"""CP1 research integrity self-review, CP2 reference evaluation, ablation, and evidence."""

from __future__ import annotations

import csv
import hashlib
import json
import random
import shutil
import tempfile
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from mergeflow.intelligence.engine import ChangeIntelligenceEngine, EngineRunResult
from mergeflow.intelligence.models import AblationLevel, ResolutionStatus
from mergeflow.intelligence.ranking import RANKING_FORMULA_EXPRESSION, RANKING_FORMULA_VERSION
from mergeflow.intelligence.resource_analyzer import SUPPORTED_SQL_SUBSET
from mergeflow.models import (
    CandidatePatch,
    CandidateStaticMetadata,
    FixtureRepoInfo,
    RunOutcome,
    serialize_value,
)
from mergeflow.pilot.protocol import PRIMARY_BUDGET, build_protocol_manifest
from mergeflow.pilot.scenarios import get_scenario, list_scenarios
from mergeflow.repository.workspace import RepositoryManager, SyntheticRepoBuilder
from mergeflow.search.base import PolicyEnvironment
from mergeflow.search.baselines import StrongSequentialPolicy
from mergeflow.search.joint import JointFeedbackPolicy
from mergeflow.verification.gate import CandidateEvaluator, run_independent_final_evaluation

ANALYSIS_PROTOCOL_VERSION = "cp2-intel-v1.0.0"


@dataclass(frozen=True)
class ReferenceAnnotation:
    """Development-stage static analysis reference annotation (never fed to analyzer)."""

    fixture_id: str
    fixture_kind: str
    provenance_note: str
    relevant_pairs: frozenset[tuple[str, str]]
    expected_resources: frozenset[str]
    expected_unresolved_min: int = 0
    is_negative_control: bool = False
    runtime_combined_failure_expected: bool | None = None


@dataclass(frozen=True)
class SupplementaryFixture:
    """Small unit/component Git analysis fixture (distinct from MergeFlow-Bench scenarios)."""

    fixture_id: str
    title: str
    base_files: dict[str, str]
    branch_x_files: dict[str, str]
    branch_y_files: dict[str, str]
    annotation: ReferenceAnnotation


# Frozen development-stage annotations for existing CP1 scenarios (kept OUTSIDE engine inputs).
# Note: MF-001..006 were created in CP1 prior to CP2; they are development-stage references,
# NOT independent held-out evaluation suites.
CP1_REFERENCE_ANNOTATIONS: dict[str, ReferenceAnnotation] = {
    "MF-001": ReferenceAnnotation(
        fixture_id="MF-001",
        fixture_kind="cp1_development_scenario",
        provenance_note=(
            "CP2 dev annotation of frozen CP1 MF-001 source revisions (cache + products)."
        ),
        relevant_pairs=frozenset(
            {
                (
                    "app.store.ProductStore.get_price",
                    "app.store.ProductStore.apply_bulk_adjustment",
                ),
            }
        ),
        expected_resources=frozenset(
            {
                "sql_table:products",
                "state:app.store.ProductStore._price_cache",
            }
        ),
        runtime_combined_failure_expected=True,
    ),
    "MF-002": ReferenceAnnotation(
        fixture_id="MF-002",
        fixture_kind="cp1_development_scenario",
        provenance_note="CP2 dev annotation of frozen CP1 MF-002 (list_orders_page pipeline).",
        relevant_pairs=frozenset(
            {
                (
                    "app.orders.OrdersService._fetch_page",
                    "app.orders.OrdersService._attach_items",
                ),
            }
        ),
        expected_resources=frozenset({"sql_table:orders", "sql_table:order_items"}),
        runtime_combined_failure_expected=True,
    ),
    "MF-003": ReferenceAnnotation(
        fixture_id="MF-003",
        fixture_kind="cp1_development_scenario",
        provenance_note=(
            "CP2 dev annotation of frozen CP1 MF-003 (catalog + search_products pipeline)."
        ),
        relevant_pairs=frozenset(
            {
                (
                    "app.catalog.CatalogService._query_products",
                    "app.catalog.CatalogService._attach_recommendations",
                ),
            }
        ),
        expected_resources=frozenset({"sql_table:catalog", "sql_table:related_items"}),
        runtime_combined_failure_expected=True,
    ),
    "MF-004": ReferenceAnnotation(
        fixture_id="MF-004",
        fixture_kind="cp1_development_control",
        provenance_note="CP2 dev annotation of clean control MF-004 (disjoint users vs audit_log).",
        relevant_pairs=frozenset(),
        expected_resources=frozenset({"sql_table:users", "sql_table:audit_log"}),
        is_negative_control=True,
        runtime_combined_failure_expected=False,
    ),
    "MF-005": ReferenceAnnotation(
        fixture_id="MF-005",
        fixture_kind="cp1_development_control",
        provenance_note=(
            "CP2 dev annotation of single-branch control MF-005: static read-read overlap on "
            "sql_table:stock exists, while runtime confirms single-branch X defect."
        ),
        relevant_pairs=frozenset(
            {
                (
                    "app.inventory.InventoryService.available_qty",
                    "app.inventory.InventoryService.list_warehouses",
                ),
            }
        ),
        expected_resources=frozenset({"sql_table:stock"}),
        is_negative_control=False,
        runtime_combined_failure_expected=False,
    ),
    "MF-006": ReferenceAnnotation(
        fixture_id="MF-006",
        fixture_kind="cp1_development_control",
        provenance_note=(
            "CP2 dev annotation of MF-006: _compute_discount_amount flows into _add_tax via "
            "calculate_total; _get_tax_rate_pct is independent on tax_rates."
        ),
        relevant_pairs=frozenset(
            {
                (
                    "app.checkout.CheckoutService._compute_discount_amount",
                    "app.checkout.CheckoutService._add_tax",
                ),
            }
        ),
        expected_resources=frozenset({"sql_table:discounts", "sql_table:tax_rates"}),
        runtime_combined_failure_expected=True,
    ),
}


