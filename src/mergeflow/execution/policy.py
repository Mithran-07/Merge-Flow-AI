"""Execution security policy validation and sanitized task export construction."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from mergeflow.errors import ExecutionUnavailableError
from mergeflow.evaluation.interference import analyze_interference
from mergeflow.evaluation.revisions import FourRevisionEvaluator
from mergeflow.execution.models import (
    DiagnosticProbeDescriptor,
    ExecutionPolicy,
    ProtectedFinalEvaluationSpec,
    SanitizedTaskExport,
    VisibleCheckSummary,
)
from mergeflow.models import RevisionRole
from mergeflow.repository.workspace import RepositoryManager, SyntheticRepoBuilder

_FORBIDDEN_PATH_TOKENS = (
    ".env",
    ".git",
    ".pem",
    ".key",
    "id_rsa",
    "credentials",
    "secret",
)

_FORBIDDEN_PREFIXES = (
    "checkpoints/",
    "tests/",
    "src/mergeflow/",
    "docs/",
    "benchmarks/",
)

_FORBIDDEN_EXACT_NAMES = frozenset(
    {
        "pyproject.toml",
        "agents.md",
        "readme.md",
        ".gitignore",
        ".env.example",
    }
)

_DIAGNOSTICS_BY_SCENARIO: dict[str, tuple[DiagnosticProbeDescriptor, ...]] = {
    "MF-001": (
        DiagnosticProbeDescriptor(
            probe_id="probe_cache_read_update_read",
            title="Cache read-update-read consistency check",
            description=(
                "Warm cache via get_price, run apply_bulk_adjustment on a category, "
                "and re-read both updated and untouched items to test stale-cache hypotheses."
            ),
            target_category="cache_consistency",
        ),
        DiagnosticProbeDescriptor(
            probe_id="probe_unrelated_cache_retention",
            title="Unrelated cache retention check",
            description=(
                "Measure whether updating one category preserves cache hits on other categories."
            ),
            target_category="cache_consistency",
        ),
    ),
    "MF-002": (
        DiagnosticProbeDescriptor(
            probe_id="probe_page_order_and_zero_items",
            title="Pagination ordering and zero-item retention check",
            description=(
                "Inspect whether batched item hydration re-orders pages or drops "
                "orders without child items."
            ),
            target_category="shared_data_transformation",
        ),
    ),
    "MF-003": (
        DiagnosticProbeDescriptor(
            probe_id="probe_rec_stock_filter_and_queries",
            title="Recommendation stock-filter and query-count check",
            description=(
                "Inspect whether recommendations include out-of-stock items and count "
                "queries per search call."
            ),
            target_category="shared_data_transformation",
        ),
    ),
    "MF-006": (
        DiagnosticProbeDescriptor(
            probe_id="probe_discount_tax_order",
            title="Discount and post-discount tax base check",
            description=(
                "Inspect intermediate discounted subtotal vs taxable base passed to _add_tax."
            ),
            target_category="shared_data_transformation",
        ),
    ),
}


def validate_execution_policy(policy: ExecutionPolicy) -> None:
    """Enforce mandatory restricted execution invariants before running generated code."""
    violations: list[str] = []
    if not policy.network_disabled:
        violations.append("network_disabled must be True")
    if not policy.read_only_root_fs:
        violations.append("read_only_root_fs must be True")
    if not policy.drop_all_capabilities:
        violations.append("drop_all_capabilities must be True")
    if not policy.no_new_privileges:
        violations.append("no_new_privileges must be True")
    user_norm = policy.non_root_user.strip().lower()
    if (
        not user_norm
        or user_norm in {"0", "0:0", "root", "root:root"}
        or user_norm.startswith("0:")
    ):
        violations.append(f"non_root_user must not be root (got {policy.non_root_user!r})")
    if policy.allow_host_fallback:
        violations.append("allow_host_fallback must remain False")
    if policy.timeout_seconds <= 0:
        violations.append("timeout_seconds must be positive")
    if policy.max_output_bytes < 1024:
        violations.append("max_output_bytes must be >= 1024")
    if (
        policy.max_patch_bytes <= 0
        or policy.max_changed_files <= 0
        or policy.max_changed_lines <= 0
    ):
        violations.append("patch limits must be positive")

    if violations:
        raise ExecutionUnavailableError(
            "Execution policy violates mandatory CP3 restrictions: " + "; ".join(violations)
        )


def is_forbidden_path(raw_path: str) -> bool:
    """Return True if ``raw_path`` escapes the workspace or hits protected files."""
    if not raw_path or raw_path.startswith(("/", "\\")) or "\\" in raw_path:
        return True
    posix_parts = Path(raw_path).parts
    if ".." in posix_parts:
        return True
    norm = Path(raw_path).as_posix().lower()
    while norm.startswith("./"):
        norm = norm[2:]
    name = Path(norm).name
    if name in _FORBIDDEN_EXACT_NAMES:
        return True
    if any(norm.startswith(prefix) for prefix in _FORBIDDEN_PREFIXES):
        return True
    return any(tok in norm for tok in _FORBIDDEN_PATH_TOKENS)


def build_sanitized_task_export(
    scenario_id: str,
) -> tuple[SanitizedTaskExport, ProtectedFinalEvaluationSpec]:
    """Construct separated model-visible task context and evaluator-only final specs.

    The returned ``SanitizedTaskExport`` omits candidate pools, outcome labels,
    hidden final check definitions, hidden final workloads, and final budgets.
    """
    from mergeflow.bench.protected_specs import get_bench_diagnostics
    from mergeflow.bench.registry import resolve_scenario_spec

    scenario = resolve_scenario_spec(scenario_id)
    tmp_dir = Path(tempfile.mkdtemp(prefix="mergeflow_task_export_"))
    try:
        builder = SyntheticRepoBuilder()
        repo_info = builder.build_fixture_repo(
            scenario_id="sanitized_task",
            repo_dir=tmp_dir,
            base_files=scenario.base_files,
            branch_x_files=scenario.branch_x_files,
            branch_y_files=scenario.branch_y_files,
        )
        repo_mgr = RepositoryManager(tmp_dir)
        if not repo_info.merge_clean or repo_info.combined_sha is None:
            revisions = {
                "B": repo_info.base_sha,
                "X": repo_info.branch_x_sha,
                "Y": repo_info.branch_y_sha,
                "XY": None,
            }
            combined_files: dict[str, str] = {}
            four_rev_summary: dict[str, object] = {
                "scope": "dev_four_revision_evaluation_only",
                "merge_clean": False,
                "conflict_files": list(repo_info.conflict_files),
                "classification": "invalid_or_incomplete_evidence",
                "repair_applicable": False,
                "q_base": None,
                "q_x": None,
                "q_y": None,
                "q_xy": None,
                "interaction_contrast": None,
                "dev_query_budget": scenario.dev_query_budget,
                "budget_violated": None,
                "revisions": {},
            }
        else:
            evaluator = FourRevisionEvaluator()
            rev_evals = evaluator.evaluate_all(
                repo_manager=repo_mgr,
                repo_info=repo_info,
                scenario=scenario,
            )
            interference = analyze_interference(
                scenario_id=scenario.scenario_id,
                revisions=rev_evals,
                query_budget=scenario.dev_query_budget,
                checks=scenario.dev_checks,
                workload_comparable=scenario.workload_comparable,
            )

            combined_files = {}
            with repo_mgr.checkout_disposable_snapshot(repo_info.combined_sha) as snap_dir:
                for rel_path in scenario.allowed_patch_paths:
                    fpath = snap_dir / rel_path
                    if fpath.is_file():
                        combined_files[rel_path] = fpath.read_text(encoding="utf-8")

            revisions = {
                "B": repo_info.base_sha,
                "X": repo_info.branch_x_sha,
                "Y": repo_info.branch_y_sha,
                "XY": repo_info.combined_sha,
            }
            four_rev_summary = {
                "scope": "dev_four_revision_evaluation_only",
                "merge_clean": repo_info.merge_clean,
                "classification": interference.classification.value,
                "repair_applicable": interference.repair_applicable,
                "q_base": interference.performance_contrast.q_base,
                "q_x": interference.performance_contrast.q_x,
                "q_y": interference.performance_contrast.q_y,
                "q_xy": interference.performance_contrast.q_xy,
                "interaction_contrast": interference.performance_contrast.interaction_contrast,
                "dev_query_budget": scenario.dev_query_budget,
                "budget_violated": interference.performance_contrast.budget_violated,
                "revisions": {
                    role.value: {
                        "all_required_passed": ev.correctness.all_required_passed,
                        "failed_tests": list(ev.correctness.failed_tests),
                        "inapplicable_tests": list(ev.correctness.inapplicable_tests),
                        "q_dev": ev.workload.measurement.primary_cost
                        if ev.workload.measurement
                        else None,
                    }
                    for role, ev in rev_evals.items()
                },
            }
        visible_checks = tuple(
            VisibleCheckSummary(
                test_id=chk.test_id,
                description=chk.description,
                protected=chk.protected,
            )
            for chk in scenario.dev_checks
        )
        avail_diags = _DIAGNOSTICS_BY_SCENARIO.get(
            scenario.scenario_id, ()
        ) or get_bench_diagnostics(scenario.scenario_id)
        task_export = SanitizedTaskExport(
            scenario_id=scenario.scenario_id,
            title=scenario.title,
            mechanism_summary=scenario.mechanism_summary,
            allowed_patch_paths=tuple(scenario.allowed_patch_paths),
            revisions=revisions,
            base_files=dict(scenario.base_files),
            branch_x_files=dict(scenario.branch_x_files),
            branch_y_files=dict(scenario.branch_y_files),
            combined_files=combined_files,
            dev_checks=visible_checks,
            required_combined_checks=tuple(
                scenario.revision_required_tests.get(RevisionRole.COMBINED, ())
            ),
            inapplicable_combined_checks=tuple(
                scenario.revision_inapplicable_tests.get(RevisionRole.COMBINED, ())
            ),
            dev_workload_id=scenario.dev_workload.workload_id,
            dev_workload_metric=scenario.dev_workload.metric_type,
            dev_workload_description=scenario.dev_workload.description,
            dev_query_budget=scenario.dev_query_budget,
            available_diagnostics=avail_diags,
            four_revision_dev_summary=four_rev_summary,
        )
        protected_final = ProtectedFinalEvaluationSpec(
            scenario_id=scenario.scenario_id,
            allowed_patch_paths=tuple(scenario.allowed_patch_paths),
            combined_sha=repo_info.combined_sha,
            combined_files=combined_files,
            final_check_ids=tuple(chk.test_id for chk in scenario.final_checks),
            final_workload_id=scenario.final_workload.workload_id,
            final_workload_metric=scenario.final_workload.metric_type,
            final_query_budget=scenario.final_query_budget,
        )
        return task_export, protected_final
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
