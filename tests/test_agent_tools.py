"""Tests for restricted typed AgentToolRegistry and unauthorized action rejection."""

from __future__ import annotations

from mergeflow.agents.budgets import AgentBudgetTracker
from mergeflow.agents.memory import AgentExperimentalMemory
from mergeflow.agents.models import AgentBudget, AgentRole, AgentState, StrategyName
from mergeflow.agents.tools import AgentToolRegistry, make_tool_request
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.intelligence.engine import ChangeIntelligenceEngine


def test_tool_registry_allows_authorized_and_blocks_forbidden_actions() -> None:
    """Confirm 18 typed tools honor state, strategy visibility, and path confinement."""
    task, _ = build_sanitized_task_export("MF-001")
    intel = ChangeIntelligenceEngine().analyze_scenario("MF-001").report

    # Diff-only sequential registry rejects graph tools and Stage 1 measure_queries
    mem_diff = AgentExperimentalMemory(
        run_id="r1", scenario_id="MF-001", strategy_name=StrategyName.DIFF_SEQUENTIAL
    )
    reg_diff = AgentToolRegistry(
        task=task,
        intel_report=intel,
        memory=mem_diff,
        budget_tracker=AgentBudgetTracker(AgentBudget()),
    )

    ok_files = reg_diff.execute(
        make_tool_request(
            "get_changed_files", {}, state=AgentState.INVESTIGATING, role=AgentRole.INVESTIGATOR
        )
    )
    assert ok_files.allowed is True
    assert "app/store.py" in ok_files.payload["changed_files"]

    ok_src = reg_diff.execute(
        make_tool_request(
            "read_source",
            {"path": "app/store.py", "revision": "XY", "start_line": 1, "end_line": 20},
            state=AgentState.INVESTIGATING,
            role=AgentRole.INVESTIGATOR,
        )
    )
    assert ok_src.allowed is True
    assert ok_src.payload["trust_level"] == "UNTRUSTED_REPOSITORY_SOURCE_DATA"

    # Reject graph tools in diff strategy
    rej_graph = reg_diff.execute(
        make_tool_request(
            "inspect_dependencies", {}, state=AgentState.INVESTIGATING, role=AgentRole.INVESTIGATOR
        )
    )
    assert rej_graph.allowed is False
    assert "graph_tool_unavailable" in rej_graph.rejected_reason

    # Reject Stage 1 measure_queries in sequential strategy prior to passing correctness
    rej_seq = reg_diff.execute(
        make_tool_request(
            "measure_queries",
            {},
            state=AgentState.RUNNING_DEVELOPMENT_EXPERIMENT,
            role=AgentRole.CONTROLLER,
        )
    )
    assert rej_seq.allowed is False
    assert "sequential_stage1_blocks_measure_queries" in rej_seq.rejected_reason

    # Reject unknown shell tool, path traversal, and hidden files
    for tool_name, args in (
        ("run_shell", {"cmd": "ls"}),
        ("read_source", {"path": "../src/mergeflow/pilot/scenarios.py"}),
        ("read_source", {"path": ".env"}),
        ("read_source", {"path": "checkpoints/CP1/protocol.json"}),
        ("get_remaining_budget", {"max_candidates": 999}),
        ("propose_patch", {}),  # wrong state (INVESTIGATING)
    ):
        res = reg_diff.execute(
            make_tool_request(
                tool_name, args, state=AgentState.INVESTIGATING, role=AgentRole.INVESTIGATOR
            )
        )
        assert res.allowed is False

    assert len(reg_diff.rejected_requests) >= 7

    # Graph-joint registry exposes inspect_* and measure_queries
    mem_gj = AgentExperimentalMemory(
        run_id="r2", scenario_id="MF-001", strategy_name=StrategyName.GRAPH_JOINT
    )
    reg_gj = AgentToolRegistry(
        task=task,
        intel_report=intel,
        memory=mem_gj,
        budget_tracker=AgentBudgetTracker(AgentBudget()),
    )
    assert (
        reg_gj.execute(
            make_tool_request(
                "inspect_interaction",
                {},
                state=AgentState.INVESTIGATING,
                role=AgentRole.INVESTIGATOR,
            )
        ).allowed
        is True
    )
    assert (
        reg_gj.execute(
            make_tool_request(
                "measure_queries",
                {},
                state=AgentState.RUNNING_DEVELOPMENT_EXPERIMENT,
                role=AgentRole.CONTROLLER,
            )
        ).allowed
        is True
    )
