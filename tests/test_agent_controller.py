"""Tests for CP3 BoundedAgentController lifecycle, adaptive retries, and terminal rules."""

from __future__ import annotations

import json

from mergeflow.agents.controller import BoundedAgentController
from mergeflow.agents.models import (
    AgentBudget,
    AgentConfiguration,
    AgentState,
    EventType,
    StrategyName,
    TerminationReason,
)
from mergeflow.agents.providers import MockModelProvider
from mergeflow.execution.models import (
    CandidateWorkloadExecResult,
    ExecutionBackendKind,
    ExecutionStatus,
)
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.runner import MockCandidateExecutionRunner
from mergeflow.intelligence.models import HypothesisEvidenceState
from mergeflow.models import RunOutcome, WorkloadObservation
from mergeflow.repository.workspace import compute_unified_diff


def _cfg(
    scenario_id: str = "MF-001",
    *,
    budget: AgentBudget | None = None,
    strategy: StrategyName = StrategyName.GRAPH_JOINT,
) -> AgentConfiguration:
    return AgentConfiguration(
        scenario_id=scenario_id,
        strategy_name=strategy,
        provider_name="mock",
        model_id="mock-deterministic-v1",
        is_mock_provider=True,
        execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
        budget=budget or AgentBudget(),
    )


def test_controller_adaptive_repair_diagnostic_and_final_verification() -> None:
    """Verify full lifecycle: probe confirms -> flush over budget -> selective pop verified."""
    run = BoundedAgentController().run(
        config=_cfg("MF-001"),
        provider=MockModelProvider(),
        execution_runner=MockCandidateExecutionRunner(),
        run_id="test-ctrl-mf001",
    )
    assert run.final_state == AgentState.VERIFIED_FOR_SCOPE
    assert run.termination_reason == TerminationReason.VERIFIED_FOR_SCOPE
    assert run.recommendation.success is True
    assert run.hypotheses[0].evidence_state == HypothesisEvidenceState.PROBE_SUPPORTED
    # Attempt 1 was over budget (Q=10 > 6); Attempt 2 adapted and passed dev (Q=4) & final (Q=6)
    assert len(run.candidates) == 2
    assert "performance_budget_exceeded" in run.candidates[0].rejected_reason
    assert run.candidates[1].selected_for_final is True
    assert run.recommendation.measured_dev_cost == 4
    assert run.recommendation.measured_final_cost == 6

    ev_types = {e.event_type for e in run.events}
    assert {
        EventType.RUN_STARTED,
        EventType.CONTEXT_BUILT,
        EventType.HYPOTHESIS_CREATED,
        EventType.DIAGNOSTIC_EXECUTED,
        EventType.PATCH_PROPOSED,
        EventType.CORRECTNESS_EXECUTED,
        EventType.WORKLOAD_EXECUTED,
        EventType.CANDIDATE_REJECTED,
        EventType.CANDIDATE_ACCEPTED_FOR_DEVELOPMENT,
        EventType.FINAL_EVALUATION_STARTED,
        EventType.FINAL_EVALUATION_COMPLETED,
        EventType.RUN_COMPLETED,
    }.issubset(ev_types)


