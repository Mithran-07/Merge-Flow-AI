"""Tests for four-revision evaluation, semantic classification, and I(X,Y) contrast."""

from __future__ import annotations

import pytest

from mergeflow.evaluation.correctness import CheckDefinition, evaluate_correctness_suite
from mergeflow.evaluation.interference import (
    analyze_interference,
    classify_semantic_interference,
    compute_performance_contrast,
)
from mergeflow.models import (
    CorrectnessObservation,
    MetricType,
    QueryMeasurement,
    RevisionEvaluation,
    RevisionRole,
    RunOutcome,
    SemanticClassification,
    WorkloadObservation,
)


def _make_rev(
    role: RevisionRole,
    *,
    passed: tuple[str, ...] = ("t1",),
    failed: tuple[str, ...] = (),
    inapplicable: tuple[str, ...] = (),
    missing: tuple[str, ...] = (),
    exec_valid: bool = True,
    q_cost: int | None = 2,
    wl_valid: bool = True,
    workload_id: str = "wl_1",
    metric_type: MetricType = MetricType.READ_QUERIES,
) -> RevisionEvaluation:
    corr = CorrectnessObservation(
        target_id=role.value,
        execution_valid=exec_valid and not missing,
        all_required_passed=exec_valid and not failed and not missing and bool(passed),
        protected_preserved=True,
        applicable_tests=passed + failed + missing,
        passed_tests=passed,
        failed_tests=failed,
        inapplicable_tests=inapplicable,
        missing_tests=missing,
        results=(),
    )
    measurement = (
        QueryMeasurement(
            metric_type=metric_type,
            primary_cost=q_cost,
            reads=q_cost,
            inserts=0,
            updates=0,
            deletes=0,
            writes=0,
            transactions=0,
            ddl_or_pragma=0,
            other=0,
            total_measured_statements=q_cost,
            setup_statements=0,
            warmup_statements=0,
            convention_id="sqlite3-trace-stmt-v1",
        )
        if (wl_valid and q_cost is not None)
        else None
    )
    wl = WorkloadObservation(
        target_id=role.value,
        workload_id=workload_id,
        valid=wl_valid and q_cost is not None,
        measurement=measurement,
    )
    return RevisionEvaluation(
        scenario_id="SC-TEST",
        role=role,
        commit_sha=f"sha_{role.value}",
        correctness=corr,
        workload=wl,
    )


def test_correctness_suite_distinguishes_applicable_inapplicable_and_missing(tmp_path) -> None:
    """Inapplicable is excluded from pass/fail; missing required test invalidates evidence."""
    checks = (
        CheckDefinition("c_ok", "always passes", lambda snap, conn: None),
        CheckDefinition(
            "c_fail",
            "always fails",
            lambda snap, conn: (_ for _ in ()).throw(AssertionError("boom")),
        ),
    )
    obs = evaluate_correctness_suite(
        target_id="X",
        snapshot_dir=tmp_path,
        checks=checks,
        required_test_ids=("c_ok", "c_inapp", "c_missing"),
        inapplicable_test_ids=("c_inapp",),
    )
    assert obs.inapplicable_tests == ("c_inapp",)
    assert obs.missing_tests == ("c_missing",)
    assert obs.passed_tests == ("c_ok",)
    assert obs.execution_valid is False
    assert obs.all_required_passed is False


@pytest.mark.parametrize(
    ("b_fail", "x_fail", "y_fail", "xy_fail", "xy_in_branches", "expected"),
    [
        ((), (), (), (), True, SemanticClassification.NO_CONFLICT_DETECTED),
        (("t1",), (), (), ("t1",), True, SemanticClassification.PREEXISTING_BASE_FAILURE),
        ((), ("t1",), (), ("t1",), True, SemanticClassification.BRANCH_X_FAILURE),
        ((), (), ("t1",), ("t1",), True, SemanticClassification.BRANCH_Y_FAILURE),
        (
            (),
            (),
            (),
            ("t_shared",),
            True,
            SemanticClassification.COMBINED_ONLY_SEMANTIC_INTERFERENCE,
        ),
        (
            (),
            (),
            (),
            ("t_combo",),
            False,
            SemanticClassification.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
        ),
    ],
)
def test_all_semantic_interference_classifications(
    b_fail,
    x_fail,
    y_fail,
    xy_fail,
    xy_in_branches,
    expected,
) -> None:
    """Verify all distinct behavioral interference classifications."""
    b_passed = ("t1",) if not b_fail else ()
    x_passed = (
        ("t1", "t_shared") if (not x_fail and xy_in_branches) else (("t1",) if not x_fail else ())
    )
    y_passed = ("t1",) if not y_fail else ()
    xy_passed = ("t1",) if not xy_fail else ()
    revs = {
        RevisionRole.BASE: _make_rev(RevisionRole.BASE, passed=b_passed, failed=b_fail),
        RevisionRole.BRANCH_X: _make_rev(RevisionRole.BRANCH_X, passed=x_passed, failed=x_fail),
        RevisionRole.BRANCH_Y: _make_rev(RevisionRole.BRANCH_Y, passed=y_passed, failed=y_fail),
        RevisionRole.COMBINED: _make_rev(RevisionRole.COMBINED, passed=xy_passed, failed=xy_fail),
    }
    checks = (
        CheckDefinition("t1", "t1", lambda s, c: None),
        CheckDefinition(
            "t_shared", "t_shared", lambda s, c: None, requires_individual_branch_baseline=True
        ),
        CheckDefinition(
            "t_combo", "t_combo", lambda s, c: None, requires_individual_branch_baseline=False
        ),
    )
    classification, _ = classify_semantic_interference(revs, checks=checks)
    assert classification == expected


