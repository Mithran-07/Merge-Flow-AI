"""Semantic interference classification and four-revision performance contrast."""

from __future__ import annotations

from collections.abc import Mapping

from mergeflow.evaluation.correctness import CheckDefinition
from mergeflow.models import (
    InterferenceAnalysis,
    PerformanceContrast,
    RevisionEvaluation,
    RevisionRole,
    RunOutcome,
    SemanticClassification,
)


def classify_semantic_interference(
    revisions: Mapping[RevisionRole, RevisionEvaluation],
    *,
    checks: tuple[CheckDefinition, ...] = (),
) -> tuple[SemanticClassification, str]:
    """Classify four-revision behavioral observations into seven explicit outcomes."""
    required_roles = (
        RevisionRole.BASE,
        RevisionRole.BRANCH_X,
        RevisionRole.BRANCH_Y,
        RevisionRole.COMBINED,
    )
    for role in required_roles:
        rev = revisions.get(role)
        if rev is None:
            return (
                SemanticClassification.INVALID_OR_INCOMPLETE_EVIDENCE,
                f"Missing evaluation for revision {role.value}.",
            )
        if rev.commit_sha is None:
            return (
                SemanticClassification.INVALID_OR_INCOMPLETE_EVIDENCE,
                f"Revision {role.value} has no commit identity.",
            )
        if not rev.correctness.execution_valid or rev.correctness.missing_tests:
            missing_desc = (
                ", ".join(rev.correctness.missing_tests) or rev.correctness.error_diagnostic
            )
            return (
                SemanticClassification.INVALID_OR_INCOMPLETE_EVIDENCE,
                f"Incomplete/invalid correctness evidence on {role.value}: {missing_desc}",
            )

    rev_b = revisions[RevisionRole.BASE]
    rev_x = revisions[RevisionRole.BRANCH_X]
    rev_y = revisions[RevisionRole.BRANCH_Y]
    rev_xy = revisions[RevisionRole.COMBINED]

    if rev_b.correctness.failed_tests:
        failed_list = ", ".join(rev_b.correctness.failed_tests)
        return (
            SemanticClassification.PREEXISTING_BASE_FAILURE,
            f"Base revision B failed applicable check(s): {failed_list}.",
        )

    x_failed = rev_x.correctness.failed_tests
    y_failed = rev_y.correctness.failed_tests
    if x_failed and not y_failed:
        return (
            SemanticClassification.BRANCH_X_FAILURE,
            f"Branch X failed independently ({', '.join(x_failed)}) while B and Y passed.",
        )
    if y_failed and not x_failed:
        return (
            SemanticClassification.BRANCH_Y_FAILURE,
            f"Branch Y failed independently ({', '.join(y_failed)}) while B and X passed.",
        )
    if x_failed and y_failed:
        return (
            SemanticClassification.BRANCH_X_FAILURE,
            f"Independent branch failures detected in both X ({', '.join(x_failed)}) "
            f"and Y ({', '.join(y_failed)}).",
        )

    xy_failed = rev_xy.correctness.failed_tests
    if not xy_failed:
        return (
            SemanticClassification.NO_CONFLICT_DETECTED,
            "All applicable behavioral checks passed across B, X, Y, and XY.",
        )

    checks_by_id = {chk.test_id: chk for chk in checks}
    b_passed = set(rev_b.correctness.passed_tests)
    x_passed = set(rev_x.correctness.passed_tests)
    y_passed = set(rev_y.correctness.passed_tests)

    has_branch_baseline_attribution = False
    for test_id in xy_failed:
        chk = checks_by_id.get(test_id)
        requires_baseline = chk.requires_individual_branch_baseline if chk is not None else True
        if (
            test_id in b_passed or test_id in x_passed or test_id in y_passed
        ) and requires_baseline:
            has_branch_baseline_attribution = True
            break

    if has_branch_baseline_attribution:
        return (
            SemanticClassification.COMBINED_ONLY_SEMANTIC_INTERFERENCE,
            f"B, X, and Y passed applicable checks, while XY failed ({', '.join(xy_failed)}).",
        )

    return (
        SemanticClassification.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
        f"XY failed combined-only requirement(s) ({', '.join(xy_failed)}) that were inapplicable "
        "to B, X, and Y independently; individual branch attribution not established.",
    )


