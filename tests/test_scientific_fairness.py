"""Scientific fairness verification tests for S1–S4 matched experimental design (§93)."""

from __future__ import annotations

import json

from mergeflow.agents.budgets import AgentBudgetTracker
from mergeflow.agents.context_manager import ContextBudgetSpec, assemble_prioritized_context
from mergeflow.agents.memory import AgentExperimentalMemory
from mergeflow.agents.models import (
    AgentBudget,
    AgentConfiguration,
    AgentRole,
    AgentState,
    StrategyName,
)
from mergeflow.agents.prompts import build_strategy_task_context
from mergeflow.agents.strategies import STRATEGY_DEFINITIONS
from mergeflow.agents.tools import AgentToolRegistry, make_tool_request
from mergeflow.bench.models import CampaignRunRecord, CampaignRunStatus, CampaignState
from mergeflow.bench.protocol import freeze_campaign_protocol
from mergeflow.bench.statistics import compute_denominators_and_strategy_summary
from mergeflow.execution.models import ExecutionBackendKind, RepairRepresentation
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.source_anchors import build_source_anchor_table
from mergeflow.intelligence.engine import ChangeIntelligenceEngine


def test_matched_protocol_enforces_common_capabilities_across_all_strategies() -> None:
    proto = freeze_campaign_protocol(protocol_id="fairness-check", selected_task_ids=("MF-010",))
    assert set(proto.search_strategy_versions.keys()) == {
        StrategyName.DIFF_SEQUENTIAL.value,
        StrategyName.DIFF_JOINT.value,
        StrategyName.GRAPH_SEQUENTIAL.value,
        StrategyName.GRAPH_JOINT.value,
    }
    assert proto.repair_representation == RepairRepresentation.AST_GUIDED.value
    assert proto.final_acceptance_policy == "query_budget_only"
    assert proto.candidate_budget > 0 and proto.total_charged_unit_budget > 0

    # All four matched arms differ strictly on (graph_context_enabled, joint_feedback_enabled)
    combos = {
        (d.graph_context_enabled, d.joint_feedback_enabled) for d in STRATEGY_DEFINITIONS.values()
    }
    assert len(combos) == 4


