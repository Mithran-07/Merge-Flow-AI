"""Tests for joint verification gate boundaries and independent final checks."""

from __future__ import annotations

import tempfile
from pathlib import Path

from mergeflow.models import (
    CorrectnessObservation,
    MetricType,
    QueryMeasurement,
    RejectionReason,
    RunOutcome,
    WorkloadObservation,
)
from mergeflow.pilot.protocol import PRIMARY_BUDGET
from mergeflow.pilot.scenarios import get_scenario
from mergeflow.repository.workspace import RepositoryManager, SyntheticRepoBuilder
from mergeflow.search.base import PolicyEnvironment
from mergeflow.search.baselines import StrongSequentialPolicy
from mergeflow.search.joint import JointFeedbackPolicy
from mergeflow.verification.gate import (
    CandidateEvaluator,
    evaluate_eligibility,
    run_independent_final_evaluation,
)


def _obs_corr(
    *, passed: bool = True, protected: bool = True, missing: tuple[str, ...] = ()
) -> CorrectnessObservation:
    return CorrectnessObservation(
        target_id="C",
        execution_valid=not missing,
        all_required_passed=passed and not missing,
        protected_preserved=protected and not missing,
        applicable_tests=("t1",),
        passed_tests=("t1",) if (passed and not missing) else (),
        failed_tests=() if (passed or missing) else ("t1",),
        inapplicable_tests=(),
        missing_tests=missing,
        results=(),
    )


def _obs_wl(*, cost: int | None = 4, valid: bool = True) -> WorkloadObservation:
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
            setup_statements=0,
            warmup_statements=0,
            convention_id="sqlite3-trace-stmt-v1",
        )
        if (valid and cost is not None)
        else None
    )
    return WorkloadObservation(
        target_id="C", workload_id="wl", valid=valid and cost is not None, measurement=meas
    )


def test_eligibility_gate_rules_and_exact_boundary() -> None:
    """Verify exact budget boundary (== passes, +1 fails) and rejection classifications."""
    at_boundary = evaluate_eligibility(
        patch_applied=True,
        patch_error="",
        correctness=_obs_corr(passed=True, protected=True),
        workload=_obs_wl(cost=4),
        query_budget=4,
    )
    assert at_boundary.eligible is True
    assert at_boundary.rejection_reasons == ()

    over_by_one = evaluate_eligibility(
        patch_applied=True,
        patch_error="",
        correctness=_obs_corr(passed=True, protected=True),
        workload=_obs_wl(cost=5),
        query_budget=4,
    )
    assert over_by_one.eligible is False
    assert RejectionReason.PERFORMANCE_BUDGET_EXCEEDED in over_by_one.rejection_reasons

    fast_incorrect = evaluate_eligibility(
        patch_applied=True,
        patch_error="",
        correctness=_obs_corr(passed=False, protected=False),
        workload=_obs_wl(cost=1),
        query_budget=4,
    )
    assert fast_incorrect.eligible is False
    assert RejectionReason.CORRECTNESS_FAILURE in fast_incorrect.rejection_reasons
    assert RejectionReason.PROTECTED_FEATURE_VIOLATION in fast_incorrect.rejection_reasons

    missing_ev = evaluate_eligibility(
        patch_applied=True,
        patch_error="",
        correctness=_obs_corr(missing=("t_req",)),
        workload=None,
        query_budget=4,
    )
    assert missing_ev.eligible is False
    assert RejectionReason.MISSING_REQUIRED_MEASUREMENT in missing_ev.rejection_reasons

    invalid_wl = evaluate_eligibility(
        patch_applied=True,
        patch_error="",
        correctness=_obs_corr(passed=True),
        workload=_obs_wl(cost=None, valid=False),
        query_budget=4,
    )
    assert invalid_wl.eligible is False
    assert RejectionReason.INVALID_WORKLOAD in invalid_wl.rejection_reasons

    impossible_budget = evaluate_eligibility(
        patch_applied=True,
        patch_error="",
        correctness=_obs_corr(passed=True),
        workload=_obs_wl(cost=1),
        query_budget=0,
    )
    assert impossible_budget.eligible is False
    assert RejectionReason.PERFORMANCE_BUDGET_EXCEEDED in impossible_budget.rejection_reasons