def build_supplementary_fixtures() -> tuple[SupplementaryFixture, ...]:
    """Build 6 frozen supplementary unit/component static-analysis fixtures."""
    sa001_writer_b = '''"""Stock writer module."""
import sqlite3

def adjust_stock(conn: sqlite3.Connection, sku: str, delta: int) -> None:
    pass
'''
    sa001_writer_x = '''"""Stock writer module."""
import sqlite3

def adjust_stock(conn: sqlite3.Connection, sku: str, delta: int) -> None:
    conn.execute("UPDATE warehouse_stock SET qty = qty + ? WHERE sku = ?", (delta, sku))
    conn.commit()
'''
    sa001_reader_b = '''"""Stock reporter module."""
import sqlite3

def stock_report(conn: sqlite3.Connection) -> list[tuple[str, int]]:
    return []
'''
    sa001_reader_y = '''"""Stock reporter module."""
import sqlite3

def stock_report(conn: sqlite3.Connection) -> list[tuple[str, int]]:
    return conn.execute("SELECT sku, qty FROM warehouse_stock ORDER BY sku").fetchall()
'''

    sa002_alpha_b = '''"""Alpha service."""
class AlphaService:
    def __init__(self) -> None:
        self._cache: dict[str, int] = {}

    def put_alpha(self, key: str, value: int) -> None:
        self._cache[key] = value
'''
    sa002_alpha_x = '''"""Alpha service."""
class AlphaService:
    def __init__(self) -> None:
        self._cache: dict[str, int] = {}

    def put_alpha(self, key: str, value: int) -> None:
        self._cache[key] = value * 2
'''
    sa002_beta_b = '''"""Beta service."""
class BetaService:
    def __init__(self) -> None:
        self._cache: dict[str, str] = {}

    def put_beta(self, key: str, value: str) -> None:
        self._cache[key] = value
'''
    sa002_beta_y = '''"""Beta service."""
class BetaService:
    def __init__(self) -> None:
        self._cache: dict[str, str] = {}

    def put_beta(self, key: str, value: str) -> None:
        self._cache[key] = value.upper()
'''

    sa003_fees_b = '''"""Tax fee helpers."""
def compute_surcharge(amount: int) -> int:
    return amount // 10
'''
    sa003_fees_x = '''"""Tax fee helpers."""
def compute_surcharge(amount: int) -> int:
    return (amount * 15) // 100
'''
    sa003_inv_b = '''"""Invoice builder."""
from pricing.fees import compute_surcharge as calc_fee

def build_invoice(subtotal: int) -> int:
    return subtotal
'''
    sa003_inv_y = '''"""Invoice builder."""
from pricing.fees import compute_surcharge as calc_fee

def build_invoice(subtotal: int) -> int:
    return subtotal + calc_fee(subtotal)
'''

    sa004_rules_b = '''"""Order validation rules."""
def validate_order(qty: int) -> bool:
    return qty > 0
'''
    sa004_rules_x = '''"""Order validation rules."""
def validate_order(qty: int) -> tuple[bool, str]:
    return (qty > 0, "ok" if qty > 0 else "bad")
'''
    sa004_api_b = '''"""API handler."""
from core.rules import validate_order

def submit_order(qty: int) -> str:
    if validate_order(qty):
        return "accepted"
    return "rejected"
'''
    sa004_api_y = '''"""API handler."""
from core.rules import validate_order

def submit_order(qty: int) -> dict[str, object]:
    ok = validate_order(qty)
    return {"accepted": ok, "qty": qty}
'''

    sa005_dyn_b = '''"""Dynamic query and plugin dispatcher."""
import sqlite3

def run_dynamic_query(conn: sqlite3.Connection, table_name: str) -> list[tuple[object, ...]]:
    return []

def dispatch_hook(plugin: object, hook_name: str) -> object:
    return None
'''
    sa005_dyn_x = '''"""Dynamic query and plugin dispatcher."""
import sqlite3

def run_dynamic_query(conn: sqlite3.Connection, table_name: str) -> list[tuple[object, ...]]:
    return conn.execute(f"SELECT id FROM {table_name}").fetchall()

def dispatch_hook(plugin: object, hook_name: str) -> object:
    return None
'''
    sa005_dyn_y = '''"""Dynamic query and plugin dispatcher."""
import sqlite3

def run_dynamic_query(conn: sqlite3.Connection, table_name: str) -> list[tuple[object, ...]]:
    return []

def dispatch_hook(plugin: object, hook_name: str) -> object:
    return getattr(plugin, hook_name)()
'''

    sa006_auth_b = '''"""Token formatting."""
def format_token(raw: str) -> str:
    return raw.strip()
'''
    sa006_auth_x = '''"""Token formatting."""
def format_token(raw: str) -> str:
    return f"tok_{raw.strip()}"
'''
    sa006_met_b = '''"""CSV header builder."""
def build_csv_header(cols: list[str]) -> str:
    return ",".join(cols)
'''
    sa006_met_y = '''"""CSV header builder."""
def build_csv_header(cols: list[str]) -> str:
    return ";".join(cols)
'''

    return (
        SupplementaryFixture(
            fixture_id="SA-001",
            title="Cross-File Shared SQL Resource",
            base_files={
                "db_writer/updater.py": sa001_writer_b,
                "db_reader/reporter.py": sa001_reader_b,
            },
            branch_x_files={
                "db_writer/updater.py": sa001_writer_x,
                "db_reader/reporter.py": sa001_reader_b,
            },
            branch_y_files={
                "db_writer/updater.py": sa001_writer_b,
                "db_reader/reporter.py": sa001_reader_y,
            },
            annotation=ReferenceAnnotation(
                fixture_id="SA-001",
                fixture_kind="supplementary_unit_fixture",
                provenance_note=(
                    "Frozen CP2 unit fixture: distinct files writing/reading warehouse_stock."
                ),
                relevant_pairs=frozenset(
                    {("db_writer.updater.adjust_stock", "db_reader.reporter.stock_report")}
                ),
                expected_resources=frozenset({"sql_table:warehouse_stock"}),
            ),
        ),
        SupplementaryFixture(
            fixture_id="SA-002",
            title="Identical Attribute Names in Unrelated Classes",
            base_files={"services/alpha.py": sa002_alpha_b, "services/beta.py": sa002_beta_b},
            branch_x_files={"services/alpha.py": sa002_alpha_x, "services/beta.py": sa002_beta_b},
            branch_y_files={"services/alpha.py": sa002_alpha_b, "services/beta.py": sa002_beta_y},
            annotation=ReferenceAnnotation(
                fixture_id="SA-002",
                fixture_kind="supplementary_unit_fixture",
                provenance_note=(
                    "Frozen CP2 negative scoping fixture: self._cache in two separate classes."
                ),
                relevant_pairs=frozenset(),
                expected_resources=frozenset(
                    {
                        "state:services.alpha.AlphaService._cache",
                        "state:services.beta.BetaService._cache",
                    }
                ),
                is_negative_control=True,
            ),
        ),
        SupplementaryFixture(
            fixture_id="SA-003",
            title="Imported and Aliased Function Call",
            base_files={"pricing/fees.py": sa003_fees_b, "billing/invoice.py": sa003_inv_b},
            branch_x_files={"pricing/fees.py": sa003_fees_x, "billing/invoice.py": sa003_inv_b},
            branch_y_files={"pricing/fees.py": sa003_fees_b, "billing/invoice.py": sa003_inv_y},
            annotation=ReferenceAnnotation(
                fixture_id="SA-003",
                fixture_kind="supplementary_unit_fixture",
                provenance_note=(
                    "Frozen CP2 unit fixture: aliased import compute_surcharge as calc_fee."
                ),
                relevant_pairs=frozenset(
                    {("pricing.fees.compute_surcharge", "billing.invoice.build_invoice")}
                ),
                expected_resources=frozenset(),
            ),
        ),
        SupplementaryFixture(
            fixture_id="SA-004",
            title="Direct Cross-File Caller-Callee Change",
            base_files={"core/rules.py": sa004_rules_b, "api/handler.py": sa004_api_b},
            branch_x_files={"core/rules.py": sa004_rules_x, "api/handler.py": sa004_api_b},
            branch_y_files={"core/rules.py": sa004_rules_b, "api/handler.py": sa004_api_y},
            annotation=ReferenceAnnotation(
                fixture_id="SA-004",
                fixture_kind="supplementary_unit_fixture",
                provenance_note=(
                    "Frozen CP2 unit fixture: validate_order signature change + submit_order."
                ),
                relevant_pairs=frozenset(
                    {("core.rules.validate_order", "api.handler.submit_order")}
                ),
                expected_resources=frozenset(),
            ),
        ),
        SupplementaryFixture(
            fixture_id="SA-005",
            title="Dynamic SQL and Dynamic Dispatch Diagnostics",
            base_files={"dyn/executor.py": sa005_dyn_b},
            branch_x_files={"dyn/executor.py": sa005_dyn_x},
            branch_y_files={"dyn/executor.py": sa005_dyn_y},
            annotation=ReferenceAnnotation(
                fixture_id="SA-005",
                fixture_kind="supplementary_unit_fixture",
                provenance_note=(
                    "Frozen CP2 ambiguous/unresolved fixture: dynamic SQL table & getattr."
                ),
                relevant_pairs=frozenset(),
                expected_resources=frozenset(),
                expected_unresolved_min=2,
                is_negative_control=True,
            ),
        ),
        SupplementaryFixture(
            fixture_id="SA-006",
            title="Deliberately Unrelated Separate-File Changes",
            base_files={"auth/tokens.py": sa006_auth_b, "metrics/export.py": sa006_met_b},
            branch_x_files={"auth/tokens.py": sa006_auth_x, "metrics/export.py": sa006_met_b},
            branch_y_files={"auth/tokens.py": sa006_auth_b, "metrics/export.py": sa006_met_y},
            annotation=ReferenceAnnotation(
                fixture_id="SA-006",
                fixture_kind="supplementary_unit_fixture",
                provenance_note=(
                    "Frozen CP2 negative control: zero overlap across independent modules."
                ),
                relevant_pairs=frozenset(),
                expected_resources=frozenset(),
                is_negative_control=True,
            ),
        ),
    )


