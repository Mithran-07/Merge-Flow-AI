"""Joint eligibility gate, shared candidate runner, and independent final checks."""

from __future__ import annotations

import hashlib

from mergeflow.errors import MergeFlowError, PatchApplicationError, PatchValidationError
from mergeflow.evaluation.correctness import (
    ScenarioSpec,
    evaluate_correctness_suite,
    execute_workload,
)
from mergeflow.models import (
    CandidateExecutionRecord,
    CandidatePatch,
    CorrectnessObservation,
    EligibilityResult,
    FinalEvaluationResult,
    FixtureRepoInfo,
    RejectionReason,
    RevisionRole,
    RunOutcome,
    WorkloadObservation,
)
from mergeflow.repository.workspace import RepositoryManager


def compute_patch_hash(patch_diff: str) -> str:
    """Return canonical SHA-256 hex digest for a candidate unified diff."""
    return hashlib.sha256(patch_diff.encode("utf-8")).hexdigest()


def evaluate_eligibility(
    *,
    patch_applied: bool,
    patch_error: str,
    correctness: CorrectnessObservation | None,
    workload: WorkloadObservation | None,
    query_budget: int,
    infrastructure_error: bool = False,
) -> EligibilityResult:
    """Apply the strict deterministic joint candidate acceptance rule."""
    reasons: list[RejectionReason] = []

    if not patch_applied:
        if "disallowed" in patch_error.lower() or "unsafe" in patch_error.lower():
            reasons.append(RejectionReason.PROTECTED_FEATURE_VIOLATION)
        reasons.append(RejectionReason.PATCH_APPLICATION_FAILURE)

    if infrastructure_error:
        reasons.append(RejectionReason.INFRASTRUCTURE_FAILURE)

    corr_valid = False
    corr_passed = False
    protected_ok = False
    if correctness is None:
        reasons.append(RejectionReason.MISSING_REQUIRED_MEASUREMENT)
    else:
        if correctness.missing_tests:
            reasons.append(RejectionReason.MISSING_REQUIRED_MEASUREMENT)
        if not correctness.execution_valid:
            reasons.append(RejectionReason.INFRASTRUCTURE_FAILURE)
        corr_valid = correctness.execution_valid and not correctness.missing_tests
        protected_ok = correctness.protected_preserved and corr_valid
        if not correctness.protected_preserved:
            reasons.append(RejectionReason.PROTECTED_FEATURE_VIOLATION)
        corr_passed = correctness.all_required_passed
        if not corr_passed:
            reasons.append(RejectionReason.CORRECTNESS_FAILURE)

    wl_valid = False
    measured_cost: int | None = None
    within_budget = False
    if workload is None:
        reasons.append(RejectionReason.MISSING_REQUIRED_MEASUREMENT)
    elif not workload.valid or workload.measurement is None:
        reasons.append(RejectionReason.INVALID_WORKLOAD)
    else:
        wl_valid = True
        measured_cost = workload.measurement.primary_cost
        within_budget = measured_cost <= query_budget
        if not within_budget:
            reasons.append(RejectionReason.PERFORMANCE_BUDGET_EXCEEDED)

    valid_execution = patch_applied and not infrastructure_error and corr_valid and wl_valid
    eligible = valid_execution and corr_passed and within_budget and protected_ok

    deduped_reasons: list[RejectionReason] = []
    for reason in reasons:
        if reason not in deduped_reasons:
            deduped_reasons.append(reason)

    return EligibilityResult(
        eligible=eligible,
        valid_execution=valid_execution,
        required_correctness_checks_pass=corr_passed,
        within_query_budget=within_budget,
        protected_requirements_preserved=protected_ok,
        measured_query_cost=measured_cost,
        frozen_query_budget=query_budget,
        rejection_reasons=tuple(deduped_reasons),
    )


