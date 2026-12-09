"""Tests for experimental memory isolation, deduplication, and bounded history truncation."""

from __future__ import annotations

from mergeflow.agents.memory import AgentExperimentalMemory
from mergeflow.agents.models import CandidateExperiment, StrategyName


def _dummy_exp(
    cid: str, patch_hash: str, content_hash: str, reason: str = ""
) -> CandidateExperiment:
    return CandidateExperiment(
        candidate_id=cid,
        patch_hash=patch_hash,
        content_hash=content_hash,
        parent_identity="parent-xy",
        proposed_hypothesis="test hyp",
        modified_files=("app/store.py",),
        validation_passed=True,
        validation_errors=(),
        correctness=None,
        workload=None,
        eligibility=None,
        rejected_reason=reason,
        charged_units=1,
        diagnostics=(),
    )


def test_memory_isolation_deduplication_and_truncation_disclosure() -> None:
    """Confirm per-run isolation, hash deduplication, and explicit omitted_entries disclosure."""
    mem_a = AgentExperimentalMemory(
        run_id="run-a", scenario_id="MF-001", strategy_name=StrategyName.GRAPH_JOINT
    )
    mem_b = AgentExperimentalMemory(
        run_id="run-b", scenario_id="MF-001", strategy_name=StrategyName.DIFF_SEQUENTIAL
    )

    mem_a.record_experiment(_dummy_exp("C1", "ph-1", "ch-1", "over_budget"))
    assert mem_a.is_duplicate_patch("ph-1") is True
    assert mem_a.is_duplicate_content("ch-1") is True
    # Completely isolated from Strategy B
    assert mem_b.is_duplicate_patch("ph-1") is False
    assert mem_b.is_duplicate_content("ch-1") is False
    assert mem_b.entries_count == 0

    for idx in range(2, 12):
        mem_a.record_experiment(_dummy_exp(f"C{idx}", f"ph-{idx}", f"ch-{idx}", f"fail-{idx}"))

    summary = mem_a.build_bounded_summary(max_entries=4, max_chars=2500)
    assert summary["truncated"] is True
    assert summary["total_entries"] == 11
    assert summary["returned_entries"] <= 4
    assert summary["omitted_entries"] == 11 - summary["returned_entries"]
    assert summary["scope"]["strategy_name"] == "graph-joint"