def run_cp1_integrity_self_review(
    *,
    seeds: tuple[int, ...] = tuple(range(101, 111)),
) -> dict[str, Any]:
    """Run bounded CP1 research integrity self-review & supplementary seeded ablations.

    Does not alter frozen CP1 protocol or historical CP1 evidence files.
    """
    scenarios = list_scenarios()
    applicable_ids = ["MF-001", "MF-002", "MF-003", "MF-006"]
    static_fields = [f.name for f in fields(CandidateStaticMetadata)]
    forbidden_field_names = [
        f
        for f in static_fields
        if any(tok in f for tok in ("outcome", "cost", "expected", "final", "label", "feasible"))
    ]

    ref_edges_summary: list[dict[str, Any]] = []
    for sc in scenarios:
        edges = [
            f"{c.metadata.candidate_id}->{c.metadata.refines_candidate_id}"
            for c in sc.candidates
            if c.metadata.refines_candidate_id
        ]
        rels = {
            c.metadata.candidate_id: list(c.metadata.related_candidate_ids)
            for c in sc.candidates
            if c.metadata.related_candidate_ids
        }
        if sc.candidates:
            ref_edges_summary.append(
                {
                    "scenario_id": sc.scenario_id,
                    "candidate_count": len(sc.candidates),
                    "refines_edges": edges,
                    "related_links": rels,
                }
            )

    def _run_pair_variant(
        scenario_id: str,
        candidates: list[CandidatePatch],
        *,
        repo_manager: RepositoryManager,
        repo_info: FixtureRepoInfo,
    ) -> dict[str, Any]:
        sc = get_scenario(scenario_id)
        evaluator = CandidateEvaluator(repo_manager=repo_manager, repo_info=repo_info, scenario=sc)
        cand_map = {c.metadata.candidate_id: c for c in candidates}

        seq_env = PolicyEnvironment(
            scenario_id=sc.scenario_id,
            candidates=candidates,
            evaluator=evaluator,
            query_budget=sc.dev_query_budget,
            budget=PRIMARY_BUDGET,
        )
        jnt_env = PolicyEnvironment(
            scenario_id=sc.scenario_id,
            candidates=candidates,
            evaluator=evaluator,
            query_budget=sc.dev_query_budget,
            budget=PRIMARY_BUDGET,
        )
        seq_res = StrongSequentialPolicy().run(seq_env, applicable_task=True)
        jnt_res = JointFeedbackPolicy().run(jnt_env, applicable_task=True)

        seq_fin = (
            run_independent_final_evaluation(
                repo_manager=repo_manager,
                repo_info=repo_info,
                scenario=sc,
                candidate=cand_map[seq_res.selected_candidate_id],
            ).outcome
            == RunOutcome.VERIFIED_FOR_SCOPE
            if seq_res.selected_candidate_id
            else False
        )
        jnt_fin = (
            run_independent_final_evaluation(
                repo_manager=repo_manager,
                repo_info=repo_info,
                scenario=sc,
                candidate=cand_map[jnt_res.selected_candidate_id],
            ).outcome
            == RunOutcome.VERIFIED_FOR_SCOPE
            if jnt_res.selected_candidate_id
            else False
        )
        return {
            "sequential_verified": seq_fin,
            "sequential_selected": seq_res.selected_candidate_id,
            "sequential_units": seq_res.budget_usage.total_units_charged,
            "joint_verified": jnt_fin,
            "joint_selected": jnt_res.selected_candidate_id,
            "joint_units": jnt_res.budget_usage.total_units_charged,
        }

    def _strip_candidates(
        cands: list[CandidatePatch], *, anonymize_family: bool
    ) -> list[CandidatePatch]:
        out: list[CandidatePatch] = []
        for idx, c in enumerate(cands):
            m = c.metadata
            fam = f"anon_family_{idx}" if anonymize_family else m.strategy_family
            out.append(
                CandidatePatch(
                    metadata=CandidateStaticMetadata(
                        candidate_id=m.candidate_id,
                        scenario_id=m.scenario_id,
                        starting_revision=m.starting_revision,
                        strategy_family=fam,
                        operation_kind=m.operation_kind,
                        hypothesis=m.hypothesis,
                        modified_files=m.modified_files,
                        patch_hash=m.patch_hash,
                        refines_candidate_id=None,
                        related_candidate_ids=(),
                    ),
                    patch_diff=c.patch_diff,
                )
            )
        return out

    order_perm_rows: list[dict[str, Any]] = []
    strip_links_frozen_rows: dict[str, Any] = {}
    strip_all_frozen_rows: dict[str, Any] = {}
    strip_links_seeded_seq = 0
    strip_links_seeded_jnt = 0
    strip_all_seeded_seq = 0
    strip_all_seeded_jnt = 0

    tmp_root = Path(tempfile.mkdtemp(prefix="mergeflow_cp1_review_"))
    try:
        builder = SyntheticRepoBuilder()
        repos: dict[str, tuple[RepositoryManager, FixtureRepoInfo]] = {}
        for sid in applicable_ids:
            sc = get_scenario(sid)
            rdir = tmp_root / sid
            rinfo = builder.build_fixture_repo(
                scenario_id=sid,
                repo_dir=rdir,
                base_files=sc.base_files,
                branch_x_files=sc.branch_x_files,
                branch_y_files=sc.branch_y_files,
            )
            repos[sid] = (RepositoryManager(rdir), rinfo)

        # Frozen-order refinement ablations
        for sid in applicable_ids:
            sc = get_scenario(sid)
            mgr, rinfo = repos[sid]
            orig = list(sc.candidates)
            strip_links_frozen_rows[sid] = _run_pair_variant(
                sid,
                _strip_candidates(orig, anonymize_family=False),
                repo_manager=mgr,
                repo_info=rinfo,
            )
            strip_all_frozen_rows[sid] = _run_pair_variant(
                sid,
                _strip_candidates(orig, anonymize_family=True),
                repo_manager=mgr,
                repo_info=rinfo,
            )

        # Seeded permutations across original + ablated metadata
        seq_order_wins = 0
        jnt_order_wins = 0
        total_trials = len(seeds) * len(applicable_ids)
        for seed in seeds:
            rng = random.Random(seed)
            seed_seq_verified = 0
            seed_jnt_verified = 0
            per_sc: dict[str, Any] = {}
            for sid in applicable_ids:
                sc = get_scenario(sid)
                mgr, rinfo = repos[sid]
                perm = list(sc.candidates)
                rng.shuffle(perm)

                res_orig = _run_pair_variant(sid, perm, repo_manager=mgr, repo_info=rinfo)
                per_sc[sid] = res_orig
                if res_orig["sequential_verified"]:
                    seed_seq_verified += 1
                    seq_order_wins += 1
                if res_orig["joint_verified"]:
                    seed_jnt_verified += 1
                    jnt_order_wins += 1

                res_sl = _run_pair_variant(
                    sid,
                    _strip_candidates(perm, anonymize_family=False),
                    repo_manager=mgr,
                    repo_info=rinfo,
                )
                if res_sl["sequential_verified"]:
                    strip_links_seeded_seq += 1
                if res_sl["joint_verified"]:
                    strip_links_seeded_jnt += 1

                res_sa = _run_pair_variant(
                    sid,
                    _strip_candidates(perm, anonymize_family=True),
                    repo_manager=mgr,
                    repo_info=rinfo,
                )
                if res_sa["sequential_verified"]:
                    strip_all_seeded_seq += 1
                if res_sa["joint_verified"]:
                    strip_all_seeded_jnt += 1

            order_perm_rows.append(
                {
                    "seed": seed,
                    "sequential_verified": seed_seq_verified,
                    "joint_verified": seed_jnt_verified,
                    "scenarios": per_sc,
                }
            )
    finally:
        shutil.rmtree(tmp_root, ignore_errors=True)

    manifest = build_protocol_manifest()
    strip_links_frozen_jnt = sum(1 for v in strip_links_frozen_rows.values() if v["joint_verified"])
    strip_links_frozen_seq = sum(
        1 for v in strip_links_frozen_rows.values() if v["sequential_verified"]
    )
    strip_all_frozen_jnt = sum(1 for v in strip_all_frozen_rows.values() if v["joint_verified"])
    strip_all_frozen_seq = sum(
        1 for v in strip_all_frozen_rows.values() if v["sequential_verified"]
    )

    return {
        "review_version": "cp2-bounded-cp1-self-review-v1",
        "supplementary_notice": (
            "Supplementary post-CP1 sensitivity checks only; does NOT alter frozen CP1 protocol "
            "or replace the deferred independent OpenAI Codex audit."
        ),
        "candidate_information_leakage_audit": {
            "static_metadata_fields": static_fields,
            "hidden_outcome_or_cost_fields_present": forbidden_field_names,
            "manual_refinement_and_family_edges": ref_edges_summary,
            "finding": (
                "No expected correctness, query cost, or final outcome fields are exposed to "
                "policies. However, refines_candidate_id (notably C5 -> C2 in MF-001/MF-002/"
                "MF-003) and strategy_family were manually authored on synthetic candidate pools, "
                "creating a structural navigation advantage for JointFeedbackPolicy whenever "
                "Stage-1 C2 fails correctness cleanly."
            ),
        },
        "sequential_baseline_fairness_audit": {
            "shared_policy_environment": True,
            "shared_primary_budget": serialize_value(PRIMARY_BUDGET),
            "shared_final_gate": "run_independent_final_evaluation",
            "structural_asymmetry_finding": (
                "StrongSequentialPolicy receives identical static metadata and budget, can "
                "replace expensive correct candidates, and can explore other families, BUT "
                "Stage 1 only evaluates workloads on functionally correct candidates. Therefore "
                "Stage 2 never prioritizes Tier-4 refines children of a fast-but-incorrect "
                "candidate (C2), contributing directly to CP1's 4/4 vs 1/4 outcome under 4c/8u."
            ),
        },
        "supplementary_robustness_experiments": {
            "seeds": list(seeds),
            "applicable_scenarios": applicable_ids,
            "trials_per_condition": total_trials,
            "experiment_a_candidate_order_permutation": {
                "sequential_verified_total": seq_order_wins,
                "joint_verified_total": jnt_order_wins,
                "sequential_pass_rate": round(seq_order_wins / total_trials, 4),
                "joint_pass_rate": round(jnt_order_wins / total_trials, 4),
                "per_seed": order_perm_rows,
            },
            "experiment_b_refinement_ablation_frozen_order": {
                "strip_refines_and_related": {
                    "sequential_verified": strip_links_frozen_seq,
                    "joint_verified": strip_links_frozen_jnt,
                    "scenarios": strip_links_frozen_rows,
                },
                "strip_links_and_anonymize_family": {
                    "sequential_verified": strip_all_frozen_seq,
                    "joint_verified": strip_all_frozen_jnt,
                    "scenarios": strip_all_frozen_rows,
                },
            },
            "experiment_c_refinement_ablation_across_seeds": {
                "strip_refines_and_related": {
                    "sequential_verified_total": strip_links_seeded_seq,
                    "joint_verified_total": strip_links_seeded_jnt,
                    "sequential_pass_rate": round(strip_links_seeded_seq / total_trials, 4),
                    "joint_pass_rate": round(strip_links_seeded_jnt / total_trials, 4),
                },
                "strip_links_and_anonymize_family": {
                    "sequential_verified_total": strip_all_seeded_seq,
                    "joint_verified_total": strip_all_seeded_jnt,
                    "sequential_pass_rate": round(strip_all_seeded_seq / total_trials, 4),
                    "joint_pass_rate": round(strip_all_seeded_jnt / total_trials, 4),
                },
            },
        },
        "protocol_hash_integrity_audit": {
            "protocol_sha256": manifest["protocol_sha256"],
            "bound_by_hash": [
                "base_files / branch_x_files / branch_y_files source digests",
                "candidate patch_hash + static metadata (family, refines, related, files)",
                "check/workload test_id and protected flags, budgets, instrumentation",
            ],
            "not_bound_by_hash": [
                "Python runner code of dev_checks and final_checks inside scenarios.py",
                "Python runner code of dev_workload and final_workload inside scenarios.py",
                "Python implementations of search policies (baselines.py, joint.py)",
            ],
        },
        "workload_comparability_audit": {
            "MF-001_Q_XY_zero": (
                "Q(XY)=0 in MF-001 occurs because stale cached prices bypass SELECT queries "
                "while failing mf001_bulk_visibility. It is NOT a genuine performance gain."
            ),
            "MF-003_Q_XY_21": (
                "Q(XY)=21 (I(X,Y)=+14) reflects true loop-nested recommendation query "
                "amplification alongside unfiltered out-of-stock recommendation leakage."
            ),
            "rule_preserved": (
                "Functional correctness validity remains strictly separate from raw query cost."
            ),
        },
    }


