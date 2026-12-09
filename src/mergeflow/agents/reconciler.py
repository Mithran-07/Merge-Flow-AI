"""Joint Reconciler logical role synthesizing original bounded candidate repairs."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mergeflow.agents.context_manager import ContextBudgetSpec, assemble_prioritized_context
from mergeflow.agents.models import (
    AgentConfiguration,
    AgentRole,
    CandidateProposal,
    InvestigationSummary,
    ModelRequest,
    ModelResponse,
    StructuredRepairOutput,
)
from mergeflow.agents.prompts import (
    AST_GUIDED_REPAIR_SCHEMA,
    CP5_PROMPT_VERSION,
    RECONCILER_AST_GUIDED_SYSTEM_PROMPT,
    RECONCILER_STRUCTURED_EDIT_SYSTEM_PROMPT,
    RECONCILER_SYSTEM_PROMPT,
    REPAIR_RESPONSE_SCHEMA,
    STRUCTURED_EDIT_REPAIR_SCHEMA,
    build_strategy_task_context,
    strategy_uses_joint_feedback,
)
from mergeflow.agents.providers.base import (
    validate_ast_guided_repair_payload,
    validate_repair_payload,
)
from mergeflow.agents.repair_planner import RepairPlanDirective
from mergeflow.execution.ast_edits import apply_ast_guided_edits
from mergeflow.execution.models import (
    ExecutionPolicy,
    PatchValidationResult,
    RepairRepresentation,
    SanitizedTaskExport,
)
from mergeflow.execution.patch_validator import validate_candidate_patch
from mergeflow.execution.source_anchors import SourceAnchorTable, build_source_anchor_table
from mergeflow.execution.structured_edits import apply_structured_edits_to_diff
from mergeflow.intelligence.models import ChangeIntelligenceReport
from mergeflow.models import serialize_value


class JointReconcilerRole:
    """Synthesizes and validates original repair patches using dev & dependency feedback."""

    def __init__(self, *, context_budget: ContextBudgetSpec | None = None) -> None:
        self._context_budget = context_budget or ContextBudgetSpec()
        self._last_context_allocation: dict[str, Any] | None = None

    @property
    def last_context_allocation(self) -> dict[str, Any] | None:
        return self._last_context_allocation

    def build_request(
        self,
        *,
        request_id: str,
        config: AgentConfiguration,
        task: SanitizedTaskExport,
        intel_report: ChangeIntelligenceReport | None,
        investigation_summary: InvestigationSummary,
        available_tools: tuple[str, ...],
        experiment_history: tuple[dict[str, Any], ...],
        sequential_stage2_unlocked: bool,
        active_files: Mapping[str, str] | None = None,
        active_anchor_table: SourceAnchorTable | None = None,
        repair_directive: RepairPlanDirective | None = None,
        performance_feedback: Mapping[str, Any] | None = None,
        failed_mechanisms_summary: str = "",
        prompt_version: str | None = None,
    ) -> ModelRequest:
        """Assemble Joint Reconciler ModelRequest respecting strategy feedback rules."""
        joint_mode = strategy_uses_joint_feedback(config.strategy_name)
        allow_perf = joint_mode or sequential_stage2_unlocked

        # In Sequential Stage 1 (prior to finding a functionally correct candidate),
        # hide dev workload cost signals so search strictly follows correctness-first timing.
        filtered_history: list[dict[str, Any]] = []
        for entry in experiment_history:
            copied = dict(entry)
            if not allow_perf and copied.get("category") == "candidate_experiment":
                pay = dict(copied.get("payload", {}))
                pay["measured_query_cost"] = None
                pay.pop("resource_attribution", None)
                pay.pop("performance_feedback", None)
                copied["payload"] = pay
            filtered_history.append(copied)

        feedback_mode = (
            "joint"
            if joint_mode
            else (
                "sequential_stage2_optimize"
                if sequential_stage2_unlocked
                else "sequential_stage1_correctness"
            )
        )

        use_ast_guided = config.repair_representation == RepairRepresentation.AST_GUIDED
        use_structured = config.repair_representation == RepairRepresentation.STRUCTURED_EDITS

        if use_ast_guided:
            eff_files = active_files if active_files is not None else task.combined_files
            parent_cid = repair_directive.parent_candidate_id if repair_directive else "XY"
            eff_table = active_anchor_table or build_source_anchor_table(
                files_by_path=eff_files,
                parent_ref=parent_cid,
                allowed_paths=task.allowed_patch_paths,
            )
            ctx, alloc_report = assemble_prioritized_context(
                task=task,
                strategy_name=config.strategy_name,
                intel_report=intel_report,
                anchor_table=eff_table,
                active_source_files=eff_files,
                parent_ref=task.revisions.get("XY") or "",
                parent_candidate_id=parent_cid,
                investigation_summary=investigation_summary,
                performance_feedback=performance_feedback if allow_perf else None,
                failed_mechanisms_summary=failed_mechanisms_summary,
                repair_directive=repair_directive.to_dict() if repair_directive else None,
                budget_spec=self._context_budget,
                allow_performance=allow_perf,
                prompt_version=prompt_version or CP5_PROMPT_VERSION,
            )
            self._last_context_allocation = alloc_report.to_dict()
            ctx["repair_representation"] = config.repair_representation.value
            ctx["feedback_mode"] = feedback_mode
            sys_prompt = RECONCILER_AST_GUIDED_SYSTEM_PROMPT
            schema_name = "ast_guided_repair_response"
            schema = AST_GUIDED_REPAIR_SCHEMA
        else:
            self._last_context_allocation = None
            ctx = build_strategy_task_context(
                task=task,
                strategy_name=config.strategy_name,
                intel_report=intel_report,
            )
            ctx["investigation_summary"] = serialize_value(investigation_summary)
            ctx["repair_representation"] = config.repair_representation.value
            ctx["feedback_mode"] = feedback_mode
            if allow_perf and performance_feedback is not None:
                ctx["performance_feedback"] = dict(performance_feedback)
            if failed_mechanisms_summary:
                ctx["failed_mechanisms_summary"] = failed_mechanisms_summary
            if repair_directive is not None:
                ctx["repair_directive"] = repair_directive.to_dict()
            sys_prompt = (
                RECONCILER_STRUCTURED_EDIT_SYSTEM_PROMPT
                if use_structured
                else RECONCILER_SYSTEM_PROMPT
            )
            schema_name = "structured_edit_repair_response" if use_structured else "repair_response"
            schema = STRUCTURED_EDIT_REPAIR_SCHEMA if use_structured else REPAIR_RESPONSE_SCHEMA

        eff_temp = (
            repair_directive.sampling_temperature
            if repair_directive is not None
            else config.temperature
        )
        eff_seed = repair_directive.sampling_seed if repair_directive is not None else config.seed

        return ModelRequest(
            request_id=request_id,
            role=AgentRole.JOINT_RECONCILER,
            model_id=config.model_id,
            system_instructions=sys_prompt,
            task_context=ctx,
            response_schema_name=schema_name,
            response_schema=schema,
            available_tools=available_tools,
            experiment_history=tuple(filtered_history),
            generation_params={
                "temperature": eff_temp,
                "seed": eff_seed,
                "num_ctx": config.num_ctx,
                **({"keep_alive": config.keep_alive} if config.keep_alive is not None else {}),
            },
            timeout_seconds=config.request_timeout_seconds,
            max_output_tokens=config.max_output_tokens,
        )

    def parse_and_validate_proposal(
        self,
        *,
        response: ModelResponse,
        config: AgentConfiguration,
        task: SanitizedTaskExport,
        execution_policy: ExecutionPolicy,
        seen_patch_hashes: frozenset[str],
        parent_files: Mapping[str, str] | None = None,
        parent_anchor_table: SourceAnchorTable | None = None,
        lineage_parent_id: str = "XY",
        repair_action_mode: str = "new_from_xy",
        context_allocation: dict[str, Any] | None = None,
    ) -> CandidateProposal | None:
        """Validate schema + AST edits, structured edits, or unified diff rules."""
        if response.structured_output is None:
            return None
        parsed: StructuredRepairOutput | None
        expected_parent = task.revisions.get("XY") or ""

        if config.repair_representation == RepairRepresentation.AST_GUIDED:
            parsed, errs = validate_ast_guided_repair_payload(response.structured_output)
            if parsed is None or errs:
                return None

            eff_files = parent_files if parent_files is not None else task.combined_files
            eff_table = parent_anchor_table or build_source_anchor_table(
                files_by_path=eff_files,
                parent_ref=lineage_parent_id,
                allowed_paths=task.allowed_patch_paths,
            )
            eff_edit_parent_ref = parsed.parent_candidate_id.strip()
            if (
                lineage_parent_id == "XY"
                and expected_parent
                and eff_edit_parent_ref == expected_parent.strip()
            ):
                eff_edit_parent_ref = "XY"
            transform = apply_ast_guided_edits(
                edits=parsed.ast_edits,
                anchor_table=eff_table,
                parent_files=eff_files,
                allowed_paths=task.allowed_patch_paths,
                policy=execution_policy,
                parent_ref=eff_edit_parent_ref,
                base_xy_files=task.combined_files if parent_files is not None else None,
                base_xy_ref=expected_parent,
                seen_patch_hashes=seen_patch_hashes,
            )
            extra_reasons = list(transform.rejection_reasons)
            if expected_parent and parsed.parent_identity.strip() != expected_parent.strip():
                extra_reasons.append(
                    f"parent_identity_mismatch (got {parsed.parent_identity!r}, "
                    f"expected {expected_parent!r})"
                )
            valid_flag = transform.valid and not extra_reasons
            val = PatchValidationResult(
                valid=valid_flag,
                patch_hash=transform.cumulative_patch_hash_from_xy,
                content_hash=transform.content_hash,
                parent_ref=parsed.parent_identity,
                target_paths=transform.modified_paths,
                changed_files_count=(
                    transform.patch_validation.changed_files_count
                    if transform.patch_validation
                    else len(transform.modified_paths)
                ),
                changed_lines_count=(
                    transform.patch_validation.changed_lines_count
                    if transform.patch_validation
                    else 0
                ),
                patch_bytes=(
                    transform.patch_validation.patch_bytes if transform.patch_validation else 0
                ),
                rejection_reasons=tuple(dict.fromkeys(extra_reasons)),
                is_duplicate_patch=(
                    transform.patch_validation.is_duplicate_patch
                    if transform.patch_validation
                    else False
                ),
                is_duplicate_content=(
                    transform.patch_validation.is_duplicate_content
                    if transform.patch_validation
                    else False
                ),
            )
            return CandidateProposal(
                candidate_id=parsed.candidate_id,
                parent_candidate_id=parsed.parent_identity,
                base_commit=task.revisions.get("B") or "",
                patch_diff=transform.cumulative_diff_from_xy,
                patch_hash=transform.cumulative_patch_hash_from_xy,
                modified_paths=val.target_paths,
                model_request_id=response.request_id,
                generation_strategy=config.strategy_name,
                repair_hypothesis=parsed.repair_hypothesis,
                expected_behavioral_effect=parsed.expected_behavioral_effect,
                expected_resource_effect=parsed.expected_resource_effect,
                known_risks=parsed.known_risks,
                validation_result=val,
                structured_edits=(),
                repair_representation=RepairRepresentation.AST_GUIDED,
                ast_edits=parsed.ast_edits,
                lineage_parent_id=lineage_parent_id,
                repair_action_mode=repair_action_mode,
                incremental_diff=transform.unified_diff,
                incremental_patch_hash=transform.patch_hash,
                resulting_content_sha256=transform.content_hash,
                changed_anchor_ids=transform.changed_anchor_ids,
                changed_symbols=transform.changed_symbols,
                mechanism_explanation=parsed.mechanism_explanation,
                context_allocation=context_allocation or self._last_context_allocation,
                updated_files=transform.updated_files,
            )

        use_structured = config.repair_representation == RepairRepresentation.STRUCTURED_EDITS
        parsed, errs = validate_repair_payload(
            response.structured_output,
            require_structured_edits=use_structured,
        )
        if parsed is None or errs:
            return None

        if parsed.edits:
            transform = apply_structured_edits_to_diff(
                edits=parsed.edits,
                parent_files=task.combined_files,
                allowed_paths=task.allowed_patch_paths,
                policy=execution_policy,
                parent_ref=parsed.parent_identity,
                expected_parent_ref=expected_parent,
                seen_patch_hashes=seen_patch_hashes,
            )
            val = transform.patch_validation or PatchValidationResult(
                valid=False,
                patch_hash=transform.patch_hash,
                content_hash=transform.content_hash,
                parent_ref=parsed.parent_identity,
                target_paths=transform.modified_paths,
                changed_files_count=len(transform.modified_paths),
                changed_lines_count=0,
                patch_bytes=0,
                rejection_reasons=transform.rejection_reasons,
                is_duplicate_patch=False,
                is_duplicate_content=False,
            )
            return CandidateProposal(
                candidate_id=parsed.candidate_id,
                parent_candidate_id=parsed.parent_identity,
                base_commit=task.revisions.get("B") or "",
                patch_diff=transform.unified_diff,
                patch_hash=transform.patch_hash,
                modified_paths=val.target_paths,
                model_request_id=response.request_id,
                generation_strategy=config.strategy_name,
                repair_hypothesis=parsed.repair_hypothesis,
                expected_behavioral_effect=parsed.expected_behavioral_effect,
                expected_resource_effect=parsed.expected_resource_effect,
                known_risks=parsed.known_risks,
                validation_result=val,
                structured_edits=parsed.edits,
                repair_representation=RepairRepresentation.STRUCTURED_EDITS,
            )

        val = validate_candidate_patch(
            parsed.unified_diff,
            allowed_paths=task.allowed_patch_paths,
            policy=execution_policy,
            parent_ref=parsed.parent_identity,
            expected_parent_ref=expected_parent,
            seen_patch_hashes=seen_patch_hashes,
        )
        return CandidateProposal(
            candidate_id=parsed.candidate_id,
            parent_candidate_id=parsed.parent_identity,
            base_commit=task.revisions.get("B") or "",
            patch_diff=parsed.unified_diff,
            patch_hash=val.patch_hash,
            modified_paths=val.target_paths,
            model_request_id=response.request_id,
            generation_strategy=config.strategy_name,
            repair_hypothesis=parsed.repair_hypothesis,
            expected_behavioral_effect=parsed.expected_behavioral_effect,
            expected_resource_effect=parsed.expected_resource_effect,
            known_risks=parsed.known_risks,
            validation_result=val,
            structured_edits=(),
            repair_representation=RepairRepresentation.UNIFIED_DIFF,
        )
