"""Command-line interface for MergeFlow AI (CP1/CP2/CP3/CP4)."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from mergeflow import CURRENT_CHECKPOINT, PROJECT_NAME, __version__
from mergeflow.agents.models import AgentBudget, AgentState, StrategyName
from mergeflow.agents.providers.ollama import (
    inspect_ollama_capabilities,
    inspect_ollama_model_details,
)
from mergeflow.agents.reporting import load_run_report, write_run_artifacts
from mergeflow.agents.strategies import (
    DEFAULT_MATCHED_BUDGET,
    compare_agent_strategies,
    run_agent_scenario,
)
from mergeflow.errors import (
    GitOperationError,
    InfrastructureError,
    InvalidEvidenceError,
    MergeFlowError,
    UnknownScenarioError,
)
from mergeflow.evidence.reporting import write_pilot_evidence
from mergeflow.execution.container_runner import inspect_execution_capabilities
from mergeflow.execution.integrity import (
    run_communication_integrity_probes,
    run_live_isolation_probes,
    run_measurement_compatibility_check,
)
from mergeflow.execution.models import ExecutionPolicy, RepairRepresentation
from mergeflow.execution.patch_validator import compute_sha256
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.runner import HardenedCandidateExecutionRunner
from mergeflow.execution.trusted_evaluator import TrustedEvaluator
from mergeflow.intelligence.engine import ChangeIntelligenceEngine, EngineRunResult
from mergeflow.intelligence.evaluation import (
    run_intelligence_evaluation_suite,
    write_cp2_evidence,
)
from mergeflow.intelligence.models import ContextBudgetConfig, ResolutionStatus
from mergeflow.models import ExperimentBudget, serialize_value
from mergeflow.performance.benchmark import run_controlled_scenario_benchmark
from mergeflow.performance.comparison import run_representative_benchmarks
from mergeflow.performance.workload import DEFAULT_CONTROLLED_PAIRS, get_benchmark_spec
from mergeflow.pilot.protocol import PRIMARY_BUDGET, SENSITIVITY_BUDGETS
from mergeflow.pilot.runner import compare_scenario, evaluate_scenario, run_pilot
from mergeflow.pilot.scenarios import list_scenarios
from mergeflow.verification.models import PerformanceGatePolicy
from mergeflow.verification.receipts import verify_receipt, write_verification_receipt

INITIALIZATION_STATUS = (
    "FINAL-CORRECTIONS local release candidate (v0.1.0-rc.3): Warm Minimalism MergeFlow Studio, "
    "MergeFlow-Core, and MergeFlow-Bench implemented, audit-remediated, and verified locally"
)
MIN_PYTHON = (3, 11)
_FAILING_STATUSES = frozenset({"missing", "error"})


@dataclass(frozen=True)
class CheckResult:
    """Structured result for a single read-only environment check."""

    name: str
    status: str
    value: str
    detail: str


def build_status_payload() -> dict[str, str]:
    """Return structured status metadata for the current checkpoint implementation."""
    return {
        "project_name": PROJECT_NAME,
        "package_version": __version__,
        "current_checkpoint": CURRENT_CHECKPOINT,
        "initialization_status": INITIALIZATION_STATUS,
    }


def _check_python_version() -> CheckResult:
    version_str = platform.python_version()
    meets_min = sys.version_info >= MIN_PYTHON
    min_label = f"{MIN_PYTHON[0]}.{MIN_PYTHON[1]}"
    return CheckResult(
        name="python_version",
        status="ok" if meets_min else "error",
        value=version_str,
        detail=(
            f"Python {version_str} meets >={min_label} requirement ({sys.executable})"
            if meets_min
            else f"Python {version_str} is below required >={min_label}"
        ),
    )


def _check_operating_system() -> CheckResult:
    system = platform.system() or "unknown"
    release = platform.release() or "unknown"
    if system == "Darwin":
        mac_ver = platform.mac_ver()[0]
        value = f"macOS {mac_ver}" if mac_ver else f"{system} {release}"
        detail = f"Darwin kernel {release}"
    else:
        value = f"{system} {release}"
        detail = f"Platform {platform.platform()}"
    return CheckResult(
        name="operating_system",
        status="ok" if system != "unknown" else "warn",
        value=value,
        detail=detail,
    )


def _check_cpu_architecture() -> CheckResult:
    arch = platform.machine() or "unknown"
    return CheckResult(
        name="cpu_architecture",
        status="ok" if arch != "unknown" else "warn",
        value=arch,
        detail=f"Detected machine architecture: {arch}",
    )


def _check_git() -> CheckResult:
    git_path = shutil.which("git")
    if git_path is None:
        return CheckResult(
            name="git",
            status="missing",
            value="not found",
            detail="git executable was not found on PATH",
        )

    try:
        completed = subprocess.run(
            [git_path, "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return CheckResult(
            name="git",
            status="error",
            value="error",
            detail=f"Failed to execute {git_path}: {exc}",
        )

    output = (completed.stdout or completed.stderr).strip()
    if completed.returncode != 0:
        return CheckResult(
            name="git",
            status="error",
            value="error",
            detail=output or f"git exited with code {completed.returncode}",
        )

    return CheckResult(
        name="git",
        status="ok",
        value=output or "available",
        detail=f"Resolved at {git_path}",
    )


def _check_sqlite() -> CheckResult:
    sqlite_ver = sqlite3.sqlite_version
    return CheckResult(
        name="sqlite",
        status="ok",
        value=sqlite_ver,
        detail=f"Python sqlite3 module bound to SQLite {sqlite_ver}",
    )


def _check_virtual_env() -> CheckResult:
    in_venv = sys.prefix != sys.base_prefix
    env_var = os.environ.get("VIRTUAL_ENV")
    if in_venv:
        return CheckResult(
            name="virtual_env",
            status="ok",
            value="active",
            detail=f"Active virtual environment at {sys.prefix}",
        )
    if env_var:
        return CheckResult(
            name="virtual_env",
            status="warn",
            value="env_var_only",
            detail=(
                f"VIRTUAL_ENV={env_var} is set, but interpreter prefix matches base ({sys.prefix})"
            ),
        )
    return CheckResult(
        name="virtual_env",
        status="warn",
        value="inactive",
        detail=f"Running outside a virtual environment ({sys.prefix})",
    )


def collect_doctor_checks() -> list[CheckResult]:
    """Run safe, read-only local environment checks and return structured results."""
    return [
        _check_python_version(),
        _check_operating_system(),
        _check_cpu_architecture(),
        _check_git(),
        _check_sqlite(),
        _check_virtual_env(),
    ]


def doctor_has_failures(checks: Sequence[CheckResult]) -> bool:
    """Return True if any environment check reported a missing requirement or error."""
    return any(check.status in _FAILING_STATUSES for check in checks)


def _run_status(as_json: bool) -> int:
    payload = build_status_payload()
    if as_json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Project: {payload['project_name']}")
    print(f"Version: {payload['package_version']}")
    print(f"Checkpoint: {payload['current_checkpoint']}")
    print(f"Status: {payload['initialization_status']}")
    return 0


def _run_doctor(as_json: bool) -> int:
    checks = collect_doctor_checks()
    has_failures = doctor_has_failures(checks)
    overall = "fail" if has_failures else "ok"

    if as_json:
        payload = {
            "project_name": PROJECT_NAME,
            "package_version": __version__,
            "current_checkpoint": CURRENT_CHECKPOINT,
            "overall_status": overall,
            "checks": [asdict(item) for item in checks],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(f"{PROJECT_NAME} v{__version__} — Environment Doctor ({overall.upper()})")
        for check in checks:
            print(f"[{check.status.upper()}] {check.name}: {check.value} ({check.detail})")

    return 1 if has_failures else 0


def _run_scenarios_list(as_json: bool) -> int:
    scenarios = list_scenarios()
    if as_json:
        payload = [
            {
                "scenario_id": s.scenario_id,
                "title": s.title,
                "is_repair_control": s.is_repair_control,
                "control_expectation": s.control_expectation,
                "metric_type": s.dev_workload.metric_type.value,
                "dev_query_budget": s.dev_query_budget,
                "final_query_budget": s.final_query_budget,
                "candidate_count": len(s.candidates),
            }
            for s in scenarios
        ]
        print(json.dumps(payload, indent=2))
        return 0

    print(f"MergeFlow AI CP1 Scenarios ({len(scenarios)} total):")
    for sc in scenarios:
        kind = "control" if sc.is_repair_control else "repair"
        print(
            f"- {sc.scenario_id} [{kind}] {sc.title} "
            f"(metric={sc.dev_workload.metric_type.value}, "
            f"dev_budget={sc.dev_query_budget}, candidates={len(sc.candidates)})"
        )
    return 0


def _run_evaluate(scenario_id: str, as_json: bool) -> int:
    result = evaluate_scenario(scenario_id)
    if as_json:
        print(json.dumps(serialize_value(result), indent=2))
        return 0

    ia = result.interference
    pc = ia.performance_contrast
    print(f"Scenario {result.scenario_id}: {result.title}")
    print(f"Merge clean: {result.repo_info.merge_clean}")
    for role_key in ("B", "X", "Y", "XY"):
        rev = result.revisions[role_key]
        q_val = rev.workload.measurement.primary_cost if rev.workload.measurement else None
        print(
            f"  {role_key}: pass={rev.correctness.all_required_passed}, "
            f"failed={list(rev.correctness.failed_tests)}, "
            f"inapplicable={list(rev.correctness.inapplicable_tests)}, Q={q_val}"
        )
    print(f"Semantic classification: {ia.classification.value}")
    print(
        f"Performance contrast I(X,Y)={pc.interaction_contrast}, "
        f"additive_expected={pc.additive_expected_cost}, "
        f"budget_excess={pc.absolute_budget_excess} ({pc.interpretation})"
    )
    return 0


def _run_compare(
    scenario_id: str,
    max_candidates: int | None,
    max_units: int | None,
    as_json: bool,
) -> int:
    if max_candidates is not None and max_candidates < 1:
        print("Error: --max-candidates must be >= 1", file=sys.stderr)
        return 2
    if max_units is not None and max_units < 1:
        print("Error: --max-units must be >= 1", file=sys.stderr)
        return 2

    budget = PRIMARY_BUDGET
    if max_candidates is not None or max_units is not None:
        c_lim = max_candidates if max_candidates is not None else PRIMARY_BUDGET.max_candidates
        u_lim = max_units if max_units is not None else PRIMARY_BUDGET.max_total_units
        budget = ExperimentBudget(
            name=f"custom_{c_lim}c_{u_lim}u",
            max_candidates=c_lim,
            max_correctness_runs=c_lim,
            max_workload_runs=c_lim,
            max_total_units=u_lim,
        )

    result = compare_scenario(scenario_id, budget=budget, include_full_pool=True)
    if as_json:
        print(json.dumps(serialize_value(result), indent=2))
        return 0

    ia = result.interference
    print(f"Scenario {result.scenario_id}: {result.title}")
    if ia is not None:
        print(
            f"Classification: {ia.classification.value} (repair_applicable={ia.repair_applicable})"
        )
    if result.full_pool_reference is not None:
        fp = result.full_pool_reference
        print(
            f"Full-pool reference: {fp.pool_size} candidates, "
            f"feasible={list(fp.feasible_candidate_ids)}"
        )
    for pname, pres in result.policy_results.items():
        final_out = pres.final_evaluation.outcome.value if pres.final_evaluation else "not_run"
        print(
            f"  {pname}: selected={pres.selected_candidate_id}, "
            f"search={pres.search_outcome.value}, final={final_out}, "
            f"units={pres.budget_usage.total_units_charged}, seq={list(pres.evaluation_sequence)}"
        )
    return 0


def _run_pilot(output_dir: str | None, reproducibility_runs: int, as_json: bool) -> int:
    if reproducibility_runs < 1:
        print("Error: --reproducibility-runs must be >= 1", file=sys.stderr)
        return 2

    bundle = run_pilot(
        budget=PRIMARY_BUDGET,
        sensitivity_budgets=SENSITIVITY_BUDGETS,
        reproducibility_runs=reproducibility_runs,
    )
    written: dict[str, str] = {}
    if output_dir is not None:
        paths = write_pilot_evidence(bundle, Path(output_dir))
        written = {k: str(v) for k, v in paths.items()}

    if as_json:
        payload = {
            "protocol_version": bundle.protocol_manifest["protocol_version"],
            "protocol_sha256": bundle.protocol_manifest["protocol_sha256"],
            "continuation_decision": serialize_value(bundle.continuation_decision),
            "reproducibility": {
                "runs_executed": bundle.reproducibility_report["runs_executed"],
                "deterministic_match": bundle.reproducibility_report["deterministic_match"],
            },
            "scenarios": [
                {
                    "scenario_id": comp.scenario_id,
                    "classification": (
                        comp.interference.classification.value if comp.interference else None
                    ),
                    "pair_summary": serialize_value(comp.pair_summary),
                }
                for comp in bundle.comparisons
            ],
            "written_files": written,
        }
        print(json.dumps(payload, indent=2))
        return 0

    dec = bundle.continuation_decision
    print(
        f"MergeFlow AI Pilot ({bundle.protocol_manifest['protocol_version']} | "
        f"sha256={bundle.protocol_manifest['protocol_sha256'][:12]})"
    )
    for comp in bundle.comparisons:
        ps = comp.pair_summary
        seq_out = ps.get("sequential_final_outcome", ps.get("outcome"))
        jnt_out = ps.get("joint_final_outcome", ps.get("outcome"))
        print(
            f"- {comp.scenario_id}: class={ps.get('classification')} | "
            f"seq={ps.get('sequential_selected', '-')}[{seq_out}] | "
            f"joint={ps.get('joint_selected', '-')}[{jnt_out}] | "
            f"success={ps.get('joint_vs_sequential_success')}"
        )
    print(
        f"Pass rates: joint={dec.joint_final_verified}/{dec.applicable_tasks_count} "
        f"({dec.joint_pass_rate:.2f}), sequential={dec.sequential_final_verified}/"
        f"{dec.applicable_tasks_count} ({dec.sequential_pass_rate:.2f})"
    )
    det_match = bundle.reproducibility_report["deterministic_match"]
    runs_exec = bundle.reproducibility_report["runs_executed"]
    print(f"Reproducibility: deterministic_match={det_match} ({runs_exec} runs)")
    print(f"Continuation verdict: {dec.verdict.value}")
    if written:
        print(f"Evidence written to: {output_dir}")
    return 0


def _resolve_engine_run(
    args: argparse.Namespace,
    *,
    budget: ContextBudgetConfig | None = None,
) -> tuple[EngineRunResult | None, str, int]:
    """Validate scenario vs read-only repository target and run ChangeIntelligenceEngine."""
    scenario_id = getattr(args, "scenario", None)
    repo = getattr(args, "repo", None)
    base_ref = getattr(args, "base", None)
    bx_ref = getattr(args, "branch_x", None)
    by_ref = getattr(args, "branch_y", None)
    combined_ref = getattr(args, "combined", None)
    with_runtime = bool(getattr(args, "with_runtime", False))

    if bool(scenario_id) == bool(repo):
        print(
            "Input error: specify either --scenario <ID> or --repo <PATH> with "
            "--base, --branch-x, and --branch-y.",
            file=sys.stderr,
        )
        return None, "", 2

    engine = ChangeIntelligenceEngine()
    effective_budget = budget or ContextBudgetConfig()
    if scenario_id:
        res = engine.analyze_scenario(
            scenario_id,
            include_cp1_runtime=with_runtime,
            budget=effective_budget,
        )
        return res, f"Scenario: {scenario_id}", 0

    if not base_ref or not bx_ref or not by_ref:
        print(
            "Input error: --repo requires --base, --branch-x, and --branch-y.",
            file=sys.stderr,
        )
        return None, "", 2

    res = engine.analyze_repository(
        repo_dir=Path(repo),
        base_ref=base_ref,
        branch_x_ref=bx_ref,
        branch_y_ref=by_ref,
        combined_ref=combined_ref,
        analysis_label="read_only_local_repository",
        budget=effective_budget,
    )
    return res, f"Repository: {Path(repo).name}", 0


def _run_analyze(args: argparse.Namespace) -> int:
    res, header, code = _resolve_engine_run(args)
    if code != 0 or res is None:
        return code

    if args.json:
        print(json.dumps(serialize_value(res.report), indent=2))
        return 0

    rep = res.report
    resolved_deps = sum(
        1
        for item in (*rep.imports, *rep.calls)
        if item.resolution_status == ResolutionStatus.RESOLVED
    )
    unresolved_deps = sum(
        1
        for item in (*rep.imports, *rep.calls, *rep.sql_accesses)
        if item.resolution_status == ResolutionStatus.UNRESOLVED
    )
    sql_tables = sorted({s.resource_id for s in rep.sql_accesses if s.table_name})
    cache_res = sorted({c.cache_resource_id for c in rep.cache_accesses})

    print("MergeFlow-Core | CP2")
    print(header)
    print("Git changes:")
    print(f"  Branch X: {len(rep.branch_x_diff.file_changes)} changed file(s)")
    print(f"  Branch Y: {len(rep.branch_y_diff.file_changes)} changed file(s)")
    print("Change intelligence:")
    print(f"  Changed symbols: X={len(rep.symbol_changes_x)}, Y={len(rep.symbol_changes_y)}")
    print(f"  Resolved dependencies (imports/calls): {resolved_deps}")
    print(f"  Shared resources indexed: SQL={sql_tables}, Cache={cache_res}")
    print(f"  Unresolved relationships: {unresolved_deps}")
    if rep.interactions:
        for inter in rep.interactions:
            print("Ranked interaction:")
            print(f"  ID: {inter.interaction_id} ({inter.category.value})")
            print(f"  Symbols: {inter.branch_x_symbol} <-> {inter.branch_y_symbol}")
            print(f"  Shared resource: {inter.shared_resource_or_dependency}")
            print(f"  Priority: {inter.priority_score:.4f} (heuristic, not probability)")
            print(f"  Status: {inter.status.value}")
            if inter.hypothesis.suggested_probes:
                first_probe = inter.hypothesis.suggested_probes[0]
                print(
                    f"  Suggested diagnostic: {first_probe.get('probe_type')} "
                    f"(executed={first_probe.get('executed')})"
                )
    else:
        print("Ranked interactions: none detected under current static scope.")
    print(f"Analysis completed in {rep.timing_ms.total_ms:.2f} ms.")
    return 0


def _run_graph(args: argparse.Namespace) -> int:
    res, header, code = _resolve_engine_run(args)
    if code != 0 or res is None:
        return code

    payload = res.graph.to_dict()
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    summary = payload["summary"]
    print("MergeFlow-Core | CP2 Shared Change-Impact Graph")
    print(header)
    print(
        f"Nodes: {summary['node_count']} | Edges: {summary['edge_count']} "
        f"| Removed-in-branch edges: {summary['removed_in_branch_edge_count']}"
    )
    print(f"Nodes by type: {summary['nodes_by_type']}")
    print(f"Edges by type: {summary['edges_by_type']}")
    return 0


def _run_context(args: argparse.Namespace) -> int:
    max_bytes = getattr(args, "max_bytes", None)
    if max_bytes is not None and max_bytes < 256:
        print("Error: --max-bytes must be >= 256", file=sys.stderr)
        return 2
    budget = (
        ContextBudgetConfig(max_serialized_bytes=max_bytes)
        if max_bytes is not None
        else ContextBudgetConfig()
    )
    res, header, code = _resolve_engine_run(args, budget=budget)
    if code != 0 or res is None:
        return code

    ctx = res.report.investigation_context
    if args.json:
        print(json.dumps(serialize_value(ctx), indent=2))
        return 0

    tsum = ctx.truncation_summary
    print("MergeFlow-Core | CP2 Investigation Context")
    print(header)
    print(
        f"Files: {len(ctx.changed_files)}, Symbols: {len(ctx.selected_symbols)}, "
        f"Interactions: {len(ctx.ranked_interactions)}, Edges: {len(ctx.important_edges)}"
    )
    print(
        f"Serialized size: {tsum.serialized_bytes} / {tsum.max_serialized_bytes} bytes "
        f"(truncated={tsum.truncated})"
    )
    return 0


def _run_intelligence_evaluate(args: argparse.Namespace) -> int:
    if args.reproducibility_runs < 1:
        print("Error: --reproducibility-runs must be >= 1", file=sys.stderr)
        return 2

    if args.output_dir is not None:
        written = write_cp2_evidence(
            Path(args.output_dir),
            reproducibility_runs=args.reproducibility_runs,
            include_cp1_self_review=bool(args.include_cp1_review),
        )
        suite = written["suite"]
        eval_payload = written["eval_payload"]
    else:
        suite = run_intelligence_evaluation_suite(reproducibility_runs=args.reproducibility_runs)
        eval_payload = {
            "diff_only_vs_full_graph": {
                "diff_only": suite["ablation_summary"]["diff_only"],
                "full_graph": suite["ablation_summary"]["full_graph"],
            }
        }

    if args.json:
        out = {
            "ablation_summary": suite["ablation_summary"],
            "reproducibility": {
                "runs_executed": suite["reproducibility"]["runs_executed"],
                "deterministic_match": suite["reproducibility"]["deterministic_match"],
            },
            "diff_only_vs_full_graph": eval_payload["diff_only_vs_full_graph"],
            "output_dir": args.output_dir,
        }
        print(json.dumps(serialize_value(out), indent=2))
        return 0

    print("MergeFlow-Core | CP2 Change Intelligence Evaluation")
    for lvl_name, agg in suite["ablation_summary"].items():
        all_12 = agg["all_12_fixtures"]
        print(
            f"- {lvl_name}: precision={all_12['micro_precision']}, "
            f"recall={all_12['micro_recall']}, top1={all_12['top_1_hit_rate']}, "
            f"irrelevant={all_12['total_irrelevant']}, "
            f"mean_runtime_ms={all_12['mean_runtime_ms']}"
        )
    rep = suite["reproducibility"]
    print(
        f"Reproducibility: deterministic_match={rep['deterministic_match']} "
        f"({rep['runs_executed']} runs)"
    )
    if args.output_dir is not None:
        print(f"Evidence written to: {args.output_dir}")
    return 0


def _build_agent_doctor_payload(
    requested_model: str | None = None,
    container_image: str | None = None,
) -> dict[str, object]:
    exec_policy = (
        ExecutionPolicy(container_image=container_image) if container_image else ExecutionPolicy()
    )
    exec_caps = inspect_execution_capabilities(exec_policy)
    hardened_runner = HardenedCandidateExecutionRunner(exec_policy)
    hardened_caps = hardened_runner.inspect_capabilities()
    ollama_caps = inspect_ollama_capabilities()
    scenarios = list_scenarios()
    selected_model = requested_model or ollama_caps.recommended_model
    selected_model_live = (
        selected_model in ollama_caps.installed_models if selected_model else False
    )
    selected_model_on_disk = (
        selected_model in ollama_caps.disk_manifest_models if selected_model else False
    )
    worker_script = Path(__file__).resolve().parent / "execution" / "candidate_worker.py"
    model_details = (
        inspect_ollama_model_details(selected_model)
        if selected_model and ollama_caps.available and selected_model_live
        else None
    )

    cp4_checks = [
        {
            "id": 1,
            "name": "docker_daemon_and_cli",
            "ok": bool(exec_caps.executable_path and exec_caps.daemon_running),
            "detail": exec_caps.docker_version or exec_caps.blocker_reason or "unavailable",
        },
        {
            "id": 2,
            "name": "pinned_container_image",
            "ok": bool(exec_caps.image_available),
            "detail": f"{exec_policy.container_image} (id={exec_caps.image_id})",
        },
        {
            "id": 3,
            "name": "hardened_trusted_evaluator",
            "ok": bool(hardened_caps.ready_for_live_execution),
            "detail": hardened_caps.backend_kind.value,
        },
        {
            "id": 4,
            "name": "worker_ipc_runtime_script",
            "ok": worker_script.is_file(),
            "detail": worker_script.name,
        },
        {
            "id": 5,
            "name": "sqlite_resource_broker",
            "ok": True,
            "detail": f"SQLite {sqlite3.sqlite_version} authorizer+trace host broker",
        },
        {
            "id": 6,
            "name": "ollama_provider_and_api",
            "ok": bool(ollama_caps.available),
            "detail": f"models={list(ollama_caps.installed_models)}",
        },
        {
            "id": 7,
            "name": "selected_model_ready",
            "ok": bool(selected_model_live or selected_model_on_disk),
            "detail": (
                f"model={selected_model}, live={selected_model_live}, disk={selected_model_on_disk}"
            ),
        },
        {
            "id": 8,
            "name": "independent_final_grader",
            "ok": len(scenarios) == 6,
            "detail": f"registered_scenarios={len(scenarios)}",
        },
        {
            "id": 9,
            "name": "verification_receipts",
            "ok": True,
            "detail": "cp4-verification-receipt-v1 canonical SHA-256 receipts & verifier",
        },
        {
            "id": 10,
            "name": "statistical_benchmarking",
            "ok": True,
            "detail": "paired bootstrap benchmark & practical equivalence gate ready",
        },
        {
            "id": 11,
            "name": "legacy_cp3_compatibility",
            "ok": bool(exec_caps.ready_for_live_execution),
            "detail": exec_caps.backend_kind.value,
        },
    ]

    return {
        "project_name": PROJECT_NAME,
        "current_checkpoint": CURRENT_CHECKPOINT,
        "live_execution_ready": bool(
            hardened_caps.ready_for_live_execution and ollama_caps.available
        ),
        "providers": {
            "mock": {"available": True, "is_mock": True},
            "ollama": serialize_value(ollama_caps),
        },
        "selected_model": {
            "model_id": selected_model,
            "live_api_available": selected_model_live,
            "local_disk_manifest_present": selected_model_on_disk,
            "details": model_details,
        },
        "execution_backend": serialize_value(hardened_caps),
        "legacy_execution_backend": serialize_value(exec_caps),
        "isolation_policy": serialize_value(exec_policy),
        "evaluators": {
            "development_evaluator_ready": len(scenarios) == 6,
            "final_evaluator_ready": len(scenarios) == 6,
            "registered_scenarios": len(scenarios),
            "hardened_trusted_evaluator_ready": hardened_caps.ready_for_live_execution,
            "receipt_verifier_ready": True,
            "statistical_benchmark_ready": True,
        },
        "cp4_checks": cp4_checks,
    }


def _run_agent_doctor(args: argparse.Namespace) -> int:
    payload = _build_agent_doctor_payload(
        requested_model=getattr(args, "model", None),
        container_image=getattr(args, "container_image", None),
    )
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0
    ol = payload["providers"]["ollama"]  # type: ignore[index]
    ex = payload["execution_backend"]
    print("MergeFlow-Core | CP4 Agent Doctor")
    print(f"Live execution ready: {payload['live_execution_ready']}")
    for chk in payload["cp4_checks"]:  # type: ignore[attr-defined]
        mark = "OK" if chk["ok"] else "BLOCKED"
        print(f"[{mark}] #{chk['id']:02d} {chk['name']}: {chk['detail']}")
    if ol["blocker_reason"]:  # type: ignore[index]
        print(f"  Ollama blocker: {ol['blocker_reason']}")  # type: ignore[index]
    if ex["blocker_reason"]:  # type: ignore[index]
        print(f"  Execution blocker: {ex['blocker_reason']}")  # type: ignore[index]
    print("[OK] Mock provider & controller unit harness: available (non-live test double only)")
    return 0


def _run_agent_providers(as_json: bool) -> int:
    ol = inspect_ollama_capabilities()
    payload = {
        "providers": [
            {
                "name": "mock",
                "is_mock": True,
                "available": True,
                "models": ["mock-deterministic-v1"],
            },
            serialize_value(ol),
        ]
    }
    if as_json:
        print(json.dumps(payload, indent=2))
        return 0
    print("MergeFlow-Core | CP3 Providers")
    print("- mock [OK, test_double]: mock-deterministic-v1")
    print(
        f"- ollama [{'OK' if ol.available else 'BLOCKED'}]: endpoint={ol.endpoint}, "
        f"live_models={list(ol.installed_models)}, disk_manifests={list(ol.disk_manifest_models)}"
    )
    if ol.blocker_reason:
        print(f"  blocker: {ol.blocker_reason}")
    return 0


def _resolve_agent_runtime_options(
    args: argparse.Namespace,
) -> tuple[ExecutionPolicy | None, AgentBudget | None, float | None]:
    container_image = getattr(args, "container_image", None)
    wall_clock = getattr(args, "wall_clock_seconds", None)
    req_timeout = getattr(args, "request_timeout", None)
    budget_name = getattr(args, "budget_name", None)
    if wall_clock is not None and wall_clock <= 0:
        raise ValueError("--wall-clock-seconds must be > 0")
    if req_timeout is not None and req_timeout <= 0:
        raise ValueError("--request-timeout must be > 0")
    exec_policy = ExecutionPolicy(container_image=container_image) if container_image else None
    budget = None
    if wall_clock is not None or budget_name is not None:
        base = DEFAULT_MATCHED_BUDGET
        budget = AgentBudget(
            name=budget_name or base.name,
            max_candidates=base.max_candidates,
            max_model_calls=base.max_model_calls,
            max_validation_retries=base.max_validation_retries,
            max_correctness_runs=base.max_correctness_runs,
            max_workload_runs=base.max_workload_runs,
            max_total_units=base.max_total_units,
            max_diagnostic_runs=base.max_diagnostic_runs,
            max_tool_calls=base.max_tool_calls,
            max_duplicate_proposals=base.max_duplicate_proposals,
            max_wall_clock_seconds=wall_clock
            if wall_clock is not None
            else base.max_wall_clock_seconds,
            correctness_unit_cost=base.correctness_unit_cost,
            workload_unit_cost=base.workload_unit_cost,
        )
    return exec_policy, budget, req_timeout


def _resolve_repair_representation(raw: str | None) -> RepairRepresentation | None:
    if raw is None:
        return None
    if raw == "ast-guided":
        return RepairRepresentation.AST_GUIDED
    if raw == "structured-edits":
        return RepairRepresentation.STRUCTURED_EDITS
    if raw == "unified-diff":
        return RepairRepresentation.UNIFIED_DIFF
    raise ValueError(f"Unsupported --repair-format: {raw!r}")


def _run_agent_run(args: argparse.Namespace) -> int:
    strat = StrategyName(args.strategy)
    try:
        exec_policy, budget, req_timeout = _resolve_agent_runtime_options(args)
        rep_fmt = _resolve_repair_representation(getattr(args, "repair_format", None))
        num_ctx = int(getattr(args, "num_ctx", 12288))
        if num_ctx < 1024:
            raise ValueError("--num-ctx must be >= 1024")
        keep_alive = getattr(args, "keep_alive", None)
        execution_backend = getattr(args, "execution_backend", None)
        seed = getattr(args, "seed", 42)
    except ValueError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    run_res = run_agent_scenario(
        scenario_id=args.scenario,
        strategy_name=strat,
        provider_name=args.provider,
        model_id=args.model,
        budget=budget,
        execution_policy=exec_policy,
        seed=seed,
        request_timeout_seconds=req_timeout,
        repair_representation=rep_fmt,
        execution_backend=execution_backend,
        num_ctx=num_ctx,
        keep_alive=keep_alive,
    )
    written: dict[str, str] = {}
    if args.output_dir is not None:
        run_dir = Path(args.output_dir) / run_res.run_id
        written = {k: str(v) for k, v in write_run_artifacts(run_res, run_dir).items()}

    if args.json:
        out = {
            "run_id": run_res.run_id,
            "scenario_id": run_res.config.scenario_id,
            "strategy": run_res.config.strategy_name.value,
            "provider": run_res.config.provider_name,
            "model_id": run_res.config.model_id,
            "execution_backend": run_res.config.execution_backend.value,
            "is_mock_run": run_res.is_mock_run,
            "final_state": run_res.final_state.value,
            "termination_reason": run_res.termination_reason.value,
            "recommendation": serialize_value(run_res.recommendation),
            "budget_consumption": serialize_value(run_res.budget_consumption),
            "verification_receipt_id": getattr(run_res.verification_receipt, "receipt_id", None),
            "written_files": written,
        }
        print(json.dumps(out, indent=2))
    else:
        rec = run_res.recommendation
        print(f"MergeFlow-Core | CP4 Agent Run ({run_res.run_id})")
        print(
            f"Scenario={run_res.config.scenario_id} "
            f"Strategy={run_res.config.strategy_name.value} "
            f"Provider={run_res.config.provider_name} "
            f"Backend={run_res.config.execution_backend.value} "
            f"(is_mock={run_res.is_mock_run})"
        )
        print(
            f"State={run_res.final_state.value} Outcome={rec.outcome.value} "
            f"Termination={run_res.termination_reason.value}"
        )
        if rec.selected_candidate_id:
            print(
                f"Selected={rec.selected_candidate_id} "
                f"dev_Q={rec.measured_dev_cost} final_Q={rec.measured_final_cost}"
            )
        if run_res.verification_receipt is not None:
            print(f"Receipt={run_res.verification_receipt.receipt_id}")
        if rec.infrastructure_or_model_limitations:
            print(f"Limitations: {list(rec.infrastructure_or_model_limitations)}")
        if written:
            print(f"Run bundle written to: {Path(args.output_dir) / run_res.run_id}")

    if run_res.final_state in {AgentState.EXECUTION_UNAVAILABLE, AgentState.PROVIDER_FAILURE}:
        return 4
    if run_res.final_state == AgentState.INVALID_EVIDENCE:
        return 3
    if run_res.final_state == AgentState.VERIFIED_FOR_SCOPE:
        return 0
    return 5


def _run_agent_compare(args: argparse.Namespace) -> int:
    try:
        exec_policy, budget, req_timeout = _resolve_agent_runtime_options(args)
        rep_fmt = _resolve_repair_representation(getattr(args, "repair_format", None))
        num_ctx = int(getattr(args, "num_ctx", 12288))
        if num_ctx < 1024:
            raise ValueError("--num-ctx must be >= 1024")
        keep_alive = getattr(args, "keep_alive", None)
        execution_backend = getattr(args, "execution_backend", None)
        seed = getattr(args, "seed", 42)
    except ValueError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    comp = compare_agent_strategies(
        scenario_id=args.scenario,
        provider_name=args.provider,
        model_id=args.model,
        budget=budget,
        execution_policy=exec_policy,
        seed=seed,
        request_timeout_seconds=req_timeout,
        repair_representation=rep_fmt,
        execution_backend=execution_backend,
        num_ctx=num_ctx,
        keep_alive=keep_alive,
    )
    written: dict[str, list[str]] = {}
    if args.output_dir is not None:
        base = Path(args.output_dir)
        for sname, srun in comp["runs"].items():
            written[sname] = [
                str(p) for p in write_run_artifacts(srun, base / srun.run_id).values()
            ]

    if args.json:
        print(
            json.dumps(
                {
                    "scenario_id": comp["scenario_id"],
                    "provider_name": comp["provider_name"],
                    "is_mock_comparison": comp["is_mock_comparison"],
                    "budget_name": comp["budget_name"],
                    "summary": comp["summary"],
                    "written": written,
                },
                indent=2,
            )
        )
    else:
        print(
            f"MergeFlow-Core | CP3 Strategy Compare ({comp['scenario_id']}, "
            f"provider={comp['provider_name']}, is_mock={comp['is_mock_comparison']})"
        )
        for row in comp["summary"]:
            print(
                f"- {row['strategy_code']} {row['strategy_name']}: "
                f"state={row['final_state']} outcome={row['outcome']} "
                f"attempts={row['attempts']} units={row['units_charged']} "
                f"final_Q={row['measured_final_cost']}"
            )
    blocked = any(
        r.final_state in {AgentState.EXECUTION_UNAVAILABLE, AgentState.PROVIDER_FAILURE}
        for r in comp["runs"].values()
    )
    return 4 if blocked else 0


def _run_agent_report(args: argparse.Namespace) -> int:
    runs_dir = Path(args.runs_dir)
    try:
        report_data = load_run_report(args.run_id, runs_dir)
    except FileNotFoundError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report_data, indent=2))
        return 0
    print(report_data["recommendation_markdown"])
    return 0


def _run_execution_doctor(args: argparse.Namespace) -> int:
    img = getattr(args, "container_image", None)
    policy = ExecutionPolicy(container_image=img) if img else ExecutionPolicy()
    runner = HardenedCandidateExecutionRunner(policy)
    hardened_caps = runner.inspect_capabilities()
    legacy_caps = inspect_execution_capabilities(policy)
    worker_script = Path(__file__).resolve().parent / "execution" / "candidate_worker.py"
    payload = {
        "current_checkpoint": CURRENT_CHECKPOINT,
        "ready_for_live_execution": bool(hardened_caps.ready_for_live_execution),
        "hardened_execution": serialize_value(hardened_caps),
        "legacy_execution": serialize_value(legacy_caps),
        "policy": serialize_value(policy),
        "worker_script_present": worker_script.is_file(),
        "sqlite_version": sqlite3.sqlite_version,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0 if hardened_caps.ready_for_live_execution else 4
    print("MergeFlow-Core | CP4 Execution Doctor")
    print(f"Ready: {hardened_caps.ready_for_live_execution} ({hardened_caps.backend_kind.value})")
    print(f"Docker daemon: {hardened_caps.daemon_running} ({hardened_caps.docker_version})")
    print(f"Pinned image: {policy.container_image} (available={hardened_caps.image_available})")
    print(f"Worker IPC script present: {worker_script.is_file()}")
    if hardened_caps.blocker_reason:
        print(f"Blocker: {hardened_caps.blocker_reason}")
    return 0 if hardened_caps.ready_for_live_execution else 4


def _run_execution_verify_isolation(args: argparse.Namespace) -> int:
    img = getattr(args, "container_image", None)
    policy = ExecutionPolicy(container_image=img) if img else ExecutionPolicy()
    runner = HardenedCandidateExecutionRunner(policy)
    caps = runner.inspect_capabilities()
    if not caps.ready_for_live_execution:
        out = {
            "checkpoint": CURRENT_CHECKPOINT,
            "all_passed": False,
            "error": caps.blocker_reason or "Docker runtime/image unavailable.",
        }
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"Execution unavailable: {out['error']}", file=sys.stderr)
        return 4
    iso = run_live_isolation_probes(policy)
    out: dict[str, object] = {"isolation": iso}
    all_ok = bool(iso["all_passed"])
    if getattr(args, "include_communication", False):
        comm = run_communication_integrity_probes(policy)
        out["communication"] = comm
        all_ok = all_ok and bool(comm["all_passed"])
    if getattr(args, "include_compatibility", False):
        compat = run_measurement_compatibility_check(policy)
        out["compatibility"] = compat
        all_ok = all_ok and bool(compat["all_compatible"])
    out["all_passed"] = all_ok
    if args.json:
        print(json.dumps(serialize_value(out), indent=2))
    else:
        print(
            f"MergeFlow-Core | CP4 Isolation Verification: "
            f"{iso['checks_passed']}/{iso['checks_total']} passed (all_passed={all_ok})"
        )
    return 0 if all_ok else 4


def _run_verification_evaluate(args: argparse.Namespace) -> int:
    from mergeflow.bench.registry import resolve_scenario_spec

    sc = resolve_scenario_spec(args.scenario)
    _task, final_spec = build_sanitized_task_export(args.scenario)
    ctrl_id = getattr(args, "controlled_candidate", None)
    patch_file = getattr(args, "patch_file", None)
    if bool(ctrl_id) == bool(patch_file):
        print(
            "Input error: specify exactly one of --controlled-candidate or --patch-file",
            file=sys.stderr,
        )
        return 2
    if ctrl_id:
        match = next((c for c in sc.candidates if c.metadata.candidate_id == ctrl_id), None)
        if match is None:
            print(f"Input error: unknown controlled candidate {ctrl_id!r}", file=sys.stderr)
            return 2
        cand_id = match.metadata.candidate_id
        patch_diff = match.patch_diff
        patch_hash = match.metadata.patch_hash
        parent_ref = final_spec.combined_sha
    else:
        patch_path = Path(patch_file)
        if not patch_path.is_file():
            print(f"Input error: patch file not found: {patch_path}", file=sys.stderr)
            return 2
        patch_diff = patch_path.read_text(encoding="utf-8")
        patch_hash = compute_sha256(patch_diff)
        cand_id = patch_path.stem
        parent_ref = getattr(args, "parent_ref", None) or final_spec.combined_sha

    img = getattr(args, "container_image", None)
    policy = ExecutionPolicy(container_image=img) if img else ExecutionPolicy()
    perf_pol = PerformanceGatePolicy(args.performance_policy)
    evaluator = TrustedEvaluator(policy)
    caps = evaluator.inspect_capabilities()
    if not caps.ready_for_live_execution:
        out = {
            "checkpoint": CURRENT_CHECKPOINT,
            "error": caps.blocker_reason or "Docker runtime/image unavailable.",
        }
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"Execution unavailable: {out['error']}", file=sys.stderr)
        return 4

    from mergeflow.verification.independent_grader import IndependentFinalGrader

    grader = IndependentFinalGrader(evaluator, performance_policy=perf_pol)
    from mergeflow.execution.workspace import prepare_candidate_workspace

    with prepare_candidate_workspace(
        candidate_id=f"{cand_id}_cli_hash",
        parent_ref=parent_ref,
        parent_files=final_spec.combined_files,
        patch_diff=patch_diff,
        patch_hash=patch_hash,
        allowed_paths=final_spec.allowed_patch_paths,
    ) as (_ws_dir, ws_spec):
        exp_hash = ws_spec.content_hash
    fin, acc, rec = grader.grade(
        final_spec=final_spec,
        candidate_id=cand_id,
        parent_ref=parent_ref,
        patch_diff=patch_diff,
        patch_hash=patch_hash,
        expected_content_hash=exp_hash,
    )
    rec_path = getattr(args, "output_receipt", None)
    if rec_path:
        write_verification_receipt(rec, Path(rec_path))
    if args.json:
        print(
            json.dumps(
                {
                    "scenario_id": sc.scenario_id,
                    "candidate_id": cand_id,
                    "final_evaluation": serialize_value(fin),
                    "acceptance": serialize_value(acc),
                    "receipt": serialize_value(rec),
                    "receipt_path": str(rec_path) if rec_path else None,
                },
                indent=2,
            )
        )
    else:
        print(
            f"MergeFlow-Core | CP4 Independent Final Grading ({sc.scenario_id} / {cand_id}): "
            f"verdict={acc.verdict_label} verified={acc.verified_for_scope} "
            f"cost={acc.measured_query_cost}/{acc.frozen_query_budget}"
        )
        if rec_path:
            print(f"Receipt written to: {rec_path}")
    return 0 if acc.verified_for_scope else 5


def _run_benchmark_run(args: argparse.Namespace) -> int:
    suite = getattr(args, "suite", None)
    scenario_id = getattr(args, "scenario", None)
    if bool(suite) == bool(scenario_id):
        print(
            "Input error: specify either --scenario ID or --suite representative",
            file=sys.stderr,
        )
        return 2
    img = getattr(args, "container_image", None)
    policy = ExecutionPolicy(container_image=img) if img else ExecutionPolicy()
    evaluator = TrustedEvaluator(policy)
    caps = evaluator.inspect_capabilities()
    if not caps.ready_for_live_execution:
        out = {
            "checkpoint": CURRENT_CHECKPOINT,
            "error": caps.blocker_reason or "Docker runtime/image unavailable.",
        }
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"Execution unavailable: {out['error']}", file=sys.stderr)
        return 4

    if suite == "representative":
        payload_obj: object = run_representative_benchmarks(
            evaluator=evaluator,
            warmup_pairs=args.warmups,
            repetitions=args.repetitions,
            min_valid_pairs=args.min_valid_pairs,
            seed=args.seed,
            tolerance_ratio=args.tolerance_ratio,
            bootstrap_resamples=args.bootstrap_resamples,
        )
    else:
        ref_id = getattr(args, "reference_candidate", None)
        cand_id = getattr(args, "candidate", None)
        if (not ref_id or not cand_id) and scenario_id in DEFAULT_CONTROLLED_PAIRS:
            def_ref, def_cand = DEFAULT_CONTROLLED_PAIRS[scenario_id]
            ref_id = ref_id or def_ref
            cand_id = cand_id or def_cand
        if not ref_id or not cand_id:
            print(
                "Input error: --reference-candidate and --candidate required for this scenario",
                file=sys.stderr,
            )
            return 2
        spec = get_benchmark_spec(
            scenario_id,
            warmup_pairs=args.warmups,
            repetitions=args.repetitions,
            min_valid_pairs=args.min_valid_pairs,
            seed=args.seed,
            tolerance_ratio=args.tolerance_ratio,
            bootstrap_resamples=args.bootstrap_resamples,
        )
        payload_obj = run_controlled_scenario_benchmark(
            evaluator=evaluator,
            scenario_id=scenario_id,
            reference_candidate_id=ref_id,
            candidate_id=cand_id,
            spec=spec,
        )

    serialized = serialize_value(payload_obj)
    out_path = getattr(args, "output", None)
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(serialized, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(serialized, indent=2))
    elif suite == "representative":
        print(
            f"MergeFlow-Core | CP4 Representative Benchmark: "
            f"verdict={serialized['overall_statistical_verdict']}"
        )
    else:
        print(
            f"MergeFlow-Core | CP4 Scenario Benchmark ({scenario_id}): "
            f"verdict={serialized['statistical_verdict']} "
            f"ratio_med={serialized['comparison']['median_ratio_candidate_over_ref']:.4f}"
        )
    return 0


def _run_receipt_verify(args: argparse.Namespace) -> int:
    rpath = Path(args.receipt)
    bdir = Path(args.base_dir) if getattr(args, "base_dir", None) else rpath.parent
    res = verify_receipt(
        rpath,
        base_dir=bdir,
        expected_candidate_content_hash=getattr(args, "expected_content_hash", None),
        expected_protocol_hash=getattr(args, "expected_protocol_hash", None),
    )
    if args.json:
        print(json.dumps(serialize_value(res), indent=2))
    else:
        print(
            f"MergeFlow-Core | CP4 Receipt Verify: status={res.status.value} "
            f"valid={res.valid} receipt_id={res.receipt_id}"
        )
        if res.failures:
            for fail in res.failures:
                print(f"- Failure: {fail}")
    return 0 if res.valid else 3


def _normalize_split_arg(raw: str | None) -> str | None:
    if raw is None:
        return None
    norm = raw.strip().lower().replace("-", "_")
    if norm not in {"development", "calibration", "held_out"}:
        raise ValueError(f"Unsupported split: {raw!r}")
    return norm


def _run_bench_list(args: argparse.Namespace) -> int:
    from mergeflow.bench.registry import list_benchmark_tasks

    split = _normalize_split_arg(getattr(args, "split", None))
    tasks = list_benchmark_tasks(split=split)
    payload = {
        "total_tasks": len(tasks),
        "split": split or "all",
        "tasks": [
            {
                "task_id": t.task_id,
                "title": t.title,
                "task_family": t.task_family,
                "dataset_split": t.dataset_split.value,
                "classification": t.scenario_classification.value,
                "is_repair_eligible": t.is_repair_eligible,
                "is_negative_control": t.is_negative_control,
                "dev_query_budget": t.development_resource_budget,
            }
            for t in tasks
        ],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"MergeFlow-Bench | Tasks ({len(tasks)}):")
        for item in payload["tasks"]:  # type: ignore[attr-defined]
            print(
                f"  {item['task_id']} [{item['dataset_split']}] "
                f"family={item['task_family']} eligible={item['is_repair_eligible']} "
                f"- {item['title']}"
            )
    return 0


def _run_bench_inspect(args: argparse.Namespace) -> int:
    from mergeflow.bench.registry import inspect_public_task

    payload = inspect_public_task(args.task)
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"MergeFlow-Bench | Public Task Spec: {payload['task_id']} ({payload['title']})")
        print(
            f"  split={payload['dataset_split']} family={payload['task_family']} "
            f"eligible={payload['is_repair_eligible']} "
            f"dev_budget={payload['development_resource_budget']}"
        )
        print(f"  paths={payload['authorized_production_paths']}")
    return 0


def _run_bench_validate(args: argparse.Namespace) -> int:
    from mergeflow.bench.validation import validate_all_benchmark_tasks

    backend = str(getattr(args, "backend", "subprocess"))
    split = _normalize_split_arg(getattr(args, "split", None))
    raw_tasks = getattr(args, "task", None)
    task_ids = [raw_tasks] if raw_tasks else None
    img = getattr(args, "container_image", None)
    policy = ExecutionPolicy(container_image=img) if img else ExecutionPolicy()

    if backend == "docker":
        caps = HardenedCandidateExecutionRunner(policy).inspect_capabilities()
        if not caps.ready_for_live_execution:
            out = {
                "backend": "docker",
                "error": caps.blocker_reason or "Docker execution unavailable.",
            }
            if args.json:
                print(json.dumps(out, indent=2))
            else:
                print(f"Execution unavailable: {out['error']}", file=sys.stderr)
            return 4

    summary = validate_all_benchmark_tasks(
        task_ids=task_ids,
        split=split,
        backend=backend,
        policy=policy,
    )
    out_path = getattr(args, "output", None)
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"MergeFlow-Bench | QA Validation (backend={backend}): "
            f"counts={summary['status_counts']}, drift_all_zero={summary['zero_counter_drift_all']}"
        )
    return 0 if summary["rejected_count"] == 0 else 3


def _run_bench_plan(args: argparse.Namespace) -> int:
    from mergeflow.bench.protocol import build_campaign_plan

    split = _normalize_split_arg(getattr(args, "split", "held_out")) or "held_out"
    raw_tasks = getattr(args, "tasks", None)
    task_ids = (
        tuple(t.strip().upper() for t in raw_tasks.split(",") if t.strip()) if raw_tasks else None
    )
    plan = build_campaign_plan(
        split=split,
        task_ids=task_ids,
        seed=int(getattr(args, "seed", 202605)),
        protocol_id=str(getattr(args, "protocol_id", "cp5-campaign-plan")),
    )
    out_path = getattr(args, "output", None)
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print(
            f"MergeFlow-Bench | Plan ({split}): "
            f"{plan['scheduled_runs_count']} runs, proto_sha={plan['protocol_sha256'][:16]}"
        )
    return 0


def _run_bench_execute(args: argparse.Namespace, *, resume: bool) -> int:
    from mergeflow.bench.reporting import analyze_and_export_campaign
    from mergeflow.bench.runner import ResumableCampaignRunner

    camp_dir = Path(args.campaign_dir)
    proto_arg = getattr(args, "protocol", None)
    proto_path = Path(proto_arg) if proto_arg else (camp_dir / "protocol_snapshot.json")
    if not proto_path.is_file():
        print(f"Input error: protocol file not found: {proto_path}", file=sys.stderr)
        return 2
    runner = ResumableCampaignRunner(mock_mode=bool(getattr(args, "mock", False)))
    try:
        state = runner.execute_campaign(
            protocol_path=proto_path,
            campaign_dir=camp_dir,
            campaign_id=getattr(args, "campaign_id", None),
            resume=resume,
            max_runs_this_invocation=getattr(args, "max_runs", None),
        )
    except ValueError as exc:
        print(f"Protocol error: {exc}", file=sys.stderr)
        return 3

    analysis = analyze_and_export_campaign(campaign_dir=camp_dir, output_dir=camp_dir)
    if args.json:
        print(
            json.dumps(
                {
                    "campaign_id": state.campaign_id,
                    "protocol_sha256": state.protocol_sha256,
                    "runs_count": len(state.runs),
                    "stopped_due_to_limit": state.stopped_due_to_limit,
                    "strategy_results": analysis["strategy_results"],
                },
                indent=2,
            )
        )
    else:
        print(
            f"MergeFlow-Bench | Campaign {state.campaign_id}: "
            f"{len(state.runs)} scheduled runs updated."
        )
    return 0


def _run_bench_analyze(args: argparse.Namespace) -> int:
    from mergeflow.bench.reporting import analyze_and_export_campaign

    camp_dir = Path(args.campaign_dir)
    out_dir = Path(args.output_dir) if getattr(args, "output_dir", None) else camp_dir
    analysis = analyze_and_export_campaign(campaign_dir=camp_dir, output_dir=out_dir)
    if args.json:
        print(json.dumps(analysis, indent=2))
    else:
        print(f"MergeFlow-Bench | Analyzed campaign {analysis['campaign_id']} -> {out_dir}")
    return 0


def _run_bench_report(args: argparse.Namespace) -> int:
    from mergeflow.bench.reporting import (
        analyze_and_export_campaign,
        render_campaign_markdown_report,
    )

    camp_dir = Path(args.campaign_dir)
    analysis = analyze_and_export_campaign(campaign_dir=camp_dir, output_dir=camp_dir)
    md = render_campaign_markdown_report(analysis)
    out_path = getattr(args, "output", None)
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(md, encoding="utf-8")
    if args.json:
        print(json.dumps({"campaign_id": analysis["campaign_id"], "markdown": md}, indent=2))
    else:
        print(md)
    return 0


def _run_studio_cmd(args: argparse.Namespace) -> int:
    try:
        from mergeflow.studio.config import StudioConfig
        from mergeflow.studio.dependencies import StudioContainer
    except ImportError as exc:
        raise InfrastructureError(
            "Studio dependencies are not installed. Install with: "
            "`.venv/bin/python -m pip install -e '.[studio,dev]'`"
        ) from exc

    sub = getattr(args, "studio_cmd", None)
    if sub == "start":
        from mergeflow.studio.app import serve_studio

        cfg = StudioConfig.from_env(
            workspace_root=Path(".").resolve(),
            host=args.host,
            port=args.port,
            dev_mode=bool(args.dev),
            simulate_unavailable_runtime=True if args.simulate_unavailable else None,
        )
        print(f"Starting MergeFlow Studio on http://{cfg.host}:{cfg.port} (loopback only)...")
        serve_studio(cfg)
        return 0
    if sub == "ingest":
        cfg = StudioConfig.from_env(workspace_root=Path(".").resolve())
        c = StudioContainer.build(cfg)
        res = c.ingestor.ingest_all()
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"Studio ingestion completed in {res['duration_ms']}ms: {res['counts']}")
        return 0
    if sub == "status":
        cfg = StudioConfig.from_env(
            workspace_root=Path(".").resolve(), enable_startup_ingestion=False
        )
        c = StudioContainer.build(cfg)
        caps = c.runtime_service.get_capabilities().model_dump()
        cons = c.persistence.check_filesystem_consistency(cfg.resolved_workspace_root())
        payload = {"capabilities": caps, "consistency": cons}
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(
                f"MergeFlow Studio ({caps['active_checkpoint']}) | "
                f"artifacts={caps['evidence_artifacts_count']} | "
                f"docker_ready={caps['docker_daemon_running']} | "
                f"ollama_ready={caps['ollama_available']}"
            )
        return 0
    return 0


def _add_target_args(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("--scenario", default=None, help="Controlled scenario ID (e.g. MF-001).")
    subparser.add_argument("--repo", default=None, help="Authorized local Git repository path.")
    subparser.add_argument("--base", default=None, help="Base commit ref (with --repo).")
    subparser.add_argument("--branch-x", default=None, help="Branch X commit ref (with --repo).")
    subparser.add_argument("--branch-y", default=None, help="Branch Y commit ref (with --repo).")
    subparser.add_argument("--combined", default=None, help="Optional combined commit ref.")
    subparser.add_argument("--json", action="store_true", help="Emit JSON output.")


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="mergeflow",
        description=(
            "MergeFlow AI CLI (CP1/CP2): deterministic evaluation and static change intelligence."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    status_parser = subparsers.add_parser(
        "status",
        help="Show MergeFlow AI project identity, version, and current checkpoint status.",
    )
    status_parser.add_argument("--json", action="store_true", help="Emit JSON output.")

    doctor_parser = subparsers.add_parser(
        "doctor",
        help="Run safe, read-only local environment checks.",
    )
    doctor_parser.add_argument("--json", action="store_true", help="Emit JSON output.")

    scenarios_parser = subparsers.add_parser(
        "scenarios",
        help="Inspect registered CP1 controlled benchmark scenarios.",
    )
    scenarios_sub = scenarios_parser.add_subparsers(dest="scenarios_cmd", metavar="ACTION")
    sc_list_parser = scenarios_sub.add_parser("list", help="List available CP1 scenarios.")
    sc_list_parser.add_argument("--json", action="store_true", help="Emit JSON output.")

    eval_parser = subparsers.add_parser(
        "evaluate",
        help="Generate disposable Git fixture and run four-revision evaluation for one scenario.",
    )
    eval_parser.add_argument("--scenario", required=True, help="Scenario ID (e.g. MF-001).")
    eval_parser.add_argument("--json", action="store_true", help="Emit JSON output.")

    compare_parser = subparsers.add_parser(
        "compare",
        help="Compare baseline and joint search policies on one scenario.",
    )
    compare_parser.add_argument("--scenario", required=True, help="Scenario ID (e.g. MF-001).")
    compare_parser.add_argument(
        "--max-candidates", type=int, default=None, help="Candidate budget."
    )
    compare_parser.add_argument("--max-units", type=int, default=None, help="Total unit budget.")
    compare_parser.add_argument("--json", action="store_true", help="Emit JSON output.")

    pilot_parser = subparsers.add_parser(
        "pilot",
        help="Execute the full six-scenario CP1 proof-of-value experiment.",
    )
    pilot_sub = pilot_parser.add_subparsers(dest="pilot_cmd", metavar="ACTION")
    pilot_run_parser = pilot_sub.add_parser("run", help="Run the full six-scenario CP1 pilot.")
    pilot_run_parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    pilot_run_parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional directory path to write JSON/CSV pilot evidence artifacts.",
    )
    pilot_run_parser.add_argument(
        "--reproducibility-runs",
        type=int,
        default=2,
        help="Number of repeated full runs to verify deterministic matching (default: 2).",
    )

    analyze_parser = subparsers.add_parser(
        "analyze",
        help="Run read-only Git+AST Change Intelligence analysis on a scenario or local repo.",
    )
    _add_target_args(analyze_parser)
    analyze_parser.add_argument(
        "--with-runtime",
        action="store_true",
        help="Reconcile static hypotheses with CP1 dev runtime evaluation (--scenario only).",
    )

    graph_parser = subparsers.add_parser(
        "graph",
        help="Build and inspect the revision-aware Shared Change-Impact Graph.",
    )
    _add_target_args(graph_parser)

    context_parser = subparsers.add_parser(
        "context",
        help="Build the budgeted, sanitized Investigation Context payload for CP3.",
    )
    _add_target_args(context_parser)
    context_parser.add_argument(
        "--with-runtime",
        action="store_true",
        help="Attach CP1 dev runtime observations (--scenario only).",
    )
    context_parser.add_argument(
        "--max-bytes",
        type=int,
        default=None,
        help="Maximum serialized UTF-8 byte budget for context output.",
    )

    intel_parser = subparsers.add_parser(
        "intelligence",
        help="Evaluate Change Intelligence retrieval quality, ablation, and reproducibility.",
    )
    intel_sub = intel_parser.add_subparsers(dest="intel_cmd", metavar="ACTION")
    intel_eval = intel_sub.add_parser(
        "evaluate",
        help="Run CP2 static analysis evaluation across CP1 + supplementary fixtures.",
    )
    intel_eval.add_argument("--json", action="store_true", help="Emit JSON output.")
    intel_eval.add_argument(
        "--output-dir",
        default=None,
        help="Optional output directory for CP2 JSON/CSV/graph/context artifacts.",
    )
    intel_eval.add_argument(
        "--reproducibility-runs",
        type=int,
        default=2,
        help="Number of repeated evaluation runs for determinism verification.",
    )
    intel_eval.add_argument(
        "--include-cp1-review",
        action="store_true",
        help="Also run seeded CP1 integrity robustness checks when writing evidence.",
    )

    agent_parser = subparsers.add_parser(
        "agent",
        help="Run CP3 bounded agent checks, strategy comparisons, and run report inspection.",
    )
    agent_sub = agent_parser.add_subparsers(dest="agent_cmd", metavar="ACTION")

    ag_doc = agent_sub.add_parser(
        "doctor", help="Inspect CP3 provider and execution isolation readiness."
    )
    ag_doc.add_argument("--model", default=None, help="Optional model ID to inspect.")
    ag_doc.add_argument(
        "--container-image",
        default=None,
        help="Optional Docker image tag/digest override to inspect.",
    )
    ag_doc.add_argument("--json", action="store_true", help="Emit JSON output.")

    ag_prov = agent_sub.add_parser("providers", help="List available CP3 model providers.")
    ag_prov.add_argument("--json", action="store_true", help="Emit JSON output.")

    ag_run = agent_sub.add_parser("run", help="Run a bounded CP3 agent workflow on a scenario.")
    ag_run.add_argument("--scenario", required=True, help="Scenario ID (e.g. MF-001).")
    ag_run.add_argument(
        "--provider", choices=("mock", "ollama"), default="mock", help="Model provider."
    )
    ag_run.add_argument("--model", default=None, help="Model ID (required/recommended for ollama).")
    ag_run.add_argument(
        "--strategy",
        choices=("diff-sequential", "diff-joint", "graph-sequential", "graph-joint"),
        default="graph-joint",
        help="Agent workflow strategy.",
    )
    ag_run.add_argument(
        "--container-image",
        default=None,
        help="Optional immutable Docker image ref (e.g. python@sha256:...).",
    )
    ag_run.add_argument(
        "--wall-clock-seconds",
        type=float,
        default=None,
        help="Optional calibrated wall-clock deadline override (default: 120.0).",
    )
    ag_run.add_argument(
        "--request-timeout",
        type=float,
        default=None,
        help="Optional per-request model timeout override in seconds (default: 45.0).",
    )
    ag_run.add_argument(
        "--budget-name",
        default=None,
        help="Optional frozen budget label.",
    )
    ag_run.add_argument(
        "--repair-format",
        choices=("ast-guided", "structured-edits", "unified-diff"),
        default=None,
        help="Candidate repair payload representation (default: structured-edits for live ollama).",
    )
    ag_run.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Base deterministic seed passed to model provider (default: 42).",
    )
    ag_run.add_argument(
        "--execution-backend",
        choices=("hardened", "legacy-cp3"),
        default="hardened",
        help="Live execution backend for Ollama runs (default: hardened).",
    )
    ag_run.add_argument(
        "--num-ctx",
        type=int,
        default=12288,
        help="Context window size passed to local provider (default: 12288).",
    )
    ag_run.add_argument(
        "--keep-alive",
        default=None,
        help="Optional Ollama keep_alive duration string (e.g. '10m' or '0').",
    )
    ag_run.add_argument(
        "--output-dir", default=None, help="Optional directory to write run bundle."
    )
    ag_run.add_argument("--json", action="store_true", help="Emit JSON output.")

    ag_cmp = agent_sub.add_parser("compare", help="Compare matched S1-S4 agent strategies.")
    ag_cmp.add_argument("--scenario", required=True, help="Scenario ID (e.g. MF-001).")
    ag_cmp.add_argument(
        "--provider", choices=("mock", "ollama"), default="mock", help="Model provider."
    )
    ag_cmp.add_argument("--model", default=None, help="Optional model ID.")
    ag_cmp.add_argument(
        "--container-image",
        default=None,
        help="Optional immutable Docker image ref (e.g. python@sha256:...).",
    )
    ag_cmp.add_argument(
        "--wall-clock-seconds",
        type=float,
        default=None,
        help="Optional calibrated wall-clock deadline override (default: 120.0).",
    )
    ag_cmp.add_argument(
        "--request-timeout",
        type=float,
        default=None,
        help="Optional per-request model timeout override in seconds (default: 45.0).",
    )
    ag_cmp.add_argument(
        "--budget-name",
        default=None,
        help="Optional frozen budget label.",
    )
    ag_cmp.add_argument(
        "--repair-format",
        choices=("ast-guided", "structured-edits", "unified-diff"),
        default=None,
        help="Candidate repair payload representation.",
    )
    ag_cmp.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Base deterministic seed passed to model provider (default: 42).",
    )
    ag_cmp.add_argument(
        "--execution-backend",
        choices=("hardened", "legacy-cp3"),
        default="hardened",
        help="Live execution backend for Ollama runs (default: hardened).",
    )
    ag_cmp.add_argument(
        "--num-ctx",
        type=int,
        default=12288,
        help="Context window size passed to local provider (default: 12288).",
    )
    ag_cmp.add_argument(
        "--keep-alive",
        default=None,
        help="Optional Ollama keep_alive duration string (e.g. '10m' or '0').",
    )
    ag_cmp.add_argument("--output-dir", default=None, help="Optional output dir for run bundles.")
    ag_cmp.add_argument("--json", action="store_true", help="Emit JSON output.")

    ag_rep = agent_sub.add_parser("report", help="Inspect persisted CP3/CP4 run bundle.")
    ag_rep.add_argument("--run-id", required=True, help="Recorded run ID under --runs-dir.")
    ag_rep.add_argument("--runs-dir", default="checkpoints/CP4/runs", help="Runs directory.")
    ag_rep.add_argument("--json", action="store_true", help="Emit JSON output.")

    exec_parser = subparsers.add_parser(
        "execution",
        help="Inspect CP4 hardened Docker+broker readiness and verify container isolation.",
    )
    exec_sub = exec_parser.add_subparsers(dest="exec_cmd", metavar="ACTION")
    ex_doc = exec_sub.add_parser("doctor", help="Inspect CP4 hardened execution prerequisites.")
    ex_doc.add_argument("--container-image", default=None, help="Pinned Docker image ref.")
    ex_doc.add_argument("--json", action="store_true", help="Emit JSON output.")
    ex_iso = exec_sub.add_parser(
        "verify-isolation",
        help="Run live Docker isolation, IPC, and measurement compatibility probes.",
    )
    ex_iso.add_argument("--container-image", default=None, help="Pinned Docker image ref.")
    ex_iso.add_argument(
        "--include-communication",
        action="store_true",
        help="Also run CP4 IPC communication integrity suite.",
    )
    ex_iso.add_argument(
        "--include-compatibility",
        action="store_true",
        help="Also run CP1 vs CP4 query-count compatibility suite.",
    )
    ex_iso.add_argument("--json", action="store_true", help="Emit JSON output.")

    ver_parser = subparsers.add_parser(
        "verification",
        help="Run CP4 independent final grading and emit canonical receipts.",
    )
    ver_sub = ver_parser.add_subparsers(dest="ver_cmd", metavar="ACTION")
    ver_ev = ver_sub.add_parser(
        "evaluate",
        help="Run IndependentFinalGrader on a controlled candidate or patch file.",
    )
    ver_ev.add_argument("--scenario", required=True, help="Scenario ID (e.g. MF-001).")
    ver_ev.add_argument(
        "--controlled-candidate", default=None, help="Controlled candidate ID (e.g. MF-001-C5)."
    )
    ver_ev.add_argument("--patch-file", default=None, help="Path to unified diff patch file.")
    ver_ev.add_argument("--parent-ref", default=None, help="Optional expected XY parent SHA.")
    ver_ev.add_argument(
        "--performance-policy",
        choices=(
            "query_budget_only",
            "query_budget_and_latency",
            "query_budget_exploratory_latency",
        ),
        default="query_budget_only",
        help="Structured acceptance performance policy mode.",
    )
    ver_ev.add_argument("--output-receipt", default=None, help="Path to write receipt JSON.")
    ver_ev.add_argument("--container-image", default=None, help="Pinned Docker image ref.")
    ver_ev.add_argument("--json", action="store_true", help="Emit JSON output.")

    bench_parser = subparsers.add_parser(
        "benchmark",
        help="Run CP4 paired warmup/randomized statistical performance benchmarks.",
    )
    bench_sub = bench_parser.add_subparsers(dest="bench_cmd", metavar="ACTION")
    b_run = bench_sub.add_parser("run", help="Execute controlled paired benchmark.")
    b_run.add_argument("--scenario", default=None, help="Single scenario ID (e.g. MF-001).")
    b_run.add_argument(
        "--suite",
        choices=("representative",),
        default=None,
        help="Run frozen representative scenario suite (MF-001, MF-002, MF-003).",
    )
    b_run.add_argument(
        "--reference-candidate", default=None, help="Reference candidate ID (e.g. MF-001-C1)."
    )
    b_run.add_argument("--candidate", default=None, help="Candidate ID (e.g. MF-001-C5).")
    b_run.add_argument("--warmups", type=int, default=5, help="Warmup pairs to discard.")
    b_run.add_argument("--repetitions", type=int, default=30, help="Measured paired repetitions.")
    b_run.add_argument("--min-valid-pairs", type=int, default=20, help="Minimum valid pairs.")
    b_run.add_argument("--seed", type=int, default=4204, help="PRNG seed for order/bootstrap.")
    b_run.add_argument("--tolerance-ratio", type=float, default=0.10, help="Practical margin.")
    b_run.add_argument(
        "--bootstrap-resamples", type=int, default=5000, help="Paired bootstrap resamples."
    )
    b_run.add_argument("--container-image", default=None, help="Pinned Docker image ref.")
    b_run.add_argument("--output", default=None, help="Optional JSON output file path.")
    b_run.add_argument("--json", action="store_true", help="Emit JSON output.")

    rcpt_parser = subparsers.add_parser(
        "receipt",
        help="Independently verify CP4 canonical verification receipts.",
    )
    rcpt_sub = rcpt_parser.add_subparsers(dest="receipt_cmd", metavar="ACTION")
    r_ver = rcpt_sub.add_parser("verify", help="Verify receipt schema, SHA-256 digests, & verdict.")
    r_ver.add_argument("--receipt", required=True, help="Path to verification receipt JSON.")
    r_ver.add_argument("--base-dir", default=None, help="Base dir for relative artifact hashes.")
    r_ver.add_argument(
        "--expected-content-hash", default=None, help="Expected candidate tree SHA-256."
    )
    r_ver.add_argument(
        "--expected-protocol-hash", default=None, help="Expected experiment protocol hash."
    )
    r_ver.add_argument("--json", action="store_true", help="Emit JSON output.")

    bench_parser = subparsers.add_parser(
        "bench",
        help="Manage MergeFlow-Bench tasks, QA validation, planning, execution, & statistics.",
    )
    bench_sub = bench_parser.add_subparsers(dest="bench_subcmd", metavar="ACTION")

    bl_p = bench_sub.add_parser("list", help="List MergeFlow-Bench tasks.")
    bl_p.add_argument("--split", default=None, help="Filter by split.")
    bl_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    bi_p = bench_sub.add_parser("inspect", help="Inspect agent-safe public task metadata.")
    bi_p.add_argument("--task", required=True, help="Task ID (e.g. MF-001 or MF-010).")
    bi_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    bv_p = bench_sub.add_parser("validate", help="Run 16-check QA validation across tasks.")
    bv_p.add_argument("--split", default=None, help="Optional split filter.")
    bv_p.add_argument("--task", default=None, help="Optional single task ID.")
    bv_p.add_argument(
        "--backend", choices=("subprocess", "docker"), default="subprocess", help="Eval backend."
    )
    bv_p.add_argument("--container-image", default=None, help="Pinned Docker image ref.")
    bv_p.add_argument("--output", default=None, help="Optional JSON output path.")
    bv_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    bp_p = bench_sub.add_parser("plan", help="Create dry campaign plan without running models.")
    bp_p.add_argument("--split", default="held-out", help="Split name.")
    bp_p.add_argument("--tasks", default=None, help="Comma-separated task IDs.")
    bp_p.add_argument("--seed", type=int, default=202605, help="Order randomization seed.")
    bp_p.add_argument("--protocol-id", default="cp5-campaign-plan", help="Protocol ID.")
    bp_p.add_argument("--output", default=None, help="Optional JSON output path.")
    bp_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    br_p = bench_sub.add_parser("run", help="Execute a frozen MergeFlow-Bench campaign.")
    br_p.add_argument("--protocol", required=True, help="Path to frozen protocol JSON.")
    br_p.add_argument("--campaign-dir", required=True, help="Campaign artifact directory.")
    br_p.add_argument("--campaign-id", default=None, help="Optional campaign ID.")
    br_p.add_argument("--max-runs", type=int, default=None, help="Optional max runs cap.")
    br_p.add_argument("--mock", action="store_true", help="Run offline deterministic test double.")
    br_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    bz_p = bench_sub.add_parser("resume", help="Resume an interrupted or partial campaign.")
    bz_p.add_argument("--campaign-dir", required=True, help="Existing campaign directory.")
    bz_p.add_argument("--protocol", default=None, help="Optional protocol JSON to verify.")
    bz_p.add_argument("--max-runs", type=int, default=None, help="Optional max runs cap.")
    bz_p.add_argument("--mock", action="store_true", help="Resume offline mock campaign.")
    bz_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    ba_p = bench_sub.add_parser("analyze", help="Compute statistical & failure analysis artifacts.")
    ba_p.add_argument("--campaign-dir", required=True, help="Campaign artifact directory.")
    ba_p.add_argument("--output-dir", default=None, help="Output directory (defaults campaign).")
    ba_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    bm_p = bench_sub.add_parser("report", help="Render campaign Markdown summary report.")
    bm_p.add_argument("--campaign-dir", required=True, help="Campaign artifact directory.")
    bm_p.add_argument("--output", default=None, help="Optional Markdown file path.")
    bm_p.add_argument("--json", action="store_true", help="Emit JSON output.")

    studio_parser = subparsers.add_parser(
        "studio",
        help="Start or inspect MergeFlow Studio full-stack local web application (CP6).",
    )
    studio_sub = studio_parser.add_subparsers(dest="studio_cmd", metavar="ACTION")

    st_start = studio_sub.add_parser(
        "start", help="Launch local MergeFlow Studio API + web server."
    )
    st_start.add_argument(
        "--host", default="127.0.0.1", help="Loopback host bind (default 127.0.0.1)."
    )
    st_start.add_argument("--port", type=int, default=8420, help="Port number (default 8420).")
    st_start.add_argument("--dev", action="store_true", help="Allow local Vite dev origin.")
    st_start.add_argument(
        "--simulate-unavailable",
        action="store_true",
        help="Simulate Docker/Ollama unavailable for controlled failure verification.",
    )

    st_status = studio_sub.add_parser(
        "status", help="Show Studio DB and runtime capability summary."
    )
    st_status.add_argument("--json", action="store_true", help="Emit JSON output.")

    st_ingest = studio_sub.add_parser(
        "ingest", help="Run idempotent historical artifact ingestion."
    )
    st_ingest.add_argument("--json", action="store_true", help="Emit JSON output.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an integer process exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        if args.command == "status":
            return _run_status(as_json=args.json)
        if args.command == "doctor":
            return _run_doctor(as_json=args.json)
        if args.command == "scenarios":
            if args.scenarios_cmd == "list":
                return _run_scenarios_list(as_json=args.json)
            parser.parse_args(["scenarios", "--help"])
            return 0
        if args.command == "evaluate":
            return _run_evaluate(args.scenario, as_json=args.json)
        if args.command == "compare":
            return _run_compare(
                args.scenario,
                args.max_candidates,
                args.max_units,
                as_json=args.json,
            )
        if args.command == "pilot":
            if args.pilot_cmd == "run":
                return _run_pilot(
                    output_dir=args.output_dir,
                    reproducibility_runs=args.reproducibility_runs,
                    as_json=args.json,
                )
            parser.parse_args(["pilot", "--help"])
            return 0
        if args.command == "analyze":
            return _run_analyze(args)
        if args.command == "graph":
            return _run_graph(args)
        if args.command == "context":
            return _run_context(args)
        if args.command == "intelligence":
            if args.intel_cmd == "evaluate":
                return _run_intelligence_evaluate(args)
            parser.parse_args(["intelligence", "--help"])
            return 0
        if args.command == "agent":
            if args.agent_cmd == "doctor":
                return _run_agent_doctor(args)
            if args.agent_cmd == "providers":
                return _run_agent_providers(as_json=args.json)
            if args.agent_cmd == "run":
                return _run_agent_run(args)
            if args.agent_cmd == "compare":
                return _run_agent_compare(args)
            if args.agent_cmd == "report":
                return _run_agent_report(args)
            parser.parse_args(["agent", "--help"])
            return 0
        if args.command == "execution":
            if args.exec_cmd == "doctor":
                return _run_execution_doctor(args)
            if args.exec_cmd == "verify-isolation":
                return _run_execution_verify_isolation(args)
            parser.parse_args(["execution", "--help"])
            return 0
        if args.command == "verification":
            if args.ver_cmd == "evaluate":
                return _run_verification_evaluate(args)
            parser.parse_args(["verification", "--help"])
            return 0
        if args.command == "benchmark":
            if args.bench_cmd == "run":
                return _run_benchmark_run(args)
            parser.parse_args(["benchmark", "--help"])
            return 0
        if args.command == "receipt":
            if args.receipt_cmd == "verify":
                return _run_receipt_verify(args)
            parser.parse_args(["receipt", "--help"])
            return 0
        if args.command == "bench":
            if args.bench_subcmd == "list":
                return _run_bench_list(args)
            if args.bench_subcmd == "inspect":
                return _run_bench_inspect(args)
            if args.bench_subcmd == "validate":
                return _run_bench_validate(args)
            if args.bench_subcmd == "plan":
                return _run_bench_plan(args)
            if args.bench_subcmd == "run":
                return _run_bench_execute(args, resume=False)
            if args.bench_subcmd == "resume":
                return _run_bench_execute(args, resume=True)
            if args.bench_subcmd == "analyze":
                return _run_bench_analyze(args)
            if args.bench_subcmd == "report":
                return _run_bench_report(args)
            parser.parse_args(["bench", "--help"])
            return 0
        if args.command == "studio":
            if args.studio_cmd in {"start", "status", "ingest"}:
                return _run_studio_cmd(args)
            parser.parse_args(["studio", "--help"])
            return 0
    except ValueError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    except UnknownScenarioError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        return 2
    except InvalidEvidenceError as exc:
        print(f"Invalid evidence error: {exc}", file=sys.stderr)
        return 3
    except (InfrastructureError, GitOperationError, MergeFlowError) as exc:
        print(f"Infrastructure error: {exc}", file=sys.stderr)
        return 4

    parser.print_help()
    return 0
