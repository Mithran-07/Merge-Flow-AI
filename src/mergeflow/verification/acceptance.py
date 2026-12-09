"""Structured 9-clause joint candidate acceptance logic (CP4 §45-48)."""

from __future__ import annotations

from mergeflow.execution.models import ExecutionStatus
from mergeflow.models import CorrectnessObservation, WorkloadObservation
from mergeflow.verification.models import (
    AcceptanceConditions,
    PerformanceGatePolicy,
    StructuredAcceptanceResult,
    VerificationRejectionReason,
)


def evaluate_structured_acceptance(
    *,
    candidate_identity_valid: bool,
    execution_policy_valid: bool,
    execution_status: ExecutionStatus,
    canary_verified: bool,
    correctness: CorrectnessObservation | None,
    workload: WorkloadObservation | None,
    frozen_query_budget: int,
    performance_policy: PerformanceGatePolicy = PerformanceGatePolicy.QUERY_BUDGET_ONLY,
    latency_decision: str | None = None,
) -> StructuredAcceptanceResult:
    """Apply the strict 9-condition §46 acceptance rule with zero silent omissions."""
    reasons: list[VerificationRejectionReason] = []

    if not candidate_identity_valid:
        reasons.append(VerificationRejectionReason.CANDIDATE_IDENTITY_MISMATCH)
    if not execution_policy_valid:
        reasons.append(VerificationRejectionReason.EXECUTION_POLICY_INVALID)

    evaluator_integrity_valid = (
        canary_verified and execution_status != ExecutionStatus.INVALID_EVIDENCE
    )
    if execution_status == ExecutionStatus.INVALID_EVIDENCE or not canary_verified:
        reasons.append(VerificationRejectionReason.EVALUATOR_INTEGRITY_FAILURE)
    elif execution_status == ExecutionStatus.EXECUTION_UNAVAILABLE:
        reasons.append(VerificationRejectionReason.EXECUTION_UNAVAILABLE)
    elif execution_status in {ExecutionStatus.INFRASTRUCTURE_ERROR, ExecutionStatus.TIMEOUT}:
        reasons.append(VerificationRejectionReason.INFRASTRUCTURE_ERROR)
    elif execution_status == ExecutionStatus.PATCH_REJECTED:
        reasons.append(VerificationRejectionReason.PATCH_INVALID)

    corr_pass = False
    protected_ok = False
    corr_exec_valid = False
    if correctness is None:
        reasons.append(VerificationRejectionReason.MEASUREMENT_INVALID)
    else:
        if correctness.missing_tests:
            reasons.append(VerificationRejectionReason.MEASUREMENT_INVALID)
        corr_exec_valid = bool(correctness.execution_valid and not correctness.missing_tests)
        protected_ok = bool(correctness.protected_preserved and corr_exec_valid)
        if not correctness.protected_preserved:
            reasons.append(VerificationRejectionReason.PROTECTED_REQUIREMENT_FAILED)
        corr_pass = bool(correctness.all_required_passed and corr_exec_valid)
        if not corr_pass:
            reasons.append(VerificationRejectionReason.CORRECTNESS_FAILED)

    wl_completed = False
    meas_valid = False
    measured_q: int | None = None
    within_budget = False
    if workload is None:
        reasons.append(VerificationRejectionReason.MEASUREMENT_INVALID)
    elif not workload.valid or workload.measurement is None:
        reasons.append(VerificationRejectionReason.WORKLOAD_FAILED)
    else:
        wl_completed = True
        meas_valid = True
        measured_q = workload.measurement.primary_cost
        within_budget = measured_q <= frozen_query_budget
        if not within_budget:
            reasons.append(VerificationRejectionReason.RESOURCE_BUDGET_EXCEEDED)

    if execution_status != ExecutionStatus.COMPLETED:
        meas_valid = False
        wl_completed = False

    secondary_ok = True
    if (
        performance_policy == PerformanceGatePolicy.QUERY_BUDGET_AND_LATENCY
        and latency_decision != "NON_REGRESSION_SUPPORTED"
    ):
        secondary_ok = False
        if latency_decision == "REGRESSION_SUPPORTED":
            reasons.append(VerificationRejectionReason.LATENCY_REGRESSION)
        else:
            reasons.append(VerificationRejectionReason.LATENCY_INCONCLUSIVE)

    conditions = AcceptanceConditions(
        candidate_identity_valid=candidate_identity_valid,
        execution_policy_valid=execution_policy_valid,
        evaluator_integrity_valid=(
            evaluator_integrity_valid and execution_status == ExecutionStatus.COMPLETED
        ),
        required_correctness_checks_pass=corr_pass,
        protected_requirements_preserved=protected_ok,
        required_workload_completed=wl_completed,
        authoritative_measurements_valid=meas_valid and corr_exec_valid,
        primary_resource_budget_satisfied=within_budget,
        all_required_secondary_policies_satisfied=secondary_ok,
    )

    verified = (
        conditions.candidate_identity_valid
        and conditions.execution_policy_valid
        and conditions.evaluator_integrity_valid
        and conditions.required_correctness_checks_pass
        and conditions.protected_requirements_preserved
        and conditions.required_workload_completed
        and conditions.authoritative_measurements_valid
        and conditions.primary_resource_budget_satisfied
        and conditions.all_required_secondary_policies_satisfied
    )

    deduped: list[VerificationRejectionReason] = []
    for r in reasons:
        if r not in deduped:
            deduped.append(r)

    if verified:
        verdict = "VERIFIED_FOR_SCOPE"
    elif (
        not conditions.evaluator_integrity_valid or not conditions.authoritative_measurements_valid
    ):
        if VerificationRejectionReason.EXECUTION_UNAVAILABLE in deduped:
            verdict = "EXECUTION_UNAVAILABLE"
        elif VerificationRejectionReason.EVALUATOR_INTEGRITY_FAILURE in deduped:
            verdict = "INVALID_EVIDENCE"
        elif VerificationRejectionReason.INFRASTRUCTURE_ERROR in deduped:
            verdict = "INFRASTRUCTURE_ERROR"
        else:
            verdict = "REJECTED"
    else:
        verdict = "REJECTED"

    return StructuredAcceptanceResult(
        verified_for_scope=verified,
        verdict_label=verdict,
        performance_policy=performance_policy,
        conditions=conditions,
        measured_query_cost=measured_q,
        frozen_query_budget=frozen_query_budget,
        rejection_reasons=tuple(deduped),
        latency_decision=latency_decision,
        human_review_required=True,
    )