def _evaluate_fixture_pair_metrics(
    *,
    retrieved_pairs: set[tuple[str, str]],
    relevant_pairs: frozenset[tuple[str, str]],
    ordered_pairs: tuple[tuple[str, str], ...],
    unresolved_count: int,
    context_bytes: int,
    runtime_ms: float,
    has_evidence: bool,
) -> dict[str, Any]:
    tp = len(retrieved_pairs & relevant_pairs)
    fp = len(retrieved_pairs - relevant_pairs)
    retrieved_n = len(retrieved_pairs)
    relevant_n = len(relevant_pairs)

    precision: float | None = round(tp / retrieved_n, 4) if retrieved_n > 0 else None
    recall: float | None = round(tp / relevant_n, 4) if relevant_n > 0 else None
    top1_hit: bool | None = (
        (ordered_pairs[0] in relevant_pairs)
        if (relevant_n > 0 and ordered_pairs)
        else (False if relevant_n > 0 else None)
    )
    top3_hit: bool | None = (
        any(p in relevant_pairs for p in ordered_pairs[:3]) if relevant_n > 0 else None
    )

    return {
        "retrieved_count": retrieved_n,
        "relevant_count": relevant_n,
        "true_positives": tp,
        "irrelevant_count": fp,
        "precision": precision,
        "precision_status": "defined" if precision is not None else "undefined_zero_retrieved",
        "recall": recall,
        "recall_status": "defined" if recall is not None else "undefined_zero_relevant",
        "relevant_coverage": recall,
        "top_1_hit": top1_hit,
        "top_3_hit": top3_hit,
        "unresolved_count": unresolved_count,
        "context_serialized_bytes": context_bytes,
        "runtime_ms": runtime_ms,
        "has_direct_graph_evidence": has_evidence,
    }


