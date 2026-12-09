"""Frozen CP1 experimental protocol, budgets, manifest hashing, and continuation rules."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from mergeflow.evaluation.query_counter import INSTRUMENTATION_CONVENTION
from mergeflow.models import (
    ContinuationDecision,
    ContinuationVerdict,
    ExperimentBudget,
    ScenarioComparisonResult,
    SemanticClassification,
    serialize_value,
)
from mergeflow.pilot.scenarios import list_scenarios

PROTOCOL_VERSION = "cp1-v1.0.0"

PRIMARY_BUDGET = ExperimentBudget(
    name="standard_4c_8u",
    max_candidates=4,
    max_correctness_runs=4,
    max_workload_runs=4,
    max_total_units=8,
    correctness_unit_cost=1,
    workload_unit_cost=1,
)

SENSITIVITY_BUDGETS: tuple[ExperimentBudget, ...] = (
    ExperimentBudget(
        name="tight_3c_6u",
        max_candidates=3,
        max_correctness_runs=3,
        max_workload_runs=3,
        max_total_units=6,
        correctness_unit_cost=1,
        workload_unit_cost=1,
    ),
    PRIMARY_BUDGET,
    ExperimentBudget(
        name="expanded_5c_10u",
        max_candidates=5,
        max_correctness_runs=5,
        max_workload_runs=5,
        max_total_units=10,
        correctness_unit_cost=1,
        workload_unit_cost=1,
    ),
)

POLICY_ORDER: tuple[str, ...] = (
    "baseline_a_ordinary_gate",
    "baseline_b_first_correct",
    "baseline_c_strong_sequential",
    "policy_d_joint_feedback",
)


def _sha256_json(payload: Any) -> str:
    canonical = json.dumps(serialize_value(payload), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_protocol_manifest(
    budget: ExperimentBudget = PRIMARY_BUDGET,
    sensitivity_budgets: tuple[ExperimentBudget, ...] = SENSITIVITY_BUDGETS,
) -> dict[str, Any]:
    """Build the frozen CP1 protocol manifest and deterministic SHA-256 digests."""
    scenario_entries: list[dict[str, Any]] = []
    for spec in list_scenarios():
        source_digest = _sha256_json(
            {
                "base": dict(spec.base_files),
                "branch_x": dict(spec.branch_x_files),
                "branch_y": dict(spec.branch_y_files),
            }
        )
        candidate_entries = [
            {
                "candidate_id": c.metadata.candidate_id,
                "strategy_family": c.metadata.strategy_family,
                "operation_kind": c.metadata.operation_kind,
                "modified_files": list(c.metadata.modified_files),
                "refines_candidate_id": c.metadata.refines_candidate_id,
                "related_candidate_ids": list(c.metadata.related_candidate_ids),
                "patch_hash": c.metadata.patch_hash,
            }
            for c in spec.candidates
        ]
        scenario_payload = {
            "scenario_id": spec.scenario_id,
            "title": spec.title,
            "mechanism_summary": spec.mechanism_summary,
            "is_repair_control": spec.is_repair_control,
            "control_expectation": spec.control_expectation,
            "expected_classification": spec.expected_classification,
            "allowed_patch_paths": list(spec.allowed_patch_paths),
            "source_digest": source_digest,
            "dev_checks": [
                {"test_id": chk.test_id, "protected": chk.protected} for chk in spec.dev_checks
            ],
            "final_checks": [
                {"test_id": chk.test_id, "protected": chk.protected} for chk in spec.final_checks
            ],
            "revision_required_tests": {
                role.value: list(tests) for role, tests in spec.revision_required_tests.items()
            },
            "revision_inapplicable_tests": {
                role.value: list(tests) for role, tests in spec.revision_inapplicable_tests.items()
            },
            "dev_workload": {
                "workload_id": spec.dev_workload.workload_id,
                "metric_type": spec.dev_workload.metric_type.value,
                "description": spec.dev_workload.description,
            },
            "final_workload": {
                "workload_id": spec.final_workload.workload_id,
                "metric_type": spec.final_workload.metric_type.value,
                "description": spec.final_workload.description,
            },
            "dev_query_budget": spec.dev_query_budget,
            "final_query_budget": spec.final_query_budget,
            "workload_comparable": spec.workload_comparable,
            "candidate_pool_size": len(candidate_entries),
            "candidates": candidate_entries,
        }
        scenario_payload["scenario_manifest_sha256"] = _sha256_json(scenario_payload)
        scenario_entries.append(scenario_payload)

    manifest: dict[str, Any] = {
        "protocol_version": PROTOCOL_VERSION,
        "policies": list(POLICY_ORDER),
        "primary_budget": serialize_value(budget),
        "sensitivity_budgets": [serialize_value(b) for b in sensitivity_budgets],
        "instrumentation_convention": INSTRUMENTATION_CONVENTION,
        "continuation_rule": {
            "requires_controls_correct": True,
            "requires_fair_comparison": True,
            "requires_valid_final_verification": True,
            "min_joint_success_wins_or_efficiency_wins": 2,
        },
        "scenarios": scenario_entries,
    }
    manifest["protocol_sha256"] = _sha256_json(manifest)
    return manifest


def evaluate_continuation_decision(
    comparisons: tuple[ScenarioComparisonResult, ...],
) -> ContinuationDecision:
    """Evaluate the frozen CP1 research continuation rule honestly from observed evidence."""
    by_id = {c.scenario_id: c for c in comparisons}

    mf004_ok = (
        "MF-004" in by_id
        and by_id["MF-004"].interference is not None
        and by_id["MF-004"].interference.classification
        == SemanticClassification.NO_CONFLICT_DETECTED
        and not by_id["MF-004"].interference.repair_applicable
    )
    mf005_ok = (
        "MF-005" in by_id
        and by_id["MF-005"].interference is not None
        and by_id["MF-005"].interference.classification == SemanticClassification.BRANCH_X_FAILURE
        and not by_id["MF-005"].interference.repair_applicable
    )
    mf006_ok = (
        "MF-006" in by_id
        and by_id["MF-006"].full_pool_reference is not None
        and len(by_id["MF-006"].full_pool_reference.feasible_candidate_ids) >= 2
    )
    controls_ok = mf004_ok and mf005_ok and mf006_ok

    applicable_tasks = [
        comp
        for comp in comparisons
        if comp.interference is not None and comp.interference.repair_applicable
    ]
    applicable_count = len(applicable_tasks)

    joint_verified = 0
    seq_verified = 0
    succ_joint = 0
    succ_seq = 0
    succ_ties = 0
    eff_joint = 0
    eff_seq = 0
    eff_ties = 0
    final_valid = True

    for comp in applicable_tasks:
        seq = comp.policy_results.get("baseline_c_strong_sequential")
        jnt = comp.policy_results.get("policy_d_joint_feedback")
        if seq is None or jnt is None:
            final_valid = False
            continue
        seq_ok = (
            seq.final_evaluation is not None
            and seq.final_evaluation.outcome.value == "VERIFIED_FOR_SCOPE"
        )
        jnt_ok = (
            jnt.final_evaluation is not None
            and jnt.final_evaluation.outcome.value == "VERIFIED_FOR_SCOPE"
        )
        if jnt_ok:
            joint_verified += 1
        if seq_ok:
            seq_verified += 1

        if jnt_ok and not seq_ok:
            succ_joint += 1
        elif seq_ok and not jnt_ok:
            succ_seq += 1
        else:
            succ_ties += 1
            if jnt_ok and seq_ok:
                ju = jnt.budget_usage.total_units_charged
                su = seq.budget_usage.total_units_charged
                if ju < su:
                    eff_joint += 1
                elif su < ju:
                    eff_seq += 1
                else:
                    eff_ties += 1

    joint_rate = (joint_verified / applicable_count) if applicable_count else 0.0
    seq_rate = (seq_verified / applicable_count) if applicable_count else 0.0
    fair_valid = applicable_count > 0 and final_valid

    if not controls_ok or not fair_valid:
        verdict = ContinuationVerdict.INCONCLUSIVE
        rationale = (
            "Control classifications or fair comparison checks did not all validate; "
            "pilot evidence is inconclusive."
        )
    elif succ_joint >= 2 and succ_joint > succ_seq:
        verdict = ContinuationVerdict.CONTINUE
        rationale = (
            f"Joint policy achieved {succ_joint} verified success wins over Strong Sequential "
            f"({joint_verified}/{applicable_count} vs {seq_verified}/{applicable_count}) across "
            "applicable scenarios while preserving all negative and equal-cost controls. "
            "Proceeding to CP2 is provisionally supported under controlled fixed-pool assumptions."
        )
    elif joint_verified >= seq_verified and eff_joint >= 2 and eff_joint > eff_seq:
        verdict = ContinuationVerdict.CONTINUE
        rationale = (
            f"Joint policy matched or exceeded verified success "
            f"({joint_verified}/{applicable_count}) with {eff_joint} charged-unit efficiency "
            "wins over Strong Sequential."
        )
    elif succ_joint == 1 or eff_joint == 1:
        verdict = ContinuationVerdict.REVISE
        rationale = (
            "Mixed/marginal advantage observed (fewer than 2 verified wins); revise protocol "
            "or candidate space before expanding."
        )
    else:
        verdict = ContinuationVerdict.STOP_SPECIALIZED_SEARCH
        rationale = (
            "Joint policy showed no verified success or efficiency advantage "
            "over Strong Sequential."
        )

    return ContinuationDecision(
        verdict=verdict,
        engineering_checks_valid=True,
        controls_all_correct=controls_ok,
        fair_comparison_valid=fair_valid,
        final_verification_valid=final_valid,
        applicable_tasks_count=applicable_count,
        joint_final_verified=joint_verified,
        sequential_final_verified=seq_verified,
        joint_pass_rate=round(joint_rate, 4),
        sequential_pass_rate=round(seq_rate, 4),
        success_wins_joint=succ_joint,
        success_wins_sequential=succ_seq,
        success_ties=succ_ties,
        efficiency_wins_joint=eff_joint,
        efficiency_wins_sequential=eff_seq,
        efficiency_ties=eff_ties,
        rationale=rationale,
    )
