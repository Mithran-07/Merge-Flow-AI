"""Deterministic dataset identity freezing and benchmark artifact generation (§58)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from mergeflow.bench.models import DatasetManifest
from mergeflow.bench.registry import (
    BENCHMARK_DATASET_ID,
    BENCHMARK_DATASET_VERSION,
    get_family_registry,
    inspect_public_task,
    list_benchmark_tasks,
    resolve_scenario_spec,
)
from mergeflow.bench.splits import validate_splits_and_leakage
from mergeflow.models import serialize_value


def _canonical_sha256(obj: Any) -> str:
    payload = json.dumps(
        serialize_value(obj), sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_dataset_manifest() -> DatasetManifest:
    """Compute a deterministic immutable DatasetManifest covering all 18 benchmark tasks."""
    tasks = list_benchmark_tasks()
    families = get_family_registry()
    split_report = validate_splits_and_leakage(tasks)

    source_hashes: dict[str, str] = {}
    workload_hashes: dict[str, str] = {}
    eval_spec_hashes: dict[str, str] = {}
    protected_entries: dict[str, Any] = {}

    for t in tasks:
        sc = resolve_scenario_spec(t.task_id)
        source_hashes[t.task_id] = _canonical_sha256(dict(t.source_hashes))
        workload_hashes[t.task_id] = _canonical_sha256(
            {
                "dev_workload_id": t.development_workload_identity,
                "final_workload_id": t.protected_final_workload_identity,
                "workload_spec": serialize_value(t.workload_spec),
            }
        )
        eval_spec_hashes[t.task_id] = _canonical_sha256(
            {
                "dev_checks": list(t.development_check_identity),
                "dev_budget": t.development_resource_budget,
                "protected_final_spec_identity": t.protected_final_spec_identity,
                "protected_final_budget_identity": t.protected_final_resource_budget_identity,
            }
        )
        protected_entries[t.task_id] = {
            "final_spec_identity": t.protected_final_spec_identity,
            "final_workload_identity": t.protected_final_workload_identity,
            "final_budget_identity": t.protected_final_resource_budget_identity,
            "reference_annotation_identity": t.reference_annotation_identity,
            "candidate_pool_count": len(sc.candidates),
        }

    core_body = {
        "dataset_id": BENCHMARK_DATASET_ID,
        "dataset_version": BENCHMARK_DATASET_VERSION,
        "total_tasks": len(tasks),
        "split_counts": split_report["split_counts"],
        "family_count": len(families),
        "task_ids": [t.task_id for t in tasks],
        "family_registry": {f: tuple(info["task_ids"]) for f, info in families.items()},
        "split_manifest": split_report["split_task_ids"],
        "source_hashes": source_hashes,
        "workload_hashes": workload_hashes,
        "evaluation_spec_hashes": eval_spec_hashes,
        "protected_artifact_manifest": protected_entries,
    }
    dataset_sha256 = _canonical_sha256(core_body)
    return DatasetManifest(
        dataset_id=BENCHMARK_DATASET_ID,
        dataset_version=BENCHMARK_DATASET_VERSION,
        release_scope=(
            "reduced_scope_18_task_controlled_benchmark "
            "(target ~30, practical min 12; 18 constructed across 18 distinct families)"
        ),
        target_size_note=(
            "Constructed 18 total tasks: 6 preserved dev (MF-001..006), "
            "3 calibration (MF-007..009), and 9 held-out (MF-010..018 including "
            "6 unseen repair tasks, 2 controls, 1 unsupported conflict)."
        ),
        total_tasks=len(tasks),
        split_counts=dict(split_report["split_counts"]),
        family_count=len(families),
        task_ids=tuple(t.task_id for t in tasks),
        family_registry={f: tuple(info["task_ids"]) for f, info in families.items()},
        split_manifest={k: tuple(v) for k, v in split_report["split_task_ids"].items()},
        source_hashes=source_hashes,
        workload_hashes=workload_hashes,
        evaluation_spec_hashes=eval_spec_hashes,
        protected_artifact_manifest=protected_entries,
        dataset_sha256=dataset_sha256,
    )


def materialize_benchmark_files(bench_root: Path) -> dict[str, Any]:
    """Write sanitized dataset manifest, family registry, splits, and public task specs."""
    bench_root.mkdir(parents=True, exist_ok=True)
    specs_dir = bench_root / "task_specs"
    specs_dir.mkdir(parents=True, exist_ok=True)
    (bench_root / "fixtures").mkdir(parents=True, exist_ok=True)
    (bench_root / "protocols").mkdir(parents=True, exist_ok=True)

    manifest = build_dataset_manifest()
    families = get_family_registry()
    split_report = validate_splits_and_leakage()

    (bench_root / "dataset_manifest.json").write_text(
        json.dumps(serialize_value(manifest), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (bench_root / "family_registry.json").write_text(
        json.dumps(serialize_value(families), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (bench_root / "splits.json").write_text(
        json.dumps(serialize_value(split_report), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    written_specs: list[str] = []
    for tid in manifest.task_ids:
        pub = inspect_public_task(tid)
        spec_path = specs_dir / f"{tid}.json"
        spec_path.write_text(
            json.dumps(serialize_value(pub), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        written_specs.append(str(spec_path.relative_to(bench_root)))

    readme_txt = (
        "# MergeFlow-Bench (`mergeflow-bench-v1.0.0`)\n\n"
        f"- **Dataset SHA-256:** `{manifest.dataset_sha256}`\n"
        f"- **Release Scope:** {manifest.release_scope}\n"
        f"- **Total Tasks:** {manifest.total_tasks} "
        f"(development={manifest.split_counts['development']}, "
        f"calibration={manifest.split_counts['calibration']}, "
        f"held_out={manifest.split_counts['held_out']})\n"
        f"- **Distinct Task Families:** {manifest.family_count} (0 cross-split family overlap)\n\n"
        "Protected final check sources, final workload seeds, final budgets, and reference "
        "repairs reside strictly inside host-only evaluators and are omitted from `task_specs/`.\n"
    )
    (bench_root / "README.md").write_text(readme_txt, encoding="utf-8")

    return {
        "bench_root": bench_root.as_posix(),
        "dataset_sha256": manifest.dataset_sha256,
        "total_tasks": manifest.total_tasks,
        "family_count": manifest.family_count,
        "written_task_specs": written_specs,
    }
