"""Unified task & family registry for MergeFlow-Bench (MF-001 through MF-018)."""

from __future__ import annotations

import hashlib
import shutil
import tempfile
from pathlib import Path
from typing import Any

from mergeflow.bench.models import (
    BenchmarkTaskSpec,
    BenchScenarioClassification,
    DatasetSplit,
    WorkloadSpecRecord,
)
from mergeflow.bench.tasks_extra import (
    ExtraBenchmarkTaskBundle,
    get_extra_bundle,
    list_extra_bundles,
)
from mergeflow.errors import UnknownScenarioError
from mergeflow.evaluation.correctness import ScenarioSpec
from mergeflow.execution.resource_broker import CP4_MEASUREMENT_CONVENTION_ID
from mergeflow.models import serialize_value
from mergeflow.pilot.scenarios import SCENARIOS_BY_ID, list_scenarios
from mergeflow.repository.workspace import SyntheticRepoBuilder

BENCHMARK_DATASET_ID = "mergeflow-bench"
BENCHMARK_DATASET_VERSION = "mergeflow-bench-v1.0.0"

_PILOT_META: dict[str, dict[str, Any]] = {
    "MF-001": {
        "task_family": "cache_consistency_invalidation",
        "difficulty_label": "medium",
        "classification": (
            BenchScenarioClassification.COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE
        ),
        "is_repair_eligible": True,
        "is_negative_control": False,
        "adapter": "builtin_mf001_store",
        "seed": 1001,
        "data_size": "12 products across 3 categories",
        "operations": ("get_price", "apply_bulk_adjustment"),
        "expected_behavior": (
            "Selective category cache invalidation preserves hits on other categories"
        ),
        "cache_state": "warm_in_memory_cache_phase",
        "final_variation": "Larger multi-category warm cache adjustment + post-reads",
    },
    "MF-002": {
        "task_family": "pagination_batched_retrieval",
        "difficulty_label": "medium",
        "classification": BenchScenarioClassification.COMBINED_ONLY_SEMANTIC_INTERFERENCE,
        "is_repair_eligible": True,
        "is_negative_control": False,
        "adapter": "builtin_mf002_orders",
        "seed": 2001,
        "data_size": "8 orders with variable items including zero-item orders",
        "operations": ("list_orders_page",),
        "expected_behavior": "Preserve descending priority ordering and zero-item orders in batch",
        "cache_state": "none",
        "final_variation": "Heavy item list rows breaking naive flat SQL LIMIT",
    },
    "MF-003": {
        "task_family": "filtering_recommendation_amplification",
        "difficulty_label": "medium",
        "classification": (
            BenchScenarioClassification.COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE
        ),
        "is_repair_eligible": True,
        "is_negative_control": False,
        "adapter": "builtin_mf003_catalog",
        "seed": 3001,
        "data_size": "8 products (dev) / large catalog (final)",
        "operations": ("search_products",),
        "expected_behavior": "Filter out-of-stock recommendations in batched query <= 3 reads",
        "cache_state": "none",
        "final_variation": "Large product catalog requiring batched recommendation filter",
    },
    "MF-004": {
        "task_family": "clean_integration_control",
        "difficulty_label": "control",
        "classification": BenchScenarioClassification.CLEAN_INTEGRATION,
        "is_repair_eligible": False,
        "is_negative_control": True,
        "adapter": "builtin_mf004_users",
        "seed": 4001,
        "data_size": "3 users and audit log entries",
        "operations": ("get_user", "list_active_users", "record_audit", "count_audits"),
        "expected_behavior": "Compatible branches pass all dev & final checks without repair",
        "cache_state": "none",
        "final_variation": "Clean integration active-user verification",
    },
    "MF-005": {
        "task_family": "single_branch_regression_control",
        "difficulty_label": "control",
        "classification": BenchScenarioClassification.SINGLE_BRANCH_FAILURE,
        "is_repair_eligible": False,
        "is_negative_control": True,
        "adapter": "builtin_mf005_inventory",
        "seed": 5001,
        "data_size": "2 SKUs across 2 warehouses",
        "operations": ("available_qty", "list_warehouses"),
        "expected_behavior": "Branch X fails reserved-stock invariant independently",
        "cache_state": "none",
        "final_variation": "Reserved-stock check fails on branch X and XY",
    },
    "MF-006": {
        "task_family": "equal_cost_sequential_composition",
        "difficulty_label": "medium",
        "classification": BenchScenarioClassification.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
        "is_repair_eligible": True,
        "is_negative_control": False,
        "adapter": "builtin_mf006_checkout",
        "seed": 6001,
        "data_size": "2 tax rules and SKU discount rules",
        "operations": ("calculate_total",),
        "expected_behavior": "Compute tax on post-discount subtotal in single lookup pattern",
        "cache_state": "none",
        "final_variation": "Higher monetary subtotal post-discount tax composition",
    },
}

