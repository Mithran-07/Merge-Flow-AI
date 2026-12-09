"""Resource and experiment-unit budget enforcement for CP3 bounded agents."""

from __future__ import annotations

import time
from typing import Any

from mergeflow.agents.models import AgentBudget, BudgetConsumption, ModelResponse


class AgentBudgetTracker:
    """Enforces frozen CP3 resource caps across model, tool, and execution calls."""

    def __init__(self, budget: AgentBudget | None = None) -> None:
        self._budget = budget or AgentBudget()
        self._start = time.monotonic()
        self._model_calls = 0
        self._validation_retries = 0
        self._candidate_proposals = 0
        self._unique_accepted_patches = 0
        self._correctness_runs = 0
        self._diagnostic_runs = 0
        self._workload_runs = 0
        self._total_units_charged = 0
        self._tool_calls = 0
        self._duplicate_proposals = 0
        self._reported_in: int | None = None
        self._reported_out: int | None = None
        self._estimated_in: int | None = None
        self._estimated_out: int | None = None
        self._exhausted = False
        self._exhaustion_reason = ""

    @property
    def budget(self) -> AgentBudget:
        return self._budget

    @property
    def exhausted(self) -> bool:
        return self._exhausted

    def elapsed_seconds(self) -> float:
        return round(time.monotonic() - self._start, 4)

    def check_wall_clock(self) -> tuple[bool, str]:
        elapsed = time.monotonic() - self._start
        if elapsed > self._budget.max_wall_clock_seconds:
            self._exhausted = True
            self._exhaustion_reason = (
                f"wall_clock_deadline ({elapsed:.2f}s > {self._budget.max_wall_clock_seconds:.2f}s)"
            )
            return False, self._exhaustion_reason
        return True, ""

    def can_call_model(self) -> tuple[bool, str]:
        ok_time, time_msg = self.check_wall_clock()
        if not ok_time:
            return False, time_msg
        if self._model_calls >= self._budget.max_model_calls:
            self._exhausted = True
            self._exhaustion_reason = (
                f"model_call_budget_exhausted ({self._model_calls}/{self._budget.max_model_calls})"
            )
            return False, self._exhaustion_reason
        return True, ""

    def record_model_response(self, resp: ModelResponse) -> None:
        self._model_calls += 1
        u = resp.usage
        if u.usage_source == "provider_reported":
            if u.input_tokens is not None:
                self._reported_in = (self._reported_in or 0) + u.input_tokens
            if u.output_tokens is not None:
                self._reported_out = (self._reported_out or 0) + u.output_tokens
        elif u.usage_source == "estimated":
            if u.input_tokens is not None:
                self._estimated_in = (self._estimated_in or 0) + u.input_tokens
            if u.output_tokens is not None:
                self._estimated_out = (self._estimated_out or 0) + u.output_tokens

    def can_retry_validation(self) -> tuple[bool, str]:
        if self._validation_retries >= self._budget.max_validation_retries:
            self._exhausted = True
            self._exhaustion_reason = (
                f"repeated_invalid_outputs ({self._validation_retries}/"
                f"{self._budget.max_validation_retries})"
            )
            return False, self._exhaustion_reason
        return True, ""

    def record_validation_retry(self) -> None:
        self._validation_retries += 1

    def can_consume_tool_call(self) -> tuple[bool, str]:
        ok_time, time_msg = self.check_wall_clock()
        if not ok_time:
            return False, time_msg
        if self._tool_calls >= self._budget.max_tool_calls:
            self._exhausted = True
            self._exhaustion_reason = (
                f"tool_call_budget_exhausted ({self._tool_calls}/{self._budget.max_tool_calls})"
            )
            return False, self._exhaustion_reason
        return True, ""

    def record_tool_call(self) -> None:
        self._tool_calls += 1

    def can_consume_diagnostic(self) -> tuple[bool, str]:
        if self._diagnostic_runs >= self._budget.max_diagnostic_runs:
            return False, (
                f"diagnostic_budget_exhausted ({self._diagnostic_runs}/"
                f"{self._budget.max_diagnostic_runs})"
            )
        return True, ""

    def record_diagnostic_run(self) -> None:
        self._diagnostic_runs += 1

    def can_propose_candidate(self) -> tuple[bool, str]:
        ok_time, time_msg = self.check_wall_clock()
        if not ok_time:
            return False, time_msg
        if self._candidate_proposals >= self._budget.max_candidates:
            self._exhausted = True
            self._exhaustion_reason = (
                f"candidate_attempt_budget_exhausted ({self._candidate_proposals}/"
                f"{self._budget.max_candidates})"
            )
            return False, self._exhaustion_reason
        return True, ""

    def record_candidate_proposal(self, *, accepted_unique: bool, duplicate: bool) -> None:
        self._candidate_proposals += 1
        if accepted_unique:
            self._unique_accepted_patches += 1
        if duplicate:
            self._duplicate_proposals += 1

    def duplicates_exhausted(self) -> bool:
        return self._duplicate_proposals >= self._budget.max_duplicate_proposals

    def can_run_correctness(self) -> tuple[bool, str]:
        if self._correctness_runs >= self._budget.max_correctness_runs:
            self._exhausted = True
            self._exhaustion_reason = (
                f"correctness_budget_exhausted ({self._correctness_runs}/"
                f"{self._budget.max_correctness_runs})"
            )
            return False, self._exhaustion_reason
        if (
            self._total_units_charged + self._budget.correctness_unit_cost
            > self._budget.max_total_units
        ):
            self._exhausted = True
            self._exhaustion_reason = (
                f"experiment_unit_budget_exhausted ({self._total_units_charged}/"
                f"{self._budget.max_total_units})"
            )
            return False, self._exhaustion_reason
        return True, ""

    def record_correctness_run(self) -> int:
        self._correctness_runs += 1
        self._total_units_charged += self._budget.correctness_unit_cost
        return self._budget.correctness_unit_cost

    def can_run_workload(self) -> tuple[bool, str]:
        if self._workload_runs >= self._budget.max_workload_runs:
            self._exhausted = True
            self._exhaustion_reason = (
                f"workload_budget_exhausted ({self._workload_runs}/"
                f"{self._budget.max_workload_runs})"
            )
            return False, self._exhaustion_reason
        if (
            self._total_units_charged + self._budget.workload_unit_cost
            > self._budget.max_total_units
        ):
            self._exhausted = True
            self._exhaustion_reason = (
                f"experiment_unit_budget_exhausted ({self._total_units_charged}/"
                f"{self._budget.max_total_units})"
            )
            return False, self._exhaustion_reason
        return True, ""

    def record_workload_run(self) -> int:
        self._workload_runs += 1
        self._total_units_charged += self._budget.workload_unit_cost
        return self._budget.workload_unit_cost

    def remaining_dict(self) -> dict[str, Any]:
        return {
            "candidates": max(0, self._budget.max_candidates - self._candidate_proposals),
            "model_calls": max(0, self._budget.max_model_calls - self._model_calls),
            "correctness_runs": max(0, self._budget.max_correctness_runs - self._correctness_runs),
            "workload_runs": max(0, self._budget.max_workload_runs - self._workload_runs),
            "total_units": max(0, self._budget.max_total_units - self._total_units_charged),
            "diagnostic_runs": max(0, self._budget.max_diagnostic_runs - self._diagnostic_runs),
            "tool_calls": max(0, self._budget.max_tool_calls - self._tool_calls),
            "wall_clock_seconds_remaining": max(
                0.0,
                round(self._budget.max_wall_clock_seconds - (time.monotonic() - self._start), 3),
            ),
        }

    def snapshot(self) -> BudgetConsumption:
        return BudgetConsumption(
            model_calls=self._model_calls,
            validation_retries=self._validation_retries,
            candidate_proposals=self._candidate_proposals,
            unique_accepted_patches=self._unique_accepted_patches,
            correctness_runs=self._correctness_runs,
            diagnostic_runs=self._diagnostic_runs,
            workload_runs=self._workload_runs,
            total_units_charged=self._total_units_charged,
            tool_calls=self._tool_calls,
            duplicate_proposals=self._duplicate_proposals,
            elapsed_seconds=self.elapsed_seconds(),
            reported_input_tokens=self._reported_in,
            reported_output_tokens=self._reported_out,
            estimated_input_tokens=self._estimated_in,
            estimated_output_tokens=self._estimated_out,
            exhausted=self._exhausted,
            exhaustion_reason=self._exhaustion_reason,
        )
