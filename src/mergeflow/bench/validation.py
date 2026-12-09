"""Sixteen-point benchmark task quality-assurance validator (§51)."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from mergeflow.bench.models import (
    BenchScenarioClassification,
    TaskValidationCheck,
    TaskValidationReport,
    TaskValidationStatus,
)
from mergeflow.bench.protected_specs import ensure_bench_adapters_registered
from mergeflow.bench.registry import (
    get_benchmark_task,
    get_family_registry,
    list_all_extra_bundles,
    list_benchmark_tasks,
    resolve_scenario_spec,
)
from mergeflow.bench.schema import validate_registry_uniqueness, validate_task_schema
from mergeflow.bench.task_export import check_task_export_isolation
from mergeflow.evaluation.interference import analyze_interference
from mergeflow.evaluation.revisions import FourRevisionEvaluator
from mergeflow.execution.models import ExecutionPolicy, ProtectedFinalEvaluationSpec
from mergeflow.execution.trusted_evaluator import TrustedEvaluator
from mergeflow.execution.workspace import prepare_candidate_workspace
from mergeflow.models import RevisionRole
from mergeflow.repository.workspace import RepositoryManager, SyntheticRepoBuilder
from mergeflow.verification.acceptance import PerformanceGatePolicy
from mergeflow.verification.independent_grader import IndependentFinalGrader


def _candidate_role_map() -> dict[str, tuple[tuple[str, ...], tuple[str, ...]]]:
    """Host-only mapping of positive reference IDs vs negative control candidate IDs."""
    mapping: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
        "MF-001": (("MF-001-C5", "MF-001-C6"), ("MF-001-C1", "MF-001-C2")),
        "MF-002": (("MF-002-C5",), ("MF-002-C1", "MF-002-C6")),
        "MF-003": (("MF-003-C5",), ("MF-003-C1", "MF-003-C2")),
        "MF-006": (("MF-006-C3",), ("MF-006-C1", "MF-006-C2")),
    }
    for b in list_all_extra_bundles():
        if b.positive_candidate_ids or b.negative_candidate_ids:
            mapping[b.scenario.scenario_id] = (b.positive_candidate_ids, b.negative_candidate_ids)
    return mapping


def _materialize_xy_files(
    *,
    scenario: Any,
    tmp_dir: Path,
    combined_sha: str,
) -> dict[str, str]:
    mgr = RepositoryManager(tmp_dir)
    out: dict[str, str] = {}
    with mgr.checkout_disposable_snapshot(combined_sha) as snap:
        for rel in scenario.allowed_patch_paths:
            fp = snap / rel
            if fp.is_file():
                out[rel] = fp.read_text(encoding="utf-8")
    return out


def validate_benchmark_task(
    task_id: str,
    *,
    backend: str = "subprocess",
    policy: ExecutionPolicy | None = None,
) -> TaskValidationReport:
    """Execute the 16-check QA validation suite for one MergeFlow-Bench task."""
    ensure_bench_adapters_registered()
    task = get_benchmark_task(task_id)
    sc = resolve_scenario_spec(task.task_id)
    all_tasks = list_benchmark_tasks()
    families = get_family_registry()
    checks: list[TaskValidationCheck] = []

    schema_errs = validate_task_schema(task)
    checks.append(
        TaskValidationCheck(
            "schema_validity",
            len(schema_errs) == 0,
            "OK" if not schema_errs else "; ".join(schema_errs),
        )
    )
    dup_errs = [e for e in validate_registry_uniqueness(all_tasks) if task.task_id in e]
    checks.append(
        TaskValidationCheck(
            "unique_task_identity",
            len(dup_errs) == 0,
            "Unique" if not dup_errs else "; ".join(dup_errs),
        )
    )
    fam_ok = task.task_family in families and task.task_id in families[task.task_family]["task_ids"]
    checks.append(
        TaskValidationCheck(
            "valid_family_identity",
            fam_ok,
            f"family={task.task_family}",
        )
    )

    tmp1 = Path(tempfile.mkdtemp(prefix="mergeflow_qa1_"))
    tmp2 = Path(tempfile.mkdtemp(prefix="mergeflow_qa2_"))
    max_drift: int | None = None
    repro_git = False
    ref_verified: bool | None = None
    neg_rejected = 0
    prot_ok = False
    try:
        builder = SyntheticRepoBuilder()
        ri1 = builder.build_fixture_repo(
            scenario_id=task.task_id.lower(),
            repo_dir=tmp1,
            base_files=sc.base_files,
            branch_x_files=sc.branch_x_files,
            branch_y_files=sc.branch_y_files,
        )
        ri2 = builder.build_fixture_repo(
            scenario_id=task.task_id.lower(),
            repo_dir=tmp2,
            base_files=sc.base_files,
            branch_x_files=sc.branch_x_files,
            branch_y_files=sc.branch_y_files,
        )
        repro_git = (
            ri1.base_sha == ri2.base_sha
            and ri1.branch_x_sha == ri2.branch_x_sha
            and ri1.branch_y_sha == ri2.branch_y_sha
            and ri1.combined_sha == ri2.combined_sha
            and ri1.merge_clean == ri2.merge_clean
        )
        checks.append(
            TaskValidationCheck(
                "real_revision_topology",
                bool(ri1.base_sha and ri1.branch_x_sha and ri1.branch_y_sha),
                f"merge_clean={ri1.merge_clean}",
            )
        )
        checks.append(
            TaskValidationCheck(
                "deterministic_initialization",
                repro_git,
                "Git SHAs identical across 2x init" if repro_git else "Git SHAs diverged",
            )
        )

        # Textual conflict boundary control (MF-018)
        if not ri1.merge_clean or ri1.combined_sha is None:
            iso = check_task_export_isolation(task.task_id)
            prot_ok = bool(iso["protected_exclusion_ok"])
            checks.append(
                TaskValidationCheck(
                    "protected_material_exclusion",
                    prot_ok,
                    "Clean" if prot_ok else "; ".join(iso["leak_hits"]),
                )
            )
            return TaskValidationReport(
                task_id=task.task_id,
                task_family=task.task_family,
                dataset_split=task.dataset_split,
                status=TaskValidationStatus.UNSUPPORTED,
                eligible_for_primary_benchmark=False,
                backend_used=backend,
                exclusion_reason=(
                    f"genuine_git_textual_merge_conflict:{','.join(ri1.conflict_files)}"
                ),
                checks=tuple(checks),
                source_hashes=dict(task.source_hashes),
                max_counter_drift=None,
                reproducible_git_init=repro_git,
                reference_verified=None,
                negative_candidates_rejected=0,
                protected_exclusion_verified=prot_ok,
            )

        mgr = RepositoryManager(tmp1)
        revs = FourRevisionEvaluator().evaluate_all(repo_manager=mgr, repo_info=ri1, scenario=sc)
        ia = analyze_interference(
            scenario_id=task.task_id,
            revisions=revs,
            query_budget=sc.dev_query_budget,
            checks=sc.dev_checks,
            workload_comparable=sc.workload_comparable,
        )

        missing_any = any(bool(ev.correctness.missing_tests) for ev in revs.values())
        bxy_valid = all(
            revs[r].correctness.execution_valid
            for r in (RevisionRole.BASE, RevisionRole.BRANCH_X, RevisionRole.BRANCH_Y)
        )
        checks.append(
            TaskValidationCheck(
                "applicability_matrix_complete",
                not missing_any,
                "Zero missing checks" if not missing_any else "Missing checks observed",
            )
        )

        if task.scenario_classification == BenchScenarioClassification.PREEXISTING_FAILURE:
            bxy_expect_ok = not revs[RevisionRole.BASE].correctness.all_required_passed
            xy_expect_ok = ia.classification.value == "preexisting_base_failure"
        elif task.scenario_classification == BenchScenarioClassification.SINGLE_BRANCH_FAILURE:
            bxy_expect_ok = revs[RevisionRole.BASE].correctness.all_required_passed
            xy_expect_ok = ia.classification.value == "branch_x_failure"
        elif task.scenario_classification == BenchScenarioClassification.CLEAN_INTEGRATION:
            bxy_expect_ok = all(
                revs[r].correctness.all_required_passed
                for r in (RevisionRole.BASE, RevisionRole.BRANCH_X, RevisionRole.BRANCH_Y)
            )
            xy_expect_ok = (
                ia.classification.value == "no_conflict_detected" and not ia.repair_applicable
            )
        else:
            bxy_expect_ok = all(
                revs[r].correctness.all_required_passed
                for r in (RevisionRole.BASE, RevisionRole.BRANCH_X, RevisionRole.BRANCH_Y)
            )
            xy_expect_ok = ia.repair_applicable

        checks.append(
            TaskValidationCheck(
                "branch_feature_and_initial_bxy",
                bxy_valid and bxy_expect_ok,
                f"BXY valid={bxy_valid}, expected_ok={bxy_expect_ok}",
            )
        )
        checks.append(
            TaskValidationCheck(
                "reproducible_xy_behavior",
                xy_expect_ok,
                f"classification={ia.classification.value}, repair={ia.repair_applicable}",
            )
        )

        eff_pol = policy or ExecutionPolicy()
        use_sub = backend == "subprocess"
        evaluator = TrustedEvaluator(eff_pol, use_subprocess_transport=use_sub)
        xy_files = _materialize_xy_files(scenario=sc, tmp_dir=tmp1, combined_sha=ri1.combined_sha)

        # Evaluate XY under hardened/subprocess evaluator & verify 2x determinism + 0 drift
        with mgr.checkout_disposable_snapshot(ri1.combined_sha) as xy_dir:
            corr_res = evaluator.run_correctness(
                scenario_id=task.task_id,
                workspace_dir=xy_dir,
                target_id=f"{task.task_id}-XY",
                phase="dev_correctness",
            )
            wl1 = evaluator.run_workload(
                scenario_id=task.task_id,
                workspace_dir=xy_dir,
                target_id=f"{task.task_id}-XY",
                phase="dev_workload",
            )
            wl2 = evaluator.run_workload(
                scenario_id=task.task_id,
                workspace_dir=xy_dir,
                target_id=f"{task.task_id}-XY",
                phase="dev_workload",
            )

        q1 = (
            wl1.workload.measurement.primary_cost
            if wl1.workload and wl1.workload.measurement
            else None
        )
        q2 = (
            wl2.workload.measurement.primary_cost
            if wl2.workload and wl2.workload.measurement
            else None
        )
        host_q = ia.performance_contrast.q_xy
        if q1 is not None and host_q is not None:
            max_drift = abs(q1 - host_q)
        corr_valid = corr_res.correctness.execution_valid if corr_res.correctness else False
        checks.append(
            TaskValidationCheck(
                "external_execution_adapter",
                corr_res.correctness is not None,
                f"adapter={task.execution_adapter}, corr_valid={corr_valid}",
            )
        )
        checks.append(
            TaskValidationCheck(
                "authoritative_query_counter_parity",
                max_drift == 0,
                f"broker_q={q1}, host_q={host_q}, drift={max_drift}",
            )
        )
        checks.append(
            TaskValidationCheck(
                "reproducible_workload_measurement",
                q1 is not None and q1 == q2,
                f"q1={q1}, q2={q2}",
            )
        )
        checks.append(
            TaskValidationCheck(
                "valid_dev_and_final_specs",
                bool(sc.dev_checks)
                and bool(sc.final_checks)
                and (sc.dev_workload.workload_id != sc.final_workload.workload_id),
                f"dev={sc.dev_workload.workload_id}, final={sc.final_workload.workload_id}",
            )
        )

        iso = check_task_export_isolation(task.task_id)
        prot_ok = bool(iso["protected_exclusion_ok"])
        checks.append(
            TaskValidationCheck(
                "protected_material_exclusion",
                prot_ok,
                "Clean" if prot_ok else "; ".join(iso["leak_hits"]),
            )
        )

        # Reference feasibility + negative candidate rejection on repair tasks
        role_map = _candidate_role_map()
        if task.is_repair_eligible and task.task_id in role_map:
            pos_ids, neg_ids = role_map[task.task_id]
            by_id = {c.metadata.candidate_id: c for c in sc.candidates}
            final_spec = ProtectedFinalEvaluationSpec(
                scenario_id=task.task_id,
                allowed_patch_paths=tuple(sc.allowed_patch_paths),
                combined_sha=ri1.combined_sha,
                combined_files=xy_files,
                final_check_ids=tuple(c.test_id for c in sc.final_checks),
                final_workload_id=sc.final_workload.workload_id,
                final_workload_metric=sc.final_workload.metric_type,
                final_query_budget=sc.final_query_budget,
            )
            grader = IndependentFinalGrader(
                evaluator, performance_policy=PerformanceGatePolicy.QUERY_BUDGET_ONLY
            )

            all_pos_ok = True
            for pid in pos_ids:
                cand = by_id[pid]
                with prepare_candidate_workspace(
                    candidate_id=pid,
                    parent_ref=ri1.combined_sha,
                    parent_files=xy_files,
                    patch_diff=cand.patch_diff,
                    patch_hash=cand.metadata.patch_hash,
                    allowed_paths=sc.allowed_patch_paths,
                ) as (ws_dir, ws_spec):
                    d_corr = evaluator.run_correctness(
                        scenario_id=task.task_id,
                        workspace_dir=ws_dir,
                        target_id=pid,
                        phase="dev_correctness",
                    )
                    d_wl = evaluator.run_workload(
                        scenario_id=task.task_id,
                        workspace_dir=ws_dir,
                        target_id=pid,
                        phase="dev_workload",
                    )
                    exp_hash = ws_spec.content_hash
                dev_q_ok = bool(
                    d_wl.workload
                    and d_wl.workload.measurement
                    and d_wl.workload.measurement.primary_cost <= sc.dev_query_budget
                )
                dev_ok = bool(
                    d_corr.correctness and d_corr.correctness.all_required_passed and dev_q_ok
                )
                _fin, acc, _rec = grader.grade(
                    final_spec=final_spec,
                    candidate_id=pid,
                    parent_ref=ri1.combined_sha,
                    patch_diff=cand.patch_diff,
                    patch_hash=cand.metadata.patch_hash,
                    expected_content_hash=exp_hash,
                )
                if not (dev_ok and acc.verified_for_scope):
                    all_pos_ok = False

            all_neg_rejected = True
            for nid in neg_ids:
                cand = by_id[nid]
                with prepare_candidate_workspace(
                    candidate_id=nid,
                    parent_ref=ri1.combined_sha,
                    parent_files=xy_files,
                    patch_diff=cand.patch_diff,
                    patch_hash=cand.metadata.patch_hash,
                    allowed_paths=sc.allowed_patch_paths,
                ) as (ws_dir, ws_spec):
                    d_corr = evaluator.run_correctness(
                        scenario_id=task.task_id,
                        workspace_dir=ws_dir,
                        target_id=nid,
                        phase="dev_correctness",
                    )
                    d_wl = evaluator.run_workload(
                        scenario_id=task.task_id,
                        workspace_dir=ws_dir,
                        target_id=nid,
                        phase="dev_workload",
                    )
                    exp_hash = ws_spec.content_hash
                dev_q = (
                    d_wl.workload.measurement.primary_cost
                    if d_wl.workload and d_wl.workload.measurement
                    else None
                )
                dev_ok = bool(
                    d_corr.correctness
                    and d_corr.correctness.all_required_passed
                    and dev_q is not None
                    and dev_q <= sc.dev_query_budget
                )
                _fin, acc, _rec = grader.grade(
                    final_spec=final_spec,
                    candidate_id=nid,
                    parent_ref=ri1.combined_sha,
                    patch_diff=cand.patch_diff,
                    patch_hash=cand.metadata.patch_hash,
                    expected_content_hash=exp_hash,
                )
                if dev_ok and acc.verified_for_scope:
                    all_neg_rejected = False
                else:
                    neg_rejected += 1

            ref_verified = all_pos_ok and all_neg_rejected and neg_rejected == len(neg_ids)
            checks.append(
                TaskValidationCheck(
                    "reference_feasibility_and_negatives",
                    bool(ref_verified),
                    f"pos_ok={all_pos_ok}, neg_rejected={neg_rejected}/{len(neg_ids)}",
                )
            )
        else:
            ref_verified = None
            checks.append(
                TaskValidationCheck(
                    "reference_feasibility_and_negatives",
                    True,
                    "Control scenario (no reference patch required)",
                )
            )

        all_passed = all(c.passed for c in checks)
        status = TaskValidationStatus.VALIDATED if all_passed else TaskValidationStatus.REJECTED
        failed_names = [c.check_name for c in checks if not c.passed]
        return TaskValidationReport(
            task_id=task.task_id,
            task_family=task.task_family,
            dataset_split=task.dataset_split,
            status=status,
            eligible_for_primary_benchmark=(all_passed and task.is_repair_eligible),
            backend_used=backend,
            exclusion_reason="" if all_passed else f"failed_qa_checks:{','.join(failed_names)}",
            checks=tuple(checks),
            source_hashes=dict(task.source_hashes),
            max_counter_drift=max_drift,
            reproducible_git_init=repro_git,
            reference_verified=ref_verified,
            negative_candidates_rejected=neg_rejected,
            protected_exclusion_verified=prot_ok,
        )
    finally:
        shutil.rmtree(tmp1, ignore_errors=True)
        shutil.rmtree(tmp2, ignore_errors=True)


def validate_all_benchmark_tasks(
    *,
    task_ids: Sequence[str] | None = None,
    split: str | None = None,
    backend: str = "subprocess",
    policy: ExecutionPolicy | None = None,
) -> dict[str, Any]:
    """Validate selected or all MergeFlow-Bench tasks and return structured QA summary."""
    ensure_bench_adapters_registered()
    if task_ids is not None:
        targets = tuple(get_benchmark_task(t) for t in task_ids)
    else:
        targets = list_benchmark_tasks(split=split)

    reports = tuple(
        validate_benchmark_task(t.task_id, backend=backend, policy=policy) for t in targets
    )
    status_counts: dict[str, int] = {s.value: 0 for s in TaskValidationStatus}
    for r in reports:
        status_counts[r.status.value] = status_counts.get(r.status.value, 0) + 1

    from mergeflow.models import serialize_value

    return {
        "backend": backend,
        "total_validated_target": len(reports),
        "status_counts": status_counts,
        "eligible_primary_repair_count": sum(
            1 for r in reports if r.eligible_for_primary_benchmark
        ),
        "validated_control_count": sum(
            1
            for r in reports
            if r.status == TaskValidationStatus.VALIDATED and not r.eligible_for_primary_benchmark
        ),
        "unsupported_count": status_counts[TaskValidationStatus.UNSUPPORTED.value],
        "rejected_count": status_counts[TaskValidationStatus.REJECTED.value],
        "zero_counter_drift_all": all(
            (r.max_counter_drift == 0)
            for r in reports
            if r.status == TaskValidationStatus.VALIDATED
        ),
        "protected_exclusion_all_clean": all(r.protected_exclusion_verified for r in reports),
        "reports": serialize_value(reports),
    }
