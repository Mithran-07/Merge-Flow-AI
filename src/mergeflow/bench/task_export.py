"""Sanitized agent-visible task export builder and protected-material leakage scanner."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from mergeflow.bench.models import BenchmarkTaskSpec
from mergeflow.bench.registry import (
    inspect_public_task,
    list_benchmark_tasks,
    resolve_scenario_spec,
)
from mergeflow.bench.schema import find_forbidden_leak_keys
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.models import serialize_value


def check_task_export_isolation(task_id: str) -> dict[str, Any]:
    """Build SanitizedTaskExport and public record for ``task_id`` and scan for leakage."""
    public_view = inspect_public_task(task_id)
    sanitized, final_spec = build_sanitized_task_export(task_id)
    sc = resolve_scenario_spec(task_id)

    san_dict = serialize_value(sanitized)
    leak_hits = find_forbidden_leak_keys(public_view, prefix="public_view")
    leak_hits.extend(find_forbidden_leak_keys(san_dict, prefix="sanitized_export"))

    # Verify final check IDs, final budget, and reference code do NOT appear in SanitizedTaskExport
    import json

    san_text = json.dumps(san_dict, ensure_ascii=True)
    for final_chk in sc.final_checks:
        if final_chk.test_id in san_text:
            leak_hits.append(f"final_check_id_exposed:{final_chk.test_id}")
    if final_spec.final_workload_id in san_text:
        leak_hits.append(f"final_workload_id_exposed:{final_spec.final_workload_id}")
    for cand in sc.candidates:
        if cand.metadata.candidate_id in san_text:
            leak_hits.append(f"candidate_id_exposed:{cand.metadata.candidate_id}")

    return {
        "task_id": task_id,
        "protected_exclusion_ok": len(leak_hits) == 0,
        "leak_hits": leak_hits,
    }


def scan_all_task_exports_for_leakage(
    tasks: Sequence[BenchmarkTaskSpec] | None = None,
) -> dict[str, Any]:
    """Run protected-material exclusion verification across all registered tasks."""
    items = list(tasks) if tasks is not None else list(list_benchmark_tasks())
    per_task = [check_task_export_isolation(t.task_id) for t in items]
    failures = [r for r in per_task if not r["protected_exclusion_ok"]]
    return {
        "total_scanned": len(per_task),
        "all_clean": len(failures) == 0,
        "failures": failures,
        "results": per_task,
    }