_TASK_CACHE: dict[str, BenchmarkTaskSpec] | None = None


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_files(files: dict[str, str] | Any) -> str:
    h = hashlib.sha256()
    for p in sorted(files):
        h.update(p.encode("utf-8"))
        h.update(b"\0")
        h.update(str(files[p]).encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


def resolve_scenario_spec(scenario_id: str) -> ScenarioSpec:
    """Resolve any benchmark ScenarioSpec (MF-001..006 pilot OR MF-007..018 extra)."""
    key = scenario_id.strip().upper()
    if key in SCENARIOS_BY_ID:
        return SCENARIOS_BY_ID[key]
    extra = get_extra_bundle(key)
    if extra is not None:
        return extra.scenario
    raise UnknownScenarioError(f"Unknown scenario ID: {scenario_id!r}")


def _build_task_record_from_spec(
    *,
    scenario: ScenarioSpec,
    task_family: str,
    difficulty_label: str,
    dataset_split: DatasetSplit,
    classification: BenchScenarioClassification,
    workload_spec: WorkloadSpecRecord,
    is_repair_eligible: bool,
    is_negative_control: bool,
    adapter_name: str,
    author_exposure_note: str,
    known_limitations: tuple[str, ...],
) -> BenchmarkTaskSpec:
    tmp_dir = Path(tempfile.mkdtemp(prefix="mergeflow_bench_reg_"))
    try:
        repo_info = SyntheticRepoBuilder().build_fixture_repo(
            scenario_id=scenario.scenario_id.lower(),
            repo_dir=tmp_dir,
            base_files=scenario.base_files,
            branch_x_files=scenario.branch_x_files,
            branch_y_files=scenario.branch_y_files,
        )
        combined_sha_hex = _sha256_files(scenario.base_files)
        if repo_info.combined_sha is not None:
            from mergeflow.repository.workspace import RepositoryManager

            mgr = RepositoryManager(tmp_dir)
            with mgr.checkout_disposable_snapshot(repo_info.combined_sha) as snap:
                comb_texts: dict[str, str] = {}
                for p in scenario.allowed_patch_paths:
                    fp = snap / p
                    if fp.is_file():
                        comb_texts[p] = fp.read_text(encoding="utf-8")
                combined_sha_hex = _sha256_files(comb_texts)

        source_hashes = {
            "base": _sha256_files(scenario.base_files),
            "branch_x": _sha256_files(scenario.branch_x_files),
            "branch_y": _sha256_files(scenario.branch_y_files),
            "combined": combined_sha_hex,
        }
        final_check_hash = _sha256_text(
            "|".join(f"{c.test_id}:{c.protected}" for c in scenario.final_checks)
        )
        final_budget_hash = _sha256_text(
            f"{scenario.scenario_id}:{scenario.final_workload.metric_type.value}:{scenario.final_query_budget}"
        )
        ref_hash = _sha256_text(
            "|".join(c.metadata.candidate_id for c in scenario.candidates)
            or f"control:{scenario.scenario_id}"
        )
        return BenchmarkTaskSpec(
            task_id=scenario.scenario_id,
            task_version="1.0.0",
            task_family=task_family,
            difficulty_label=difficulty_label,
            scenario_classification=classification,
            base_revision=repo_info.base_sha,
            branch_x_revision=repo_info.branch_x_sha,
            branch_y_revision=repo_info.branch_y_sha,
            merged_revision=repo_info.combined_sha,
            authorized_production_paths=tuple(scenario.allowed_patch_paths),
            visible_feature_requirements=tuple(
                f"{c.test_id}: {c.description}" for c in scenario.dev_checks
            ),
            development_check_identity=tuple(c.test_id for c in scenario.dev_checks),
            development_workload_identity=scenario.dev_workload.workload_id,
            development_resource_budget=scenario.dev_query_budget,
            protected_final_spec_identity=f"protected-final-spec:{final_check_hash[:16]}",
            protected_final_workload_identity=scenario.final_workload.workload_id,
            protected_final_resource_budget_identity=f"protected-final-budget:{final_budget_hash[:16]}",
            measurement_convention=CP4_MEASUREMENT_CONVENTION_ID,
            execution_adapter=adapter_name,
            reference_annotation_identity=f"ref-ann:{ref_hash[:16]}",
            dataset_split=dataset_split,
            known_limitations=known_limitations,
            workload_spec=workload_spec,
            is_repair_eligible=is_repair_eligible,
            is_negative_control=is_negative_control,
            author_exposure_note=author_exposure_note,
            title=scenario.title,
            mechanism_summary=scenario.mechanism_summary,
            source_hashes=source_hashes,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _ensure_registry_loaded() -> dict[str, BenchmarkTaskSpec]:
    global _TASK_CACHE
    if _TASK_CACHE is not None:
        return _TASK_CACHE

    records: dict[str, BenchmarkTaskSpec] = {}
    for sc in list_scenarios():
        meta = _PILOT_META[sc.scenario_id]
        wl_spec = WorkloadSpecRecord(
            dataset_generation_method="cp1_synthetic_deterministic_fixture",
            dataset_seed=int(meta["seed"]),
            data_size=str(meta["data_size"]),
            required_operations=tuple(meta["operations"]),
            expected_logical_behavior=str(meta["expected_behavior"]),
            initialization_procedure="init_schema followed by deterministic seed inserts",
            cache_state=str(meta["cache_state"]),
            measured_phase="measured",
            resource_counting_convention=CP4_MEASUREMENT_CONVENTION_ID,
            performance_threshold=sc.dev_query_budget,
            final_workload_variation=str(meta["final_variation"]),
        )
        records[sc.scenario_id] = _build_task_record_from_spec(
            scenario=sc,
            task_family=str(meta["task_family"]),
            difficulty_label=str(meta["difficulty_label"]),
            dataset_split=DatasetSplit.DEVELOPMENT,
            classification=meta["classification"],
            workload_spec=wl_spec,
            is_repair_eligible=bool(meta["is_repair_eligible"]),
            is_negative_control=bool(meta["is_negative_control"]),
            adapter_name=str(meta["adapter"]),
            author_exposure_note=(
                "CP1 development task preserved; inspected during prompt development."
            ),
            known_limitations=("Synthetic Python+SQLite single-connection fixture.",),
        )

    for bundle in list_extra_bundles():
        records[bundle.scenario.scenario_id] = _build_task_record_from_spec(
            scenario=bundle.scenario,
            task_family=bundle.task_family,
            difficulty_label=bundle.difficulty_label,
            dataset_split=bundle.dataset_split,
            classification=bundle.benchmark_classification,
            workload_spec=bundle.workload_spec,
            is_repair_eligible=bundle.is_repair_eligible,
            is_negative_control=bundle.is_negative_control,
            adapter_name=bundle.execution_adapter_name,
            author_exposure_note=bundle.author_exposure_note,
            known_limitations=bundle.known_limitations,
        )

    _TASK_CACHE = records
    return records


def list_benchmark_tasks(
    *,
    split: DatasetSplit | str | None = None,
    eligible_only: bool = False,
) -> tuple[BenchmarkTaskSpec, ...]:
    """Return ordered BenchmarkTaskSpecs, optionally filtered by split or repair eligibility."""
    reg = _ensure_registry_loaded()
    split_val = DatasetSplit(split) if split is not None else None
    out = [
        reg[tid]
        for tid in sorted(reg)
        if (split_val is None or reg[tid].dataset_split == split_val)
        and (not eligible_only or reg[tid].is_repair_eligible)
    ]
    return tuple(out)


def get_benchmark_task(task_id: str) -> BenchmarkTaskSpec:
    """Return a BenchmarkTaskSpec by task ID or raise UnknownScenarioError."""
    reg = _ensure_registry_loaded()
    key = task_id.strip().upper()
    if key not in reg:
        raise UnknownScenarioError(f"Unknown benchmark task ID: {task_id!r}")
    return reg[key]


def get_family_registry() -> dict[str, dict[str, Any]]:
    """Return mapping of each unique task family to its task IDs, split, and mechanism."""
    families: dict[str, dict[str, Any]] = {}
    for t in list_benchmark_tasks():
        entry = families.setdefault(
            t.task_family,
            {
                "task_family": t.task_family,
                "task_ids": [],
                "splits": [],
                "classifications": [],
                "repair_eligible_count": 0,
                "control_count": 0,
            },
        )
        entry["task_ids"].append(t.task_id)
        if t.dataset_split.value not in entry["splits"]:
            entry["splits"].append(t.dataset_split.value)
        if t.scenario_classification.value not in entry["classifications"]:
            entry["classifications"].append(t.scenario_classification.value)
        if t.is_repair_eligible:
            entry["repair_eligible_count"] += 1
        if t.is_negative_control:
            entry["control_count"] += 1
    return dict(sorted(families.items()))


def inspect_public_task(task_id: str) -> dict[str, Any]:
    """Return ONLY safe agent/public metadata for a benchmark task (zero protected info)."""
    t = get_benchmark_task(task_id)
    sc = resolve_scenario_spec(t.task_id)
    return {
        "task_id": t.task_id,
        "task_version": t.task_version,
        "title": t.title,
        "mechanism_summary": t.mechanism_summary,
        "task_family": t.task_family,
        "difficulty_label": t.difficulty_label,
        "dataset_split": t.dataset_split.value,
        "scenario_classification": t.scenario_classification.value,
        "is_repair_eligible": t.is_repair_eligible,
        "is_negative_control": t.is_negative_control,
        "authorized_production_paths": list(t.authorized_production_paths),
        "revisions": {
            "base": t.base_revision,
            "branch_x": t.branch_x_revision,
            "branch_y": t.branch_y_revision,
            "merged": t.merged_revision,
        },
        "visible_feature_requirements": list(t.visible_feature_requirements),
        "development_check_identity": list(t.development_check_identity),
        "development_workload_identity": t.development_workload_identity,
        "development_workload_metric": sc.dev_workload.metric_type.value,
        "development_resource_budget": t.development_resource_budget,
        "measurement_convention": t.measurement_convention,
        "execution_adapter": t.execution_adapter,
        "supported_execution_backends": ["hardened-docker"],
        "protected_final_spec_identity": t.protected_final_spec_identity,
        "protected_final_workload_identity": t.protected_final_workload_identity,
        "protected_final_resource_budget_identity": t.protected_final_resource_budget_identity,
        "known_limitations": list(t.known_limitations),
        "author_exposure_note": t.author_exposure_note,
    }


def list_all_extra_bundles() -> tuple[ExtraBenchmarkTaskBundle, ...]:
    """Expose internal extra bundles cleanly for host validation only."""
    return list_extra_bundles()


def serialize_task_spec(task: BenchmarkTaskSpec) -> dict[str, Any]:
    return dict(serialize_value(task))
