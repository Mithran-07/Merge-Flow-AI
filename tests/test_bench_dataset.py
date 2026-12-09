"""Offline unit & QA tests for MergeFlow-Bench dataset schema, splits, and validation (§92)."""

from __future__ import annotations

from dataclasses import replace

from mergeflow.bench.dataset import build_dataset_manifest
from mergeflow.bench.models import DatasetSplit, TaskValidationStatus, WorkloadSpecRecord
from mergeflow.bench.registry import get_benchmark_task, list_benchmark_tasks
from mergeflow.bench.schema import validate_registry_uniqueness, validate_task_schema
from mergeflow.bench.splits import validate_splits_and_leakage
from mergeflow.bench.task_export import scan_all_task_exports_for_leakage
from mergeflow.bench.validation import validate_all_benchmark_tasks, validate_benchmark_task


def test_registry_splits_families_and_deterministic_manifest() -> None:
    tasks = list_benchmark_tasks()
    assert len(tasks) == 18
    assert len({t.task_id for t in tasks}) == 18
    assert len({t.task_family for t in tasks}) == 18

    split_info = validate_splits_and_leakage(tasks)
    assert split_info["valid"] is True
    assert split_info["split_counts"] == {"development": 6, "calibration": 3, "held_out": 9}
    assert split_info["zero_family_overlap"] is True
    assert split_info["separation_classification"] == "strict_unseen_family_separation"

    dev_ids = {t.task_id for t in list_benchmark_tasks(split=DatasetSplit.DEVELOPMENT)}
    assert {"MF-001", "MF-002", "MF-003", "MF-004", "MF-005", "MF-006"} == dev_ids

    m1 = build_dataset_manifest()
    m2 = build_dataset_manifest()
    assert m1.dataset_sha256 == m2.dataset_sha256
    assert m1.total_tasks == 18
    assert m1.family_count == 18


def test_schema_validation_rejects_defective_task_specs() -> None:
    t = get_benchmark_task("MF-007")
    assert validate_task_schema(t) == []

    bad_budget = replace(t, development_resource_budget=0)
    assert "invalid_development_resource_budget" in validate_task_schema(bad_budget)

    bad_checks = replace(t, development_check_identity=())
    assert "missing_development_check_identity" in validate_task_schema(bad_checks)

    bad_revs = replace(t, branch_x_revision="")
    assert "missing_git_revisions" in validate_task_schema(bad_revs)

    bad_wl = replace(
        t,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="seed",
            dataset_seed=0,
            data_size="",
            required_operations=(),
            expected_logical_behavior="behavior",
            initialization_procedure="init",
            cache_state="none",
            measured_phase="setup",
            resource_counting_convention="",
            performance_threshold=0,
            final_workload_variation="var",
        ),
    )
    errs = validate_task_schema(bad_wl)
    assert "invalid_dataset_seed" in errs
    assert "missing_required_operations" in errs
    assert "invalid_measured_phase:setup" in errs
    assert "invalid_performance_threshold" in errs
    assert "duplicate_task_id:MF-007" in validate_registry_uniqueness([t, t])


def test_protected_export_exclusion_across_all_18_tasks() -> None:
    scan = scan_all_task_exports_for_leakage()
    assert scan["total_scanned"] == 18
    assert scan["all_clean"] is True
    assert scan["failures"] == []


def test_unsupported_textual_conflict_and_controls_in_subprocess_qa() -> None:
    res_18 = validate_benchmark_task("MF-018", backend="subprocess")
    assert res_18.status == TaskValidationStatus.UNSUPPORTED
    assert res_18.eligible_for_primary_benchmark is False
    assert "genuine_git_textual_merge_conflict" in res_18.exclusion_reason
    assert res_18.protected_exclusion_verified is True

    res_16 = validate_benchmark_task("MF-016", backend="subprocess")
    assert res_16.status == TaskValidationStatus.VALIDATED
    assert res_16.eligible_for_primary_benchmark is False
    assert res_16.max_counter_drift == 0

    res_17 = validate_benchmark_task("MF-017", backend="subprocess")
    assert res_17.status == TaskValidationStatus.VALIDATED
    assert res_17.eligible_for_primary_benchmark is False
    assert res_17.max_counter_drift == 0


def test_full_18_task_subprocess_qa_reference_feasibility_and_zero_drift() -> None:
    summary = validate_all_benchmark_tasks(backend="subprocess")
    assert summary["total_validated_target"] == 18
    assert summary["status_counts"] == {
        "VALIDATED": 17,
        "CONDITIONALLY_VALIDATED": 0,
        "REJECTED": 0,
        "UNSUPPORTED": 1,
    }
    assert summary["eligible_primary_repair_count"] == 13
    assert summary["validated_control_count"] == 4
    assert summary["unsupported_count"] == 1
    assert summary["rejected_count"] == 0
    assert summary["zero_counter_drift_all"] is True
    assert summary["protected_exclusion_all_clean"] is True

    reports_by_id = {r["task_id"]: r for r in summary["reports"]}
    for rep_tid in (
        "MF-001",
        "MF-002",
        "MF-003",
        "MF-006",
        "MF-007",
        "MF-008",
        "MF-009",
        "MF-010",
        "MF-011",
        "MF-012",
        "MF-013",
        "MF-014",
        "MF-015",
    ):
        assert reports_by_id[rep_tid]["reference_verified"] is True
        assert reports_by_id[rep_tid]["negative_candidates_rejected"] >= 2
