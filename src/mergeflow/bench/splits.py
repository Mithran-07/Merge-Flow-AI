"""Dataset split policies and task-family leakage analysis for MergeFlow-Bench."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from mergeflow.bench.models import BenchmarkTaskSpec, DatasetSplit
from mergeflow.bench.registry import list_benchmark_tasks

_REQUIRED_DEVELOPMENT_IDS = frozenset({"MF-001", "MF-002", "MF-003", "MF-004", "MF-005", "MF-006"})


def validate_splits_and_leakage(
    tasks: Sequence[BenchmarkTaskSpec] | None = None,
) -> dict[str, Any]:
    """Verify split separation, pilot preservation, and task-family independence."""
    items = list(tasks) if tasks is not None else list(list_benchmark_tasks())
    by_split: dict[str, list[BenchmarkTaskSpec]] = {
        DatasetSplit.DEVELOPMENT.value: [],
        DatasetSplit.CALIBRATION.value: [],
        DatasetSplit.HELD_OUT.value: [],
    }
    for t in items:
        by_split[t.dataset_split.value].append(t)

    dev_ids = {t.task_id for t in by_split[DatasetSplit.DEVELOPMENT.value]}
    cal_ids = {t.task_id for t in by_split[DatasetSplit.CALIBRATION.value]}
    held_ids = {t.task_id for t in by_split[DatasetSplit.HELD_OUT.value]}

    errors: list[str] = []
    if not _REQUIRED_DEVELOPMENT_IDS.issubset(dev_ids):
        missing = sorted(_REQUIRED_DEVELOPMENT_IDS - dev_ids)
        errors.append(f"missing_required_development_tasks:{missing}")
    if _REQUIRED_DEVELOPMENT_IDS & held_ids:
        overlap = sorted(_REQUIRED_DEVELOPMENT_IDS & held_ids)
        errors.append(f"development_tasks_in_held_out:{overlap}")
    if dev_ids & cal_ids or dev_ids & held_ids or cal_ids & held_ids:
        errors.append("overlapping_task_ids_across_splits")

    dev_families = {t.task_family for t in by_split[DatasetSplit.DEVELOPMENT.value]}
    cal_families = {t.task_family for t in by_split[DatasetSplit.CALIBRATION.value]}
    held_families = {t.task_family for t in by_split[DatasetSplit.HELD_OUT.value]}

    cross_dev_held = sorted(dev_families & held_families)
    cross_cal_held = sorted(cal_families & held_families)
    cross_dev_cal = sorted(dev_families & cal_families)

    held_eligible = [t for t in by_split[DatasetSplit.HELD_OUT.value] if t.is_repair_eligible]
    held_controls = [t for t in by_split[DatasetSplit.HELD_OUT.value] if not t.is_repair_eligible]

    separation_mode = (
        "strict_unseen_family_separation"
        if not cross_dev_held and not cross_cal_held
        else "mixed_related_family_transfer"
    )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "total_tasks": len(items),
        "unique_task_families": len({t.task_family for t in items}),
        "split_counts": {k: len(v) for k, v in by_split.items()},
        "split_task_ids": {k: [t.task_id for t in v] for k, v in by_split.items()},
        "held_out_repair_eligible_ids": [t.task_id for t in held_eligible],
        "held_out_control_or_unsupported_ids": [t.task_id for t in held_controls],
        "family_overlap": {
            "development_vs_held_out": cross_dev_held,
            "calibration_vs_held_out": cross_cal_held,
            "development_vs_calibration": cross_dev_cal,
        },
        "zero_family_overlap": (
            len(cross_dev_held) == 0 and len(cross_cal_held) == 0 and len(cross_dev_cal) == 0
        ),
        "separation_classification": separation_mode,
        "honest_blindness_note": (
            "Benchmark tasks were authored in the same implementation workspace as CP5; "
            "splits are strictly 'runtime-agent-held-out' and 'development-separated', not "
            "independently third-party authored blind tasks."
        ),
    }
