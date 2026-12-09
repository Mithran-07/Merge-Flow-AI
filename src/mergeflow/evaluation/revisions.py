"""Four-revision evaluator executing B, X, Y, and XY in isolated snapshots."""

from __future__ import annotations

import platform
import sqlite3

from mergeflow.evaluation.correctness import (
    ScenarioSpec,
    evaluate_correctness_suite,
    execute_workload,
)
from mergeflow.models import (
    CorrectnessObservation,
    FixtureRepoInfo,
    RevisionEvaluation,
    RevisionRole,
    WorkloadObservation,
)
from mergeflow.repository.workspace import RepositoryManager


class FourRevisionEvaluator:
    """Evaluates B, X, Y, and XY independently using fresh disposable checkouts."""

    def evaluate_revision(
        self,
        *,
        repo_manager: RepositoryManager,
        repo_info: FixtureRepoInfo,
        scenario: ScenarioSpec,
        role: RevisionRole,
    ) -> RevisionEvaluation:
        """Evaluate one revision role (B, X, Y, or XY) under fresh state."""
        commit_sha = repo_info.sha_for_role(role)
        env_meta = (
            ("python_version", platform.python_version()),
            ("sqlite_version", sqlite3.sqlite_version),
            ("metric_type", scenario.dev_workload.metric_type.value),
        )
        required_ids = scenario.revision_required_tests.get(role, ())
        inapplicable_ids = scenario.revision_inapplicable_tests.get(role, ())

        if commit_sha is None:
            missing_obs = CorrectnessObservation(
                target_id=role.value,
                execution_valid=False,
                all_required_passed=False,
                protected_preserved=False,
                applicable_tests=(),
                passed_tests=(),
                failed_tests=(),
                inapplicable_tests=tuple(inapplicable_ids),
                missing_tests=tuple(t for t in required_ids if t not in inapplicable_ids),
                results=(),
                error_diagnostic=f"Revision {role.value} has no valid commit SHA",
            )
            missing_wl = WorkloadObservation(
                target_id=role.value,
                workload_id=scenario.dev_workload.workload_id,
                valid=False,
                measurement=None,
                error_diagnostic=f"Revision {role.value} has no valid commit SHA",
            )
            return RevisionEvaluation(
                scenario_id=scenario.scenario_id,
                role=role,
                commit_sha=None,
                correctness=missing_obs,
                workload=missing_wl,
                environment_metadata=env_meta,
            )

        with repo_manager.checkout_disposable_snapshot(commit_sha) as snapshot_dir:
            correctness = evaluate_correctness_suite(
                target_id=role.value,
                snapshot_dir=snapshot_dir,
                checks=scenario.dev_checks,
                required_test_ids=required_ids,
                inapplicable_test_ids=inapplicable_ids,
            )
            workload = execute_workload(
                target_id=role.value,
                snapshot_dir=snapshot_dir,
                workload=scenario.dev_workload,
            )

        return RevisionEvaluation(
            scenario_id=scenario.scenario_id,
            role=role,
            commit_sha=commit_sha,
            correctness=correctness,
            workload=workload,
            environment_metadata=env_meta,
        )

    def evaluate_all(
        self,
        *,
        repo_manager: RepositoryManager,
        repo_info: FixtureRepoInfo,
        scenario: ScenarioSpec,
    ) -> dict[RevisionRole, RevisionEvaluation]:
        """Evaluate B, X, Y, and XY sequentially under isolated fresh checkouts."""
        results: dict[RevisionRole, RevisionEvaluation] = {}
        for role in (
            RevisionRole.BASE,
            RevisionRole.BRANCH_X,
            RevisionRole.BRANCH_Y,
            RevisionRole.COMBINED,
        ):
            results[role] = self.evaluate_revision(
                repo_manager=repo_manager,
                repo_info=repo_info,
                scenario=scenario,
                role=role,
            )
        return results
