"""Bounded CP3 autonomous state-machine controller mediating roles, tools, and execution."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mergeflow.agents.budgets import AgentBudgetTracker
from mergeflow.agents.diversity import (
    DiversityClassification,
    RepairMechanismRecord,
    assess_candidate_diversity,
    format_failed_mechanism_feedback,
)
from mergeflow.agents.investigator import InvestigatorRole
from mergeflow.agents.memory import AgentExperimentalMemory
from mergeflow.agents.models import (
    AgentConfiguration,
    AgentEvent,
    AgentRole,
    AgentRun,
    AgentState,
    CandidateExperiment,
    CandidateProposal,
    ControllerActionType,
    EventType,
    FinalRecommendation,
    HypothesisRecord,
    InvestigationSummary,
    ModelRequest,
    ModelResponse,
    TerminationReason,
    ValidationStatus,
    assert_valid_transition,
)
from mergeflow.agents.performance_feedback import (
    PerformanceFeedbackValidity,
    build_structured_performance_feedback,
)
from mergeflow.agents.prompts import (
    CONTROLLER_ACTION_SCHEMA,
    CONTROLLER_SYSTEM_PROMPT,
    CP5_PROMPT_VERSION,
    CP5_SCHEMA_VERSION,
    PROMPT_VERSION,
    RESPONSE_SCHEMA_VERSION,
    strategy_uses_graph,
    strategy_uses_joint_feedback,
)
from mergeflow.agents.provenance import (
    build_cp3_experiment_manifest,
    build_model_visible_manifest_summary,
)
from mergeflow.agents.providers.base import (
    ModelProvider,
    validate_controller_action_payload,
)
from mergeflow.agents.reconciler import JointReconcilerRole
from mergeflow.agents.repair_planner import (
    BoundedRepairPlanner,
    CandidateLineageGraph,
    CandidateLineageNode,
)
from mergeflow.agents.tools import AgentToolRegistry, make_tool_request
from mergeflow.errors import ExecutionUnavailableError, ProviderError, ProviderTimeoutError
from mergeflow.execution.models import (
    ExecutionPolicy,
    ExecutionStatus,
    ProtectedFinalEvaluationSpec,
    RepairRepresentation,
    SanitizedTaskExport,
)
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.runner import CandidateExecutionRunner, HardenedCandidateExecutionRunner
from mergeflow.execution.source_anchors import SourceAnchorTable, build_source_anchor_table
from mergeflow.execution.workspace import prepare_candidate_workspace
from mergeflow.intelligence.engine import ChangeIntelligenceEngine
from mergeflow.intelligence.models import ChangeIntelligenceReport
from mergeflow.models import (
    EligibilityResult,
    RejectionReason,
    RunOutcome,
    serialize_value,
)
from mergeflow.verification.gate import evaluate_eligibility


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _termination_from_budget_reason(reason: str) -> TerminationReason:
    low = reason.lower()
    if "wall_clock" in low:
        return TerminationReason.WALL_CLOCK_DEADLINE
    if "model_call" in low:
        return TerminationReason.MODEL_CALL_BUDGET_EXHAUSTED
    if "tool_call" in low:
        return TerminationReason.TOOL_CALL_BUDGET_EXHAUSTED
    if "unit_budget" in low or "workload_budget" in low or "correctness_budget" in low:
        return TerminationReason.EXPERIMENT_UNIT_BUDGET_EXHAUSTED
    if "invalid_output" in low:
        return TerminationReason.REPEATED_INVALID_OUTPUTS
    return TerminationReason.CANDIDATE_ATTEMPT_BUDGET_EXHAUSTED


class BoundedAgentController:
    """Deterministic CP3 controller owning state transitions, tools, memory, and final gate."""

    def __init__(
        self,
        *,
        execution_policy: ExecutionPolicy | None = None,
        use_controller_action_step: bool = False,
    ) -> None:
        self._exec_policy = execution_policy or ExecutionPolicy()
        self._use_controller_action_step = use_controller_action_step
        self._investigator = InvestigatorRole()
        self._reconciler = JointReconcilerRole()

    def run(
        self,
        *,
        config: AgentConfiguration,
        provider: ModelProvider,
        execution_runner: CandidateExecutionRunner,
        run_id: str | None = None,
        on_event: Callable[[AgentEvent], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> AgentRun:
        """Execute one complete bounded CP3 integration investigation and repair attempt."""
        eff_run_id = run_id or (
            f"{config.scenario_id}_{config.strategy_name.value}_{uuid.uuid4().hex[:8]}"
        )
        state = AgentState.INITIALIZING
        events: list[AgentEvent] = []

        def emit(
            event_type: EventType,
            *,
            refs: tuple[str, ...] = (),
            payload: dict[str, Any] | None = None,
        ) -> None:
            evt = AgentEvent(
                event_id=f"EVT-{len(events) + 1:04d}",
                run_id=eff_run_id,
                sequence_number=len(events) + 1,
                event_type=event_type,
                state=state,
                timestamp_utc=_utc_now(),
                artifact_refs=refs,
                payload=payload or {},
            )
            events.append(evt)
            if on_event is not None:
                on_event(evt)

        def transition(target: AgentState) -> None:
            nonlocal state
            state = assert_valid_transition(state, target)

        prov_caps = serialize_value(provider.inspect_capabilities())
        exec_caps = serialize_value(execution_runner.inspect_capabilities())
        budget_tracker = AgentBudgetTracker(config.budget)
        memory = AgentExperimentalMemory(
            run_id=eff_run_id,
            scenario_id=config.scenario_id,
            strategy_name=config.strategy_name,
        )

        # Mandatory safety check: NEVER execute live models with mock runner or broken isolation
        if not provider.is_mock:
            if execution_runner.is_mock_execution:
                transition(AgentState.EXECUTION_UNAVAILABLE)
                return self._build_early_terminal_run(
                    run_id=eff_run_id,
                    config=config,
                    final_state=state,
                    termination_reason=TerminationReason.EXECUTION_UNAVAILABLE,
                    prov_caps=prov_caps,
                    exec_caps=exec_caps,
                    budget_tracker=budget_tracker,
                    memory=memory,
                    events=events,
                    diagnostic="Live model runs cannot use MockCandidateExecutionRunner.",
                )
            if not exec_caps.get("ready_for_live_execution", False):
                transition(AgentState.EXECUTION_UNAVAILABLE)
                blocker = str(
                    exec_caps.get("blocker_reason")
                    or "Restricted container execution prerequisites unavailable."
                )
                return self._build_early_terminal_run(
                    run_id=eff_run_id,
                    config=config,
                    final_state=state,
                    termination_reason=TerminationReason.EXECUTION_UNAVAILABLE,
                    prov_caps=prov_caps,
                    exec_caps=exec_caps,
                    budget_tracker=budget_tracker,
                    memory=memory,
                    events=events,
                    diagnostic=blocker,
                )

        if not provider.is_mock and not prov_caps.get("available", False):
            transition(AgentState.EXECUTION_UNAVAILABLE)
            return self._build_early_terminal_run(
                run_id=eff_run_id,
                config=config,
                final_state=state,
                termination_reason=TerminationReason.PROVIDER_UNAVAILABLE,
                prov_caps=prov_caps,
                exec_caps=exec_caps,
                budget_tracker=budget_tracker,
                memory=memory,
                events=events,
                diagnostic=str(prov_caps.get("blocker_reason") or "Model provider unavailable."),
            )

        task: SanitizedTaskExport
        final_spec: ProtectedFinalEvaluationSpec
        task, final_spec = build_sanitized_task_export(config.scenario_id)

        full_manifest = build_cp3_experiment_manifest(
            task=task,
            final_spec=final_spec,
            config=config,
            execution_policy=self._exec_policy,
            provider_capabilities=prov_caps,
        )
        manifest_sha = str(full_manifest["experiment_manifest_sha256"])
        model_visible_manifest = build_model_visible_manifest_summary(full_manifest)

        emit(
            EventType.RUN_STARTED,
            refs=(config.scenario_id, config.strategy_name.value),
            payload={
                "provider": config.provider_name,
                "model_id": config.model_id,
                "is_mock": provider.is_mock,
                "experiment_manifest_sha256": manifest_sha,
            },
        )

        # Control handling from immutable four-revision observations
        four_rev = task.four_revision_dev_summary
        classification = str(four_rev.get("classification", ""))
        repair_applicable = bool(four_rev.get("repair_applicable", True))
        if not repair_applicable:
            if not bool(four_rev.get("merge_clean", True)):
                transition(AgentState.ESCALATED)
                term = TerminationReason.UNSUPPORTED_TEXTUAL_CONFLICT
                outcome = RunOutcome.UNSUPPORTED_TEXTUAL_CONFLICT
                success = False
            elif classification == "no_conflict_detected":
                transition(AgentState.VERIFIED_FOR_SCOPE)
                term = TerminationReason.NO_REPAIR_REQUIRED
                outcome = RunOutcome.NO_REPAIR_REQUIRED
                success = True
            elif classification == "preexisting_base_failure":
                transition(AgentState.ESCALATED)
                term = TerminationReason.PREEXISTING_FAILURE
                outcome = RunOutcome.PREEXISTING_FAILURE
                success = False
            else:
                transition(AgentState.ESCALATED)
                term = TerminationReason.SINGLE_BRANCH_FAILURE
                outcome = RunOutcome.SINGLE_BRANCH_FAILURE
                success = False
            emit(
                EventType.RUN_COMPLETED,
                payload={"classification": classification, "outcome": outcome.value},
            )
            rec = FinalRecommendation(
                success=success,
                outcome=outcome,
                termination_reason=term,
                selected_candidate_id=None,
                selected_patch_diff=None,
                selected_patch_hash=None,
                revision_provenance=dict(task.revisions),
                supporting_evidence=(f"Four-revision dev classification={classification}",),
                executed_checks=task.required_combined_checks,
                measured_dev_cost=four_rev.get("q_xy"),
                measured_final_cost=None,
                final_evaluation=None,
                attempted_hypotheses=(),
                attempted_candidates_count=0,
                observed_failures=(),
                remaining_uncertainty=(),
                infrastructure_or_model_limitations=(),
                human_review_required=not success,
                suggested_human_direction=(
                    "No merge repair required; clean integration verified."
                    if success
                    else f"Fix isolated single-branch defect ({classification}) on its branch."
                ),
            )
            return AgentRun(
                run_id=eff_run_id,
                config=config,
                final_state=state,
                termination_reason=term,
                is_mock_run=provider.is_mock or execution_runner.is_mock_execution,
                provider_capabilities_snapshot=prov_caps,
                execution_capabilities_snapshot=exec_caps,
                context_summary={
                    "visible_manifest_sha256": model_visible_manifest.get(
                        "experiment_manifest_sha256"
                    )
                },
                investigation_summary=None,
                hypotheses=(),
                candidates=(),
                events=tuple(events),
                budget_consumption=budget_tracker.snapshot(),
                final_evaluation=None,
                recommendation=rec,
                model_requests_summary=(),
                model_responses_summary=(),
                rejected_tool_requests=(),
                memory_entries_count=memory.entries_count,
                experiment_manifest_sha256=manifest_sha,
            )

        intel_report: ChangeIntelligenceReport | None = None
        if strategy_uses_graph(config.strategy_name):
            intel_report = (
                ChangeIntelligenceEngine()
                .analyze_scenario(
                    config.scenario_id,
                    include_cp1_runtime=False,
                )
                .report
            )

        def _exec_diag(probe_id: str) -> Any:
            return execution_runner.run_diagnostic_probe(task=task, probe_id=probe_id)

        tools = AgentToolRegistry(
            task=task,
            intel_report=intel_report,
            memory=memory,
            budget_tracker=budget_tracker,
            diagnostic_executor=_exec_diag,
        )

        transition(AgentState.CONTEXT_READY)
        ctx_summary = {
            "strategy_name": config.strategy_name.value,
            "graph_enabled": strategy_uses_graph(config.strategy_name),
            "joint_feedback_enabled": strategy_uses_joint_feedback(config.strategy_name),
            "allowed_patch_paths": list(task.allowed_patch_paths),
            "dev_query_budget": task.dev_query_budget,
            "graph_interactions_count": len(intel_report.interactions) if intel_report else 0,
        }
        emit(EventType.CONTEXT_BUILT, payload=ctx_summary)

        # --- Stage 1: Investigation ---
        transition(AgentState.INVESTIGATING)
        hypotheses: list[HypothesisRecord] = []

        if should_cancel is not None and should_cancel():
            transition(AgentState.ESCALATED)
            return self._finalize_non_success(
                run_id=eff_run_id,
                config=config,
                final_state=state,
                termination_reason=TerminationReason.CANCELLED_BY_USER,
                prov_caps=prov_caps,
                exec_caps=exec_caps,
                ctx_summary=ctx_summary,
                inv_summary=None,
                memory=memory,
                tools=tools,
                budget_tracker=budget_tracker,
                events=events,
                task=task,
                manifest_sha=manifest_sha,
                reason_detail="Cancelled by Studio job request before investigation.",
                emit=emit,
            )

        if self._use_controller_action_step:
            act_res, term_act, term_state = self._request_controller_action(
                phase="investigate",
                extra={"diagnostic_already_ran": False},
                config=config,
                task=task,
                provider=provider,
                budget_tracker=budget_tracker,
                memory=memory,
                tools=tools,
                state=state,
                emit=emit,
            )
            if term_act is not None:
                transition(term_state)
                return self._finalize_non_success(
                    run_id=eff_run_id,
                    config=config,
                    final_state=state,
                    termination_reason=term_act,
                    prov_caps=prov_caps,
                    exec_caps=exec_caps,
                    ctx_summary=ctx_summary,
                    inv_summary=None,
                    memory=memory,
                    tools=tools,
                    budget_tracker=budget_tracker,
                    events=events,
                    task=task,
                    manifest_sha=manifest_sha,
                    reason_detail="Terminated during controller action selection.",
                    emit=emit,
                )
            if act_res == ControllerActionType.ESCALATE:
                transition(AgentState.ESCALATED)
                return self._finalize_non_success(
                    run_id=eff_run_id,
                    config=config,
                    final_state=state,
                    termination_reason=TerminationReason.EXPLICIT_ESCALATION,
                    prov_caps=prov_caps,
                    exec_caps=exec_caps,
                    ctx_summary=ctx_summary,
                    inv_summary=None,
                    memory=memory,
                    tools=tools,
                    budget_tracker=budget_tracker,
                    events=events,
                    task=task,
                    manifest_sha=manifest_sha,
                    reason_detail="Model explicitly escalated during investigation.",
                    emit=emit,
                )

        inv_resp, inv_term, inv_term_state, inv_err = self._call_model_with_retries(
            request_builder=lambda req_id: self._investigator.build_request(
                request_id=req_id,
                config=config,
                task=task,
                intel_report=intel_report,
                available_tools=tools.list_permitted_tools(state),
                experiment_history=memory.history_for_model(),
            ),
            provider=provider,
            budget_tracker=budget_tracker,
            memory=memory,
            emit=emit,
            run_id=eff_run_id,
            default_num_ctx=config.num_ctx,
            default_keep_alive=config.keep_alive,
            should_cancel=should_cancel,
        )
        if inv_term is not None or inv_resp is None:
            transition(inv_term_state)
            return self._finalize_non_success(
                run_id=eff_run_id,
                config=config,
                final_state=state,
                termination_reason=inv_term or TerminationReason.PROVIDER_UNAVAILABLE,
                prov_caps=prov_caps,
                exec_caps=exec_caps,
                ctx_summary=ctx_summary,
                inv_summary=None,
                memory=memory,
                tools=tools,
                budget_tracker=budget_tracker,
                events=events,
                task=task,
                manifest_sha=manifest_sha,
                reason_detail=inv_err,
                emit=emit,
            )

        inv_parsed = self._investigator.parse_response(inv_resp)
        assert inv_parsed is not None
        hyp = self._investigator.create_hypothesis_record(
            output=inv_parsed,
            task=task,
            intel_report=intel_report,
            used_graph=strategy_uses_graph(config.strategy_name),
        )
        emit(
            EventType.HYPOTHESIS_CREATED,
            refs=(hyp.hypothesis_id,),
            payload={"evidence_state": hyp.evidence_state.value},
        )

        # Optional authorized diagnostic probe execution if requested
        if hyp.requested_probe:
            t_req = make_tool_request(
                "request_diagnostic",
                {"probe_id": hyp.requested_probe},
                state=state,
                role=AgentRole.INVESTIGATOR,
            )
            emit(
                EventType.TOOL_REQUESTED,
                refs=(hyp.requested_probe,),
                payload=serialize_value(t_req),
            )
            try:
                t_res = tools.execute(t_req)
            except ExecutionUnavailableError as exc:
                transition(AgentState.EXECUTION_UNAVAILABLE)
                return self._finalize_non_success(
                    run_id=eff_run_id,
                    config=config,
                    final_state=state,
                    termination_reason=TerminationReason.EXECUTION_UNAVAILABLE,
                    prov_caps=prov_caps,
                    exec_caps=exec_caps,
                    ctx_summary=ctx_summary,
                    inv_summary=None,
                    memory=memory,
                    tools=tools,
                    budget_tracker=budget_tracker,
                    events=events,
                    task=task,
                    manifest_sha=manifest_sha,
                    reason_detail=str(exc),
                    emit=emit,
                )
            if t_res.allowed:
                diag_dict = t_res.payload["diagnostic"]
                from mergeflow.execution.models import DiagnosticProbeResult

                diag_obj = DiagnosticProbeResult(
                    probe_id=str(diag_dict["probe_id"]),
                    executed=bool(diag_dict["executed"]),
                    relevant_to_hypothesis=bool(diag_dict["relevant_to_hypothesis"]),
                    supports_hypothesis=diag_dict.get("supports_hypothesis"),
                    observed_summary=str(diag_dict.get("observed_summary", "")),
                    details=dict(diag_dict.get("details", {})),
                    execution_status=ExecutionStatus(
                        diag_dict.get("execution_status", "completed")
                    ),
                )
                hyp = self._investigator.apply_diagnostic_result(hyp, diag_obj)
                memory.record_probe(diag_obj)
                emit(
                    EventType.DIAGNOSTIC_EXECUTED,
                    refs=(hyp.hypothesis_id, diag_obj.probe_id),
                    payload={
                        "relevant": diag_obj.relevant_to_hypothesis,
                        "supports": diag_obj.supports_hypothesis,
                        "new_evidence_state": hyp.evidence_state.value,
                    },
                )
            else:
                emit(
                    EventType.TOOL_REJECTED,
                    refs=(hyp.requested_probe,),
                    payload={"reason": t_res.rejected_reason},
                )

        memory.record_hypothesis(hyp)
        hypotheses.append(hyp)
        transition(AgentState.HYPOTHESIS_FORMED)
        inv_summary = self._investigator.build_summary(
            task=task,
            config=config,
            hypotheses=tuple(hypotheses),
        )

        # --- Stage 2: Bounded Repair Search Loop ---
        selected_proposal: CandidateProposal | None = None
        selected_experiment_idx: int | None = None
        sequential_stage2_unlocked = False
        search_term_reason: TerminationReason | None = None
        search_term_detail = ""
        planner = BoundedRepairPlanner()
        lineage = CandidateLineageGraph(root_state_id="XY")
        xy_anchor_table = build_source_anchor_table(
            files_by_path=task.combined_files,
            parent_ref="XY",
            allowed_paths=task.allowed_patch_paths,
        )
        candidate_trees: dict[str, tuple[dict[str, str], SourceAnchorTable]] = {
            "XY": (dict(task.combined_files), xy_anchor_table)
        }
        consecutive_duplicates = 0
        consecutive_stagnation = 0
        seen_invalid_payload_hashes: set[str] = set()
        repair_iter = 0
        latest_perf_feedback: dict[str, Any] | None = None
        baseline_xy_cost = four_rev.get("q_xy") if isinstance(four_rev.get("q_xy"), int) else None
        eff_prompt_ver = (
            CP5_PROMPT_VERSION
            if config.repair_representation == RepairRepresentation.AST_GUIDED
            else PROMPT_VERSION
        )
        eff_schema_ver = (
            CP5_SCHEMA_VERSION
            if config.repair_representation == RepairRepresentation.AST_GUIDED
            else RESPONSE_SCHEMA_VERSION
        )

        while True:
            if should_cancel is not None and should_cancel():
                transition(AgentState.ESCALATED)
                search_term_reason = TerminationReason.CANCELLED_BY_USER
                search_term_detail = "Cancelled by Studio job request during repair search."
                break
            ok_cand, cand_msg = budget_tracker.can_propose_candidate()
            if not ok_cand:
                transition(AgentState.BUDGET_EXHAUSTED)
                search_term_reason = _termination_from_budget_reason(cand_msg)
                search_term_detail = cand_msg
                break

            transition(AgentState.PROPOSING_REPAIR)
            allow_perf_now = (
                strategy_uses_joint_feedback(config.strategy_name) or sequential_stage2_unlocked
            )
            directive = planner.plan_next(
                iteration_index=repair_iter,
                base_seed=config.seed,
                base_temperature=config.temperature,
                xy_ref=task.revisions.get("XY") or "",
                lineage=lineage,
                allow_performance_refinement=allow_perf_now,
                consecutive_duplicates=consecutive_duplicates,
                dev_budget=task.dev_query_budget,
                consecutive_stagnation=consecutive_stagnation,
            )
            active_files, active_table = candidate_trees.get(
                directive.parent_candidate_id, candidate_trees["XY"]
            )
            parent_exp = next(
                (
                    e
                    for e in memory.experiments()
                    if e.candidate_id == directive.parent_candidate_id
                ),
                None,
            )
            active_dev_summary: dict[str, Any] = {
                "active_candidate_id": directive.parent_candidate_id,
                "modified_paths": list(parent_exp.modified_files) if parent_exp else [],
                "correctness_passed": (
                    parent_exp.correctness.all_required_passed
                    if parent_exp and parent_exp.correctness
                    else None
                ),
                "rejected_reason": parent_exp.rejected_reason if parent_exp else "",
            }
            if allow_perf_now and parent_exp is not None:
                active_dev_summary["measured_query_cost"] = (
                    parent_exp.workload.measurement.primary_cost
                    if parent_exp.workload and parent_exp.workload.measurement
                    else None
                )
                active_dev_summary["dev_query_budget"] = task.dev_query_budget
                active_dev_summary["resource_attribution"] = parent_exp.resource_attribution
                active_dev_summary["performance_feedback"] = parent_exp.performance_feedback
            tools.set_active_candidate_state(
                candidate_id=directive.parent_candidate_id,
                files=active_files,
                anchor_table=active_table,
                dev_summary=active_dev_summary,
            )

            if self._use_controller_action_step:
                act_res, term_act, term_state = self._request_controller_action(
                    phase="repair",
                    extra={"sequential_stage2_unlocked": sequential_stage2_unlocked},
                    config=config,
                    task=task,
                    provider=provider,
                    budget_tracker=budget_tracker,
                    memory=memory,
                    tools=tools,
                    state=state,
                    emit=emit,
                )
                if term_act is not None:
                    transition(term_state)
                    search_term_reason = term_act
                    search_term_detail = "Terminated during repair action selection."
                    break
                if act_res == ControllerActionType.ESCALATE:
                    transition(AgentState.ESCALATED)
                    search_term_reason = TerminationReason.EXPLICIT_ESCALATION
                    search_term_detail = "Model explicitly escalated instead of proposing a patch."
                    break

            failed_mech_txt = format_failed_mechanism_feedback(
                memory.mechanism_records(),
                allow_performance=allow_perf_now,
            )

            def _build_repair_req(
                req_id: str,
                unlocked: bool = sequential_stage2_unlocked,
                dir_obj: Any = directive,
                af: dict[str, str] = active_files,
                at: SourceAnchorTable = active_table,
                allow_p: bool = allow_perf_now,
                perf_fb: dict[str, Any] | None = latest_perf_feedback,
                mech_s: str = failed_mech_txt,
            ) -> ModelRequest:
                return self._reconciler.build_request(
                    request_id=req_id,
                    config=config,
                    task=task,
                    intel_report=intel_report,
                    investigation_summary=inv_summary,
                    available_tools=tools.list_permitted_tools(state),
                    experiment_history=memory.history_for_model(allow_performance=allow_p),
                    sequential_stage2_unlocked=unlocked,
                    active_files=af,
                    active_anchor_table=at,
                    repair_directive=dir_obj,
                    performance_feedback=perf_fb if allow_p else None,
                    failed_mechanisms_summary=mech_s,
                    prompt_version=eff_prompt_ver,
                )

            rep_resp, rep_term, rep_term_state, rep_err = self._call_model_with_retries(
                request_builder=_build_repair_req,
                provider=provider,
                budget_tracker=budget_tracker,
                memory=memory,
                emit=emit,
                run_id=eff_run_id,
                default_num_ctx=config.num_ctx,
                default_keep_alive=config.keep_alive,
                should_cancel=should_cancel,
            )
            repair_iter += 1
            if rep_term is not None or rep_resp is None:
                transition(rep_term_state)
                search_term_reason = rep_term or TerminationReason.PROVIDER_UNAVAILABLE
                search_term_detail = rep_err
                break

            prior_patch_hashes = memory.seen_patch_hashes
            prior_content_hashes = memory.seen_content_hashes
            ctx_alloc = self._reconciler.last_context_allocation
            proposal = self._reconciler.parse_and_validate_proposal(
                response=rep_resp,
                config=config,
                task=task,
                execution_policy=self._exec_policy,
                seen_patch_hashes=prior_patch_hashes,
                parent_files=(active_files if directive.parent_candidate_id != "XY" else None),
                parent_anchor_table=active_table,
                lineage_parent_id=directive.parent_candidate_id,
                repair_action_mode=directive.mode.value,
                context_allocation=ctx_alloc,
            )
            assert proposal is not None
            used_cids = {e.candidate_id for e in memory.experiments()} | {"XY"}
            if not proposal.candidate_id.strip() or proposal.candidate_id in used_cids:
                base_cid = proposal.candidate_id.strip() or "CAND"
                proposal = replace(
                    proposal,
                    candidate_id=f"{base_cid}_try{len(memory.experiments()) + 1}",
                )
            memory.record_proposal(proposal)
            emit(
                EventType.PATCH_PROPOSED,
                refs=(proposal.candidate_id, proposal.patch_hash[:12]),
                payload={
                    "modified_paths": list(proposal.modified_paths),
                    "repair_representation": proposal.repair_representation.value,
                    "edits_count": len(proposal.ast_edits) or len(proposal.structured_edits),
                    "lineage_parent_id": proposal.lineage_parent_id,
                    "repair_action_mode": proposal.repair_action_mode,
                    "sampling_seed": directive.sampling_seed,
                    "sampling_temperature": directive.sampling_temperature,
                },
            )

            transition(AgentState.VALIDATING_PATCH)
            val = proposal.validation_result

            # Check patch-level duplicate or validation rejection BEFORE execution
            if val.is_duplicate_patch:
                consecutive_duplicates += 1
                budget_tracker.record_candidate_proposal(accepted_unique=False, duplicate=True)
                emit(
                    EventType.PATCH_REJECTED,
                    refs=(proposal.candidate_id,),
                    payload={"reason": "duplicate_patch_hash"},
                )
                memory.record_experiment(
                    CandidateExperiment(
                        candidate_id=proposal.candidate_id,
                        patch_hash=proposal.patch_hash,
                        content_hash=None,
                        parent_identity=proposal.parent_candidate_id,
                        proposed_hypothesis=proposal.repair_hypothesis,
                        modified_files=proposal.modified_paths,
                        validation_passed=False,
                        validation_errors=("duplicate_patch_hash",),
                        correctness=None,
                        workload=None,
                        eligibility=None,
                        rejected_reason="duplicate_patch_hash",
                        charged_units=0,
                        diagnostics=("Duplicate patch hash skipped.",),
                        patch_diff=proposal.patch_diff,
                        repair_representation=proposal.repair_representation,
                        structured_edits=proposal.structured_edits,
                        lineage_parent_id=proposal.lineage_parent_id,
                        repair_action_mode=proposal.repair_action_mode,
                        ast_edits=proposal.ast_edits,
                        incremental_diff=proposal.incremental_diff,
                        diversity_status=DiversityClassification.EXACT_PATCH_DUPLICATE.value,
                        context_allocation=ctx_alloc,
                        sampling_seed=directive.sampling_seed,
                        sampling_temperature=directive.sampling_temperature,
                    )
                )
                if budget_tracker.duplicates_exhausted():
                    transition(AgentState.ESCALATED)
                    search_term_reason = TerminationReason.REPEATED_DUPLICATE_PROPOSALS
                    search_term_detail = "Maximum consecutive or total duplicate proposals reached."
                    break
                transition(AgentState.REVIEWING_FEEDBACK)
                continue

            if not val.valid:
                consecutive_duplicates = 0
                raw_payload = proposal.ast_edits or proposal.structured_edits or proposal.patch_diff
                payload_hash = hashlib.sha256(
                    json.dumps(
                        serialize_value(raw_payload), sort_keys=True, ensure_ascii=True
                    ).encode("utf-8")
                ).hexdigest()
                if (
                    any("no_op_" in r for r in val.rejection_reasons)
                    or payload_hash in seen_invalid_payload_hashes
                ):
                    consecutive_stagnation += 1
                else:
                    consecutive_stagnation = 0
                seen_invalid_payload_hashes.add(payload_hash)
                budget_tracker.record_candidate_proposal(accepted_unique=False, duplicate=False)
                err_txt = "; ".join(val.rejection_reasons)
                emit(
                    EventType.PATCH_REJECTED,
                    refs=(proposal.candidate_id,),
                    payload={"reasons": list(val.rejection_reasons)},
                )
                memory.record_experiment(
                    CandidateExperiment(
                        candidate_id=proposal.candidate_id,
                        patch_hash=proposal.patch_hash,
                        content_hash=None,
                        parent_identity=proposal.parent_candidate_id,
                        proposed_hypothesis=proposal.repair_hypothesis,
                        modified_files=proposal.modified_paths,
                        validation_passed=False,
                        validation_errors=val.rejection_reasons,
                        correctness=None,
                        workload=None,
                        eligibility=None,
                        rejected_reason=err_txt,
                        charged_units=0,
                        diagnostics=val.rejection_reasons,
                        patch_diff=proposal.patch_diff,
                        repair_representation=proposal.repair_representation,
                        structured_edits=proposal.structured_edits,
                        lineage_parent_id=proposal.lineage_parent_id,
                        repair_action_mode=proposal.repair_action_mode,
                        ast_edits=proposal.ast_edits,
                        incremental_diff=proposal.incremental_diff,
                        context_allocation=ctx_alloc,
                        sampling_seed=directive.sampling_seed,
                        sampling_temperature=directive.sampling_temperature,
                    )
                )
                transition(AgentState.REVIEWING_FEEDBACK)
                continue

            # Apply in temporary disposable workspace solely to verify post-apply & content hash
            content_hash: str | None = None
            apply_error = ""
            cand_files: dict[str, str] = dict(task.combined_files)
            try:
                with prepare_candidate_workspace(
                    candidate_id=proposal.candidate_id,
                    parent_ref=proposal.parent_candidate_id,
                    parent_files=task.combined_files,
                    patch_diff=proposal.patch_diff,
                    patch_hash=proposal.patch_hash,
                    allowed_paths=task.allowed_patch_paths,
                ) as (_ws_dir, ws_spec):
                    content_hash = ws_spec.content_hash
                    for rel_p in task.allowed_patch_paths:
                        fp = Path(_ws_dir) / rel_p
                        if fp.is_file():
                            cand_files[rel_p] = fp.read_text(encoding="utf-8")
            except Exception as exc:  # noqa: BLE001
                apply_error = str(exc)

            if apply_error:
                consecutive_duplicates = 0
                budget_tracker.record_candidate_proposal(accepted_unique=False, duplicate=False)
                emit(
                    EventType.PATCH_REJECTED,
                    refs=(proposal.candidate_id,),
                    payload={"reason": apply_error},
                )
                memory.record_experiment(
                    CandidateExperiment(
                        candidate_id=proposal.candidate_id,
                        patch_hash=proposal.patch_hash,
                        content_hash=None,
                        parent_identity=proposal.parent_candidate_id,
                        proposed_hypothesis=proposal.repair_hypothesis,
                        modified_files=proposal.modified_paths,
                        validation_passed=False,
                        validation_errors=(apply_error,),
                        correctness=None,
                        workload=None,
                        eligibility=None,
                        rejected_reason=apply_error,
                        charged_units=0,
                        diagnostics=(apply_error,),
                        patch_diff=proposal.patch_diff,
                        repair_representation=proposal.repair_representation,
                        structured_edits=proposal.structured_edits,
                        lineage_parent_id=proposal.lineage_parent_id,
                        repair_action_mode=proposal.repair_action_mode,
                        ast_edits=proposal.ast_edits,
                        incremental_diff=proposal.incremental_diff,
                        context_allocation=ctx_alloc,
                        sampling_seed=directive.sampling_seed,
                        sampling_temperature=directive.sampling_temperature,
                    )
                )
                transition(AgentState.REVIEWING_FEEDBACK)
                continue

            div_assessment = assess_candidate_diversity(
                candidate_id=proposal.candidate_id,
                parent_candidate_id=proposal.lineage_parent_id,
                target_files=proposal.modified_paths,
                edited_anchors=proposal.changed_anchor_ids,
                edited_symbols=proposal.changed_symbols,
                operations=tuple(e.operation.value for e in proposal.ast_edits),
                patch_sha256=proposal.patch_hash,
                resulting_content_sha256=content_hash,
                candidate_source_files=cand_files,
                prior_records=memory.mechanism_records(),
                seen_patch_hashes=prior_patch_hashes,
                seen_content_hashes=prior_content_hashes,
            )

            if memory.is_duplicate_content(content_hash) or div_assessment.should_reject:
                consecutive_duplicates += 1
                budget_tracker.record_candidate_proposal(accepted_unique=False, duplicate=True)
                emit(
                    EventType.CANDIDATE_REJECTED,
                    refs=(proposal.candidate_id,),
                    payload={
                        "reason": "duplicate_resulting_source_content",
                        "content_hash": content_hash,
                    },
                )
                memory.record_mechanism(
                    RepairMechanismRecord(
                        candidate_id=div_assessment.mechanism_record.candidate_id,
                        parent_candidate_id=div_assessment.mechanism_record.parent_candidate_id,
                        target_files=div_assessment.mechanism_record.target_files,
                        edited_anchors=div_assessment.mechanism_record.edited_anchors,
                        edited_symbols=div_assessment.mechanism_record.edited_symbols,
                        operations=div_assessment.mechanism_record.operations,
                        patch_sha256=div_assessment.mechanism_record.patch_sha256,
                        resulting_content_sha256=(
                            div_assessment.mechanism_record.resulting_content_sha256
                        ),
                        mechanism_signature=div_assessment.mechanism_record.mechanism_signature,
                        mechanism_tags=div_assessment.mechanism_record.mechanism_tags,
                        dev_correctness_passed=None,
                        dev_workload_passed=None,
                        rejected_reason="duplicate_resulting_source_content",
                    )
                )
                memory.record_experiment(
                    CandidateExperiment(
                        candidate_id=proposal.candidate_id,
                        patch_hash=proposal.patch_hash,
                        content_hash=content_hash,
                        parent_identity=proposal.parent_candidate_id,
                        proposed_hypothesis=proposal.repair_hypothesis,
                        modified_files=proposal.modified_paths,
                        validation_passed=True,
                        validation_errors=(),
                        correctness=None,
                        workload=None,
                        eligibility=None,
                        rejected_reason="duplicate_resulting_source_content",
                        charged_units=0,
                        diagnostics=(
                            div_assessment.warning_message
                            or "Resulting source content matches previously evaluated candidate.",
                        ),
                        patch_diff=proposal.patch_diff,
                        repair_representation=proposal.repair_representation,
                        structured_edits=proposal.structured_edits,
                        lineage_parent_id=proposal.lineage_parent_id,
                        repair_action_mode=proposal.repair_action_mode,
                        ast_edits=proposal.ast_edits,
                        incremental_diff=proposal.incremental_diff,
                        mechanism_signature=div_assessment.mechanism_record.mechanism_signature,
                        mechanism_tags=div_assessment.mechanism_record.mechanism_tags,
                        diversity_status=div_assessment.classification.value,
                        diversity_warning=div_assessment.warning_message,
                        context_allocation=ctx_alloc,
                        sampling_seed=directive.sampling_seed,
                        sampling_temperature=directive.sampling_temperature,
                    )
                )
                if budget_tracker.duplicates_exhausted():
                    transition(AgentState.ESCALATED)
                    search_term_reason = TerminationReason.REPEATED_DUPLICATE_PROPOSALS
                    search_term_detail = "Maximum duplicate candidate content threshold reached."
                    break
                transition(AgentState.REVIEWING_FEEDBACK)
                continue

            consecutive_duplicates = 0
            consecutive_stagnation = 0
            budget_tracker.record_candidate_proposal(accepted_unique=True, duplicate=False)
            transition(AgentState.RUNNING_DEVELOPMENT_EXPERIMENT)
            emit(
                EventType.CANDIDATE_PREPARED,
                refs=(proposal.candidate_id,),
                payload={"content_hash": content_hash},
            )

            # Check correctness budget
            ok_corr, corr_msg = budget_tracker.can_run_correctness()
            if not ok_corr:
                transition(AgentState.BUDGET_EXHAUSTED)
                search_term_reason = _termination_from_budget_reason(corr_msg)
                search_term_detail = corr_msg
                break

            try:
                corr_exec = execution_runner.run_dev_correctness(
                    task=task,
                    candidate_id=proposal.candidate_id,
                    parent_ref=proposal.parent_candidate_id,
                    patch_diff=proposal.patch_diff,
                    patch_hash=proposal.patch_hash,
                )
            except ExecutionUnavailableError as exc:
                transition(AgentState.EXECUTION_UNAVAILABLE)
                search_term_reason = TerminationReason.EXECUTION_UNAVAILABLE
                search_term_detail = str(exc)
                break

            charged = budget_tracker.record_correctness_run()
            emit(
                EventType.CORRECTNESS_EXECUTED,
                refs=(proposal.candidate_id,),
                payload={
                    "status": corr_exec.execution_status.value,
                    "all_passed": (
                        corr_exec.correctness.all_required_passed
                        if corr_exec.correctness
                        else False
                    ),
                },
            )
            emit(EventType.BUDGET_UPDATED, payload=serialize_value(budget_tracker.snapshot()))

            corr_obs = corr_exec.correctness
            corr_passed = bool(corr_obs is not None and corr_obs.all_required_passed)
            tools.mark_functional_correctness_observed(corr_passed)
            if corr_passed:
                sequential_stage2_unlocked = True

            # Sequential only runs workload on functionally correct candidates (or Stage 2)
            should_run_workload = (
                strategy_uses_joint_feedback(config.strategy_name)
                or corr_passed
                or sequential_stage2_unlocked
            )

            wl_obs = None
            wl_infra_err = False
            wl_invalid_evidence = False
            wl_diag = ""
            wl_canary_failed = False
            wl_exec_attr: Any = None
            if should_run_workload:
                ok_wl, wl_msg = budget_tracker.can_run_workload()
                if not ok_wl:
                    transition(AgentState.BUDGET_EXHAUSTED)
                    search_term_reason = _termination_from_budget_reason(wl_msg)
                    search_term_detail = wl_msg
                    break
                try:
                    wl_exec = execution_runner.run_dev_workload(
                        task=task,
                        candidate_id=proposal.candidate_id,
                        parent_ref=proposal.parent_candidate_id,
                        patch_diff=proposal.patch_diff,
                        patch_hash=proposal.patch_hash,
                    )
                except ExecutionUnavailableError as exc:
                    transition(AgentState.EXECUTION_UNAVAILABLE)
                    search_term_reason = TerminationReason.EXECUTION_UNAVAILABLE
                    search_term_detail = str(exc)
                    break

                charged += budget_tracker.record_workload_run()
                wl_obs = wl_exec.workload
                wl_diag = wl_exec.error_diagnostic
                wl_canary_failed = not wl_exec.canary_verified
                wl_exec_attr = getattr(wl_exec, "resource_attribution", None)
                wl_invalid_evidence = (
                    wl_canary_failed or wl_exec.execution_status == ExecutionStatus.INVALID_EVIDENCE
                )
                wl_infra_err = (
                    wl_exec.execution_status
                    in {
                        ExecutionStatus.INFRASTRUCTURE_ERROR,
                        ExecutionStatus.TIMEOUT,
                        ExecutionStatus.INVALID_EVIDENCE,
                    }
                    or wl_canary_failed
                )
                emit(
                    EventType.WORKLOAD_EXECUTED,
                    refs=(proposal.candidate_id,),
                    payload={
                        "status": wl_exec.execution_status.value,
                        "canary_verified": wl_exec.canary_verified,
                        "primary_cost": (
                            wl_obs.measurement.primary_cost
                            if wl_obs and wl_obs.measurement
                            else None
                        ),
                    },
                )
                emit(EventType.BUDGET_UPDATED, payload=serialize_value(budget_tracker.snapshot()))

            if should_run_workload:
                elig: EligibilityResult = evaluate_eligibility(
                    patch_applied=True,
                    patch_error="",
                    correctness=corr_obs,
                    workload=wl_obs if not wl_canary_failed else None,
                    query_budget=task.dev_query_budget,
                    infrastructure_error=(
                        wl_infra_err or corr_exec.execution_status != ExecutionStatus.COMPLETED
                    ),
                )
            else:
                elig = EligibilityResult(
                    eligible=False,
                    valid_execution=bool(corr_obs and corr_obs.execution_valid),
                    required_correctness_checks_pass=False,
                    within_query_budget=False,
                    protected_requirements_preserved=bool(
                        corr_obs and corr_obs.protected_preserved
                    ),
                    measured_query_cost=None,
                    frozen_query_budget=task.dev_query_budget,
                    rejection_reasons=(RejectionReason.CORRECTNESS_FAILURE,),
                )

            rej_str = "" if elig.eligible else ", ".join(r.value for r in elig.rejection_reasons)
            diags: list[str] = []
            if div_assessment.warning_message:
                diags.append(div_assessment.warning_message)
            if wl_diag:
                diags.append(wl_diag)
            if corr_exec.error_diagnostic:
                diags.append(corr_exec.error_diagnostic)
            if (
                not corr_passed
                and wl_obs
                and wl_obs.measurement
                and wl_obs.measurement.primary_cost <= task.dev_query_budget
            ):
                diags.append(
                    "Low query count occurred alongside failed correctness check "
                    "and is NOT an optimization."
                )

            allow_perf_after = (
                strategy_uses_joint_feedback(config.strategy_name)
                or corr_passed
                or sequential_stage2_unlocked
            )
            perf_fb_obj = build_structured_performance_feedback(
                withhold_performance=not allow_perf_after,
                correctness_passed=corr_passed,
                metric_name=task.dev_workload_metric.value,
                dev_budget=task.dev_query_budget,
                workload=wl_obs,
                attribution=wl_exec_attr,
                baseline_xy_value=baseline_xy_cost if allow_perf_after else None,
                error_diagnostic=wl_diag,
            )
            if perf_fb_obj.validity != PerformanceFeedbackValidity.WITHHELD_STAGE_1:
                latest_perf_feedback = perf_fb_obj.to_dict()

            res_attr_dict = (
                serialize_value(wl_exec_attr)
                if (allow_perf_after and wl_exec_attr is not None)
                else None
            )

            memory.record_mechanism(
                RepairMechanismRecord(
                    candidate_id=div_assessment.mechanism_record.candidate_id,
                    parent_candidate_id=div_assessment.mechanism_record.parent_candidate_id,
                    target_files=div_assessment.mechanism_record.target_files,
                    edited_anchors=div_assessment.mechanism_record.edited_anchors,
                    edited_symbols=div_assessment.mechanism_record.edited_symbols,
                    operations=div_assessment.mechanism_record.operations,
                    patch_sha256=div_assessment.mechanism_record.patch_sha256,
                    resulting_content_sha256=(
                        div_assessment.mechanism_record.resulting_content_sha256
                    ),
                    mechanism_signature=div_assessment.mechanism_record.mechanism_signature,
                    mechanism_tags=div_assessment.mechanism_record.mechanism_tags,
                    dev_correctness_passed=corr_passed,
                    dev_workload_passed=(elig.within_query_budget if should_run_workload else None),
                    rejected_reason=rej_str,
                )
            )
            if lineage.get(proposal.candidate_id) is None and proposal.candidate_id != "XY":
                lineage.add_node(
                    CandidateLineageNode(
                        candidate_id=proposal.candidate_id,
                        parent_candidate_id=directive.parent_candidate_id,
                        repair_action_mode=directive.mode,
                        base_state_id=directive.base_ref,
                        patch_sha256=proposal.patch_hash,
                        incremental_diff_sha256=(
                            proposal.incremental_patch_hash or proposal.patch_hash
                        ),
                        resulting_content_sha256=content_hash,
                        dev_correctness_passed=corr_passed,
                        protected_preserved=bool(corr_obs and corr_obs.protected_preserved),
                        dev_workload_passed=bool(elig.within_query_budget),
                        dev_metric_value=elig.measured_query_cost,
                        rejected_reason=rej_str,
                    )
                )
            if corr_passed and bool(corr_obs and corr_obs.protected_preserved):
                candidate_trees[proposal.candidate_id] = (
                    cand_files,
                    build_source_anchor_table(
                        files_by_path=cand_files,
                        parent_ref=proposal.candidate_id,
                        allowed_paths=task.allowed_patch_paths,
                    ),
                )

            exp_rec = CandidateExperiment(
                candidate_id=proposal.candidate_id,
                patch_hash=proposal.patch_hash,
                content_hash=content_hash,
                parent_identity=proposal.parent_candidate_id,
                proposed_hypothesis=proposal.repair_hypothesis,
                modified_files=proposal.modified_paths,
                validation_passed=True,
                validation_errors=(),
                correctness=corr_obs,
                workload=wl_obs,
                eligibility=elig,
                rejected_reason=rej_str,
                charged_units=charged,
                diagnostics=tuple(diags),
                patch_diff=proposal.patch_diff,
                repair_representation=proposal.repair_representation,
                structured_edits=proposal.structured_edits,
                lineage_parent_id=proposal.lineage_parent_id,
                repair_action_mode=proposal.repair_action_mode,
                ast_edits=proposal.ast_edits,
                incremental_diff=proposal.incremental_diff,
                mechanism_signature=div_assessment.mechanism_record.mechanism_signature,
                mechanism_tags=div_assessment.mechanism_record.mechanism_tags,
                diversity_status=div_assessment.classification.value,
                diversity_warning=div_assessment.warning_message,
                resource_attribution=res_attr_dict,
                performance_feedback=perf_fb_obj.to_dict(),
                context_allocation=ctx_alloc,
                sampling_seed=directive.sampling_seed,
                sampling_temperature=directive.sampling_temperature,
            )
            memory.record_experiment(exp_rec)

            if wl_invalid_evidence:
                emit(
                    EventType.CANDIDATE_REJECTED,
                    refs=(proposal.candidate_id,),
                    payload={"rejection_reasons": rej_str},
                )
                transition(AgentState.INVALID_EVIDENCE)
                search_term_reason = TerminationReason.INVALID_EVIDENCE
                search_term_detail = (
                    "Workload instrumentation canary verification failed."
                    if wl_canary_failed
                    else (wl_diag or "Workload execution produced invalid evidence.")
                )
                break

            if elig.eligible:
                selected_proposal = proposal
                selected_experiment_idx = len(memory.experiments()) - 1
                transition(AgentState.DEVELOPMENT_ELIGIBLE)
                emit(
                    EventType.CANDIDATE_ACCEPTED_FOR_DEVELOPMENT,
                    refs=(proposal.candidate_id,),
                    payload={
                        "measured_cost": elig.measured_query_cost,
                        "dev_query_budget": task.dev_query_budget,
                    },
                )
                break

            emit(
                EventType.CANDIDATE_REJECTED,
                refs=(proposal.candidate_id,),
                payload={"rejection_reasons": rej_str},
            )
            transition(AgentState.REVIEWING_FEEDBACK)

        # If search terminated without finding a dev-eligible candidate
        if selected_proposal is None:
            emit(
                EventType.SEARCH_TERMINATED,
                payload={
                    "reason": (search_term_reason or TerminationReason.EXPLICIT_ESCALATION).value
                },
            )
            return self._finalize_non_success(
                run_id=eff_run_id,
                config=config,
                final_state=state,
                termination_reason=search_term_reason or TerminationReason.NO_ADMISSIBLE_ACTION,
                prov_caps=prov_caps,
                exec_caps=exec_caps,
                ctx_summary=ctx_summary,
                inv_summary=inv_summary,
                memory=memory,
                tools=tools,
                budget_tracker=budget_tracker,
                events=events,
                task=task,
                manifest_sha=manifest_sha,
                reason_detail=search_term_detail,
                emit=emit,
                lineage_summary=lineage.to_dict(),
                prompt_version=eff_prompt_ver,
                schema_version=eff_schema_ver,
            )

        # --- Stage 3: Single-Shot Independent Final Verification ---
        emit(
            EventType.SEARCH_TERMINATED,
            refs=(selected_proposal.candidate_id,),
            payload={"reason": "development_eligible_selected"},
        )
        transition(AgentState.FINAL_EVALUATION)
        emit(
            EventType.FINAL_EVALUATION_STARTED,
            refs=(selected_proposal.candidate_id,),
        )

        exps = list(memory.experiments())
        assert selected_experiment_idx is not None
        sel_exp = exps[selected_experiment_idx]

        if isinstance(execution_runner, HardenedCandidateExecutionRunner):
            receipt_ctx = {
                "run_id": eff_run_id,
                "strategy_name": config.strategy_name.value,
                "provider_name": config.provider_name,
                "model_id": config.model_id,
                "model_artifact_identity": {
                    "provider": config.provider_name,
                    "model_id": config.model_id,
                    "num_ctx": config.num_ctx,
                    "keep_alive": config.keep_alive,
                    "provider_version": prov_caps.get("version"),
                },
                "revision_identities": dict(task.revisions),
                "source_manifest_identity": str(full_manifest.get("scenario_source_sha256", "")),
                "experiment_protocol_hash": manifest_sha,
                "dev_spec_identity": str(
                    full_manifest.get("development_correctness_specs", {}).get(
                        "dev_harness_source_sha256", ""
                    )
                ),
                "dev_workload_id": task.dev_workload_id,
                "artifact_hashes": {},
            }
            final_res = execution_runner.run_independent_final(
                final_spec=final_spec,
                candidate_id=selected_proposal.candidate_id,
                parent_ref=selected_proposal.parent_candidate_id,
                patch_diff=selected_proposal.patch_diff,
                patch_hash=selected_proposal.patch_hash,
                expected_content_hash=sel_exp.content_hash,
                receipt_context=receipt_ctx,
            )
        else:
            final_res = execution_runner.run_independent_final(
                final_spec=final_spec,
                candidate_id=selected_proposal.candidate_id,
                parent_ref=selected_proposal.parent_candidate_id,
                patch_diff=selected_proposal.patch_diff,
                patch_hash=selected_proposal.patch_hash,
            )

        structured_acceptance = getattr(execution_runner, "last_acceptance", None)
        verification_receipt = getattr(execution_runner, "last_receipt", None)

        emit(
            EventType.FINAL_EVALUATION_COMPLETED,
            refs=(selected_proposal.candidate_id,),
            payload={
                "outcome": final_res.outcome.value,
                "executed": final_res.executed,
                "measured_cost": (
                    final_res.workload.measurement.primary_cost
                    if final_res.workload and final_res.workload.measurement
                    else None
                ),
                "final_query_budget": final_spec.final_query_budget,
                "receipt_id": getattr(verification_receipt, "receipt_id", None),
            },
        )

        exps[selected_experiment_idx] = CandidateExperiment(
            candidate_id=sel_exp.candidate_id,
            patch_hash=sel_exp.patch_hash,
            content_hash=sel_exp.content_hash,
            parent_identity=sel_exp.parent_identity,
            proposed_hypothesis=sel_exp.proposed_hypothesis,
            modified_files=sel_exp.modified_files,
            validation_passed=sel_exp.validation_passed,
            validation_errors=sel_exp.validation_errors,
            correctness=sel_exp.correctness,
            workload=sel_exp.workload,
            eligibility=sel_exp.eligibility,
            rejected_reason=sel_exp.rejected_reason,
            charged_units=sel_exp.charged_units,
            diagnostics=sel_exp.diagnostics,
            patch_diff=sel_exp.patch_diff,
            repair_representation=sel_exp.repair_representation,
            structured_edits=sel_exp.structured_edits,
            selected_for_final=True,
            final_evaluation=final_res,
            lineage_parent_id=sel_exp.lineage_parent_id,
            repair_action_mode=sel_exp.repair_action_mode,
            ast_edits=sel_exp.ast_edits,
            incremental_diff=sel_exp.incremental_diff,
            mechanism_signature=sel_exp.mechanism_signature,
            mechanism_tags=sel_exp.mechanism_tags,
            diversity_status=sel_exp.diversity_status,
            diversity_warning=sel_exp.diversity_warning,
            resource_attribution=sel_exp.resource_attribution,
            performance_feedback=sel_exp.performance_feedback,
            context_allocation=sel_exp.context_allocation,
            sampling_seed=sel_exp.sampling_seed,
            sampling_temperature=sel_exp.sampling_temperature,
        )

        if final_res.outcome == RunOutcome.VERIFIED_FOR_SCOPE:
            transition(AgentState.VERIFIED_FOR_SCOPE)
            term_reason = TerminationReason.VERIFIED_FOR_SCOPE
            success = True
        elif final_res.outcome == RunOutcome.INVALID_EVIDENCE:
            transition(AgentState.INVALID_EVIDENCE)
            term_reason = TerminationReason.INVALID_EVIDENCE
            success = False
        elif final_res.outcome == RunOutcome.INFRASTRUCTURE_ERROR:
            transition(AgentState.EXECUTION_UNAVAILABLE)
            term_reason = TerminationReason.INFRASTRUCTURE_FAILURE
            success = False
        else:
            transition(AgentState.ESCALATED)
            term_reason = TerminationReason.FINAL_VERIFICATION_FAILED
            success = False

        final_q = (
            final_res.workload.measurement.primary_cost
            if final_res.workload and final_res.workload.measurement
            else None
        )
        dev_q = sel_exp.eligibility.measured_query_cost if sel_exp.eligibility else None
        executed_checks = (sel_exp.correctness.applicable_tests if sel_exp.correctness else ()) + (
            final_res.correctness.applicable_tests if final_res.correctness else ()
        )
        obs_failures = final_res.correctness.failed_tests if final_res.correctness else ()
        rec = FinalRecommendation(
            success=success,
            outcome=final_res.outcome,
            termination_reason=term_reason,
            selected_candidate_id=selected_proposal.candidate_id,
            selected_patch_diff=selected_proposal.patch_diff,
            selected_patch_hash=selected_proposal.patch_hash,
            revision_provenance=dict(task.revisions),
            supporting_evidence=tuple(
                f"{h.hypothesis_id}: {h.evidence_state.value} — {h.expected_failure_mechanism}"
                for h in memory.hypotheses()
            ),
            executed_checks=tuple(dict.fromkeys(executed_checks)),
            measured_dev_cost=dev_q,
            measured_final_cost=final_q,
            final_evaluation=final_res,
            attempted_hypotheses=tuple(h.hypothesis_id for h in memory.hypotheses()),
            attempted_candidates_count=len(exps),
            observed_failures=tuple(obs_failures),
            remaining_uncertainty=tuple(h.uncertainty_statement for h in memory.hypotheses()),
            infrastructure_or_model_limitations=(
                ("Generated by MockModelProvider test double; not live LLM evidence.",)
                if provider.is_mock
                else ()
            ),
            human_review_required=True,
            suggested_human_direction=(
                "Inspect unified diff, dev/final SQLite query measurements, and probe evidence "
                "before human sign-off."
                if success
                else "Development-eligible candidate failed independent held-out final grading; "
                "inspect held-out failure reasons before opening a new investigation."
            ),
        )
        emit(
            EventType.RUN_COMPLETED,
            refs=(selected_proposal.candidate_id,),
            payload={"final_state": state.value, "outcome": final_res.outcome.value},
        )
        return AgentRun(
            run_id=eff_run_id,
            config=config,
            final_state=state,
            termination_reason=term_reason,
            is_mock_run=provider.is_mock or execution_runner.is_mock_execution,
            provider_capabilities_snapshot=prov_caps,
            execution_capabilities_snapshot=exec_caps,
            context_summary=ctx_summary,
            investigation_summary=inv_summary,
            hypotheses=memory.hypotheses(),
            candidates=tuple(exps),
            events=tuple(events),
            budget_consumption=budget_tracker.snapshot(),
            final_evaluation=final_res,
            recommendation=rec,
            model_requests_summary=memory.model_requests_summary(),
            model_responses_summary=memory.model_responses_summary(),
            rejected_tool_requests=tools.rejected_requests,
            memory_entries_count=memory.entries_count,
            experiment_manifest_sha256=manifest_sha,
            structured_acceptance=structured_acceptance,
            verification_receipt=verification_receipt,
            lineage_summary=lineage.to_dict(),
            prompt_version=eff_prompt_ver,
            schema_version=eff_schema_ver,
        )

    def _call_model_with_retries(
        self,
        *,
        request_builder: Any,
        provider: ModelProvider,
        budget_tracker: AgentBudgetTracker,
        memory: AgentExperimentalMemory,
        emit: Any,
        run_id: str,
        default_num_ctx: int = 12288,
        default_keep_alive: str | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> tuple[ModelResponse | None, TerminationReason | None, AgentState, str]:
        prior_errors: list[dict[str, str]] = []
        while True:
            if should_cancel is not None and should_cancel():
                return (
                    None,
                    TerminationReason.CANCELLED_BY_USER,
                    AgentState.ESCALATED,
                    "Cancelled by Studio job request.",
                )
            ok_model, m_msg = budget_tracker.can_call_model()
            if not ok_model:
                return (
                    None,
                    _termination_from_budget_reason(m_msg),
                    AgentState.BUDGET_EXHAUSTED,
                    m_msg,
                )
            req_id = f"{run_id}-req-{budget_tracker.snapshot().model_calls + 1:02d}"
            req: ModelRequest = request_builder(req_id)
            new_params = dict(req.generation_params)
            new_params.setdefault("num_ctx", default_num_ctx)
            if default_keep_alive is not None:
                new_params.setdefault("keep_alive", default_keep_alive)
            if prior_errors and isinstance(new_params.get("seed"), int):
                new_params["seed"] = int(new_params["seed"]) + len(prior_errors)
            req = ModelRequest(
                request_id=req.request_id,
                role=req.role,
                model_id=req.model_id,
                system_instructions=req.system_instructions,
                task_context=(
                    {
                        **req.task_context,
                        "prior_validation_errors": list(prior_errors),
                    }
                    if prior_errors
                    else req.task_context
                ),
                response_schema_name=req.response_schema_name,
                response_schema=req.response_schema,
                available_tools=req.available_tools,
                experiment_history=req.experiment_history,
                generation_params=new_params,
                timeout_seconds=req.timeout_seconds,
                max_output_tokens=req.max_output_tokens,
            )
            emit(
                EventType.MODEL_REQUESTED,
                refs=(req.request_id, req.role.value),
                payload={"schema": req.response_schema_name, "model_id": req.model_id},
            )
            try:
                resp = provider.generate(req)
            except ProviderTimeoutError as exc:
                return (
                    None,
                    TerminationReason.PROVIDER_UNAVAILABLE,
                    AgentState.PROVIDER_FAILURE,
                    str(exc),
                )
            except ProviderError as exc:
                return (
                    None,
                    TerminationReason.PROVIDER_UNAVAILABLE,
                    AgentState.PROVIDER_FAILURE,
                    str(exc),
                )

            budget_tracker.record_model_response(resp)
            memory.record_model_call(
                {
                    "request_id": req.request_id,
                    "role": req.role.value,
                    "schema": req.response_schema_name,
                    "model_id": req.model_id,
                },
                {
                    "request_id": resp.request_id,
                    "validation_status": resp.validation_status.value,
                    "observed_model_id": resp.observed_model_id,
                    "latency_ms": resp.latency_ms,
                    "usage": serialize_value(resp.usage),
                    "error_message": resp.error_message,
                    "structured_output": resp.structured_output,
                    "raw_output_excerpt": resp.raw_output[:4000],
                },
            )
            emit(
                EventType.MODEL_RESPONDED,
                refs=(resp.request_id,),
                payload={
                    "validation_status": resp.validation_status.value,
                    "latency_ms": resp.latency_ms,
                },
            )
            if (
                resp.validation_status == ValidationStatus.VALID
                and resp.structured_output is not None
            ):
                return resp, None, AgentState.INVESTIGATING, ""

            ok_retry, r_msg = budget_tracker.can_retry_validation()
            if not ok_retry:
                return (
                    None,
                    TerminationReason.REPEATED_INVALID_OUTPUTS,
                    AgentState.INVALID_EVIDENCE,
                    f"{r_msg}: {resp.error_message}",
                )
            prior_errors.append(
                {
                    "attempt": str(len(prior_errors) + 1),
                    "validation_status": resp.validation_status.value,
                    "error_message": resp.error_message,
                }
            )
            budget_tracker.record_validation_retry()

    def _request_controller_action(
        self,
        *,
        phase: str,
        extra: dict[str, Any],
        config: AgentConfiguration,
        task: SanitizedTaskExport,
        provider: ModelProvider,
        budget_tracker: AgentBudgetTracker,
        memory: AgentExperimentalMemory,
        tools: AgentToolRegistry,
        state: AgentState,
        emit: Any,
    ) -> tuple[ControllerActionType | None, TerminationReason | None, AgentState]:
        ok_model, m_msg = budget_tracker.can_call_model()
        if not ok_model:
            return None, _termination_from_budget_reason(m_msg), AgentState.BUDGET_EXHAUSTED
        req = ModelRequest(
            request_id=f"act-{budget_tracker.snapshot().model_calls + 1:02d}",
            role=AgentRole.CONTROLLER,
            model_id=config.model_id,
            system_instructions=CONTROLLER_SYSTEM_PROMPT,
            task_context={
                "scenario_id": task.scenario_id,
                "controller_phase": phase,
                "available_diagnostic_ids": [d.probe_id for d in task.available_diagnostics],
                **extra,
            },
            response_schema_name="controller_action",
            response_schema=CONTROLLER_ACTION_SCHEMA,
            available_tools=tools.list_permitted_tools(state),
            experiment_history=memory.history_for_model(),
            generation_params={
                "temperature": config.temperature,
                "seed": config.seed,
                "num_ctx": config.num_ctx,
                **({"keep_alive": config.keep_alive} if config.keep_alive is not None else {}),
            },
            timeout_seconds=config.request_timeout_seconds,
            max_output_tokens=min(config.max_output_tokens, 512),
        )
        emit(
            EventType.MODEL_REQUESTED, refs=(req.request_id, "controller"), payload={"phase": phase}
        )
        try:
            resp = provider.generate(req)
        except ProviderError:
            return None, TerminationReason.PROVIDER_UNAVAILABLE, AgentState.PROVIDER_FAILURE
        budget_tracker.record_model_response(resp)
        emit(
            EventType.MODEL_RESPONDED,
            refs=(resp.request_id,),
            payload={"validation_status": resp.validation_status.value},
        )
        if resp.validation_status != ValidationStatus.VALID or resp.structured_output is None:
            return None, TerminationReason.REPEATED_INVALID_OUTPUTS, AgentState.INVALID_EVIDENCE
        act, errs = validate_controller_action_payload(resp.structured_output)
        if act is None or errs:
            return None, TerminationReason.REPEATED_INVALID_OUTPUTS, AgentState.INVALID_EVIDENCE
        return act.action, None, state

    def _build_early_terminal_run(
        self,
        *,
        run_id: str,
        config: AgentConfiguration,
        final_state: AgentState,
        termination_reason: TerminationReason,
        prov_caps: dict[str, Any],
        exec_caps: dict[str, Any],
        budget_tracker: AgentBudgetTracker,
        memory: AgentExperimentalMemory,
        events: list[AgentEvent],
        diagnostic: str,
    ) -> AgentRun:
        rec = FinalRecommendation(
            success=False,
            outcome=(
                RunOutcome.INFRASTRUCTURE_ERROR
                if final_state == AgentState.EXECUTION_UNAVAILABLE
                else RunOutcome.INCONCLUSIVE
            ),
            termination_reason=termination_reason,
            selected_candidate_id=None,
            selected_patch_diff=None,
            selected_patch_hash=None,
            revision_provenance={},
            supporting_evidence=(),
            executed_checks=(),
            measured_dev_cost=None,
            measured_final_cost=None,
            final_evaluation=None,
            attempted_hypotheses=(),
            attempted_candidates_count=0,
            observed_failures=(diagnostic,),
            remaining_uncertainty=(),
            infrastructure_or_model_limitations=(diagnostic,),
            human_review_required=True,
            suggested_human_direction=diagnostic,
        )
        return AgentRun(
            run_id=run_id,
            config=config,
            final_state=final_state,
            termination_reason=termination_reason,
            is_mock_run=config.is_mock_provider,
            provider_capabilities_snapshot=prov_caps,
            execution_capabilities_snapshot=exec_caps,
            context_summary={"blocked_reason": diagnostic},
            investigation_summary=None,
            hypotheses=(),
            candidates=(),
            events=tuple(events),
            budget_consumption=budget_tracker.snapshot(),
            final_evaluation=None,
            recommendation=rec,
            model_requests_summary=(),
            model_responses_summary=(),
            rejected_tool_requests=(),
            memory_entries_count=memory.entries_count,
            experiment_manifest_sha256="not_initialized_blocked",
        )

    def _finalize_non_success(
        self,
        *,
        run_id: str,
        config: AgentConfiguration,
        final_state: AgentState,
        termination_reason: TerminationReason,
        prov_caps: dict[str, Any],
        exec_caps: dict[str, Any],
        ctx_summary: dict[str, Any],
        inv_summary: InvestigationSummary | None,
        memory: AgentExperimentalMemory,
        tools: AgentToolRegistry,
        budget_tracker: AgentBudgetTracker,
        events: list[AgentEvent],
        task: SanitizedTaskExport,
        manifest_sha: str,
        reason_detail: str,
        emit: Any,
        lineage_summary: dict[str, Any] | None = None,
        prompt_version: str = "",
        schema_version: str = "",
    ) -> AgentRun:
        outcome = RunOutcome.NO_FEASIBLE_CANDIDATE_FOUND
        if termination_reason in {
            TerminationReason.CANDIDATE_ATTEMPT_BUDGET_EXHAUSTED,
            TerminationReason.MODEL_CALL_BUDGET_EXHAUSTED,
            TerminationReason.TOOL_CALL_BUDGET_EXHAUSTED,
            TerminationReason.EXPERIMENT_UNIT_BUDGET_EXHAUSTED,
            TerminationReason.WALL_CLOCK_DEADLINE,
        }:
            outcome = RunOutcome.BUDGET_EXHAUSTED
        elif termination_reason == TerminationReason.INVALID_EVIDENCE:
            outcome = RunOutcome.INVALID_EVIDENCE
        elif termination_reason == TerminationReason.CANCELLED_BY_USER:
            outcome = RunOutcome.CANCELLED
        elif termination_reason in {
            TerminationReason.EXECUTION_UNAVAILABLE,
            TerminationReason.INFRASTRUCTURE_FAILURE,
            TerminationReason.PROVIDER_UNAVAILABLE,
        }:
            outcome = RunOutcome.INFRASTRUCTURE_ERROR

        exps = memory.experiments()
        failures = [f"{e.candidate_id}: {e.rejected_reason}" for e in exps if e.rejected_reason]
        if reason_detail:
            failures.append(reason_detail)

        rec = FinalRecommendation(
            success=False,
            outcome=outcome,
            termination_reason=termination_reason,
            selected_candidate_id=None,
            selected_patch_diff=None,
            selected_patch_hash=None,
            revision_provenance=dict(task.revisions),
            supporting_evidence=tuple(
                f"{h.hypothesis_id}: {h.evidence_state.value}" for h in memory.hypotheses()
            ),
            executed_checks=task.required_combined_checks,
            measured_dev_cost=None,
            measured_final_cost=None,
            final_evaluation=None,
            attempted_hypotheses=tuple(h.hypothesis_id for h in memory.hypotheses()),
            attempted_candidates_count=len(exps),
            observed_failures=tuple(failures),
            remaining_uncertainty=tuple(h.uncertainty_statement for h in memory.hypotheses()),
            infrastructure_or_model_limitations=tuple(
                part
                for part in (
                    "MockModelProvider test double run." if config.is_mock_provider else "",
                    reason_detail,
                )
                if part
            ),
            human_review_required=True,
            suggested_human_direction=(
                "Review attempted hypotheses, rejected candidates, and diagnostic observations; "
                "no candidate satisfied development and final acceptance gates."
            ),
        )
        if termination_reason == TerminationReason.CANCELLED_BY_USER:
            emit(
                EventType.RUN_CANCELLED,
                payload={"final_state": final_state.value, "reason": reason_detail},
            )
        emit(
            EventType.RUN_COMPLETED,
            payload={"final_state": final_state.value, "outcome": outcome.value},
        )
        return AgentRun(
            run_id=run_id,
            config=config,
            final_state=final_state,
            termination_reason=termination_reason,
            is_mock_run=config.is_mock_provider,
            provider_capabilities_snapshot=prov_caps,
            execution_capabilities_snapshot=exec_caps,
            context_summary=ctx_summary,
            investigation_summary=inv_summary,
            hypotheses=memory.hypotheses(),
            candidates=exps,
            events=tuple(events),
            budget_consumption=budget_tracker.snapshot(),
            final_evaluation=None,
            recommendation=rec,
            model_requests_summary=memory.model_requests_summary(),
            model_responses_summary=memory.model_responses_summary(),
            rejected_tool_requests=tools.rejected_requests,
            memory_entries_count=memory.entries_count,
            experiment_manifest_sha256=manifest_sha,
            lineage_summary=lineage_summary,
            prompt_version=prompt_version,
            schema_version=schema_version,
        )
