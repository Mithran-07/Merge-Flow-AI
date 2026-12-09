"""Isolated policy execution environment enforcing equal access and accounting."""

from __future__ import annotations

from collections.abc import Sequence

from mergeflow.errors import InvalidEvidenceError
from mergeflow.models import (
    BudgetUsage,
    CandidateExecutionRecord,
    CandidatePatch,
    CandidateStaticMetadata,
    CorrectnessObservation,
    EligibilityResult,
    ExperimentBudget,
    WorkloadObservation,
)
from mergeflow.search.budget import BudgetTracker
from mergeflow.search.candidates import CandidateGraph, strip_to_static_metadata
from mergeflow.verification.gate import CandidateEvaluator, evaluate_eligibility


class PolicyEnvironment:
    """Isolated sandboxed view for a single search policy on one scenario.

    Exposes only static candidate metadata, development correctness/workload
    probes, and shared budget accounting. Never exposes hidden final checks or
    measurements collected by other policies.
    """

    def __init__(
        self,
        *,
        scenario_id: str,
        candidates: Sequence[CandidatePatch],
        evaluator: CandidateEvaluator,
        query_budget: int,
        budget: ExperimentBudget,
    ) -> None:
        self._scenario_id = scenario_id
        self._candidates_by_id = {c.metadata.candidate_id: c for c in candidates}
        self._static = strip_to_static_metadata(candidates)
        self._graph = CandidateGraph(self._static)
        self._evaluator = evaluator
        self._query_budget = query_budget
        self._tracker = BudgetTracker(budget)

        self._patch_applied: dict[str, bool] = {}
        self._patch_errors: dict[str, str] = {}
        self._correctness: dict[str, CorrectnessObservation | None] = {}
        self._workload: dict[str, WorkloadObservation | None] = {}
        self._eligibility: dict[str, EligibilityResult] = {}
        self._sequence: list[str] = []
        self._actions: list[str] = []

    @property
    def scenario_id(self) -> str:
        """Return scenario identifier."""
        return self._scenario_id

    @property
    def query_budget(self) -> int:
        """Return frozen development query budget."""
        return self._query_budget

    @property
    def static_candidates(self) -> tuple[CandidateStaticMetadata, ...]:
        """Return static candidate metadata in frozen initial order."""
        return self._static

    @property
    def graph(self) -> CandidateGraph:
        """Return read-only static candidate graph."""
        return self._graph

    def usage(self) -> BudgetUsage:
        """Return current resource usage."""
        return self._tracker.usage()

    def can_evaluate_correctness(self, candidate_id: str) -> bool:
        """Check whether budget permits evaluating development correctness."""
        return candidate_id not in self._correctness and self._tracker.can_charge(
            candidate_id, correctness_runs=1
        )

    def can_evaluate_workload(self, candidate_id: str) -> bool:
        """Check whether budget permits evaluating development workload."""
        return candidate_id not in self._workload and self._tracker.can_charge(
            candidate_id, workload_runs=1
        )

    def can_evaluate_both(self, candidate_id: str) -> bool:
        """Check whether budget permits evaluating both correctness and workload."""
        return (
            candidate_id not in self._correctness
            and candidate_id not in self._workload
            and self._tracker.can_charge(candidate_id, correctness_runs=1, workload_runs=1)
        )

    def mark_budget_exhausted(self) -> None:
        """Record that search terminated due to budget exhaustion."""
        self._tracker.mark_exhausted()

    def _require_candidate(self, candidate_id: str) -> CandidatePatch:
        if candidate_id not in self._candidates_by_id:
            raise InvalidEvidenceError(f"Unknown candidate ID {candidate_id!r}")
        return self._candidates_by_id[candidate_id]

    def _record_touch(self, candidate_id: str) -> None:
        if candidate_id not in self._sequence:
            self._sequence.append(candidate_id)

    def evaluate_correctness(self, candidate_id: str) -> CorrectnessObservation | None:
        """Run development correctness checks for ``candidate_id`` once."""
        if candidate_id in self._correctness:
            raise InvalidEvidenceError(f"Duplicate correctness evaluation for {candidate_id}")
        cand = self._require_candidate(candidate_id)
        self._tracker.charge(candidate_id, correctness_runs=1)
        self._record_touch(candidate_id)
        applied, err, obs = self._evaluator.run_correctness_only(cand)
        self._patch_applied[candidate_id] = applied
        if err:
            self._patch_errors[candidate_id] = err
        self._correctness[candidate_id] = obs
        self._actions.append(f"correctness:{candidate_id}")
        return obs

    def evaluate_workload(self, candidate_id: str) -> WorkloadObservation | None:
        """Run development workload measurement for ``candidate_id`` once."""
        if candidate_id in self._workload:
            raise InvalidEvidenceError(f"Duplicate workload evaluation for {candidate_id}")
        cand = self._require_candidate(candidate_id)
        self._tracker.charge(candidate_id, workload_runs=1)
        self._record_touch(candidate_id)
        applied, err, wl = self._evaluator.run_workload_only(cand)
        prev_applied = self._patch_applied.get(candidate_id, True)
        self._patch_applied[candidate_id] = prev_applied and applied
        if err:
            self._patch_errors[candidate_id] = err
        self._workload[candidate_id] = wl
        self._actions.append(f"workload:{candidate_id}")
        return wl

    def evaluate_both(self, candidate_id: str) -> CandidateExecutionRecord:
        """Run both dev correctness and workload in one candidate snapshot."""
        if candidate_id in self._correctness or candidate_id in self._workload:
            raise InvalidEvidenceError(f"Duplicate full evaluation for {candidate_id}")
        cand = self._require_candidate(candidate_id)
        self._tracker.charge(candidate_id, correctness_runs=1, workload_runs=1)
        self._record_touch(candidate_id)
        rec = self._evaluator.run_both(cand, query_budget=self._query_budget)
        self._patch_applied[candidate_id] = rec.patch_applied
        self._patch_errors[candidate_id] = rec.patch_error
        self._correctness[candidate_id] = rec.correctness
        self._workload[candidate_id] = rec.workload
        self._eligibility[candidate_id] = rec.eligibility
        self._actions.append(f"both:{candidate_id}")
        return rec

    def check_dev_gate(self, candidate_id: str) -> EligibilityResult:
        """Compute deterministic development eligibility for an evaluated candidate."""
        if candidate_id in self._eligibility:
            return self._eligibility[candidate_id]
        if candidate_id not in self._correctness or candidate_id not in self._workload:
            raise InvalidEvidenceError(
                f"Cannot evaluate dev gate for {candidate_id} without correctness and workload."
            )
        elig = evaluate_eligibility(
            patch_applied=self._patch_applied.get(candidate_id, False),
            patch_error=self._patch_errors.get(candidate_id, ""),
            correctness=self._correctness[candidate_id],
            workload=self._workload[candidate_id],
            query_budget=self._query_budget,
        )
        self._eligibility[candidate_id] = elig
        return elig

    def candidate_records(self) -> tuple[CandidateExecutionRecord, ...]:
        """Return records for all candidates touched by this policy."""
        records: list[CandidateExecutionRecord] = []
        for cid in self._sequence:
            if cid in self._eligibility:
                elig = self._eligibility[cid]
            else:
                elig = evaluate_eligibility(
                    patch_applied=self._patch_applied.get(cid, False),
                    patch_error=self._patch_errors.get(cid, ""),
                    correctness=self._correctness.get(cid),
                    workload=self._workload.get(cid),
                    query_budget=self._query_budget,
                )
            records.append(
                CandidateExecutionRecord(
                    candidate_id=cid,
                    scenario_id=self._scenario_id,
                    patch_applied=self._patch_applied.get(cid, False),
                    patch_error=self._patch_errors.get(cid, ""),
                    correctness=self._correctness.get(cid),
                    workload=self._workload.get(cid),
                    eligibility=elig,
                )
            )
        return tuple(records)

    def evaluation_sequence(self) -> tuple[str, ...]:
        """Return ordered candidate IDs evaluated by this policy."""
        return tuple(self._sequence)

    def action_log(self) -> tuple[str, ...]:
        """Return ordered probe actions executed by this policy."""
        return tuple(self._actions)
