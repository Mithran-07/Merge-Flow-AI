"""Comparable benchmark workload definitions and controlled candidate lookup (§34-35, §67)."""

from __future__ import annotations

import hashlib
import json

from mergeflow.performance.models import BenchmarkWorkloadSpec
from mergeflow.pilot.scenarios import get_scenario

DEFAULT_CONTROLLED_PAIRS: dict[str, tuple[str, str]] = {
    "MF-001": ("MF-001-C1", "MF-001-C5"),
    "MF-002": ("MF-002-C1", "MF-002-C5"),
    "MF-003": ("MF-003-C1", "MF-003-C5"),
}


def get_benchmark_spec(
    scenario_id: str,
    *,
    warmup_pairs: int = 5,
    repetitions: int = 30,
    min_valid_pairs: int = 20,
    seed: int = 4204,
    tolerance_ratio: float = 0.10,
    bootstrap_resamples: int = 5000,
) -> BenchmarkWorkloadSpec:
    """Build explicit BenchmarkWorkloadSpec for a supported controlled scenario."""
    spec = get_scenario(scenario_id)
    meta_by_id = {
        "MF-001": {
            "dataset_id": "mf001_seed_12_products",
            "dataset_size": "12 products across 3 categories (electronics, books, home)",
            "required_operations": (
                "8 pre-bulk get_price reads",
                "apply_bulk_adjustment(electronics, 200)",
                "2 rounds x 12 get_price reads preserving consistency & unrelated hits",
            ),
            "expected_semantics": (
                "Immediate price visibility on updated category; cache hits kept elsewhere."
            ),
            "initialization_rules": (
                "Fresh container + fresh host :memory: SQLite DB + init_schema + 12 seeded rows."
            ),
            "cache_state": "Pre-warmed with products 1..12 before entering measured phase.",
            "warmup_procedure": (
                "5 unmeasured reference/candidate warmup pairs + internal 12-item warmup."
            ),
        },
        "MF-002": {
            "dataset_id": "mf002_seed_8_orders_6_items",
            "dataset_size": "8 orders (priority 1..5), 6 order items (3 zero-item orders)",
            "required_operations": (
                "list_orders_page(page=1, page_size=4)",
                "list_orders_page(page=2, page_size=4)",
            ),
            "expected_semantics": (
                "Pages ordered by priority DESC, id ASC keeping all items and zero-item orders."
            ),
            "initialization_rules": (
                "Fresh container + host :memory: SQLite DB + init_schema + 8 orders/6 items."
            ),
            "cache_state": "Stateless per query connection (no app read cache).",
            "warmup_procedure": "5 unmeasured reference/candidate warmup pairs.",
        },
        "MF-003": {
            "dataset_id": "mf003_seed_10_catalog_12_links",
            "dataset_size": "10 catalog products (1 out-of-stock) + 12 related_items edges",
            "required_operations": (
                "search_products(categories=['audio','tech'], min_rating=4.0, in_stock_only=True)",
            ),
            "expected_semantics": (
                "Rating/stock filter applied to products and attached recommendations; "
                "order preserved."
            ),
            "initialization_rules": (
                "Fresh container + host :memory: SQLite DB + init_schema + 10 catalog/12 edges."
            ),
            "cache_state": "Stateless per search invocation.",
            "warmup_procedure": "5 unmeasured reference/candidate warmup pairs.",
        },
    }
    info = meta_by_id.get(
        spec.scenario_id,
        {
            "dataset_id": f"{spec.scenario_id.lower()}_default",
            "dataset_size": "Synthetic controlled scenario fixture",
            "required_operations": (spec.dev_workload.description,),
            "expected_semantics": spec.mechanism_summary,
            "initialization_rules": (
                "Fresh container + fresh host :memory: SQLite DB per execution."
            ),
            "cache_state": "Scenario default.",
            "warmup_procedure": f"{warmup_pairs} unmeasured reference/candidate warmup pairs.",
        },
    )
    wl_hash = hashlib.sha256(
        json.dumps(
            {
                "scenario_id": spec.scenario_id,
                "workload_id": spec.dev_workload.workload_id,
                **info,
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    return BenchmarkWorkloadSpec(
        scenario_id=spec.scenario_id,
        workload_id=spec.dev_workload.workload_id,
        workload_hash=wl_hash,
        dataset_id=str(info["dataset_id"]),
        dataset_size=str(info["dataset_size"]),
        required_operations=tuple(info["required_operations"]),
        expected_semantics=str(info["expected_semantics"]),
        initialization_rules=str(info["initialization_rules"]),
        cache_state=str(info["cache_state"]),
        warmup_procedure=str(info["warmup_procedure"]),
        measured_boundaries=(
            "Includes IPC + host SQLiteResourceBroker measured phase across fresh session; "
            "excludes container spawn, schema/seed setup, cache warmup, and teardown."
        ),
        warmup_pairs=warmup_pairs,
        repetitions=repetitions,
        min_valid_pairs=min_valid_pairs,
        seed=seed,
        tolerance_ratio=tolerance_ratio,
        bootstrap_resamples=bootstrap_resamples,
        note=(
            "Small synthetic SQLite workload (~ms) measured over Docker IPC on Apple silicon; "
            "interpret latency ratios alongside IPC overhead rather than production TPS."
        ),
    )
