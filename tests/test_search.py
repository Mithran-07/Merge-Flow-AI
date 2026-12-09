"""Tests for fair budget accounting, policy isolation, Sequential, and Joint search."""

from __future__ import annotations

import dataclasses
import tempfile
from pathlib import Path

import pytest

from mergeflow.errors import InvalidEvidenceError
from mergeflow.models import CandidateStaticMetadata, ExperimentBudget, RunOutcome
from mergeflow.pilot.protocol import PRIMARY_BUDGET
from mergeflow.pilot.scenarios import get_scenario
from mergeflow.repository.workspace import RepositoryManager, SyntheticRepoBuilder
from mergeflow.search.base import PolicyEnvironment
from mergeflow.search.baselines import FirstCorrectPolicy, StrongSequentialPolicy
from mergeflow.search.joint import JointFeedbackPolicy
from mergeflow.verification.gate import CandidateEvaluator


def test_static_metadata_has_no_outcome_fields() -> None:
    """CandidateStaticMetadata must not carry correctness, query cost, or final labels."""
    field_names = {f.name for f in dataclasses.fields(CandidateStaticMetadata)}
    forbidden = {"eligible", "query_cost", "dev_cost", "final_outcome", "passed", "expected_cost"}
    assert field_names.isdisjoint(forbidden)


def test_policy_environment_isolation_and_duplicate_guard() -> None:
    """Separate PolicyEnvironments keep histories isolated and block duplicate probes."""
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

        env1 = PolicyEnvironment(
            scenario_id="MF-001",
            candidates=sc.candidates,
            evaluator=ce,
            query_budget=sc.dev_query_budget,
            budget=PRIMARY_BUDGET,
        )
        env2 = PolicyEnvironment(
            scenario_id="MF-001",
            candidates=sc.candidates,
            evaluator=ce,
            query_budget=sc.dev_query_budget,
            budget=PRIMARY_BUDGET,
        )
        env1.evaluate_correctness("MF-001-C1")
        assert env1.evaluation_sequence() == ("MF-001-C1",)
        assert env2.evaluation_sequence() == ()
        assert env2.usage().total_units_charged == 0

        with pytest.raises(InvalidEvidenceError):
            env1.evaluate_correctness("MF-001-C1")


def test_sequential_vs_joint_behavior_and_budget_exhaustion() -> None:
    """Verify Baseline B, Strong Sequential, Joint Feedback, and tight-budget exhaustion."""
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

        # Baseline B selects first correct (C1) and stops without optimizing
        env_b = PolicyEnvironment(
            scenario_id="MF-001",
            candidates=sc.candidates,
            evaluator=ce,
            query_budget=sc.dev_query_budget,
            budget=PRIMARY_BUDGET,
        )
        res_b = FirstCorrectPolicy().run(env_b)
        assert res_b.evaluation_sequence == ("MF-001-C1",)
        assert res_b.selected_candidate_id is None

        # Strong Sequential checks C1, measures C1 (expensive), revisits C2..C4 -> hits cap
        env_c = PolicyEnvironment(
            scenario_id="MF-001",
            candidates=sc.candidates,
            evaluator=ce,
            query_budget=sc.dev_query_budget,
            budget=PRIMARY_BUDGET,
        )
        res_c = StrongSequentialPolicy().run(env_c)
        assert res_c.search_outcome == RunOutcome.BUDGET_EXHAUSTED
        assert res_c.budget_usage.budget_exhausted is True
        assert res_c.budget_usage.candidates_touched == 4

        # Joint Feedback evaluates C1 (expensive), C2 (fast, incorrect), follows refines edge -> C5!
        env_d = PolicyEnvironment(
            scenario_id="MF-001",
            candidates=sc.candidates,
            evaluator=ce,
            query_budget=sc.dev_query_budget,
            budget=PRIMARY_BUDGET,
        )
        res_d = JointFeedbackPolicy().run(env_d)
        assert res_d.evaluation_sequence == ("MF-001-C1", "MF-001-C2", "MF-001-C5")
        assert res_d.selected_candidate_id == "MF-001-C5"
        assert res_d.search_outcome == RunOutcome.VERIFIED_FOR_SCOPE

        # Very tight budget (1 candidate) forces budget exhaustion on Joint too
        tiny_budget = ExperimentBudget(
            name="tiny_1c",
            max_candidates=1,
            max_correctness_runs=1,
            max_workload_runs=1,
            max_total_units=2,
        )
        env_tiny = PolicyEnvironment(
            scenario_id="MF-001",
            candidates=sc.candidates,
            evaluator=ce,
            query_budget=sc.dev_query_budget,
            budget=tiny_budget,
        )
        res_tiny = JointFeedbackPolicy().run(env_tiny)
        assert res_tiny.search_outcome == RunOutcome.BUDGET_EXHAUSTED
        assert res_tiny.selected_candidate_id is None
