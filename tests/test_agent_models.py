"""Tests for CP3 agent state machine transitions and hypothesis evidence semantics."""

from __future__ import annotations

import pytest

from mergeflow.agents.models import (
    TERMINAL_AGENT_STATES,
    AgentState,
    assert_valid_transition,
)
from mergeflow.errors import InvalidStateTransitionError
from mergeflow.intelligence import (
    HypothesisEvidenceState,
    InteractionCategory,
    InteractionStatus,
    apply_probe_result_to_hypothesis,
)
from mergeflow.intelligence.engine import _reconcile_static_with_runtime
from mergeflow.intelligence.models import (
    InteractionCandidate,
    InvestigationHypothesis,
    ResolutionStatus,
)
from mergeflow.models import SemanticClassification


def test_agent_state_machine_valid_and_invalid_transitions() -> None:
    """Verify explicit controller transitions and forbid retries out of FINAL_EVALUATION."""
    s = assert_valid_transition(AgentState.INITIALIZING, AgentState.CONTEXT_READY)
    s = assert_valid_transition(s, AgentState.INVESTIGATING)
    s = assert_valid_transition(s, AgentState.HYPOTHESIS_FORMED)
    s = assert_valid_transition(s, AgentState.PROPOSING_REPAIR)
    s = assert_valid_transition(s, AgentState.VALIDATING_PATCH)
    s = assert_valid_transition(s, AgentState.RUNNING_DEVELOPMENT_EXPERIMENT)
    s = assert_valid_transition(s, AgentState.DEVELOPMENT_ELIGIBLE)
    s = assert_valid_transition(s, AgentState.FINAL_EVALUATION)
    s = assert_valid_transition(s, AgentState.ESCALATED)
    assert s == AgentState.ESCALATED

    # Never allow search loop resumption after independent final grading starts
    with pytest.raises(InvalidStateTransitionError):
        assert_valid_transition(AgentState.FINAL_EVALUATION, AgentState.PROPOSING_REPAIR)
    with pytest.raises(InvalidStateTransitionError):
        assert_valid_transition(AgentState.FINAL_EVALUATION, AgentState.INVESTIGATING)
    # Terminal states allow zero outgoing transitions
    for term in TERMINAL_AGENT_STATES:
        with pytest.raises(InvalidStateTransitionError):
            assert_valid_transition(term, AgentState.INITIALIZING)


def _sample_interaction() -> InteractionCandidate:
    hyp = InvestigationHypothesis(
        hypothesis_id="HYP-001",
        category=InteractionCategory.CACHE_CONSISTENCY,
        status=InteractionStatus.POTENTIAL_INTERACTION,
        summary="Cache consistency suspect",
        direct_evidence=("ev1",),
        inferred_evidence=("inf1",),
        suggested_probes=({"probe_type": "read_update_read", "executed": False},),
        known_limitations=("static_only",),
        evidence_state=HypothesisEvidenceState.STATIC_SUSPECTED,
    )
    return InteractionCandidate(
        interaction_id="INT-001",
        category=InteractionCategory.CACHE_CONSISTENCY,
        branch_x_symbol="app.store.get_price",
        branch_y_symbol="app.store.apply_bulk",
        shared_resource_or_dependency="sql_table:products",
        supporting_graph_path=("sym:get_price", "sql_table:products", "sym:apply_bulk"),
        supporting_edge_ids=("e1",),
        source_locations=(),
        direct_evidence=(),
        inferred_evidence=("inf1",),
        resolution_status=ResolutionStatus.RESOLVED,
        status=InteractionStatus.POTENTIAL_INTERACTION,
        priority_score=0.95,
        score_components={"total": 0.95},
        score_explanation="heuristic",
        hypothesis=hyp,
        known_limitations=("static_only",),
        evidence_state=HypothesisEvidenceState.STATIC_SUSPECTED,
    )


def test_hypothesis_confirmation_semantics_regression() -> None:
    """Scenario failures yield SCENARIO_FAILURE_OBSERVED; only relevant probes confirm/reject."""
    cand = _sample_interaction()
    assert cand.evidence_state == HypothesisEvidenceState.STATIC_SUSPECTED

    # Scenario failure without a targeted probe must NOT claim PROBE_SUPPORTED
    rec_fail, _ = _reconcile_static_with_runtime(
        interactions=(cand,),
        classification=SemanticClassification.COMBINED_ONLY_SEMANTIC_INTERFERENCE,
        attribution_summary="combined failure",
        revisions={},
        q_contrast=0,
        budget_violated=False,
    )
    assert rec_fail[0].status == InteractionStatus.SCENARIO_FAILURE_OBSERVED
    assert rec_fail[0].evidence_state == HypothesisEvidenceState.SCENARIO_FAILURE_OBSERVED

    # Single-branch failure does NOT disprove every additional static interaction
    rec_x, _ = _reconcile_static_with_runtime(
        interactions=(cand,),
        classification=SemanticClassification.BRANCH_X_FAILURE,
        attribution_summary="branch x",
        revisions={},
        q_contrast=0,
        budget_violated=False,
    )
    assert rec_x[0].status == InteractionStatus.INCONCLUSIVE
    assert rec_x[0].evidence_state == HypothesisEvidenceState.INCONCLUSIVE

    # Unrelated check failure keeps hypothesis INCONCLUSIVE
    unrelated = apply_probe_result_to_hypothesis(
        cand.hypothesis,
        supports=True,
        relevant=False,
        probe_summary="unrelated check",
    )
    assert unrelated.evidence_state == HypothesisEvidenceState.INCONCLUSIVE

    # Only a relevant executed probe can mark PROBE_SUPPORTED or PROBE_REJECTED
    supported = apply_probe_result_to_hypothesis(
        cand.hypothesis,
        supports=True,
        relevant=True,
        probe_summary="read-update-read confirmed stale read",
    )
    assert supported.evidence_state == HypothesisEvidenceState.PROBE_SUPPORTED

    rejected = apply_probe_result_to_hypothesis(
        cand.hypothesis,
        supports=False,
        relevant=True,
        probe_summary="read-update-read returned fresh DB value",
    )
    assert rejected.evidence_state == HypothesisEvidenceState.PROBE_REJECTED
