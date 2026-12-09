"""Tests for CP4 9-clause StructuredAcceptanceResult and all rejection reasons."""

from __future__ import annotations

from mergeflow.execution.models import ExecutionStatus
from mergeflow.models import (
    CorrectnessObservation,
    MetricType,
    QueryMeasurement,
    WorkloadObservation,
)
from mergeflow.verification.acceptance import evaluate_structured_acceptance
from mergeflow.verification.models import (
    PerformanceGatePolicy,
    VerificationRejectionReason,
)


def _ok_corr(
    *,
    missing: tuple[str, ...] = (),
    protected: bool = True,
    passed: bool = True,
    valid: bool = True,
) -> CorrectnessObservation:  # noqa: E501
    return CorrectnessObservation(
        target_id="cand",
        execution_valid=valid,
        all_required_passed=passed,
        protected_preserved=protected,
        applicable_tests=("t1",),
        passed_tests=("t1",) if passed else (),
        failed_tests=() if passed else ("t1",),
        inapplicable_tests=(),
        missing_tests=missing,
        results=(),
    )


def _ok_wl(cost: int = 5, *, valid: bool = True) -> WorkloadObservation:
    meas = (
        QueryMeasurement(
            metric_type=MetricType.READ_QUERIES,
            primary_cost=cost,
            reads=cost,
            inserts=0,
            updates=0,
            deletes=0,
            writes=0,
            transactions=0,
            ddl_or_pragma=0,
            other=0,
            total_measured_statements=cost,
            setup_statements=1,
            warmup_statements=1,
            convention_id="cp4-broker-query-count-v1",
        )
        if valid
        else None
    )
    return WorkloadObservation(target_id="cand", workload_id="wl1", valid=valid, measurement=meas)


def test_structured_acceptance_all_nine_clauses_and_policies() -> None:
    """VERIFIED_FOR_SCOPE requires all 9 clauses; latency policy activates when strict."""
    res_ok = evaluate_structured_acceptance(
        candidate_identity_valid=True,
        execution_policy_valid=True,
        execution_status=ExecutionStatus.COMPLETED,
        canary_verified=True,
        correctness=_ok_corr(),
        workload=_ok_wl(5),
        frozen_query_budget=10,
    )
    assert res_ok.verified_for_scope is True
    assert res_ok.verdict_label == "VERIFIED_FOR_SCOPE"
    assert res_ok.rejection_reasons == ()

    # Exploratory latency does NOT block query-budget-satisfying candidates
    res_exp = evaluate_structured_acceptance(
        candidate_identity_valid=True,
        execution_policy_valid=True,
        execution_status=ExecutionStatus.COMPLETED,
        canary_verified=True,
        correctness=_ok_corr(),
        workload=_ok_wl(5),
        frozen_query_budget=10,
        performance_policy=PerformanceGatePolicy.QUERY_BUDGET_EXPLORATORY_LATENCY,
        latency_decision="REGRESSION_SUPPORTED",
    )
    assert res_exp.verified_for_scope is True

    # Strict QUERY_BUDGET_AND_LATENCY rejects REGRESSION_SUPPORTED or INCONCLUSIVE
    res_lat_reg = evaluate_structured_acceptance(
        candidate_identity_valid=True,
        execution_policy_valid=True,
        execution_status=ExecutionStatus.COMPLETED,
        canary_verified=True,
        correctness=_ok_corr(),
        workload=_ok_wl(5),
        frozen_query_budget=10,
        performance_policy=PerformanceGatePolicy.QUERY_BUDGET_AND_LATENCY,
        latency_decision="REGRESSION_SUPPORTED",
    )
    assert res_lat_reg.verified_for_scope is False
    assert VerificationRejectionReason.LATENCY_REGRESSION in res_lat_reg.rejection_reasons

    res_lat_inc = evaluate_structured_acceptance(
        candidate_identity_valid=True,
        execution_policy_valid=True,
        execution_status=ExecutionStatus.COMPLETED,
        canary_verified=True,
        correctness=_ok_corr(),
        workload=_ok_wl(5),
        frozen_query_budget=10,
        performance_policy=PerformanceGatePolicy.QUERY_BUDGET_AND_LATENCY,
        latency_decision="INCONCLUSIVE",
    )
    assert res_lat_inc.verified_for_scope is False
    assert VerificationRejectionReason.LATENCY_INCONCLUSIVE in res_lat_inc.rejection_reasons


def test_structured_acceptance_rejection_reason_coverage() -> None:
    """Verify explicit rejection categories across all failure modes."""
    cases = [
        (
            dict(
                candidate_identity_valid=False,
                execution_policy_valid=False,
                execution_status=ExecutionStatus.COMPLETED,
                canary_verified=True,
                correctness=_ok_corr(),
                workload=_ok_wl(5),
                frozen_query_budget=10,
            ),
            {
                VerificationRejectionReason.CANDIDATE_IDENTITY_MISMATCH,
                VerificationRejectionReason.EXECUTION_POLICY_INVALID,
            },
        ),
        (
            dict(
                candidate_identity_valid=True,
                execution_policy_valid=True,
                execution_status=ExecutionStatus.COMPLETED,
                canary_verified=False,
                correctness=_ok_corr(missing=("m1",), protected=False, passed=False),
                workload=_ok_wl(25),
                frozen_query_budget=10,
            ),
            {
                VerificationRejectionReason.EVALUATOR_INTEGRITY_FAILURE,
                VerificationRejectionReason.MEASUREMENT_INVALID,
                VerificationRejectionReason.PROTECTED_REQUIREMENT_FAILED,
                VerificationRejectionReason.CORRECTNESS_FAILED,
                VerificationRejectionReason.RESOURCE_BUDGET_EXCEEDED,
            },
        ),
        (
            dict(
                candidate_identity_valid=True,
                execution_policy_valid=True,
                execution_status=ExecutionStatus.TIMEOUT,
                canary_verified=True,
                correctness=_ok_corr(),
                workload=_ok_wl(valid=False),
                frozen_query_budget=10,
            ),
            {
                VerificationRejectionReason.INFRASTRUCTURE_ERROR,
                VerificationRejectionReason.WORKLOAD_FAILED,
            },
        ),
        (
            dict(
                candidate_identity_valid=True,
                execution_policy_valid=True,
                execution_status=ExecutionStatus.EXECUTION_UNAVAILABLE,
                canary_verified=True,
                correctness=None,
                workload=None,
                frozen_query_budget=10,
            ),
            {
                VerificationRejectionReason.EXECUTION_UNAVAILABLE,
                VerificationRejectionReason.MEASUREMENT_INVALID,
            },
        ),
    ]
    for kwargs, expected in cases:
        out = evaluate_structured_acceptance(**kwargs)
        assert out.verified_for_scope is False
        assert expected.issubset(set(out.rejection_reasons))