def _run_supplementary_fixture(
    fixture: SupplementaryFixture,
    *,
    engine: ChangeIntelligenceEngine,
    ablation_level: AblationLevel,
) -> EngineRunResult:
    tmp_dir = Path(tempfile.mkdtemp(prefix="mergeflow_sup_"))
    try:
        builder = SyntheticRepoBuilder()
        rinfo: FixtureRepoInfo = builder.build_fixture_repo(
            scenario_id="synthetic_unit",
            repo_dir=tmp_dir,
            base_files=fixture.base_files,
            branch_x_files=fixture.branch_x_files,
            branch_y_files=fixture.branch_y_files,
        )
        return engine.analyze_repository(
            repo_dir=tmp_dir,
            base_ref=rinfo.base_sha,
            branch_x_ref=rinfo.branch_x_sha,
            branch_y_ref=rinfo.branch_y_sha,
            combined_ref=rinfo.combined_sha,
            analysis_label=fixture.fixture_id,
            ablation_level=ablation_level,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def run_intelligence_evaluation_suite(
    *,
    reproducibility_runs: int = 2,
) -> dict[str, Any]:
    """Run full CP2 static intelligence, ablation, baseline comparison, and reproducibility."""
    engine = ChangeIntelligenceEngine()
    cp1_ids = [s.scenario_id for s in list_scenarios()]
    supp_fixtures = build_supplementary_fixtures()
    all_annotations: dict[str, ReferenceAnnotation] = dict(CP1_REFERENCE_ANNOTATIONS)
    for sf in supp_fixtures:
        all_annotations[sf.fixture_id] = sf.annotation

    levels = (
        AblationLevel.DIFF_ONLY,
        AblationLevel.DIFF_AST,
        AblationLevel.AST_CALLS_IMPORTS,
        AblationLevel.FULL_GRAPH,
    )

    ablation_rows: dict[str, list[dict[str, Any]]] = {lvl.value: [] for lvl in levels}
    full_runs_cp1: dict[str, EngineRunResult] = {}
    full_runs_supp: dict[str, EngineRunResult] = {}

    for lvl in levels:
        for sid in cp1_ids:
            include_rt = lvl == AblationLevel.FULL_GRAPH
            res = engine.analyze_scenario(sid, include_cp1_runtime=include_rt, ablation_level=lvl)
            if lvl == AblationLevel.FULL_GRAPH:
                full_runs_cp1[sid] = res
            rep = res.report
            ann = all_annotations[sid]
            ordered = tuple((i.branch_x_symbol, i.branch_y_symbol) for i in rep.interactions)
            unresolved_cnt = sum(
                1
                for item in (*rep.imports, *rep.calls, *rep.sql_accesses)
                if item.resolution_status == ResolutionStatus.UNRESOLVED
            )
            has_ev = any(
                bool(i.direct_evidence)
                and bool(i.supporting_edge_ids or ":" in i.shared_resource_or_dependency)
                for i in rep.interactions
            )
            metrics = _evaluate_fixture_pair_metrics(
                retrieved_pairs=set(ordered),
                relevant_pairs=ann.relevant_pairs,
                ordered_pairs=ordered,
                unresolved_count=unresolved_cnt,
                context_bytes=rep.investigation_context.truncation_summary.serialized_bytes,
                runtime_ms=rep.timing_ms.total_ms,
                has_evidence=has_ev,
            )
            ablation_rows[lvl.value].append(
                {
                    "fixture_id": sid,
                    "fixture_kind": ann.fixture_kind,
                    "retrieved_pairs": [list(p) for p in ordered],
                    "top_category": rep.interactions[0].category.value
                    if rep.interactions
                    else None,
                    **metrics,
                }
            )

        for sf in supp_fixtures:
            res = _run_supplementary_fixture(sf, engine=engine, ablation_level=lvl)
            if lvl == AblationLevel.FULL_GRAPH:
                full_runs_supp[sf.fixture_id] = res
            rep = res.report
            ann = sf.annotation
            ordered = tuple((i.branch_x_symbol, i.branch_y_symbol) for i in rep.interactions)
            unresolved_cnt = sum(
                1
                for item in (*rep.imports, *rep.calls, *rep.sql_accesses)
                if item.resolution_status == ResolutionStatus.UNRESOLVED
            )
            has_ev = any(bool(i.direct_evidence) for i in rep.interactions)
            metrics = _evaluate_fixture_pair_metrics(
                retrieved_pairs=set(ordered),
                relevant_pairs=ann.relevant_pairs,
                ordered_pairs=ordered,
                unresolved_count=unresolved_cnt,
                context_bytes=rep.investigation_context.truncation_summary.serialized_bytes,
                runtime_ms=rep.timing_ms.total_ms,
                has_evidence=has_ev,
            )
            ablation_rows[lvl.value].append(
                {
                    "fixture_id": sf.fixture_id,
                    "fixture_kind": ann.fixture_kind,
                    "retrieved_pairs": [list(p) for p in ordered],
                    "top_category": rep.interactions[0].category.value
                    if rep.interactions
                    else None,
                    **metrics,
                }
            )

    def _aggregate_level(
        rows: list[dict[str, Any]], *, kind_filter: str | None = None
    ) -> dict[str, Any]:
        sub = [
            r
            for r in rows
            if kind_filter is None
            or (
                (kind_filter == "cp1" and r["fixture_id"].startswith("MF-"))
                or (kind_filter == "supplementary" and r["fixture_id"].startswith("SA-"))
            )
        ]
        total_tp = sum(r["true_positives"] for r in sub)
        total_ret = sum(r["retrieved_count"] for r in sub)
        total_rel = sum(r["relevant_count"] for r in sub)
        total_irr = sum(r["irrelevant_count"] for r in sub)
        rel_cases = [r for r in sub if r["relevant_count"] > 0]
        top1_hits = sum(1 for r in rel_cases if r["top_1_hit"])
        top3_hits = sum(1 for r in rel_cases if r["top_3_hit"])
        return {
            "fixture_count": len(sub),
            "micro_precision": round(total_tp / total_ret, 4) if total_ret > 0 else None,
            "micro_recall": round(total_tp / total_rel, 4) if total_rel > 0 else None,
            "total_true_positives": total_tp,
            "total_retrieved": total_ret,
            "total_relevant": total_rel,
            "total_irrelevant": total_irr,
            "top_1_hit_rate": round(top1_hits / len(rel_cases), 4) if rel_cases else None,
            "top_3_hit_rate": round(top3_hits / len(rel_cases), 4) if rel_cases else None,
            "mean_context_bytes": round(
                sum(r["context_serialized_bytes"] for r in sub) / max(1, len(sub)), 2
            ),
            "mean_runtime_ms": round(sum(r["runtime_ms"] for r in sub) / max(1, len(sub)), 3),
        }

    ablation_summary = {
        lvl.value: {
            "all_12_fixtures": _aggregate_level(ablation_rows[lvl.value]),
            "cp1_6_scenarios": _aggregate_level(ablation_rows[lvl.value], kind_filter="cp1"),
            "supplementary_6_fixtures": _aggregate_level(
                ablation_rows[lvl.value], kind_filter="supplementary"
            ),
        }
        for lvl in levels
    }

    # Reproducibility check across `reproducibility_runs` on all 6 CP1 scenarios
    run_signatures: list[dict[str, str]] = []
    for _ in range(max(2, reproducibility_runs)):
        per_sc_sig: dict[str, str] = {}
        for sid in cp1_ids:
            res = engine.analyze_scenario(sid, include_cp1_runtime=False)
            sig_payload = {
                "diff_x": serialize_value(res.report.branch_x_diff),
                "diff_y": serialize_value(res.report.branch_y_diff),
                "sym_x": serialize_value(res.report.symbol_changes_x),
                "sym_y": serialize_value(res.report.symbol_changes_y),
                "imports": serialize_value(res.report.imports),
                "calls": serialize_value(res.report.calls),
                "states": serialize_value(res.report.shared_state_accesses),
                "sql": serialize_value(res.report.sql_accesses),
                "cache": serialize_value(res.report.cache_accesses),
                "graph": res.graph.to_dict(),
                "interactions": serialize_value(res.report.interactions),
                "context": serialize_value(res.report.investigation_context),
            }
            canonical = json.dumps(sig_payload, sort_keys=True, separators=(",", ":"))
            per_sc_sig[sid] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        run_signatures.append(per_sc_sig)

    reproducible = all(sig == run_signatures[0] for sig in run_signatures[1:])
    repro_report = {
        "reproducibility_version": "cp2-reproducibility-v1",
        "runs_executed": len(run_signatures),
        "excluded_volatile_fields": [
            "timing_ms",
            "temp_repo_dir",
            "git_commit_shas_identical_via_synthetic_date",
        ],
        "deterministic_match": reproducible,
        "per_run_scenario_sha256": run_signatures,
    }

    return {
        "cp1_ids": cp1_ids,
        "supp_fixtures": supp_fixtures,
        "annotations": all_annotations,
        "full_runs_cp1": full_runs_cp1,
        "full_runs_supp": full_runs_supp,
        "ablation_rows": ablation_rows,
        "ablation_summary": ablation_summary,
        "reproducibility": repro_report,
    }


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(serialize_value(payload), indent=2) + "\n", encoding="utf-8")


