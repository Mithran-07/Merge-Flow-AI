"""Failure taxonomy classification, trajectory extraction, and run metrics (CP5)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from mergeflow.agents.models import AgentRun, AgentState, TerminationReason
from mergeflow.bench.models import CampaignRunRecord, CampaignRunStatus, FailureCategory
from mergeflow.models import RunOutcome


def classify_run_failure_taxonomy(
    run: AgentRun,
    *,
    receipt_verified: bool | None = None,
) -> tuple[FailureCategory, ...]:
    """Classify an unsuccessful run into CP5 failure taxonomy, earliest failure first (§84)."""
    if run.recommendation.outcome in {RunOutcome.VERIFIED_FOR_SCOPE, RunOutcome.NO_REPAIR_REQUIRED}:
        if receipt_verified is False:
            return (FailureCategory.MEASUREMENT_INVALID,)
        return ()
    if (
        run.recommendation.outcome
        in {
            RunOutcome.PREEXISTING_FAILURE,
            RunOutcome.SINGLE_BRANCH_FAILURE,
            RunOutcome.UNSUPPORTED_TEXTUAL_CONFLICT,
        }
        and run.recommendation.attempted_candidates_count == 0
    ):
        return ()

    factors: list[FailureCategory] = []

    def _add(cat: FailureCategory) -> None:
        if cat not in factors:
            factors.append(cat)

    # Check earliest model/response/validation/application failures across attempts
    for mr in run.model_responses_summary:
        st = str(mr.get("status", "")).lower()
        err = str(mr.get("error", "")).lower()
        if st == "timeout" or "timeout" in err or st == "provider_error":
            _add(FailureCategory.PROVIDER_FAILURE)
        elif st in {"malformed_json", "schema_error"}:
            _add(FailureCategory.RESPONSE_SCHEMA_FAILURE)
        if "context" in err and "length" in err:
            _add(FailureCategory.CONTEXT_LIMIT_EXCEEDED)

    for exp in run.candidates:
        if not exp.validation_passed:
            errs = " ".join(exp.validation_errors).lower()
            if (
                "unknown_source_anchor" in errs
                or "expected_source_sha256_mismatch" in errs
                or "stale_anchor" in errs
            ):
                _add(FailureCategory.ANCHOR_RESOLUTION_FAILURE)
            elif "no_op_" in errs or "syntax" in errs or "missing_source_match" in errs:
                _add(FailureCategory.INVALID_SOURCE_EDIT)
            else:
                _add(FailureCategory.PATCH_VALIDATION_FAILURE)
            continue

        if exp.rejected_reason in {"duplicate_patch_hash", "duplicate_resulting_source_content"}:
            continue

        if exp.correctness is not None and not exp.correctness.all_required_passed:
            _add(FailureCategory.FUNCTIONAL_REPAIR_FAILURE)
        if (
            exp.correctness is not None
            and exp.correctness.all_required_passed
            and exp.workload is not None
            and exp.workload.measurement is not None
            and exp.eligibility is not None
            and not exp.eligibility.within_query_budget
        ):
            _add(FailureCategory.PERFORMANCE_BUDGET_EXCEEDED)

    # Terminal evaluation / outcome mapping
    term = run.termination_reason
    outcome = run.recommendation.outcome
    if term in {
        TerminationReason.EXECUTION_UNAVAILABLE,
        TerminationReason.INFRASTRUCTURE_FAILURE,
    }:
        _add(FailureCategory.INFRASTRUCTURE_FAILURE)
    elif (
        term == TerminationReason.INVALID_EVIDENCE or run.final_state == AgentState.INVALID_EVIDENCE
    ):
        _add(FailureCategory.MEASUREMENT_INVALID)
    elif term in {
        TerminationReason.PROVIDER_UNAVAILABLE,
        TerminationReason.REPEATED_INVALID_OUTPUTS,
    }:
        if term == TerminationReason.REPEATED_INVALID_OUTPUTS:
            _add(FailureCategory.RESPONSE_SCHEMA_FAILURE)
        else:
            _add(FailureCategory.PROVIDER_FAILURE)
    elif term == TerminationReason.REPEATED_DUPLICATE_PROPOSALS:
        _add(FailureCategory.DUPLICATE_PROPOSAL_EXHAUSTION)
    elif (
        term
        in {
            TerminationReason.FINAL_VERIFICATION_FAILED,
        }
        or outcome == RunOutcome.HELD_OUT_FAILED
    ):
        if (
            run.final_evaluation is not None
            and run.final_evaluation.correctness
            and not run.final_evaluation.correctness.all_required_passed
        ):
            _add(FailureCategory.FINAL_CORRECTNESS_FAILURE)
        elif (
            run.final_evaluation is not None
            and run.final_evaluation.workload
            and run.final_evaluation.workload.measurement
            and run.final_evaluation.final_query_budget is not None
            and run.final_evaluation.workload.measurement.primary_cost
            > run.final_evaluation.final_query_budget
        ):
            _add(FailureCategory.FINAL_PERFORMANCE_FAILURE)
        else:
            _add(FailureCategory.FINAL_CORRECTNESS_FAILURE)
    elif term in {
        TerminationReason.CANDIDATE_ATTEMPT_BUDGET_EXHAUSTED,
        TerminationReason.MODEL_CALL_BUDGET_EXHAUSTED,
        TerminationReason.TOOL_CALL_BUDGET_EXHAUSTED,
        TerminationReason.EXPERIMENT_UNIT_BUDGET_EXHAUSTED,
        TerminationReason.WALL_CLOCK_DEADLINE,
    }:
        _add(FailureCategory.BUDGET_EXHAUSTED)
    elif term in {
        TerminationReason.EXPLICIT_ESCALATION,
        TerminationReason.NO_ADMISSIBLE_ACTION,
        TerminationReason.SINGLE_BRANCH_FAILURE,
        TerminationReason.PREEXISTING_FAILURE,
        TerminationReason.UNSUPPORTED_TEXTUAL_CONFLICT,
    }:
        _add(FailureCategory.EXPLICIT_ESCALATION)

    if not factors:
        _add(FailureCategory.FUNCTIONAL_REPAIR_FAILURE)
    return tuple(factors)


def compute_run_secondary_metrics(run: AgentRun) -> dict[str, Any]:
    """Extract secondary operational metrics cleanly from an ``AgentRun``."""
    bc = run.budget_consumption
    applicable = sum(1 for c in run.candidates if c.validation_passed)
    executed = sum(1 for c in run.candidates if c.correctness is not None)
    dev_corr = any(
        bool(c.correctness and c.correctness.all_required_passed) for c in run.candidates
    )
    dev_joint = any(bool(c.eligibility and c.eligibility.eligible) for c in run.candidates)
    return {
        "total_proposals": len(run.candidates),
        "applicable_proposals": applicable,
        "executed_candidates": executed,
        "dev_correctness_passed": dev_corr,
        "dev_joint_eligible": dev_joint,
        "correctness_runs": bc.correctness_runs,
        "workload_runs": bc.workload_runs,
        "diagnostic_runs": bc.diagnostic_runs,
        "model_calls": bc.model_calls,
        "charged_units": bc.total_units_charged,
        "input_tokens": bc.reported_input_tokens,
        "output_tokens": bc.reported_output_tokens,
        "wall_clock_seconds": round(float(bc.elapsed_seconds), 3),
        "dev_metric_cost": run.recommendation.measured_dev_cost,
        "final_metric_cost": run.recommendation.measured_final_cost,
        "final_budget": (
            run.final_evaluation.final_query_budget if run.final_evaluation is not None else None
        ),
    }


def extract_representative_trajectories(
    runs: Sequence[CampaignRunRecord],
) -> list[dict[str, Any]]:
    """Select representative trajectories deterministically without cherry-picking (§85)."""
    selected: list[tuple[str, CampaignRunRecord]] = []
    seen_ids: set[str] = set()

    def _pick(label: str, predicate: Any) -> None:
        for r in runs:
            if r.run_id in seen_ids:
                continue
            if r.status not in {CampaignRunStatus.COMPLETED, CampaignRunStatus.FAILED_AGENT}:
                continue
            if predicate(r):
                seen_ids.add(r.run_id)
                selected.append((label, r))
                return

    _pick("verified_repair", lambda r: (not r.is_control) and r.verified_for_scope)
    _pick(
        "correct_but_expensive",
        lambda r: (not r.is_control) and r.dev_correctness_passed and not r.dev_joint_eligible,
    )
    _pick(
        "invalid_edit_or_anchor_issue",
        lambda r: any(
            fc
            in {
                FailureCategory.INVALID_SOURCE_EDIT.value,
                FailureCategory.ANCHOR_RESOLUTION_FAILURE.value,
            }
            for fc in r.failure_categories
        ),
    )
    _pick(
        "repeated_mechanism_or_duplicate",
        lambda r: FailureCategory.DUPLICATE_PROPOSAL_EXHAUSTION.value in r.failure_categories,
    )
    _pick(
        "final_evaluation_failure",
        lambda r: any(
            fc
            in {
                FailureCategory.FINAL_CORRECTNESS_FAILURE.value,
                FailureCategory.FINAL_PERFORMANCE_FAILURE.value,
            }
            for fc in r.failure_categories
        ),
    )
    _pick("clean_or_control", lambda r: r.is_control)
    _pick("graph_assisted_sample", lambda r: "graph-" in r.strategy_name)
    _pick("diff_only_sample", lambda r: "diff-" in r.strategy_name)

    return [
        {
            "category": label,
            "run_id": r.run_id,
            "task_id": r.task_id,
            "task_family": r.task_family,
            "strategy_name": r.strategy_name,
            "is_control": r.is_control,
            "status": r.status.value,
            "verified_for_scope": r.verified_for_scope,
            "termination_reason": r.termination_reason,
            "run_outcome": r.run_outcome,
            "failure_categories": list(r.failure_categories),
            "dev_correctness_passed": r.dev_correctness_passed,
            "dev_joint_eligible": r.dev_joint_eligible,
            "applicable_proposals": r.applicable_proposals,
            "total_proposals": r.total_proposals,
            "charged_units": r.charged_units,
            "wall_clock_seconds": r.wall_clock_seconds,
            "artifact_location": r.artifact_location,
        }
        for label, r in selected
    ]