def test_controller_controls_and_error_terminations() -> None:
    """Test controls, invalid JSON retries, duplicate suppression, provider failure, escalation."""
    ctrl = BoundedAgentController()
    runner = MockCandidateExecutionRunner()

    # Non-repair controls
    r_clean = ctrl.run(config=_cfg("MF-004"), provider=MockModelProvider(), execution_runner=runner)
    assert r_clean.final_state == AgentState.VERIFIED_FOR_SCOPE
    assert r_clean.recommendation.outcome == RunOutcome.NO_REPAIR_REQUIRED

    r_single = ctrl.run(
        config=_cfg("MF-005"), provider=MockModelProvider(), execution_runner=runner
    )
    assert r_single.final_state == AgentState.ESCALATED
    assert r_single.recommendation.outcome == RunOutcome.SINGLE_BRANCH_FAILURE

    # Repeated invalid outputs
    r_bad_json = ctrl.run(
        config=_cfg("MF-001", budget=AgentBudget(max_validation_retries=2)),
        provider=MockModelProvider(mode="invalid_json"),
        execution_runner=runner,
    )
    assert r_bad_json.final_state == AgentState.INVALID_EVIDENCE
    assert r_bad_json.termination_reason == TerminationReason.REPEATED_INVALID_OUTPUTS

    # Provider timeout / failure
    r_timeout = ctrl.run(
        config=_cfg("MF-001"),
        provider=MockModelProvider(mode="timeout"),
        execution_runner=runner,
    )
    assert r_timeout.final_state == AgentState.PROVIDER_FAILURE
    assert r_timeout.termination_reason == TerminationReason.PROVIDER_UNAVAILABLE

    # Duplicate proposals exhaustion
    r_dup = ctrl.run(
        config=_cfg("MF-001", budget=AgentBudget(max_duplicate_proposals=1)),
        provider=MockModelProvider(mode="duplicate_proposal"),
        execution_runner=runner,
    )
    assert r_dup.final_state == AgentState.ESCALATED
    assert r_dup.termination_reason == TerminationReason.REPEATED_DUPLICATE_PROPOSALS

    # Explicit escalation action
    r_esc = BoundedAgentController(use_controller_action_step=True).run(
        config=_cfg("MF-001"),
        provider=MockModelProvider(mode="escalate"),
        execution_runner=runner,
    )
    assert r_esc.final_state == AgentState.ESCALATED
    assert r_esc.termination_reason == TerminationReason.EXPLICIT_ESCALATION


def test_controller_blocks_retry_after_independent_final_failure() -> None:
    """A dev-passing held-out trap must fail independent final grading with zero retries."""
    task, _ = build_sanitized_task_export("MF-001")
    xy_src = task.combined_files["app/store.py"]
    trap_src = xy_src.replace(
        "        return int(cur.rowcount)",
        '        if category == "electronics":\n'
        "            for pid in self.list_category_ids(category):\n"
        "                self._price_cache.pop(pid, None)\n"
        "        return int(cur.rowcount)",
    )
    trap_diff = compute_unified_diff({"app/store.py": xy_src}, {"app/store.py": trap_src})
    scripted = [
        json.dumps(
            {
                "hypothesis_id": "HYP-TRAP",
                "affected_symbols": ["ProductStore.apply_bulk_adjustment"],
                "suspected_resources": ["sql_table:products"],
                "evidence_references": ["app/store.py"],
                "expected_failure_mechanism": "Dev-only hardcode trap test.",
                "requested_diagnostic_probe": None,
                "uncertainty_statement": "Testing held-out gate.",
            }
        ),
        json.dumps(
            {
                "candidate_id": "dev_trap_patch",
                "parent_identity": str(task.revisions["XY"]),
                "repair_hypothesis": "Invalidate only electronics",
                "unified_diff": trap_diff,
                "expected_behavioral_effect": "Passes dev checks",
                "expected_resource_effect": "Passes dev budget",
                "requested_development_checks": ["mf001_bulk_visibility"],
                "known_risks": ["hardcoded category"],
            }
        ),
    ]
    run = BoundedAgentController().run(
        config=_cfg("MF-001", budget=AgentBudget(max_candidates=4, max_total_units=8)),
        provider=MockModelProvider(scripted_responses=scripted),
        execution_runner=MockCandidateExecutionRunner(),
    )
    # Dev accepted candidate 1, final caught trap -> terminated with zero retry attempts!
    assert len(run.candidates) == 1
    assert run.final_state == AgentState.ESCALATED
    assert run.termination_reason == TerminationReason.FINAL_VERIFICATION_FAILED
    assert run.recommendation.outcome == RunOutcome.HELD_OUT_FAILED
    assert run.recommendation.success is False


