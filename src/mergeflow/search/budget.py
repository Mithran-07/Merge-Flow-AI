"""Shared deterministic resource accounting for candidate search policies."""

from __future__ import annotations

import time

from mergeflow.errors import BudgetExhaustedError
from mergeflow.models import BudgetUsage, ExperimentBudget


class BudgetTracker:
    """Enforces frozen candidate, correctness, workload, and total unit limits."""

    def __init__(self, budget: ExperimentBudget) -> None:
        self._budget = budget
        self._started_at = time.perf_counter()
        self._touched_candidates: set[str] = set()
        self._proposals = 0
        self._correctness_runs = 0
        self._workload_runs = 0
        self._total_units = 0
        self._exhausted = False

    @property
    def budget(self) -> ExperimentBudget:
        """Return the frozen budget limits."""
        return self._budget

    def can_charge(
        self,
        candidate_id: str,
        *,
        correctness_runs: int = 0,
        workload_runs: int = 0,
    ) -> bool:
        """Return True if charging these operations stays within all frozen limits."""
        new_cand = 0 if candidate_id in self._touched_candidates else 1
        if len(self._touched_candidates) + new_cand > self._budget.max_candidates:
            return False
        if self._correctness_runs + correctness_runs > self._budget.max_correctness_runs:
            return False
        if self._workload_runs + workload_runs > self._budget.max_workload_runs:
            return False
        unit_delta = (
            correctness_runs * self._budget.correctness_unit_cost
            + workload_runs * self._budget.workload_unit_cost
        )
        return self._total_units + unit_delta <= self._budget.max_total_units

    def mark_exhausted(self) -> None:
        """Explicitly mark that a requested action could not fit in remaining budget."""
        self._exhausted = True

    def charge(
        self,
        candidate_id: str,
        *,
        correctness_runs: int = 0,
        workload_runs: int = 0,
    ) -> None:
        """Charge resources for an evaluation step or raise BudgetExhaustedError."""
        if not self.can_charge(
            candidate_id,
            correctness_runs=correctness_runs,
            workload_runs=workload_runs,
        ):
            self._exhausted = True
            raise BudgetExhaustedError(
                f"Budget {self._budget.name!r} exhausted attempting {candidate_id}"
            )
        if candidate_id not in self._touched_candidates:
            self._touched_candidates.add(candidate_id)
            self._proposals += 1
        self._correctness_runs += correctness_runs
        self._workload_runs += workload_runs
        self._total_units += (
            correctness_runs * self._budget.correctness_unit_cost
            + workload_runs * self._budget.workload_unit_cost
        )

    def usage(self) -> BudgetUsage:
        """Return an immutable snapshot of charged resources."""
        return BudgetUsage(
            proposals=self._proposals,
            correctness_runs=self._correctness_runs,
            workload_runs=self._workload_runs,
            total_units_charged=self._total_units,
            candidates_touched=len(self._touched_candidates),
            elapsed_seconds=round(time.perf_counter() - self._started_at, 6),
            budget_exhausted=self._exhausted,
        )