def test_independent_final_evaluation_catches_dev_only_hardcode() -> None:
    """MF-001-C7 passes dev checks on electronics but fails held-out final checks."""
    sc = get_scenario("MF-001")
    c7 = next(c for c in sc.candidates if c.metadata.candidate_id == "MF-001-C7")
    builder = SyntheticRepoBuilder()
    with tempfile.TemporaryDirectory() as td:
        info = builder.build_fixture_repo(
            scenario_id="MF-001",
            repo_dir=Path(td) / "repo",
            base_files=sc.base_files,
            branch_x_files=sc.branch_x_files,
            branch_y_files=sc.branch_y_files,
        )
        rm = RepositoryManager(Path(info.repo_dir))
        final_res = run_independent_final_evaluation(
            repo_manager=rm,
            repo_info=info,
            scenario=sc,
            candidate=c7,
        )
        assert final_res.executed is True
        assert final_res.outcome == RunOutcome.HELD_OUT_FAILED


def test_no_retry_after_independent_final_failure() -> None:
    """Policy cannot retry after independent held-out final evaluation rejects selection."""
    sc = get_scenario("MF-001")
    c7 = next(c for c in sc.candidates if c.metadata.candidate_id == "MF-001-C7")
    builder = SyntheticRepoBuilder()
    with tempfile.TemporaryDirectory() as td:
        info = builder.build_fixture_repo(
            scenario_id="MF-001",
            repo_dir=Path(td) / "repo",
            base_files=sc.base_files,
            branch_x_files=sc.branch_x_files,
            branch_y_files=sc.branch_y_files,
        )
        rm = RepositoryManager(Path(info.repo_dir))
        ce = CandidateEvaluator(repo_manager=rm, repo_info=info, scenario=sc)
        env = PolicyEnvironment(
            scenario_id="MF-001",
            candidates=(c7,),
            evaluator=ce,
            query_budget=sc.dev_query_budget,
            budget=PRIMARY_BUDGET,
        )
        policy_res = JointFeedbackPolicy().run(env, applicable_task=True)
        assert policy_res.selected_candidate_id == "MF-001-C7"
        assert policy_res.evaluation_sequence == ("MF-001-C7",)
        assert policy_res.budget_usage.proposals == 1

        final_res = run_independent_final_evaluation(
            repo_manager=rm,
            repo_info=info,
            scenario=sc,
            candidate=c7,
        )
        assert final_res.outcome == RunOutcome.HELD_OUT_FAILED
        assert policy_res.budget_usage.proposals == 1
        assert policy_res.evaluation_sequence == ("MF-001-C7",)


def test_search_under_impossible_query_budget_rejects_all() -> None:
    """Impossible query_budget=0 prevents either policy from selecting any candidate."""
    sc = get_scenario("MF-001")
    builder = SyntheticRepoBuilder()
    with tempfile.TemporaryDirectory() as td:
        info = builder.build_fixture_repo(
            scenario_id="MF-001",
            repo_dir=Path(td) / "repo",
            base_files=sc.base_files,
            branch_x_files=sc.branch_x_files,
            branch_y_files=sc.branch_y_files,
        )
        rm = RepositoryManager(Path(info.repo_dir))
        ce = CandidateEvaluator(repo_manager=rm, repo_info=info, scenario=sc)

        for policy in (StrongSequentialPolicy(), JointFeedbackPolicy()):
            env = PolicyEnvironment(
                scenario_id="MF-001",
                candidates=sc.candidates,
                evaluator=ce,
                query_budget=0,
                budget=PRIMARY_BUDGET,
            )
            res = policy.run(env, applicable_task=True)
            assert res.selected_candidate_id is None
            assert res.search_outcome in {
                RunOutcome.BUDGET_EXHAUSTED,
                RunOutcome.NO_FEASIBLE_CANDIDATE_FOUND,
            }
