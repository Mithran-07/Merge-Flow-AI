"""Offline tests for CP5 agent refinement modules, attribution, tools, and controller."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from mergeflow.agents.budgets import AgentBudgetTracker
from mergeflow.agents.context_manager import ContextBudgetSpec, assemble_prioritized_context
from mergeflow.agents.controller import BoundedAgentController
from mergeflow.agents.diversity import (
    DiversityClassification,
    RepairMechanismRecord,
    assess_candidate_diversity,
)
from mergeflow.agents.memory import AgentExperimentalMemory
from mergeflow.agents.models import (
    AgentBudget,
    AgentConfiguration,
    AgentRole,
    AgentState,
    StrategyName,
)
from mergeflow.agents.performance_feedback import (
    PerformanceFeedbackValidity,
    build_structured_performance_feedback,
)
from mergeflow.agents.providers import MockModelProvider
from mergeflow.agents.repair_planner import (
    BoundedRepairPlanner,
    CandidateLineageGraph,
    CandidateLineageNode,
    RepairActionMode,
)
from mergeflow.agents.tools import AgentToolRegistry, make_tool_request
from mergeflow.execution.models import ExecutionBackendKind, ExecutionPolicy, RepairRepresentation
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.resource_broker import SQLiteResourceBroker
from mergeflow.execution.runner import MockCandidateExecutionRunner
from mergeflow.execution.source_anchors import build_source_anchor_table
from mergeflow.execution.trusted_evaluator import TrustedEvaluator
from mergeflow.intelligence.engine import ChangeIntelligenceEngine
from mergeflow.models import MetricType, WorkloadObservation


def test_host_broker_step_attribution_and_zero_counter_drift() -> None:
    broker = SQLiteResourceBroker()
    try:
        broker.begin_phase("setup")
        broker.host_execute("CREATE TABLE items (id INTEGER PRIMARY KEY, cat TEXT)")
        broker.host_execute("INSERT INTO items VALUES (1, 'a'), (2, 'b')")
        broker.host_commit()

        broker.begin_phase("measured")
        broker.begin_workload_step("step_alpha")
        for pid in (1, 2, 1):
            broker.record_step_invocation()
            broker.handle_candidate_request(
                {"op": "execute", "sql": "SELECT cat FROM items WHERE id = ?", "params": [pid]}
            )
        broker.end_workload_step()

        broker.begin_workload_step("step_beta")
        broker.record_step_invocation()
        broker.handle_candidate_request(
            {"op": "execute", "sql": "SELECT COUNT(*) FROM items", "params": []}
        )
        broker.end_workload_step()

        snap = broker.snapshot(MetricType.READ_QUERIES, phase="measured")
        attr = broker.attribution_report(MetricType.READ_QUERIES)
        assert snap.reads == 4
        assert attr.total_measured_reads == snap.reads
        assert len(attr.step_attributions) == 2
        assert attr.step_attributions[0].step_label == "step_alpha"
        assert attr.step_attributions[0].invocations == 3
        assert attr.step_attributions[0].reads == 3
        assert "items" in attr.tables_accessed
        assert attr.repeated_query_fingerprints[0]["count"] == 3
    finally:
        broker.close()


def test_trusted_evaluator_populates_workload_resource_attribution() -> None:
    task, _ = build_sanitized_task_export("MF-001")
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        for rel, content in task.combined_files.items():
            dest = ws / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if rel == "app/store.py":
                content = content.replace(
                    "        return int(cur.rowcount)",
                    "        self._price_cache.clear()\n        return int(cur.rowcount)",
                )
            dest.write_text(content, encoding="utf-8")
        ev = TrustedEvaluator(ExecutionPolicy(), use_subprocess_transport=True)
        res = ev.run_workload(
            scenario_id="MF-001",
            workspace_dir=ws,
            target_id="MF-001-C1",
            phase="dev_workload",
        )
        assert res.workload is not None
        assert res.workload.valid is True
        assert res.workload.measurement is not None
        assert res.workload.measurement.primary_cost == 12
        assert res.resource_attribution is not None
        assert res.resource_attribution.total_measured_reads == 12
        labels = [s.step_label for s in res.resource_attribution.step_attributions]
        assert labels == ["step_1_pre_reads", "step_2_bulk_adjustment", "step_post_reads"]
        assert res.resource_attribution.step_attributions[-1].reads == 12


def test_context_manager_deduplicates_bounds_chars_and_reports_truncation() -> None:
    task, _ = build_sanitized_task_export("MF-001")
    intel = ChangeIntelligenceEngine().analyze_scenario("MF-001").report
    table = build_source_anchor_table(
        files_by_path=task.combined_files, parent_ref="XY", allowed_paths=task.allowed_patch_paths
    )
    tiny_budget = ContextBudgetSpec(
        max_prompt_chars=4500,
        max_source_chars=1200,
        max_anchor_catalog_chars=600,
        max_diff_chars=800,
        max_graph_chars=600,
    )
    ctx, report = assemble_prioritized_context(
        task=task,
        strategy_name=StrategyName.GRAPH_JOINT,
        intel_report=intel,
        anchor_table=table,
        active_source_files=task.combined_files,
        parent_ref=str(task.revisions["XY"]),
        budget_spec=tiny_budget,
        allow_performance=True,
    )
    assert report.total_chars <= tiny_budget.max_prompt_chars
    assert report.deduplicated_items >= 1
    assert report.truncated_sections or report.omitted_sections
    assert "retrieval tools" in ctx["retrieval_hint"]


def test_context_manager_enforces_strict_s1_s4_strategy_fairness() -> None:
    task, _ = build_sanitized_task_export("MF-001")
    intel = ChangeIntelligenceEngine().analyze_scenario("MF-001").report
    table = build_source_anchor_table(
        files_by_path=task.combined_files, parent_ref="XY", allowed_paths=task.allowed_patch_paths
    )
    ctx_s1, rep_s1 = assemble_prioritized_context(
        task=task,
        strategy_name=StrategyName.DIFF_SEQUENTIAL,
        intel_report=intel,
        anchor_table=table,
        active_source_files=task.combined_files,
        parent_ref=str(task.revisions["XY"]),
        performance_feedback={"observed_value": 24, "dev_budget": 6},
        allow_performance=False,
    )
    assert ctx_s1["change_intelligence_context"] is None
    assert ctx_s1["performance_feedback"] is None
    assert "dev_query_budget" not in ctx_s1["dev_workload"]
    assert "change_intelligence_context" in rep_s1.omitted_sections
    assert "performance_feedback" in rep_s1.omitted_sections

    ctx_s4, _ = assemble_prioritized_context(
        task=task,
        strategy_name=StrategyName.GRAPH_JOINT,
        intel_report=intel,
        anchor_table=table,
        active_source_files=task.combined_files,
        parent_ref=str(task.revisions["XY"]),
        performance_feedback={"validity": "VALID", "observed_value": 12},
        allow_performance=True,
    )
    assert ctx_s4["change_intelligence_context"] is not None
    assert ctx_s4["performance_feedback"] is not None


def test_diversity_rejects_dups_and_warns_only_on_similar_failed_mechanism() -> None:
    src_a = {
        "app/store.py": (
            "class Store:\n"
            "    def apply_bulk(self, cat: str) -> None:\n"
            "        self.cache.clear()\n"
        )
    }
    a1 = assess_candidate_diversity(
        candidate_id="C1",
        parent_candidate_id="XY",
        target_files=("app/store.py",),
        edited_anchors=("anchor-001",),
        edited_symbols=("app.store.Store.apply_bulk",),
        operations=("replace_method",),
        patch_sha256="patch-1",
        resulting_content_sha256="content-1",
        candidate_source_files=src_a,
        prior_records=(),
    )
    assert a1.classification == DiversityClassification.UNIQUE
    assert a1.should_reject is False
    failed_rec = RepairMechanismRecord(
        **{
            **a1.mechanism_record.to_dict(),
            "dev_correctness_passed": True,
            "dev_workload_passed": False,
            "rejected_reason": "performance_budget_exceeded",
        }  # type: ignore[arg-type]
    )
    # Level 1: exact patch duplicate -> reject
    dup_patch = assess_candidate_diversity(
        candidate_id="C2",
        parent_candidate_id="XY",
        target_files=("app/store.py",),
        edited_anchors=("anchor-001",),
        edited_symbols=("app.store.Store.apply_bulk",),
        operations=("replace_method",),
        patch_sha256="patch-1",
        resulting_content_sha256="content-other",
        candidate_source_files=src_a,
        prior_records=(failed_rec,),
    )
    assert dup_patch.classification == DiversityClassification.EXACT_PATCH_DUPLICATE
    assert dup_patch.should_reject is True

    # Level 2: different patch, identical resulting content -> reject
    dup_content = assess_candidate_diversity(
        candidate_id="C3",
        parent_candidate_id="XY",
        target_files=("app/store.py",),
        edited_anchors=("anchor-001",),
        edited_symbols=("app.store.Store.apply_bulk",),
        operations=("replace_method",),
        patch_sha256="patch-3",
        resulting_content_sha256="content-1",
        candidate_source_files=src_a,
        prior_records=(failed_rec,),
    )
    assert dup_content.classification == DiversityClassification.RESULTING_CONTENT_DUPLICATE
    assert dup_content.should_reject is True

    # Level 3: different source with identical mechanism tags -> warn only, allow evaluation
    src_b = {
        "app/store.py": (
            "class Store:\n"
            "    def apply_bulk(self, cat: str) -> None:\n"
            "        # note\n"
            "        self.cache.clear()\n"
        )
    }
    sim = assess_candidate_diversity(
        candidate_id="C4",
        parent_candidate_id="XY",
        target_files=("app/store.py",),
        edited_anchors=("anchor-001",),
        edited_symbols=("app.store.Store.apply_bulk",),
        operations=("replace_method",),
        patch_sha256="patch-4",
        resulting_content_sha256="content-4",
        candidate_source_files=src_b,
        prior_records=(failed_rec,),
    )
    assert sim.classification == DiversityClassification.SIMILAR_FAILED_MECHANISM
    assert sim.should_reject is False
    assert "C1" in sim.warning_message


def test_lineage_graph_enforces_dag_and_rejects_cycles_and_self_loops() -> None:
    dag = CandidateLineageGraph()
    dag.add_node(
        CandidateLineageNode(
            candidate_id="CAND-001",
            parent_candidate_id="XY",
            repair_action_mode=RepairActionMode.NEW_FROM_XY,
            base_state_id="XY",
            patch_sha256="p1",
            incremental_diff_sha256="p1",
            resulting_content_sha256="c1",
            dev_correctness_passed=True,
            protected_preserved=True,
            dev_workload_passed=False,
            dev_metric_value=12,
        )
    )
    dag.add_node(
        CandidateLineageNode(
            candidate_id="CAND-002",
            parent_candidate_id="CAND-001",
            repair_action_mode=RepairActionMode.REFINEMENT_OF_CANDIDATE,
            base_state_id="CAND-001",
            patch_sha256="p2",
            incremental_diff_sha256="ip2",
            resulting_content_sha256="c2",
            dev_correctness_passed=True,
            protected_preserved=True,
            dev_workload_passed=True,
            dev_metric_value=4,
        )
    )
    assert dag.lineage_path("CAND-002") == ("XY", "CAND-001", "CAND-002")
    assert dag.max_depth() == 2
    assert dag.refinement_count() == 1

    with pytest.raises(ValueError, match="Self-loop"):
        dag.add_node(
            CandidateLineageNode(
                candidate_id="CAND-003",
                parent_candidate_id="CAND-003",
                repair_action_mode=RepairActionMode.NEW_FROM_XY,
                base_state_id="CAND-003",
                patch_sha256="p3",
                incremental_diff_sha256="p3",
                resulting_content_sha256="c3",
                dev_correctness_passed=False,
                protected_preserved=False,
                dev_workload_passed=False,
                dev_metric_value=None,
            )
        )
    with pytest.raises(ValueError, match="Unknown parent"):
        dag.add_node(
            CandidateLineageNode(
                candidate_id="CAND-004",
                parent_candidate_id="MISSING",
                repair_action_mode=RepairActionMode.NEW_FROM_XY,
                base_state_id="MISSING",
                patch_sha256="p4",
                incremental_diff_sha256="p4",
                resulting_content_sha256="c4",
                dev_correctness_passed=False,
                protected_preserved=False,
                dev_workload_passed=False,
                dev_metric_value=None,
            )
        )


def test_repair_planner_refines_correct_expensive_parent_and_skips_broken() -> None:
    dag = CandidateLineageGraph()
    dag.add_node(
        CandidateLineageNode(
            candidate_id="BROKEN",
            parent_candidate_id="XY",
            repair_action_mode=RepairActionMode.NEW_FROM_XY,
            base_state_id="XY",
            patch_sha256="pb",
            incremental_diff_sha256="pb",
            resulting_content_sha256="cb",
            dev_correctness_passed=False,
            protected_preserved=False,
            dev_workload_passed=True,
            dev_metric_value=2,
        )
    )
    dag.add_node(
        CandidateLineageNode(
            candidate_id="EXPENSIVE_OK",
            parent_candidate_id="XY",
            repair_action_mode=RepairActionMode.NEW_FROM_XY,
            base_state_id="XY",
            patch_sha256="pe",
            incremental_diff_sha256="pe",
            resulting_content_sha256="ce",
            dev_correctness_passed=True,
            protected_preserved=True,
            dev_workload_passed=False,
            dev_metric_value=12,
        )
    )
    planner = BoundedRepairPlanner()
    dir_seq1 = planner.plan_next(
        iteration_index=1,
        base_seed=42,
        base_temperature=0.0,
        xy_ref="xy-sha",
        lineage=dag,
        allow_performance_refinement=False,
        consecutive_duplicates=0,
        dev_budget=6,
    )
    assert dir_seq1.mode == RepairActionMode.NEW_FROM_XY
    assert dir_seq1.parent_candidate_id == "XY"

    dir_opt = planner.plan_next(
        iteration_index=2,
        base_seed=42,
        base_temperature=0.0,
        xy_ref="xy-sha",
        lineage=dag,
        allow_performance_refinement=True,
        consecutive_duplicates=0,
        dev_budget=6,
    )
    assert dir_opt.mode == RepairActionMode.REFINEMENT_OF_CANDIDATE
    assert dir_opt.parent_candidate_id == "EXPENSIVE_OK"
    assert dir_opt.sampling_seed == 42 + 2 * 17


def test_repair_planner_triggers_duplicate_escape_with_seed_and_temp() -> None:
    dag = CandidateLineageGraph()
    planner = BoundedRepairPlanner()
    d = planner.plan_next(
        iteration_index=1,
        base_seed=42,
        base_temperature=0.0,
        xy_ref="xy-sha",
        lineage=dag,
        allow_performance_refinement=True,
        consecutive_duplicates=1,
        dev_budget=6,
    )
    assert d.mode == RepairActionMode.REPLACEMENT_FROM_XY
    assert d.duplicate_escape is True
    assert d.sampling_temperature == 0.2
    assert d.sampling_seed > 42 + 17


def test_performance_feedback_withheld_stage1_zero_leakage() -> None:
    fb = build_structured_performance_feedback(
        withhold_performance=True,
        correctness_passed=False,
        metric_name="read_queries",
        dev_budget=6,
        workload=WorkloadObservation(
            target_id="C1", workload_id="wl", valid=True, measurement=None
        ),
        attribution=None,
    )
    assert fb.validity == PerformanceFeedbackValidity.WITHHELD_STAGE_1
    assert fb.observed_value is None
    assert fb.dev_budget is None
    assert fb.step_breakdown == ()


def test_performance_feedback_correctness_invalid_and_valid_attribution() -> None:
    broker = SQLiteResourceBroker()
    try:
        broker.begin_phase("setup")
        broker.host_execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
        broker.begin_phase("measured")
        broker.begin_workload_step("loop_step")
        broker.record_step_invocation()
        broker.handle_candidate_request({"op": "execute", "sql": "SELECT id FROM t", "params": []})
        broker.end_workload_step()
        snap = broker.snapshot(MetricType.READ_QUERIES)
        attr = broker.attribution_report(MetricType.READ_QUERIES)
    finally:
        broker.close()

    wl = WorkloadObservation(
        target_id="C1", workload_id="wl", valid=True, measurement=snap.to_query_measurement()
    )
    fb_bad = build_structured_performance_feedback(
        withhold_performance=False,
        correctness_passed=False,
        metric_name="read_queries",
        dev_budget=6,
        workload=wl,
        attribution=attr,
    )
    assert fb_bad.validity == PerformanceFeedbackValidity.CORRECTNESS_INVALID_WORKLOAD
    assert "inadmissible" in fb_bad.bottleneck_summary

    fb_ok = build_structured_performance_feedback(
        withhold_performance=False,
        correctness_passed=True,
        metric_name="read_queries",
        dev_budget=6,
        workload=wl,
        attribution=attr,
    )
    assert fb_ok.validity == PerformanceFeedbackValidity.VALID
    assert fb_ok.step_breakdown[0]["step_label"] == "loop_step"


def test_progressive_tools_common_and_graph_gating_and_parent_rebinding() -> None:
    task, _ = build_sanitized_task_export("MF-001")
    intel = ChangeIntelligenceEngine().analyze_scenario("MF-001").report

    reg_s1 = AgentToolRegistry(
        task=task,
        intel_report=intel,
        memory=AgentExperimentalMemory(
            run_id="r1", scenario_id="MF-001", strategy_name=StrategyName.DIFF_SEQUENTIAL
        ),
        budget_tracker=AgentBudgetTracker(AgentBudget()),
    )
    assert (
        reg_s1.execute(
            make_tool_request(
                "list_editable_symbols",
                {},
                state=AgentState.INVESTIGATING,
                role=AgentRole.INVESTIGATOR,
            )
        ).allowed
        is True
    )
    assert (
        reg_s1.execute(
            make_tool_request(
                "inspect_related_symbols",
                {},
                state=AgentState.INVESTIGATING,
                role=AgentRole.INVESTIGATOR,
            )
        ).allowed
        is False
    )
    reg_s4 = AgentToolRegistry(
        task=task,
        intel_report=intel,
        memory=AgentExperimentalMemory(
            run_id="r2", scenario_id="MF-001", strategy_name=StrategyName.GRAPH_JOINT
        ),
        budget_tracker=AgentBudgetTracker(AgentBudget()),
    )
    assert (
        reg_s4.execute(
            make_tool_request(
                "inspect_resource_access",
                {},
                state=AgentState.INVESTIGATING,
                role=AgentRole.INVESTIGATOR,
            )
        ).allowed
        is True
    )
    syms = reg_s4.execute(
        make_tool_request(
            "list_editable_symbols", {}, state=AgentState.INVESTIGATING, role=AgentRole.INVESTIGATOR
        )
    )
    anc_id = syms.payload["symbols"][0]["anchor_id"]
    insp = reg_s4.execute(
        make_tool_request(
            "inspect_source_anchor",
            {"anchor_id": anc_id},
            state=AgentState.INVESTIGATING,
            role=AgentRole.INVESTIGATOR,
        )
    )
    assert insp.allowed is True
    assert insp.payload["expected_source_sha256"]

    # Rebind to CAND-001
    new_files = {"app/store.py": task.combined_files["app/store.py"] + "\n# marker\n"}
    reg_s4.set_active_candidate_state(
        candidate_id="CAND-001",
        files=new_files,
        dev_summary={"measured_query_cost": 12, "correctness_passed": True},
    )
    cur = reg_s4.execute(
        make_tool_request(
            "inspect_current_candidate",
            {},
            state=AgentState.PROPOSING_REPAIR,
            role=AgentRole.JOINT_RECONCILER,
        )
    )
    assert cur.allowed is True
    assert cur.payload["active_candidate_id"] == "CAND-001"
    assert cur.payload["summary"]["measured_query_cost"] == 12


def test_progressive_tools_inspect_current_candidate_redacts_stage1_perf() -> None:
    task, _ = build_sanitized_task_export("MF-001")
    reg_seq = AgentToolRegistry(
        task=task,
        intel_report=None,
        memory=AgentExperimentalMemory(
            run_id="r3", scenario_id="MF-001", strategy_name=StrategyName.DIFF_SEQUENTIAL
        ),
        budget_tracker=AgentBudgetTracker(AgentBudget()),
    )
    reg_seq.set_active_candidate_state(
        candidate_id="CAND-001",
        files=task.combined_files,
        dev_summary={"measured_query_cost": 99, "dev_query_budget": 6, "correctness_passed": False},
    )
    res = reg_seq.execute(
        make_tool_request(
            "inspect_current_candidate",
            {},
            state=AgentState.PROPOSING_REPAIR,
            role=AgentRole.JOINT_RECONCILER,
        )
    )
    assert res.allowed is True
    assert "measured_query_cost" not in res.payload["summary"]
    assert "dev_query_budget" not in res.payload["summary"]
    assert res.payload["summary"]["performance_withheld_stage_1"] is True


def test_sequential_stage1_zero_perf_leakage_across_memory_and_requests() -> None:
    task, _ = build_sanitized_task_export("MF-001")
    seen_contexts: list[str] = []

    class _RecordingMockProvider(MockModelProvider):
        def generate(self, request):  # type: ignore[override]
            if request.role == AgentRole.JOINT_RECONCILER:
                seen_contexts.append(
                    json.dumps(request.task_context) + json.dumps(request.experiment_history)
                )
            return super().generate(request)

    xy_src = task.combined_files["app/store.py"]
    broken_src = xy_src.replace(
        "        return int(cur.rowcount)",
        "        return int(cur.rowcount)  # still stale",
    )
    table = build_source_anchor_table(
        files_by_path=task.combined_files, parent_ref="XY", allowed_paths=task.allowed_patch_paths
    )
    anc = [a for a in table.symbol_anchors() if a.symbol.endswith(".apply_bulk_adjustment")][0]
    inv = {
        "hypothesis_id": "H-1",
        "affected_symbols": ["ProductStore.apply_bulk_adjustment"],
        "suspected_resources": ["sql_table:products"],
        "evidence_references": ["app/store.py"],
        "expected_failure_mechanism": "Stale cache",
        "requested_diagnostic_probe": None,
        "uncertainty_statement": "Needs check",
    }
    bad_ast = {
        "candidate_id": "bad_1",
        "parent_identity": str(task.revisions["XY"]),
        "parent_candidate_id": "XY",
        "repair_hypothesis": "Incorrect attempt",
        "mechanism_explanation": "No-op comment",
        "edits": [
            {
                "anchor_id": anc.anchor_id,
                "expected_source_sha256": anc.source_sha256,
                "operation": "replace_method",
                "replacement_source": (
                    "def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:\n"
                    "    first_pid = self.list_category_ids(category)[0]\n"
                    "    cur = self.conn.execute(\n"
                    '        "UPDATE products SET price_cents = price_cents + ? "\n'
                    '        "WHERE category = ?",\n'
                    "        (delta_cents, category),\n"
                    "    )\n"
                    "    self.conn.commit()\n"
                    "    self._price_cache.pop(first_pid, None)\n"
                    "    return int(cur.rowcount)"
                ),
            }
        ],
        "expected_behavioral_effect": "Fails check",
        "expected_resource_effect": "Unchanged",
        "requested_development_checks": ["mf001_bulk_visibility"],
        "known_risks": ["broken"],
    }
    _ = broken_src
    run = BoundedAgentController().run(
        config=AgentConfiguration(
            scenario_id="MF-001",
            strategy_name=StrategyName.GRAPH_SEQUENTIAL,
            provider_name="mock",
            model_id="mock",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            budget=AgentBudget(max_candidates=2),
            repair_representation=RepairRepresentation.AST_GUIDED,
        ),
        provider=_RecordingMockProvider(scripted_responses=[json.dumps(inv), json.dumps(bad_ast)]),
        execution_runner=MockCandidateExecutionRunner(),
    )
    assert run.candidates[0].workload is None
    assert len(seen_contexts) >= 2
    assert "dev_query_budget" not in seen_contexts[0]
    assert "dev_query_budget" not in seen_contexts[1]
    assert "step_breakdown" not in seen_contexts[1]
    assert "top_sql_patterns" not in seen_contexts[1]


def test_controller_ast_guided_two_step_parent_refinement_end_to_end() -> None:
    run = BoundedAgentController().run(
        config=AgentConfiguration(
            scenario_id="MF-001",
            strategy_name=StrategyName.GRAPH_JOINT,
            provider_name="mock",
            model_id="mock-deterministic-v1",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            budget=AgentBudget(),
            repair_representation=RepairRepresentation.AST_GUIDED,
        ),
        provider=MockModelProvider(),
        execution_runner=MockCandidateExecutionRunner(),
        run_id="test-ast-refine-mf001",
    )
    assert run.final_state == AgentState.VERIFIED_FOR_SCOPE
    assert run.prompt_version == "cp5-prompts-v1.2.0"
    assert len(run.candidates) == 2
    c1, c2 = run.candidates
    assert c1.candidate_id == "mock_ast_1_full_clear"
    assert c1.lineage_parent_id == "XY"
    assert c1.repair_action_mode == "new_from_xy"
    assert c1.repair_representation == RepairRepresentation.AST_GUIDED
    assert "performance_budget_exceeded" in c1.rejected_reason

    assert c2.lineage_parent_id == "mock_ast_1_full_clear"
    assert c2.repair_action_mode == "refinement_of_candidate"
    assert c2.selected_for_final is True
    assert run.lineage_summary is not None
    assert run.lineage_summary["refinement_count"] == 1
    assert run.lineage_summary["max_depth"] == 2


def test_stagnation_escape_from_noop_parent_refinement_and_control_outcomes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace

    from mergeflow.agents.models import TerminationReason
    from mergeflow.execution.models import SanitizedTaskExport
    from mergeflow.models import MetricType, RunOutcome

    lineage = CandidateLineageGraph()
    lineage.add_node(
        CandidateLineageNode(
            candidate_id="C_SLOW",
            parent_candidate_id="XY",
            repair_action_mode=RepairActionMode.NEW_FROM_XY,
            base_state_id="XY",
            patch_sha256="p1",
            incremental_diff_sha256="i1",
            resulting_content_sha256="c1",
            dev_correctness_passed=True,
            protected_preserved=True,
            dev_workload_passed=False,
            dev_metric_value=14,
        )
    )
    planner = BoundedRepairPlanner()
    d_stag1 = planner.plan_next(
        iteration_index=1,
        base_seed=42,
        base_temperature=0.0,
        xy_ref="XY",
        lineage=lineage,
        allow_performance_refinement=True,
        consecutive_duplicates=0,
        dev_budget=6,
        consecutive_stagnation=1,
    )
    assert d_stag1.mode == RepairActionMode.REFINEMENT_OF_CANDIDATE
    assert d_stag1.duplicate_escape is True
    assert d_stag1.sampling_temperature == pytest.approx(0.2)
    assert "stagnated" in d_stag1.objective_summary.lower()

    d_stag2 = planner.plan_next(
        iteration_index=2,
        base_seed=42,
        base_temperature=0.0,
        xy_ref="XY",
        lineage=lineage,
        allow_performance_refinement=True,
        consecutive_duplicates=0,
        dev_budget=6,
        consecutive_stagnation=2,
    )
    assert d_stag2.mode == RepairActionMode.REPLACEMENT_FROM_XY
    assert d_stag2.parent_candidate_id == "XY"
    assert d_stag2.duplicate_escape is True
    assert d_stag2.sampling_temperature == pytest.approx(0.2)

    base_task, base_final = build_sanitized_task_export("MF-001")
    task_pre = SanitizedTaskExport(
        scenario_id="CTRL-PRE",
        title="Preexisting base failure control",
        mechanism_summary="Base bug",
        allowed_patch_paths=base_task.allowed_patch_paths,
        revisions=base_task.revisions,
        base_files=base_task.base_files,
        branch_x_files=base_task.branch_x_files,
        branch_y_files=base_task.branch_y_files,
        combined_files=base_task.combined_files,
        dev_checks=base_task.dev_checks,
        required_combined_checks=base_task.required_combined_checks,
        inapplicable_combined_checks=base_task.inapplicable_combined_checks,
        dev_workload_id=base_task.dev_workload_id,
        dev_workload_metric=MetricType.READ_QUERIES,
        dev_workload_description="desc",
        dev_query_budget=6,
        available_diagnostics=(),
        four_revision_dev_summary={
            "classification": "preexisting_base_failure",
            "repair_applicable": False,
            "merge_clean": True,
        },
    )
    task_conf = SanitizedTaskExport(
        scenario_id="CTRL-CONF",
        title="Textual merge conflict control",
        mechanism_summary="Conflict",
        allowed_patch_paths=base_task.allowed_patch_paths,
        revisions={"B": "b", "X": "x", "Y": "y", "XY": None},
        base_files=base_task.base_files,
        branch_x_files=base_task.branch_x_files,
        branch_y_files=base_task.branch_y_files,
        combined_files={},
        dev_checks=base_task.dev_checks,
        required_combined_checks=base_task.required_combined_checks,
        inapplicable_combined_checks=base_task.inapplicable_combined_checks,
        dev_workload_id=base_task.dev_workload_id,
        dev_workload_metric=MetricType.READ_QUERIES,
        dev_workload_description="desc",
        dev_query_budget=6,
        available_diagnostics=(),
        four_revision_dev_summary={
            "classification": "invalid_or_incomplete_evidence",
            "repair_applicable": False,
            "merge_clean": False,
        },
    )
    import mergeflow.agents.controller as ctrl_mod

    monkeypatch.setattr(
        ctrl_mod,
        "build_sanitized_task_export",
        lambda _sid: (task_pre, replace(base_final, scenario_id="CTRL-PRE")),
    )
    run_pre = BoundedAgentController().run(
        config=AgentConfiguration(
            scenario_id="CTRL-PRE",
            strategy_name=StrategyName.DIFF_SEQUENTIAL,
            provider_name="mock",
            model_id="mock",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            repair_representation=RepairRepresentation.AST_GUIDED,
        ),
        provider=MockModelProvider(),
        execution_runner=MockCandidateExecutionRunner(),
        run_id="test-ctrl-pre",
    )
    assert run_pre.final_state == AgentState.ESCALATED
    assert run_pre.termination_reason == TerminationReason.PREEXISTING_FAILURE
    assert run_pre.recommendation.outcome == RunOutcome.PREEXISTING_FAILURE

    monkeypatch.setattr(
        ctrl_mod,
        "build_sanitized_task_export",
        lambda _sid: (task_conf, replace(base_final, scenario_id="CTRL-CONF")),
    )
    run_conf = BoundedAgentController().run(
        config=AgentConfiguration(
            scenario_id="CTRL-CONF",
            strategy_name=StrategyName.DIFF_SEQUENTIAL,
            provider_name="mock",
            model_id="mock",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            repair_representation=RepairRepresentation.AST_GUIDED,
        ),
        provider=MockModelProvider(),
        execution_runner=MockCandidateExecutionRunner(),
        run_id="test-ctrl-conf",
    )
    assert run_conf.final_state == AgentState.ESCALATED
    assert run_conf.termination_reason == TerminationReason.UNSUPPORTED_TEXTUAL_CONFLICT
    assert run_conf.recommendation.outcome == RunOutcome.UNSUPPORTED_TEXTUAL_CONFLICT


def test_controller_noop_stagnation_triggers_temp_escalation_and_xy_fallback() -> None:
    base_task, base_final = build_sanitized_task_export("MF-001")
    table = build_source_anchor_table(
        files_by_path=base_task.combined_files,
        parent_ref="XY",
        allowed_paths=base_task.allowed_patch_paths,
    )
    anc = [a for a in table.symbol_anchors() if a.symbol.endswith(".apply_bulk_adjustment")][0]
    xy_lines = base_task.combined_files["app/store.py"].splitlines()
    orig_method = "\n".join(xy_lines[anc.line_start - 1 : anc.line_end])
    slow_method = orig_method.replace(
        "        return int(cur.rowcount)",
        "        self._price_cache.clear()\n        return int(cur.rowcount)",
    )
    table_after_clear = build_source_anchor_table(
        files_by_path={
            "app/store.py": base_task.combined_files["app/store.py"].replace(
                orig_method, slow_method
            )
        },
        parent_ref="CAND_CLEAR",
        allowed_paths=base_task.allowed_patch_paths,
    )
    anc_clear = [
        a for a in table_after_clear.symbol_anchors() if a.symbol.endswith(".apply_bulk_adjustment")
    ][0]
    inv = {
        "hypothesis_id": "H-STAG",
        "affected_symbols": ["ProductStore.apply_bulk_adjustment"],
        "suspected_resources": ["sql_table:products"],
        "evidence_references": ["app/store.py"],
        "expected_failure_mechanism": "Stale cache",
        "requested_diagnostic_probe": None,
        "uncertainty_statement": "Needs test",
    }
    resp1 = {
        "candidate_id": "CAND_CLEAR",
        "parent_identity": str(base_task.revisions["XY"]),
        "parent_candidate_id": "XY",
        "repair_hypothesis": "Full clear passes correctness but exceeds budget",
        "mechanism_explanation": "Clear entire cache",
        "edits": [
            {
                "anchor_id": anc.anchor_id,
                "expected_source_sha256": anc.source_sha256,
                "operation": "replace_method",
                "replacement_source": slow_method,
            }
        ],
        "expected_behavioral_effect": "Correct",
        "expected_resource_effect": "High reads",
        "requested_development_checks": ["mf001_bulk_visibility"],
        "known_risks": ["budget"],
    }
    resp_noop = {
        "candidate_id": "CAND_NOOP",
        "parent_identity": str(base_task.revisions["XY"]),
        "parent_candidate_id": "CAND_CLEAR",
        "repair_hypothesis": "Accidental verbatim copy",
        "mechanism_explanation": "Unchanged",
        "edits": [
            {
                "anchor_id": anc_clear.anchor_id,
                "expected_source_sha256": anc_clear.source_sha256,
                "operation": "replace_method",
                "replacement_source": slow_method,
            }
        ],
        "expected_behavioral_effect": "Unchanged",
        "expected_resource_effect": "Unchanged",
        "requested_development_checks": ["mf001_bulk_visibility"],
        "known_risks": [],
    }
    run = BoundedAgentController().run(
        config=AgentConfiguration(
            scenario_id="MF-001",
            strategy_name=StrategyName.GRAPH_JOINT,
            provider_name="mock",
            model_id="mock",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            budget=AgentBudget(max_candidates=4),
            repair_representation=RepairRepresentation.AST_GUIDED,
            temperature=0.0,
        ),
        provider=MockModelProvider(
            scripted_responses=[
                json.dumps(inv),
                json.dumps(resp1),
                json.dumps(resp_noop),
                json.dumps(resp_noop),
                json.dumps(resp_noop),
            ]
        ),
        execution_runner=MockCandidateExecutionRunner(),
        run_id="test-noop-stag",
    )
    assert len(run.candidates) == 4
    c1, c2, c3, c4 = run.candidates
    assert c1.candidate_id == "CAND_CLEAR" and c1.sampling_temperature == pytest.approx(0.0)
    assert c2.lineage_parent_id == "CAND_CLEAR" and "no_op_ast_edit" in c2.rejected_reason
    assert c3.lineage_parent_id == "CAND_CLEAR" and c3.sampling_temperature == pytest.approx(0.2)
    assert c4.lineage_parent_id == "XY"
    assert c4.repair_action_mode == "replacement_from_xy"
    assert c4.sampling_temperature == pytest.approx(0.2)