def write_cp2_evidence(
    output_dir: Path,
    *,
    reproducibility_runs: int = 2,
    include_cp1_self_review: bool = True,
) -> dict[str, Any]:
    """Execute full CP2 suite and write required JSON/CSV evidence under ``output_dir``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir = output_dir / "results"
    graphs_dir = output_dir / "graphs"
    contexts_dir = output_dir / "contexts"
    results_dir.mkdir(parents=True, exist_ok=True)
    graphs_dir.mkdir(parents=True, exist_ok=True)
    contexts_dir.mkdir(parents=True, exist_ok=True)

    suite = run_intelligence_evaluation_suite(reproducibility_runs=reproducibility_runs)
    cp1_ids: list[str] = suite["cp1_ids"]
    full_cp1: dict[str, EngineRunResult] = suite["full_runs_cp1"]
    full_supp: dict[str, EngineRunResult] = suite["full_runs_supp"]

    protocol_payload = {
        "protocol_version": ANALYSIS_PROTOCOL_VERSION,
        "ranking_formula_version": RANKING_FORMULA_VERSION,
        "ranking_formula_expression": RANKING_FORMULA_EXPRESSION,
        "max_graph_traversal_hops": 4,
        "max_interaction_candidates": 24,
        "max_file_bytes": 512 * 1024,
        "supported_sql_subset": list(SUPPORTED_SQL_SUBSET),
        "ablation_levels": [lvl.value for lvl in AblationLevel],
        "reference_annotations": {
            k: {
                "fixture_id": v.fixture_id,
                "fixture_kind": v.fixture_kind,
                "provenance_note": v.provenance_note,
                "relevant_pairs": [list(p) for p in sorted(v.relevant_pairs)],
                "expected_resources": sorted(v.expected_resources),
                "expected_unresolved_min": v.expected_unresolved_min,
                "is_negative_control": v.is_negative_control,
                "runtime_combined_failure_expected": v.runtime_combined_failure_expected,
            }
            for k, v in sorted(suite["annotations"].items())
        },
        "limitation_notice": (
            "MF-001..MF-006 reference annotations are development-stage references derived from "
            "CP1 fixtures. SA-001..SA-006 are unit/component static fixtures, not additional "
            "MergeFlow-Bench integration scenarios."
        ),
    }
    _write_json(output_dir / "analysis_protocol.json", protocol_payload)

    if include_cp1_self_review:
        robustness = run_cp1_integrity_self_review()
        _write_json(results_dir / "cp1_robustness.json", robustness)

    all_full_runs = list(full_cp1.items()) + list(full_supp.items())

    diff_rows = [
        {
            "fixture_id": fid,
            "branch_x_diff": serialize_value(res.report.branch_x_diff),
            "branch_y_diff": serialize_value(res.report.branch_y_diff),
            "git_diff_ms": res.report.timing_ms.git_diff_ms,
        }
        for fid, res in all_full_runs
    ]
    _write_json(results_dir / "diff_analysis.json", diff_rows)

    sym_rows = [
        {
            "fixture_id": fid,
            "symbol_changes_x": serialize_value(res.report.symbol_changes_x),
            "symbol_changes_y": serialize_value(res.report.symbol_changes_y),
            "ast_symbol_ms": res.report.timing_ms.ast_symbol_ms,
        }
        for fid, res in all_full_runs
    ]
    _write_json(results_dir / "symbol_analysis.json", sym_rows)

    dep_rows = [
        {
            "fixture_id": fid,
            "imports": serialize_value(res.report.imports),
            "calls": serialize_value(res.report.calls),
            "shared_state_accesses": serialize_value(res.report.shared_state_accesses),
            "diagnostics": serialize_value(res.report.diagnostics),
        }
        for fid, res in all_full_runs
    ]
    _write_json(results_dir / "dependency_analysis.json", dep_rows)

    res_rows = [
        {
            "fixture_id": fid,
            "sql_accesses": serialize_value(res.report.sql_accesses),
            "cache_accesses": serialize_value(res.report.cache_accesses),
        }
        for fid, res in all_full_runs
    ]
    _write_json(results_dir / "resource_analysis.json", res_rows)

    rank_rows = [
        {
            "fixture_id": fid,
            "traversal_truncated": res.report.traversal_truncated,
            "interactions": serialize_value(res.report.interactions),
            "cp1_runtime_reconciliation": res.report.cp1_runtime_reconciliation,
            "timing_ms": serialize_value(res.report.timing_ms),
        }
        for fid, res in all_full_runs
    ]
    _write_json(results_dir / "interaction_rankings.json", rank_rows)

    diff_only_summary = suite["ablation_summary"][AblationLevel.DIFF_ONLY.value]
    full_graph_summary = suite["ablation_summary"][AblationLevel.FULL_GRAPH.value]
    eval_payload = {
        "evaluation_version": "cp2-intelligence-evaluation-v1",
        "diff_only_vs_full_graph": {
            "diff_only": diff_only_summary,
            "full_graph": full_graph_summary,
        },
        "diff_only_per_fixture": suite["ablation_rows"][AblationLevel.DIFF_ONLY.value],
        "full_graph_per_fixture": suite["ablation_rows"][AblationLevel.FULL_GRAPH.value],
        "graph_and_context_sizes": {
            fid: {
                "nodes": res.report.graph_summary["node_count"],
                "edges": res.report.graph_summary["edge_count"],
                "removed_in_branch_edges": res.report.graph_summary["removed_in_branch_edge_count"],
                "graph_json_bytes": len(json.dumps(res.graph.to_dict(), indent=2).encode("utf-8")),
                "context_json_bytes": (
                    res.report.investigation_context.truncation_summary.serialized_bytes
                ),
                "context_truncated": res.report.investigation_context.truncation_summary.truncated,
                "timing_ms": serialize_value(res.report.timing_ms),
            }
            for fid, res in all_full_runs
        },
    }
    _write_json(results_dir / "intelligence_evaluation.json", eval_payload)

    ablation_payload = {
        "ablation_version": "cp2-graph-ablation-v1",
        "summary": suite["ablation_summary"],
        "per_level_fixtures": suite["ablation_rows"],
    }
    _write_json(results_dir / "graph_ablation.json", ablation_payload)
    _write_json(results_dir / "reproducibility.json", suite["reproducibility"])

    for sid in cp1_ids:
        res = full_cp1[sid]
        _write_json(graphs_dir / f"{sid}.json", res.graph.to_dict())
        _write_json(contexts_dir / f"{sid}.json", res.report.investigation_context)

    csv_path = results_dir / "summary.csv"
    fieldnames = [
        "fixture_id",
        "fixture_kind",
        "ablation_level",
        "retrieved_count",
        "relevant_count",
        "true_positives",
        "irrelevant_count",
        "precision",
        "recall",
        "top_1_hit",
        "top_3_hit",
        "unresolved_count",
        "context_serialized_bytes",
        "runtime_ms",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for lvl_name, rows in suite["ablation_rows"].items():
            for r in rows:
                writer.writerow(
                    {
                        "fixture_id": r["fixture_id"],
                        "fixture_kind": r["fixture_kind"],
                        "ablation_level": lvl_name,
                        "retrieved_count": r["retrieved_count"],
                        "relevant_count": r["relevant_count"],
                        "true_positives": r["true_positives"],
                        "irrelevant_count": r["irrelevant_count"],
                        "precision": r["precision"] if r["precision"] is not None else "",
                        "recall": r["recall"] if r["recall"] is not None else "",
                        "top_1_hit": r["top_1_hit"] if r["top_1_hit"] is not None else "",
                        "top_3_hit": r["top_3_hit"] if r["top_3_hit"] is not None else "",
                        "unresolved_count": r["unresolved_count"],
                        "context_serialized_bytes": r["context_serialized_bytes"],
                        "runtime_ms": r["runtime_ms"],
                    }
                )

    return {
        "suite": suite,
        "eval_payload": eval_payload,
        "ablation_payload": ablation_payload,
    }