def test_missing_required_test_gives_invalid_evidence() -> None:
    """Missing required tests on any revision yield INVALID_OR_INCOMPLETE_EVIDENCE."""
    revs = {
        RevisionRole.BASE: _make_rev(RevisionRole.BASE),
        RevisionRole.BRANCH_X: _make_rev(RevisionRole.BRANCH_X, missing=("t_req",)),
        RevisionRole.BRANCH_Y: _make_rev(RevisionRole.BRANCH_Y),
        RevisionRole.COMBINED: _make_rev(RevisionRole.COMBINED),
    }
    analysis = analyze_interference(scenario_id="S1", revisions=revs, query_budget=5)
    assert analysis.classification == SemanticClassification.INVALID_OR_INCOMPLETE_EVIDENCE
    assert analysis.run_outcome == RunOutcome.INVALID_EVIDENCE


def test_performance_contrast_positive_negative_zero_and_budget_separation() -> None:
    """Verify I(X,Y) sign cases and independence from absolute budget violation."""
    # Positive I(X,Y) = 10 - 2 - 3 + 1 = +6, still WITHIN budget 12!
    revs_pos = {
        RevisionRole.BASE: _make_rev(RevisionRole.BASE, q_cost=1),
        RevisionRole.BRANCH_X: _make_rev(RevisionRole.BRANCH_X, q_cost=2),
        RevisionRole.BRANCH_Y: _make_rev(RevisionRole.BRANCH_Y, q_cost=3),
        RevisionRole.COMBINED: _make_rev(RevisionRole.COMBINED, q_cost=10),
    }
    c_pos = compute_performance_contrast(scenario_id="P", revisions=revs_pos, query_budget=12)
    assert c_pos.comparable is True
    assert c_pos.interaction_contrast == 6
    assert c_pos.additive_expected_cost == 4
    assert c_pos.absolute_budget_excess == -2
    assert c_pos.interpretation == "positive"
    assert c_pos.budget_violated is False

    # Zero I(X,Y) = 5 - 3 - 4 + 2 = 0, EXCEEDS budget 4!
    revs_zero = {
        RevisionRole.BASE: _make_rev(RevisionRole.BASE, q_cost=2),
        RevisionRole.BRANCH_X: _make_rev(RevisionRole.BRANCH_X, q_cost=3),
        RevisionRole.BRANCH_Y: _make_rev(RevisionRole.BRANCH_Y, q_cost=4),
        RevisionRole.COMBINED: _make_rev(RevisionRole.COMBINED, q_cost=5),
    }
    c_zero = compute_performance_contrast(scenario_id="Z", revisions=revs_zero, query_budget=4)
    assert c_zero.interaction_contrast == 0
    assert c_zero.interpretation == "zero"
    assert c_zero.absolute_budget_excess == 1
    assert c_zero.budget_violated is True

    # Negative I(X,Y) = 1 - 4 - 5 + 3 = -5
    revs_neg = {
        RevisionRole.BASE: _make_rev(RevisionRole.BASE, q_cost=3),
        RevisionRole.BRANCH_X: _make_rev(RevisionRole.BRANCH_X, q_cost=4),
        RevisionRole.BRANCH_Y: _make_rev(RevisionRole.BRANCH_Y, q_cost=5),
        RevisionRole.COMBINED: _make_rev(RevisionRole.COMBINED, q_cost=1),
    }
    c_neg = compute_performance_contrast(scenario_id="N", revisions=revs_neg, query_budget=5)
    assert c_neg.interaction_contrast == -5
    assert c_neg.interpretation == "negative"


def test_incomparable_and_missing_workload_observations() -> None:
    """Incomparable workloads or invalid workload runs never fabricate numeric I(X,Y)."""
    revs_mismatch = {
        RevisionRole.BASE: _make_rev(RevisionRole.BASE, q_cost=1, workload_id="wl_a"),
        RevisionRole.BRANCH_X: _make_rev(RevisionRole.BRANCH_X, q_cost=2, workload_id="wl_a"),
        RevisionRole.BRANCH_Y: _make_rev(RevisionRole.BRANCH_Y, q_cost=3, workload_id="wl_b"),
        RevisionRole.COMBINED: _make_rev(RevisionRole.COMBINED, q_cost=4, workload_id="wl_b"),
    }
    c_mismatched = compute_performance_contrast(
        scenario_id="I1", revisions=revs_mismatch, query_budget=5
    )
    assert c_mismatched.comparable is False
    assert c_mismatched.interaction_contrast is None
    assert c_mismatched.interpretation == "incomparable"

    revs_invalid = {
        RevisionRole.BASE: _make_rev(RevisionRole.BASE, q_cost=1),
        RevisionRole.BRANCH_X: _make_rev(RevisionRole.BRANCH_X, q_cost=None, wl_valid=False),
        RevisionRole.BRANCH_Y: _make_rev(RevisionRole.BRANCH_Y, q_cost=2),
        RevisionRole.COMBINED: _make_rev(RevisionRole.COMBINED, q_cost=8),
    }
    c_missing = compute_performance_contrast(
        scenario_id="I2", revisions=revs_invalid, query_budget=5
    )
    assert c_missing.comparable is False
    assert c_missing.interaction_contrast is None
    assert c_missing.absolute_budget_excess == 3
    assert c_missing.budget_violated is True