def test_graph_visibility_and_stage1_perf_timing_differ_only_as_intended() -> None:
    task, _ = build_sanitized_task_export("MF-009")
    intel = ChangeIntelligenceEngine().analyze_scenario("MF-009").report
    anchors = build_source_anchor_table(
        files_by_path=task.combined_files,
        parent_ref="XY",
        allowed_paths=task.allowed_patch_paths,
    )
    budget = ContextBudgetSpec()

    # S1/S2 diff-only vs S3/S4 graph-assisted share identical prompt budgets
    ctx_s1, rep_s1 = assemble_prioritized_context(
        task=task,
        strategy_name=StrategyName.DIFF_SEQUENTIAL,
        intel_report=intel,
        anchor_table=anchors,
        active_source_files=task.combined_files,
        parent_ref=str(task.revisions["XY"]),
        budget_spec=budget,
        allow_performance=False,
    )
    ctx_s3, rep_s3 = assemble_prioritized_context(
        task=task,
        strategy_name=StrategyName.GRAPH_SEQUENTIAL,
        intel_report=intel,
        anchor_table=anchors,
        active_source_files=task.combined_files,
        parent_ref=str(task.revisions["XY"]),
        budget_spec=budget,
        allow_performance=False,
    )
    assert rep_s1.budget_chars == rep_s3.budget_chars
    assert ctx_s1["change_intelligence_context"] is None
    assert ctx_s3["change_intelligence_context"] is not None
    assert "dev_query_budget" not in ctx_s1["dev_workload"]
    assert "dev_query_budget" not in ctx_s3["dev_workload"]
    assert "workload_id" not in ctx_s1["dev_workload"]
    assert "workload_id" not in ctx_s3["dev_workload"]
    assert "withheld" in str(ctx_s1["dev_workload"].get("note", "")).lower()
    assert "withheld" in str(ctx_s3["dev_workload"].get("note", "")).lower()
    assert ctx_s1["performance_feedback"] is None
    assert ctx_s3["performance_feedback"] is None

    # S2/S4 joint receive dev_workload under identical AST context and budgets
    ctx_s2, rep_s2 = assemble_prioritized_context(
        task=task,
        strategy_name=StrategyName.DIFF_JOINT,
        intel_report=intel,
        anchor_table=anchors,
        active_source_files=task.combined_files,
        parent_ref=str(task.revisions["XY"]),
        budget_spec=budget,
        allow_performance=True,
    )
    ctx_s4, rep_s4 = assemble_prioritized_context(
        task=task,
        strategy_name=StrategyName.GRAPH_JOINT,
        intel_report=intel,
        anchor_table=anchors,
        active_source_files=task.combined_files,
        parent_ref=str(task.revisions["XY"]),
        budget_spec=budget,
        allow_performance=True,
    )
    assert rep_s2.budget_chars == rep_s4.budget_chars
    assert ctx_s2["dev_workload"]["dev_query_budget"] == task.dev_query_budget
    assert ctx_s4["dev_workload"]["dev_query_budget"] == task.dev_query_budget
    assert ctx_s2["change_intelligence_context"] is None
    assert ctx_s4["change_intelligence_context"] is not None

    # No reference candidate leaks into model-visible task context
    blob = json.dumps(
        build_strategy_task_context(
            task=task, strategy_name=StrategyName.GRAPH_JOINT, intel_report=intel
        )
    )
    assert "MF-009-REF" not in blob

    # Sequential Stage-1 blocks inspect_current_candidate perf and permits common AST source tools
    mem_s1 = AgentExperimentalMemory(
        run_id="r_s1", scenario_id="MF-009", strategy_name=StrategyName.DIFF_SEQUENTIAL
    )
    mem_s4 = AgentExperimentalMemory(
        run_id="r_s4", scenario_id="MF-009", strategy_name=StrategyName.GRAPH_JOINT
    )
    assert mem_s1.run_id != mem_s4.run_id and len(mem_s1.experiments()) == 0
    reg_s1 = AgentToolRegistry(
        task=task,
        intel_report=intel,
        memory=mem_s1,
        budget_tracker=AgentBudgetTracker(AgentBudget()),
    )
    common_res = reg_s1.execute(
        make_tool_request(
            "list_editable_symbols",
            {},
            state=AgentState.INVESTIGATING,
            role=AgentRole.INVESTIGATOR,
        )
    )
    assert common_res.allowed is True
    graph_res = reg_s1.execute(
        make_tool_request(
            "inspect_graph",
            {},
            state=AgentState.INVESTIGATING,
            role=AgentRole.INVESTIGATOR,
        )
    )
    assert graph_res.allowed is False


def test_control_tasks_isolated_from_repair_denominator() -> None:
    runs = (
        CampaignRunRecord(
            run_id="r1",
            task_id="MF-010",
            task_family="deduplication_uniqueness_constraint",
            is_control=False,
            block_index=0,
            strategy_name=StrategyName.GRAPH_JOINT.value,
            protocol_id="p",
            protocol_sha256="sha",
            run_seed=42,
            status=CampaignRunStatus.FAILED_AGENT,
            verified_for_scope=False,
        ),
        CampaignRunRecord(
            run_id="c1",
            task_id="MF-016",
            task_family="unrelated_resource_name_control",
            is_control=True,
            block_index=1,
            strategy_name=StrategyName.GRAPH_JOINT.value,
            protocol_id="p",
            protocol_sha256="sha",
            run_seed=42,
            status=CampaignRunStatus.COMPLETED,
            run_outcome="NO_REPAIR_REQUIRED",
            verified_for_scope=False,
        ),
    )
    state = CampaignState(
        campaign_id="camp",
        protocol_id="p",
        protocol_sha256="sha",
        dataset_sha256="dsha",
        model_identifier="m",
        model_digest="md",
        execution_backend="mock",
        created_at_utc="2026-12-03T00:00:00Z",
        updated_at_utc="2026-12-03T00:00:00Z",
        execution_order=("r1", "c1"),
        runs=runs,
    )
    summary = compute_denominators_and_strategy_summary(state)
    assert summary["repair_scheduled_total"] == 1
    assert summary["control_scheduled_total"] == 1
    assert summary["control_correctly_classified"] == 1
    assert summary["control_accuracy"] == 1.0
    assert (
        summary["strategies"][StrategyName.GRAPH_JOINT.value]["independently_verified_repairs"] == 0
    )
    _ = AgentConfiguration(
        scenario_id="MF-009",
        strategy_name=StrategyName.DIFF_SEQUENTIAL,
        provider_name="mock",
        model_id="mock",
        is_mock_provider=True,
        execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
    )