class CandidateEvaluator:
    """Shared candidate execution engine applied identically across all policies."""

    def __init__(
        self,
        *,
        repo_manager: RepositoryManager,
        repo_info: FixtureRepoInfo,
        scenario: ScenarioSpec,
    ) -> None:
        self._repo_manager = repo_manager
        self._repo_info = repo_info
        self._scenario = scenario

    def _starting_commit(self, candidate: CandidatePatch) -> str:
        sha = self._repo_info.sha_for_role(candidate.metadata.starting_revision)
        if sha is None:
            raise PatchApplicationError(
                f"Starting revision {candidate.metadata.starting_revision.value} is unavailable."
            )
        return sha

    def run_correctness_only(
        self,
        candidate: CandidatePatch,
    ) -> tuple[bool, str, CorrectnessObservation | None]:
        """Apply a candidate patch in a fresh snapshot and execute dev checks only."""
        cid = candidate.metadata.candidate_id
        try:
            start_sha = self._starting_commit(candidate)
            with self._repo_manager.checkout_disposable_snapshot(start_sha) as snap_dir:
                self._repo_manager.apply_candidate_patch(
                    snap_dir,
                    candidate.patch_diff,
                    self._scenario.allowed_patch_paths,
                )
                required_ids = self._scenario.revision_required_tests.get(
                    RevisionRole.COMBINED,
                    (),
                )
                inapplicable_ids = self._scenario.revision_inapplicable_tests.get(
                    RevisionRole.COMBINED,
                    (),
                )
                obs = evaluate_correctness_suite(
                    target_id=cid,
                    snapshot_dir=snap_dir,
                    checks=self._scenario.dev_checks,
                    required_test_ids=required_ids,
                    inapplicable_test_ids=inapplicable_ids,
                )
                return True, "", obs
        except (PatchValidationError, PatchApplicationError, MergeFlowError) as exc:
            return False, str(exc), None

    def run_workload_only(
        self,
        candidate: CandidatePatch,
    ) -> tuple[bool, str, WorkloadObservation | None]:
        """Apply a candidate patch in a fresh snapshot and run dev workload only."""
        cid = candidate.metadata.candidate_id
        try:
            start_sha = self._starting_commit(candidate)
            with self._repo_manager.checkout_disposable_snapshot(start_sha) as snap_dir:
                self._repo_manager.apply_candidate_patch(
                    snap_dir,
                    candidate.patch_diff,
                    self._scenario.allowed_patch_paths,
                )
                wl = execute_workload(
                    target_id=cid,
                    snapshot_dir=snap_dir,
                    workload=self._scenario.dev_workload,
                )
                return True, "", wl
        except (PatchValidationError, PatchApplicationError, MergeFlowError) as exc:
            return False, str(exc), None

    def run_both(
        self,
        candidate: CandidatePatch,
        *,
        query_budget: int | None = None,
    ) -> CandidateExecutionRecord:
        """Apply a candidate patch once and execute both dev checks and dev workload."""
        cid = candidate.metadata.candidate_id
        effective_budget = self._scenario.dev_query_budget if query_budget is None else query_budget
        try:
            start_sha = self._starting_commit(candidate)
            with self._repo_manager.checkout_disposable_snapshot(start_sha) as snap_dir:
                self._repo_manager.apply_candidate_patch(
                    snap_dir,
                    candidate.patch_diff,
                    self._scenario.allowed_patch_paths,
                )
                required_ids = self._scenario.revision_required_tests.get(
                    RevisionRole.COMBINED,
                    (),
                )
                inapplicable_ids = self._scenario.revision_inapplicable_tests.get(
                    RevisionRole.COMBINED,
                    (),
                )
                corr = evaluate_correctness_suite(
                    target_id=cid,
                    snapshot_dir=snap_dir,
                    checks=self._scenario.dev_checks,
                    required_test_ids=required_ids,
                    inapplicable_test_ids=inapplicable_ids,
                )
                wl = execute_workload(
                    target_id=cid,
                    snapshot_dir=snap_dir,
                    workload=self._scenario.dev_workload,
                )
        except (PatchValidationError, PatchApplicationError, MergeFlowError) as exc:
            err = str(exc)
            eligibility = evaluate_eligibility(
                patch_applied=False,
                patch_error=err,
                correctness=None,
                workload=None,
                query_budget=effective_budget,
            )
            return CandidateExecutionRecord(
                candidate_id=cid,
                scenario_id=self._scenario.scenario_id,
                patch_applied=False,
                patch_error=err,
                correctness=None,
                workload=None,
                eligibility=eligibility,
            )

        eligibility = evaluate_eligibility(
            patch_applied=True,
            patch_error="",
            correctness=corr,
            workload=wl,
            query_budget=effective_budget,
        )
        return CandidateExecutionRecord(
            candidate_id=cid,
            scenario_id=self._scenario.scenario_id,
            patch_applied=True,
            patch_error="",
            correctness=corr,
            workload=wl,
            eligibility=eligibility,
        )


