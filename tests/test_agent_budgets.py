"""Tests for CP3 AgentBudgetTracker enforcement and token usage accounting."""

from __future__ import annotations

import time

from mergeflow.agents.budgets import AgentBudgetTracker
from mergeflow.agents.models import (
    AgentBudget,
    ModelResponse,
    ModelUsage,
    ValidationStatus,
)
from mergeflow.agents.strategies import DEFAULT_MATCHED_BUDGET, STRATEGY_DEFINITIONS


def _fake_resp(usage_source: str, in_tok: int | None, out_tok: int | None) -> ModelResponse:
    return ModelResponse(
        request_id="req-x",
        provider_name="test",
        is_mock=(usage_source == "estimated"),
        requested_model_id="m1",
        observed_model_id="m1",
        structured_output={},
        raw_output="{}",
        finish_reason="stop",
        latency_ms=1.0,
        usage=ModelUsage(
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=(in_tok + out_tok)
            if (in_tok is not None and out_tok is not None)
            else None,
            usage_source=usage_source,
        ),
        validation_status=ValidationStatus.VALID,
    )


def test_budget_tracker_enforces_all_limits_and_separates_usage_sources() -> None:
    """Verify unit, call, retry, tool, duplicate, deadline caps, and usage sources."""
    assert len(STRATEGY_DEFINITIONS) == 4
    assert DEFAULT_MATCHED_BUDGET.max_candidates == 4
    assert DEFAULT_MATCHED_BUDGET.max_total_units == 8

    b = AgentBudget(
        max_candidates=2,
        max_model_calls=3,
        max_validation_retries=1,
        max_correctness_runs=2,
        max_workload_runs=1,
        max_total_units=3,
        max_diagnostic_runs=1,
        max_tool_calls=2,
        max_duplicate_proposals=1,
        max_wall_clock_seconds=5.0,
    )
    tracker = AgentBudgetTracker(b)

    assert tracker.can_call_model()[0] is True
    tracker.record_model_response(_fake_resp("provider_reported", 100, 25))
    tracker.record_model_response(_fake_resp("estimated", 40, 10))
    tracker.record_model_response(_fake_resp("unknown", None, None))
    assert tracker.can_call_model()[0] is False  # 3/3

    assert tracker.can_retry_validation()[0] is True
    tracker.record_validation_retry()
    assert tracker.can_retry_validation()[0] is False  # 1/1

    assert tracker.can_consume_diagnostic()[0] is True
    tracker.record_diagnostic_run()
    assert tracker.can_consume_diagnostic()[0] is False

    assert tracker.can_consume_tool_call()[0] is True
    tracker.record_tool_call()
    tracker.record_tool_call()
    assert tracker.can_consume_tool_call()[0] is False

    tracker.record_candidate_proposal(accepted_unique=True, duplicate=False)
    tracker.record_candidate_proposal(accepted_unique=False, duplicate=True)
    assert tracker.can_propose_candidate()[0] is False
    assert tracker.duplicates_exhausted() is True

    assert tracker.can_run_correctness()[0] is True
    tracker.record_correctness_run()
    assert tracker.can_run_workload()[0] is True
    tracker.record_workload_run()
    assert tracker.can_run_workload()[0] is False  # 1/1 workload cap

    snap = tracker.snapshot()
    assert snap.reported_input_tokens == 100
    assert snap.reported_output_tokens == 25
    assert snap.estimated_input_tokens == 40
    assert snap.estimated_output_tokens == 10
    assert snap.exhausted is True


def test_wall_clock_deadline_enforcement() -> None:
    """Confirm expired wall-clock budget terminates cleanly."""
    tracker = AgentBudgetTracker(AgentBudget(max_wall_clock_seconds=0.01))
    time.sleep(0.02)
    ok, reason = tracker.can_call_model()
    assert ok is False
    assert "wall_clock_deadline" in reason
