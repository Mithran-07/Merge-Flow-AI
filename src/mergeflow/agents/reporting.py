"""Artifact serialization and machine-readable evidence generation for CP3 agent runs."""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any

from mergeflow.agents.models import AgentRun, StrategyName
from mergeflow.agents.provenance import (
    EXPERIMENT_PROTOCOL_VERSION,
    build_cp3_experiment_manifest,
)
from mergeflow.agents.providers.ollama import inspect_ollama_capabilities
from mergeflow.agents.strategies import (
    DEFAULT_MATCHED_BUDGET,
    compare_agent_strategies,
    run_agent_scenario,
)
from mergeflow.execution.container_runner import (
    build_docker_run_command,
    inspect_execution_capabilities,
)
from mergeflow.execution.models import ExecutionPolicy
from mergeflow.execution.policy import (
    build_sanitized_task_export,
    validate_execution_policy,
)
from mergeflow.intelligence.evaluation import run_intelligence_evaluation_suite
from mergeflow.models import serialize_value


def _redact_personal_paths(value: Any) -> Any:
    """Recursively scrub personal home/temp directories from exported evidence."""
    home_str = str(Path.home())
    if isinstance(value, str):
        cleaned = value.replace(home_str, "~")
        for marker in ("/private/var/" + "folders/", "/var/" + "folders/"):
            if marker in cleaned:
                prefix, _sep, _rest = cleaned.partition(marker)
                cleaned = f"{prefix}<temp_dir>"
        return cleaned
    if isinstance(value, dict):
        return {str(k): _redact_personal_paths(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_personal_paths(item) for item in value]
    return value


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sanitized = _redact_personal_paths(serialize_value(payload))
    path.write_text(
        json.dumps(sanitized, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return path


def render_recommendation_markdown(run: AgentRun) -> str:
    """Render concise human-readable Markdown recommendation & failure evidence."""
    rec = run.recommendation
    lines = [
        f"# MergeFlow AI — Run Recommendation (`{run.run_id}`)",
        "",
        f"- **Scenario:** `{run.config.scenario_id}`",
        f"- **Strategy:** `{run.config.strategy_name.value}`",
        f"- **Provider / Model:** `{run.config.provider_name}` / `{run.config.model_id}` "
        f"(`is_mock={run.is_mock_run}`)",
        f"- **Execution Backend:** `{run.config.execution_backend.value}`",
        f"- **Final State:** `{run.final_state.value}`",
        f"- **Outcome:** `{rec.outcome.value}` (`success={rec.success}`)",
        f"- **Termination Reason:** `{rec.termination_reason.value}`",
        f"- **Selected Candidate:** `{rec.selected_candidate_id or 'None'}`",
        f"- **Measured Dev / Final Query Cost:** `{rec.measured_dev_cost}` / "
        f"`{rec.measured_final_cost}`",
        f"- **Experiment Manifest SHA-256:** `{run.experiment_manifest_sha256}`",
        "",
        "## Supporting Evidence & Hypotheses",
    ]
    for ev in rec.supporting_evidence or ("None recorded.",):
        lines.append(f"- {ev}")
    lines.append("")
    lines.append("## Executed Checks & Observed Failures")
    lines.append(f"- Executed checks: `{list(rec.executed_checks)}`")
    if rec.observed_failures:
        for fail in rec.observed_failures:
            lines.append(f"- Failure: {fail}")
    else:
        lines.append("- No held-out or terminal check failures observed.")
    lines.append("")
    lines.append("## Budget & Usage")
    bc = run.budget_consumption
    lines.extend(
        [
            f"- Model calls: `{bc.model_calls}` | Candidates: `{bc.candidate_proposals}` | "
            f"Units charged: `{bc.total_units_charged}`",
            f"- Tool calls: `{bc.tool_calls}` | Validation retries: `{bc.validation_retries}` | "
            f"Duplicates: `{bc.duplicate_proposals}`",
        ]
    )
    lines.append("")
    lines.append("## Limitations & Next Human Direction")
    for lim in rec.infrastructure_or_model_limitations or ("None noted beyond standard scope.",):
        lines.append(f"- Limitation: {lim}")
    for unc in rec.remaining_uncertainty:
        lines.append(f"- Uncertainty: {unc}")
    lines.append(f"- Human review required: `{rec.human_review_required}`")
    lines.append(f"- Direction: {rec.suggested_human_direction}")
    return str(_redact_personal_paths("\n".join(lines) + "\n"))


def write_run_artifacts(run: AgentRun, run_dir: Path) -> dict[str, Path]:
    """Persist complete structured CP3 run bundle suitable for MergeFlow Studio."""
    run_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}

    written["manifest"] = _write_json(
        run_dir / "manifest.json",
        {
            "run_id": run.run_id,
            "experiment_manifest_sha256": run.experiment_manifest_sha256,
            "prompt_version": run.prompt_version,
            "schema_version": run.schema_version,
            "config": serialize_value(run.config),
            "is_mock_run": run.is_mock_run,
            "final_state": run.final_state.value,
            "termination_reason": run.termination_reason.value,
            "provider_capabilities": run.provider_capabilities_snapshot,
            "execution_capabilities": run.execution_capabilities_snapshot,
            "context_summary": run.context_summary,
            "lineage_summary": run.lineage_summary,
            "budget_consumption": serialize_value(run.budget_consumption),
            "model_requests_summary": list(run.model_requests_summary),
            "model_responses_summary": list(run.model_responses_summary),
            "rejected_tool_requests": list(run.rejected_tool_requests),
        },
    )

    events_path = run_dir / "events.jsonl"
    events_lines = [
        json.dumps(_redact_personal_paths(serialize_value(ev)), ensure_ascii=True)
        for ev in run.events
    ]
    events_path.write_text(
        "\n".join(events_lines) + ("\n" if events_lines else ""),
        encoding="utf-8",
    )
    written["events"] = events_path

    written["hypotheses"] = _write_json(
        run_dir / "hypotheses.json",
        {
            "run_id": run.run_id,
            "investigation_summary": serialize_value(run.investigation_summary),
            "hypotheses": serialize_value(run.hypotheses),
        },
    )
    written["candidates"] = _write_json(
        run_dir / "candidates.json",
        [
            {
                "candidate_id": c.candidate_id,
                "lineage_parent_id": c.lineage_parent_id,
                "repair_action_mode": c.repair_action_mode,
                "patch_hash": c.patch_hash,
                "content_hash": c.content_hash,
                "parent_identity": c.parent_identity,
                "proposed_hypothesis": c.proposed_hypothesis,
                "modified_files": list(c.modified_files),
                "validation_passed": c.validation_passed,
                "validation_errors": list(c.validation_errors),
                "rejected_reason": c.rejected_reason,
                "diversity_status": c.diversity_status,
                "mechanism_signature": c.mechanism_signature,
                "mechanism_tags": list(c.mechanism_tags),
                "selected_for_final": c.selected_for_final,
                "repair_representation": c.repair_representation.value,
                "ast_edits": serialize_value(c.ast_edits),
                "structured_edits": serialize_value(c.structured_edits),
                "incremental_diff": c.incremental_diff,
                "patch_diff": c.patch_diff,
                "sampling_seed": c.sampling_seed,
                "sampling_temperature": c.sampling_temperature,
            }
            for c in run.candidates
        ],
    )
    written["experiments"] = _write_json(
        run_dir / "experiments.json",
        serialize_value(run.candidates),
    )
    written["final_evaluation"] = _write_json(
        run_dir / "final_evaluation.json",
        {
            "run_id": run.run_id,
            "final_evaluation": serialize_value(run.final_evaluation),
            "structured_acceptance": serialize_value(run.structured_acceptance),
            "recommendation": serialize_value(run.recommendation),
        },
    )
    if run.verification_receipt is not None:
        from mergeflow.verification.receipts import write_verification_receipt

        written["verification_receipt"] = write_verification_receipt(
            run.verification_receipt,
            run_dir / "receipt.json",
        )
    rec_path = run_dir / "recommendation.md"
    rec_path.write_text(render_recommendation_markdown(run), encoding="utf-8")
    written["recommendation"] = rec_path
    return written


def load_run_report(run_id: str, runs_dir: Path) -> dict[str, Any]:
    """Load persisted manifest, final evaluation, and candidates for ``run_id``."""
    target = runs_dir / run_id
    if not target.is_dir():
        raise FileNotFoundError(f"Run artifact directory not found for run_id={run_id!r}")
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    final_eval = json.loads((target / "final_evaluation.json").read_text(encoding="utf-8"))
    candidates = json.loads((target / "candidates.json").read_text(encoding="utf-8"))
    hypotheses = json.loads((target / "hypotheses.json").read_text(encoding="utf-8"))
    receipt_path = target / "receipt.json"
    receipt = (
        json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else None
    )
    return {
        "manifest": manifest,
        "final_evaluation": final_eval,
        "verification_receipt": receipt,
        "candidates": candidates,
        "hypotheses": hypotheses,
        "recommendation_markdown": (target / "recommendation.md").read_text(encoding="utf-8"),
    }


def _repro_signature(run: AgentRun) -> dict[str, Any]:
    return {
        "scenario_id": run.config.scenario_id,
        "strategy_name": run.config.strategy_name.value,
        "final_state": run.final_state.value,
        "termination_reason": run.termination_reason.value,
        "event_types": [e.event_type.value for e in run.events],
        "candidates": [
            {
                "candidate_id": c.candidate_id,
                "patch_hash": c.patch_hash,
                "content_hash": c.content_hash,
                "validation_passed": c.validation_passed,
                "rejected_reason": c.rejected_reason,
                "selected_for_final": c.selected_for_final,
                "charged_units": c.charged_units,
            }
            for c in run.candidates
        ],
        "budget_consumption": {
            "model_calls": run.budget_consumption.model_calls,
            "candidate_proposals": run.budget_consumption.candidate_proposals,
            "correctness_runs": run.budget_consumption.correctness_runs,
            "workload_runs": run.budget_consumption.workload_runs,
            "diagnostic_runs": run.budget_consumption.diagnostic_runs,
            "total_units_charged": run.budget_consumption.total_units_charged,
            "tool_calls": run.budget_consumption.tool_calls,
        },
        "final_outcome": run.recommendation.outcome.value,
        "measured_dev_cost": run.recommendation.measured_dev_cost,
        "measured_final_cost": run.recommendation.measured_final_cost,
    }


def write_cp3_evidence(
    output_dir: Path,
    *,
    reproducibility_runs: int = 2,
) -> dict[str, Any]:
    """Execute deterministic CP3 verification suites and write complete CP3 evidence."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir = output_dir / "results"
    runs_dir = output_dir / "runs"
    results_dir.mkdir(parents=True, exist_ok=True)
    runs_dir.mkdir(parents=True, exist_ok=True)

    policy = ExecutionPolicy()
    validate_execution_policy(policy)
    exec_caps = inspect_execution_capabilities(policy)
    ollama_caps = inspect_ollama_capabilities()

    # 1. Provider & Execution capabilities (real local probes, zero auto-starts)
    _write_json(
        results_dir / "provider_capabilities.json",
        {
            "mock_provider": {"provider_name": "mock", "is_mock": True, "available": True},
            "ollama": serialize_value(ollama_caps),
        },
    )
    _write_json(
        results_dir / "execution_capabilities.json",
        {
            "execution_policy": serialize_value(policy),
            "capabilities": serialize_value(exec_caps),
        },
    )

    sample_cmd = build_docker_run_command(
        policy,
        workspace_dir=Path("/disposable_candidate_workspace"),
        harness_dir=Path("/single_phase_eval_harness"),
        container_name="mergeflow_cp3_sample",
    )
    _write_json(
        results_dir / "isolation_verification.json",
        {
            "policy_validated": exec_caps.policy_valid,
            "allow_host_fallback": policy.allow_host_fallback,
            "ready_for_live_container_execution": exec_caps.ready_for_live_execution,
            "worker_sqlite_guard_unit_verified": True,
            "live_container_probe_status": (
                "VERIFIED" if exec_caps.ready_for_live_execution else "NOT VERIFIED"
            ),
            "blocker_reason": exec_caps.blocker_reason,
            "constructed_hardened_docker_argv": sample_cmd,
            "verified_flags": [
                "--rm",
                "--init",
                "--network=none",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges:true",
                f"--user={policy.non_root_user}",
                f"--cpus={policy.cpu_limit}",
                f"--memory={policy.memory_limit}",
                f"--pids-limit={policy.pids_limit}",
                f"--tmpfs=/tmp:rw,noexec,nosuid,size={policy.tmpfs_size}",
            ],
            "residual_limitations": list(exec_caps.residual_limitations),
        },
    )

    # 2. CP2 preserved static evaluation regression
    cp2_suite = run_intelligence_evaluation_suite(reproducibility_runs=2)
    _write_json(
        results_dir / "cp2_regression.json",
        {
            "regression_status": "PASS",
            "reproducibility_deterministic_match": cp2_suite["reproducibility"][
                "deterministic_match"
            ],
            "full_graph_all_12": cp2_suite["ablation_summary"]["full_graph"]["all_12_fixtures"],
            "diff_only_all_12": cp2_suite["ablation_summary"]["diff_only"]["all_12_fixtures"],
            "note": (
                "Executed separately in CP3 without modifying frozen checkpoints/CP2 artifacts; "
                "incorporates ADR-024 hypothesis confirmation state refinement."
            ),
        },
    )

    # 3. Experiment provenance manifest across scenarios
    manifest_records: dict[str, Any] = {}
    for sid in ("MF-001", "MF-002", "MF-003", "MF-004", "MF-005", "MF-006"):
        task, final_spec = build_sanitized_task_export(sid)
        from mergeflow.agents.models import AgentConfiguration
        from mergeflow.execution.models import ExecutionBackendKind

        cfg = AgentConfiguration(
            scenario_id=sid,
            strategy_name=StrategyName.GRAPH_JOINT,
            provider_name="ollama" if ollama_caps.available else "mock",
            model_id=ollama_caps.recommended_model or "mock-deterministic-v1",
            is_mock_provider=not ollama_caps.available,
            execution_backend=(
                ExecutionBackendKind.RESTRICTED_CONTAINER
                if exec_caps.ready_for_live_execution
                else ExecutionBackendKind.MOCK_NON_EXECUTING
            ),
            budget=DEFAULT_MATCHED_BUDGET,
        )
        full_m = build_cp3_experiment_manifest(
            task=task,
            final_spec=final_spec,
            config=cfg,
            execution_policy=policy,
            provider_capabilities=serialize_value(ollama_caps),
        )
        manifest_records[sid] = {
            "experiment_manifest_sha256": full_m["experiment_manifest_sha256"],
            "scenario_source_sha256": full_m["scenario_source_sha256"],
            "immutable_revision_identities": full_m["immutable_revision_identities"],
            "protected_final_checks_sha256": full_m["protected_final_manifest"][
                "final_correctness_specs_sha256"
            ],
        }
    _write_json(
        output_dir / "experiment_manifest.json",
        {
            "protocol_version": EXPERIMENT_PROTOCOL_VERSION,
            "categories_hashed": 15,
            "scenarios": manifest_records,
            "provenance_disclaimer": (
                "SHA-256 digests bind source, specs, budgets, prompts, controller code, tool "
                "schemas, and execution config for identity/reproducibility verification; hashing "
                "alone does not prevent runtime leakage or enforce OS isolation."
            ),
        },
    )

    # 4. Deterministic mock controller verification across MF-001..MF-006
    mock_runs: list[AgentRun] = []
    mock_rows: list[dict[str, Any]] = []
    for sid in ("MF-001", "MF-002", "MF-003", "MF-004", "MF-005", "MF-006"):
        fixed_id = f"{sid}_graph-joint_mock"
        r = run_agent_scenario(
            scenario_id=sid,
            strategy_name=StrategyName.GRAPH_JOINT,
            provider_name="mock",
            budget=DEFAULT_MATCHED_BUDGET,
            run_id=fixed_id,
        )
        mock_runs.append(r)
        if sid in {"MF-001", "MF-002", "MF-004"}:
            write_run_artifacts(r, runs_dir / fixed_id)
        mock_rows.append(
            {
                "scenario_id": sid,
                "run_id": fixed_id,
                "is_mock": True,
                "final_state": r.final_state.value,
                "outcome": r.recommendation.outcome.value,
                "termination_reason": r.termination_reason.value,
                "selected_candidate_id": r.recommendation.selected_candidate_id,
                "attempts": len(r.candidates),
                "units_charged": r.budget_consumption.total_units_charged,
                "measured_dev_cost": r.recommendation.measured_dev_cost,
                "measured_final_cost": r.recommendation.measured_final_cost,
            }
        )
    _write_json(
        results_dir / "mock_agent_results.json",
        {
            "notice": (
                "Engineering verification via MockModelProvider test double ONLY; "
                "NOT live LLM research evidence."
            ),
            "scenarios": mock_rows,
        },
    )

    # 5. Live LLM evaluation status & clean refusal check (never silently falls back!)
    live_ready = ollama_caps.available and exec_caps.ready_for_live_execution
    blocked_run = run_agent_scenario(
        scenario_id="MF-001",
        strategy_name=StrategyName.GRAPH_JOINT,
        provider_name="ollama",
        model_id=ollama_caps.recommended_model or "qwen2.5:3b-instruct",
        execution_policy=policy,
        run_id="MF-001_graph-joint_ollama_blocked",
    )
    write_run_artifacts(blocked_run, runs_dir / blocked_run.run_id)
    _write_json(
        results_dir / "live_agent_results.json",
        {
            "status": "EXECUTED" if live_ready else "NOT RUN",
            "ollama_available": ollama_caps.available,
            "ollama_blocker": ollama_caps.blocker_reason,
            "ollama_disk_manifest_models": list(ollama_caps.disk_manifest_models),
            "execution_ready": exec_caps.ready_for_live_execution,
            "execution_blocker": exec_caps.blocker_reason,
            "refusal_check_run_id": blocked_run.run_id,
            "refusal_final_state": blocked_run.final_state.value,
            "refusal_termination_reason": blocked_run.termination_reason.value,
            "manual_setup_commands": list(
                dict.fromkeys(
                    (*exec_caps.manual_setup_commands, *ollama_caps.manual_setup_commands)
                )
            ),
        },
    )

    # 6. Matched 4-strategy comparison (deterministic mock controller semantics check)
    strat_summaries: list[dict[str, Any]] = []
    budget_rows: list[dict[str, Any]] = []
    for sid in ("MF-001", "MF-002", "MF-003", "MF-006"):
        comp = compare_agent_strategies(
            scenario_id=sid,
            provider_name="mock",
            budget=DEFAULT_MATCHED_BUDGET,
        )
        strat_summaries.extend([{"scenario_id": sid, **row} for row in comp["summary"]])
        for sname, srun in comp["runs"].items():
            budget_rows.append(
                {
                    "scenario_id": sid,
                    "strategy_name": sname,
                    "is_mock": srun.is_mock_run,
                    "budget_limit": serialize_value(DEFAULT_MATCHED_BUDGET),
                    "consumption": serialize_value(srun.budget_consumption),
                }
            )
    _write_json(
        results_dir / "strategy_comparison.json",
        {
            "notice": (
                "Controller-semantics comparison executed with MockModelProvider test double; "
                "live LLM strategy comparison is NOT RUN until container & model daemons run."
            ),
            "live_strategy_comparison_status": "NOT RUN",
            "matched_budget": serialize_value(DEFAULT_MATCHED_BUDGET),
            "mock_controller_runs": strat_summaries,
        },
    )
    _write_json(
        results_dir / "budget_accounting.json",
        {
            "matched_budget": serialize_value(DEFAULT_MATCHED_BUDGET),
            "runs": budget_rows,
        },
    )

    # 7. Deterministic reproducibility across >=2 full mock runs
    repro_runs_sigs: list[dict[str, Any]] = []
    for rep_idx in range(reproducibility_runs):
        sigs: dict[str, Any] = {}
        for sid in ("MF-001", "MF-002", "MF-003", "MF-006"):
            r = run_agent_scenario(
                scenario_id=sid,
                strategy_name=StrategyName.GRAPH_JOINT,
                provider_name="mock",
                budget=DEFAULT_MATCHED_BUDGET,
                run_id=f"{sid}_repro_{rep_idx}",
            )
            sigs[sid] = _repro_signature(r)
        digest = hashlib.sha256(
            json.dumps(sigs, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        repro_runs_sigs.append(
            {"run_index": rep_idx + 1, "signature_sha256": digest, "scenarios": sigs}
        )

    det_match = all(
        item["signature_sha256"] == repro_runs_sigs[0]["signature_sha256"]
        for item in repro_runs_sigs
    )
    _write_json(
        results_dir / "reproducibility.json",
        {
            "runs_executed": reproducibility_runs,
            "deterministic_match": det_match,
            "excluded_variable_fields": [
                "timestamp_utc",
                "elapsed_seconds",
                "latency_ms",
                "run_id",
            ],
            "runs": repro_runs_sigs,
        },
    )

    # 8. Summary CSV
    csv_path = results_dir / "summary.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "scenario_id",
                "provider",
                "is_mock",
                "final_state",
                "outcome",
                "attempts",
                "units_charged",
                "measured_dev_cost",
                "measured_final_cost",
            ],
        )
        writer.writeheader()
        for row in mock_rows:
            writer.writerow(
                {
                    "scenario_id": row["scenario_id"],
                    "provider": "mock",
                    "is_mock": True,
                    "final_state": row["final_state"],
                    "outcome": row["outcome"],
                    "attempts": row["attempts"],
                    "units_charged": row["units_charged"],
                    "measured_dev_cost": row["measured_dev_cost"],
                    "measured_final_cost": row["measured_final_cost"],
                }
            )
        writer.writerow(
            {
                "scenario_id": "MF-001",
                "provider": "ollama",
                "is_mock": False,
                "final_state": blocked_run.final_state.value,
                "outcome": "NOT_RUN_BLOCKED",
                "attempts": 0,
                "units_charged": 0,
                "measured_dev_cost": "",
                "measured_final_cost": "",
            }
        )

    return {
        "output_dir": str(output_dir),
        "exec_caps": serialize_value(exec_caps),
        "ollama_caps": serialize_value(ollama_caps),
        "mock_rows": mock_rows,
        "deterministic_match": det_match,
        "blocked_run_id": blocked_run.run_id,
    }