def run_independent_final_evaluation(
    *,
    repo_manager: RepositoryManager,
    repo_info: FixtureRepoInfo,
    scenario: ScenarioSpec,
    candidate: CandidatePatch,
) -> FinalEvaluationResult:
    """Independently reconstruct a selected candidate and run held-out checks & workload."""
    cid = candidate.metadata.candidate_id
    actual_hash = compute_patch_hash(candidate.patch_diff)
    if actual_hash != candidate.metadata.patch_hash:
        return FinalEvaluationResult(
            scenario_id=scenario.scenario_id,
            candidate_id=cid,
            executed=False,
            outcome=RunOutcome.INVALID_EVIDENCE,
            correctness=None,
            workload=None,
            eligibility=None,
            final_workload_id=scenario.final_workload.workload_id,
            final_query_budget=scenario.final_query_budget,
            error_diagnostic="Candidate patch_hash mismatch during final evaluation.",
        )

    start_sha = repo_info.sha_for_role(candidate.metadata.starting_revision)
    if start_sha is None:
        missing_role = candidate.metadata.starting_revision.value
        return FinalEvaluationResult(
            scenario_id=scenario.scenario_id,
            candidate_id=cid,
            executed=False,
            outcome=RunOutcome.INFRASTRUCTURE_ERROR,
            correctness=None,
            workload=None,
            eligibility=None,
            final_workload_id=scenario.final_workload.workload_id,
            final_query_budget=scenario.final_query_budget,
            error_diagnostic=f"Missing starting revision {missing_role}",
        )

    try:
        with repo_manager.checkout_disposable_snapshot(start_sha) as snap_dir:
            repo_manager.apply_candidate_patch(
                snap_dir,
                candidate.patch_diff,
                scenario.allowed_patch_paths,
            )
            final_required_ids = tuple(chk.test_id for chk in scenario.final_checks)
            corr = evaluate_correctness_suite(
                target_id=f"{cid}:final",
                snapshot_dir=snap_dir,
                checks=scenario.final_checks,
                required_test_ids=final_required_ids,
                inapplicable_test_ids=(),
            )
            wl = execute_workload(
                target_id=f"{cid}:final",
                snapshot_dir=snap_dir,
                workload=scenario.final_workload,
            )
    except (PatchValidationError, PatchApplicationError, MergeFlowError) as exc:
        err = str(exc)
        elig = evaluate_eligibility(
            patch_applied=False,
            patch_error=err,
            correctness=None,
            workload=None,
            query_budget=scenario.final_query_budget,
        )
        return FinalEvaluationResult(
            scenario_id=scenario.scenario_id,
            candidate_id=cid,
            executed=False,
            outcome=RunOutcome.INFRASTRUCTURE_ERROR,
            correctness=None,
            workload=None,
            eligibility=elig,
            final_workload_id=scenario.final_workload.workload_id,
            final_query_budget=scenario.final_query_budget,
            error_diagnostic=err,
        )

    elig = evaluate_eligibility(
        patch_applied=True,
        patch_error="",
        correctness=corr,
        workload=wl,
        query_budget=scenario.final_query_budget,
    )

    if elig.eligible:
        outcome = RunOutcome.VERIFIED_FOR_SCOPE
    elif not elig.valid_execution:
        outcome = RunOutcome.INVALID_EVIDENCE
    else:
        outcome = RunOutcome.HELD_OUT_FAILED

    return FinalEvaluationResult(
        scenario_id=scenario.scenario_id,
        candidate_id=cid,
        executed=True,
        outcome=outcome,
        correctness=corr,
        workload=wl,
        eligibility=elig,
        final_workload_id=scenario.final_workload.workload_id,
        final_query_budget=scenario.final_query_budget,
        error_diagnostic="",
    )