def compute_performance_contrast(
    *,
    scenario_id: str,
    revisions: Mapping[RevisionRole, RevisionEvaluation],
    query_budget: int,
    workload_comparable: bool = True,
) -> PerformanceContrast:
    """Compute I(X,Y) = Q(XY) - Q(X) - Q(Y) + Q(B) and budget excess separately."""
    rev_b = revisions.get(RevisionRole.BASE)
    rev_x = revisions.get(RevisionRole.BRANCH_X)
    rev_y = revisions.get(RevisionRole.BRANCH_Y)
    rev_xy = revisions.get(RevisionRole.COMBINED)

    q_b = (
        rev_b.workload.measurement.primary_cost
        if (rev_b and rev_b.workload.valid and rev_b.workload.measurement)
        else None
    )
    q_x = (
        rev_x.workload.measurement.primary_cost
        if (rev_x and rev_x.workload.valid and rev_x.workload.measurement)
        else None
    )
    q_y = (
        rev_y.workload.measurement.primary_cost
        if (rev_y and rev_y.workload.valid and rev_y.workload.measurement)
        else None
    )
    q_xy = (
        rev_xy.workload.measurement.primary_cost
        if (rev_xy and rev_xy.workload.valid and rev_xy.workload.measurement)
        else None
    )

    metric_type = (
        rev_xy.workload.measurement.metric_type
        if (rev_xy and rev_xy.workload.valid and rev_xy.workload.measurement)
        else None
    )

    abs_excess = (q_xy - query_budget) if q_xy is not None else None
    budget_violated = (q_xy > query_budget) if q_xy is not None else None

    all_revs = (rev_b, rev_x, rev_y, rev_xy)
    all_valid = all(
        r is not None and r.workload.valid and r.workload.measurement is not None for r in all_revs
    )
    workload_ids = {r.workload.workload_id for r in all_revs if r is not None}
    metric_types = {
        r.workload.measurement.metric_type
        for r in all_revs
        if r is not None and r.workload.measurement is not None
    }

    if not workload_comparable or not all_valid or len(workload_ids) != 1 or len(metric_types) != 1:
        reasons: list[str] = []
        if not workload_comparable:
            reasons.append("workload marked incomparable across revisions")
        if not all_valid:
            reasons.append("one or more revision workload observations are missing or invalid")
        if len(workload_ids) != 1:
            reasons.append("workload identities differ across revisions")
        if len(metric_types) != 1:
            reasons.append("metric types differ across revisions")
        return PerformanceContrast(
            scenario_id=scenario_id,
            comparable=False,
            metric_type=metric_type,
            q_base=q_b,
            q_x=q_x,
            q_y=q_y,
            q_xy=q_xy,
            query_budget=query_budget,
            interaction_contrast=None,
            additive_expected_cost=None,
            absolute_budget_excess=abs_excess,
            interpretation="incomparable",
            budget_violated=budget_violated,
            note="; ".join(reasons) or "Incomparable four-revision workload.",
        )

    assert q_b is not None and q_x is not None and q_y is not None and q_xy is not None
    additive_expected = q_x + q_y - q_b
    contrast = q_xy - q_x - q_y + q_b
    if contrast > 0:
        interpretation = "positive"
    elif contrast < 0:
        interpretation = "negative"
    else:
        interpretation = "zero"

    return PerformanceContrast(
        scenario_id=scenario_id,
        comparable=True,
        metric_type=metric_type,
        q_base=q_b,
        q_x=q_x,
        q_y=q_y,
        q_xy=q_xy,
        query_budget=query_budget,
        interaction_contrast=contrast,
        additive_expected_cost=additive_expected,
        absolute_budget_excess=abs_excess,
        interpretation=interpretation,
        budget_violated=budget_violated,
        note="Comparable controlled four-revision workload.",
    )


def analyze_interference(
    *,
    scenario_id: str,
    revisions: Mapping[RevisionRole, RevisionEvaluation],
    query_budget: int,
    checks: tuple[CheckDefinition, ...] = (),
    workload_comparable: bool = True,
) -> InterferenceAnalysis:
    """Combine semantic classification and performance contrast into one assessment."""
    classification, summary = classify_semantic_interference(revisions, checks=checks)
    contrast = compute_performance_contrast(
        scenario_id=scenario_id,
        revisions=revisions,
        query_budget=query_budget,
        workload_comparable=workload_comparable,
    )

    rev_xy = revisions.get(RevisionRole.COMBINED)
    xy_workload_invalid = (
        rev_xy is None or not rev_xy.workload.valid or rev_xy.workload.measurement is None
    )

    if (
        classification == SemanticClassification.INVALID_OR_INCOMPLETE_EVIDENCE
        or xy_workload_invalid
    ):
        outcome = RunOutcome.INVALID_EVIDENCE
        repair_applicable = False
    elif classification == SemanticClassification.PREEXISTING_BASE_FAILURE:
        outcome = RunOutcome.PREEXISTING_FAILURE
        repair_applicable = False
    elif classification in {
        SemanticClassification.BRANCH_X_FAILURE,
        SemanticClassification.BRANCH_Y_FAILURE,
    }:
        outcome = RunOutcome.SINGLE_BRANCH_FAILURE
        repair_applicable = False
    elif classification == SemanticClassification.NO_CONFLICT_DETECTED:
        if contrast.budget_violated:
            outcome = RunOutcome.NO_FEASIBLE_CANDIDATE_FOUND
            repair_applicable = True
        else:
            outcome = RunOutcome.NO_REPAIR_REQUIRED
            repair_applicable = False
    else:
        outcome = RunOutcome.NO_FEASIBLE_CANDIDATE_FOUND
        repair_applicable = True

    diagnostics: list[str] = []
    if contrast.budget_violated is True:
        diagnostics.append(
            f"XY query cost ({contrast.q_xy}) exceeds frozen dev budget ({query_budget})."
        )
    if not contrast.comparable:
        diagnostics.append(contrast.note)

    return InterferenceAnalysis(
        scenario_id=scenario_id,
        classification=classification,
        run_outcome=outcome,
        repair_applicable=repair_applicable,
        performance_contrast=contrast,
        attribution_summary=summary,
        diagnostics=tuple(diagnostics),
    )
