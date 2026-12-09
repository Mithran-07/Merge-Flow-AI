"""Tests for matched agent strategies (S1-S4), information separation, and provenance."""

from __future__ import annotations

import json

from mergeflow.agents.models import StrategyName
from mergeflow.agents.prompts import build_strategy_task_context
from mergeflow.agents.provenance import (
    build_cp3_experiment_manifest,
    build_model_visible_manifest_summary,
)
from mergeflow.agents.strategies import compare_agent_strategies
from mergeflow.execution.models import ExecutionPolicy
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.intelligence.engine import ChangeIntelligenceEngine


def test_information_separation_excludes_pools_and_final_eval_data() -> None:
    """Verify SanitizedTaskExport, strategy context, and manifest summaries omit protected data."""
    task, final_spec = build_sanitized_task_export("MF-001")
    intel = ChangeIntelligenceEngine().analyze_scenario("MF-001").report

    diff_ctx = build_strategy_task_context(
        task=task, strategy_name=StrategyName.DIFF_JOINT, intel_report=intel
    )
    graph_ctx = build_strategy_task_context(
        task=task, strategy_name=StrategyName.GRAPH_JOINT, intel_report=intel
    )

    assert diff_ctx["change_intelligence_context"] is None
    assert graph_ctx["change_intelligence_context"] is not None

    for raw in (json.dumps(diff_ctx), json.dumps(graph_ctx)):
        assert "MF-001-C5" not in raw
        assert "mf001_final_multi_category" not in raw
        assert "final_query_budget" not in raw
        assert "scenarios.py" not in raw
        assert "checkpoints/CP1" not in raw

    # Provenance manifest binds all 15 categories and strips protected_final_manifest for model
    comp = compare_agent_strategies(scenario_id="MF-006", provider_name="mock")
    sample_run = comp["runs"][StrategyName.GRAPH_JOINT.value]
    full_m = build_cp3_experiment_manifest(
        task=task,
        final_spec=final_spec,
        config=sample_run.config,
        execution_policy=ExecutionPolicy(),
        provider_capabilities=sample_run.provider_capabilities_snapshot,
    )
    assert "protected_final_manifest" in full_m
    assert "experiment_manifest_sha256" in full_m
    visible_m = build_model_visible_manifest_summary(full_m)
    assert "protected_final_manifest" not in visible_m


def test_matched_four_strategies_execute_with_distinct_feedback_timing() -> None:
    """Execute S1-S4 on MF-001 under matched budgets; verify sequential Stage 1 behavior."""
    comp = compare_agent_strategies(scenario_id="MF-001", provider_name="mock")
    assert comp["is_mock_comparison"] is True
    assert set(comp["runs"]) == {
        "diff-sequential",
        "diff-joint",
        "graph-sequential",
        "graph-joint",
    }
    for sname, run_res in comp["runs"].items():
        assert run_res.final_state.value == "VERIFIED_FOR_SCOPE", sname
        assert run_res.budget_consumption.total_units_charged == 4
        # Compare isolated runs against each other
        assert run_res.config.strategy_name.value == sname


def test_sequential_vs_joint_skips_workload_on_stage1_correctness_failure() -> None:
    """Confirm sequential Stage 1 skips workload on broken patch while joint measures early."""
    from mergeflow.agents.controller import BoundedAgentController
    from mergeflow.agents.models import AgentBudget, AgentConfiguration
    from mergeflow.agents.providers import MockModelProvider
    from mergeflow.execution.models import ExecutionBackendKind
    from mergeflow.execution.runner import MockCandidateExecutionRunner
    from mergeflow.repository.workspace import compute_unified_diff

    task, _ = build_sanitized_task_export("MF-001")
    xy_src = task.combined_files["app/store.py"]
    broken_src = xy_src.replace(
        "        return int(cur.rowcount)",
        "        first_pid = self.list_category_ids(category)[0]\n"
        "        self._price_cache.pop(first_pid, None)\n"
        "        return int(cur.rowcount)",
    )
    fixed_src = xy_src.replace(
        "        return int(cur.rowcount)",
        "        for pid in self.list_category_ids(category):\n"
        "            self._price_cache.pop(pid, None)\n"
        "        return int(cur.rowcount)",
    )
    inv_msg = json.dumps(
        {
            "hypothesis_id": "H-SEQ",
            "affected_symbols": ["ProductStore.apply_bulk_adjustment"],
            "suspected_resources": ["sql_table:products"],
            "evidence_references": ["app/store.py"],
            "expected_failure_mechanism": "Stale cache",
            "requested_diagnostic_probe": None,
            "uncertainty_statement": "Needs check",
        }
    )
    bad_msg = json.dumps(
        {
            "candidate_id": "bad_1",
            "parent_identity": str(task.revisions["XY"]),
            "repair_hypothesis": "Pop first_pid",
            "unified_diff": compute_unified_diff(
                {"app/store.py": xy_src}, {"app/store.py": broken_src}
            ),
            "expected_behavioral_effect": "Partial pop",
            "expected_resource_effect": "Low queries",
            "requested_development_checks": ["mf001_bulk_visibility"],
            "known_risks": ["only first id"],
        }
    )
    good_msg = json.dumps(
        {
            "candidate_id": "good_2",
            "parent_identity": str(task.revisions["XY"]),
            "repair_hypothesis": "Pop all updated category IDs",
            "unified_diff": compute_unified_diff(
                {"app/store.py": xy_src}, {"app/store.py": fixed_src}
            ),
            "expected_behavioral_effect": "Correct",
            "expected_resource_effect": "Within budget",
            "requested_development_checks": ["mf001_bulk_visibility"],
            "known_risks": ["minimal"],
        }
    )

    seq_run = BoundedAgentController().run(
        config=AgentConfiguration(
            scenario_id="MF-001",
            strategy_name=StrategyName.GRAPH_SEQUENTIAL,
            provider_name="mock",
            model_id="mock",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            budget=AgentBudget(),
        ),
        provider=MockModelProvider(scripted_responses=[inv_msg, bad_msg, good_msg]),
        execution_runner=MockCandidateExecutionRunner(),
    )
    jnt_run = BoundedAgentController().run(
        config=AgentConfiguration(
            scenario_id="MF-001",
            strategy_name=StrategyName.GRAPH_JOINT,
            provider_name="mock",
            model_id="mock",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            budget=AgentBudget(),
        ),
        provider=MockModelProvider(scripted_responses=[inv_msg, bad_msg, good_msg]),
        execution_runner=MockCandidateExecutionRunner(),
    )

    assert seq_run.candidates[0].workload is None
    assert seq_run.budget_consumption.workload_runs == 1
    assert seq_run.budget_consumption.total_units_charged == 3

    assert jnt_run.candidates[0].workload is not None
    assert jnt_run.budget_consumption.workload_runs == 2
    assert jnt_run.budget_consumption.total_units_charged == 4