def test_controller_injects_validation_feedback_and_bumps_seed_on_retry() -> None:
    """Validation retries pass prior schema errors back and advance seed cleanly."""
    seen_requests: list[tuple[dict[str, object], dict[str, object]]] = []

    class _SpyProvider(MockModelProvider):
        def generate(self, request):  # type: ignore[override]
            seen_requests.append((dict(request.task_context), dict(request.generation_params)))
            return super().generate(request)

    valid_inv = json.dumps(
        {
            "hypothesis_id": "HYP-RETRY-1",
            "affected_symbols": ["ProductStore.get_price"],
            "suspected_resources": ["sql_table:products"],
            "evidence_references": ["app/store.py"],
            "expected_failure_mechanism": "Stale cache",
            "requested_diagnostic_probe": None,
            "uncertainty_statement": "Needs test.",
        }
    )
    spy = _SpyProvider(scripted_responses=["{}", valid_inv])
    run = BoundedAgentController().run(
        config=_cfg("MF-001", budget=AgentBudget(max_candidates=1, max_validation_retries=2)),
        provider=spy,
        execution_runner=MockCandidateExecutionRunner(),
    )
    assert len(seen_requests) >= 2
    assert "prior_validation_errors" not in seen_requests[0][0]
    assert "prior_validation_errors" in seen_requests[1][0]
    assert seen_requests[0][1].get("seed") == 42
    assert seen_requests[1][1].get("seed") == 43
    assert run.budget_consumption.validation_retries == 1


def test_controller_records_crash_candidates_and_handles_canary_failure() -> None:
    """Clean workload crashes record and continue search; canary failure records then halts."""

    class _WorkloadCrashThenOkRunner(MockCandidateExecutionRunner):
        def __init__(self, *, fail_canary: bool) -> None:
            super().__init__()
            self._fail_canary = fail_canary
            self._calls = 0

        def run_dev_workload(self, *, task, candidate_id, parent_ref, patch_diff, patch_hash):
            self._calls += 1
            if self._calls == 1:
                canary_ok = not self._fail_canary
                return CandidateWorkloadExecResult(
                    candidate_id=candidate_id,
                    execution_status=(
                        ExecutionStatus.INVALID_EVIDENCE
                        if self._fail_canary
                        else ExecutionStatus.COMPLETED
                    ),
                    backend_kind=self.backend_kind,
                    is_mock=True,
                    patch_applied=True,
                    workload=WorkloadObservation(
                        target_id=candidate_id,
                        workload_id=task.dev_workload_id,
                        valid=False,
                        measurement=None,
                        error_diagnostic="RecursionError: maximum recursion depth exceeded",
                    ),
                    canary_verified=canary_ok,
                    error_diagnostic="RecursionError: maximum recursion depth exceeded",
                )
            return super().run_dev_workload(
                task=task,
                candidate_id=candidate_id,
                parent_ref=parent_ref,
                patch_diff=patch_diff,
                patch_hash=patch_hash,
            )

    run_recover = BoundedAgentController().run(
        config=_cfg("MF-001"),
        provider=MockModelProvider(),
        execution_runner=_WorkloadCrashThenOkRunner(fail_canary=False),
    )
    assert run_recover.final_state == AgentState.VERIFIED_FOR_SCOPE
    assert len(run_recover.candidates) == 2
    assert "RecursionError" in " ".join(run_recover.candidates[0].diagnostics)
    assert "invalid_workload" in run_recover.candidates[0].rejected_reason

    run_tamper = BoundedAgentController().run(
        config=_cfg("MF-001"),
        provider=MockModelProvider(),
        execution_runner=_WorkloadCrashThenOkRunner(fail_canary=True),
    )
    assert run_tamper.final_state == AgentState.INVALID_EVIDENCE
    assert run_tamper.termination_reason == TerminationReason.INVALID_EVIDENCE
    assert len(run_tamper.candidates) == 1
    assert run_tamper.recommendation.attempted_candidates_count == 1
