"""Investigator logical role synthesizing source evidence and hypothesis records."""

from __future__ import annotations

from typing import Any

from mergeflow.agents.models import (
    AgentConfiguration,
    AgentRole,
    HypothesisEvidenceItem,
    HypothesisRecord,
    InvestigationSummary,
    ModelRequest,
    ModelResponse,
    StructuredInvestigationOutput,
)
from mergeflow.agents.prompts import (
    INVESTIGATION_RESPONSE_SCHEMA,
    INVESTIGATOR_SYSTEM_PROMPT,
    build_strategy_task_context,
    strategy_uses_graph,
)
from mergeflow.agents.providers.base import validate_investigation_payload
from mergeflow.execution.models import (
    DiagnosticProbeResult,
    RepairRepresentation,
    SanitizedTaskExport,
)
from mergeflow.intelligence.models import ChangeIntelligenceReport, HypothesisEvidenceState


class InvestigatorRole:
    """Bounded Investigator consuming authorized source & strategy context."""

    def build_request(
        self,
        *,
        request_id: str,
        config: AgentConfiguration,
        task: SanitizedTaskExport,
        intel_report: ChangeIntelligenceReport | None,
        available_tools: tuple[str, ...],
        experiment_history: tuple[dict[str, Any], ...],
    ) -> ModelRequest:
        """Build a bounded investigation ModelRequest scoped by strategy visibility."""
        ctx = build_strategy_task_context(
            task=task,
            strategy_name=config.strategy_name,
            intel_report=intel_report,
        )
        if config.repair_representation == RepairRepresentation.AST_GUIDED:
            # Trim redundant graph fields & overly verbose sources for focused investigation calls
            graph_ctx = ctx.get("change_intelligence_context")
            if isinstance(graph_ctx, dict):
                cleaned_syms = [
                    {
                        k: v
                        for k, v in s.items()
                        if k not in {"source_snippet", "source_text", "body", "raw_source"}
                    }
                    for s in graph_ctx.get("selected_symbols", [])[:8]
                    if isinstance(s, dict)
                ]
                ctx["change_intelligence_context"] = {
                    "schema_version": graph_ctx.get("schema_version"),
                    "shared_resources": list(graph_ctx.get("shared_resources", []))[:8],
                    "ranked_interactions": list(graph_ctx.get("ranked_interactions", []))[:3],
                    "important_edges": list(graph_ctx.get("important_edges", []))[:8],
                    "selected_symbols": cleaned_syms,
                }
            top = ctx.get("top_interaction")
            if isinstance(top, dict):
                ctx["top_interaction"] = {
                    k: top[k]
                    for k in (
                        "interaction_id",
                        "category",
                        "branch_x_symbol",
                        "branch_y_symbol",
                        "shared_resource",
                        "hypothesis_summary",
                    )
                    if k in top
                }
            auth = ctx.get("authorized_sources")
            if isinstance(auth, dict):
                trimmed_auth = {}
                for path, text in auth.items():
                    t_str = str(text)
                    trimmed_auth[path] = (
                        t_str[:3200] + "\n... [truncated]" if len(t_str) > 3200 else t_str
                    )
                ctx["authorized_sources"] = trimmed_auth
        return ModelRequest(
            request_id=request_id,
            role=AgentRole.INVESTIGATOR,
            model_id=config.model_id,
            system_instructions=INVESTIGATOR_SYSTEM_PROMPT,
            task_context=ctx,
            response_schema_name="investigation_response",
            response_schema=INVESTIGATION_RESPONSE_SCHEMA,
            available_tools=available_tools,
            experiment_history=experiment_history,
            generation_params={
                "temperature": config.temperature,
                "seed": config.seed,
                "num_ctx": config.num_ctx,
                **({"keep_alive": config.keep_alive} if config.keep_alive is not None else {}),
            },
            timeout_seconds=config.request_timeout_seconds,
            max_output_tokens=config.max_output_tokens,
        )

    def parse_response(self, response: ModelResponse) -> StructuredInvestigationOutput | None:
        """Extract validated investigation payload or return None on validation error."""
        if response.structured_output is None:
            return None
        parsed, errs = validate_investigation_payload(response.structured_output)
        return parsed if not errs else None

    def create_hypothesis_record(
        self,
        *,
        output: StructuredInvestigationOutput,
        task: SanitizedTaskExport,
        intel_report: ChangeIntelligenceReport | None,
        used_graph: bool,
    ) -> HypothesisRecord:
        """Build initial HypothesisRecord separating static suspicion from probe proof."""
        four_rev = task.four_revision_dev_summary
        classification = str(four_rev.get("classification", ""))
        initial_state = (
            HypothesisEvidenceState.SCENARIO_FAILURE_OBSERVED
            if classification
            in {
                "combined_only_semantic_interference",
                "combination_requirement_failure_unattributed",
            }
            else HypothesisEvidenceState.STATIC_SUSPECTED
        )

        items: list[HypothesisEvidenceItem] = []
        for fact in output.observed_facts:
            items.append(HypothesisEvidenceItem(source_kind="observed_source_fact", summary=fact))
        for inf in output.static_inferences:
            items.append(HypothesisEvidenceItem(source_kind="static_inference", summary=inf))
        if used_graph and intel_report and intel_report.interactions:
            top = intel_report.interactions[0]
            items.append(
                HypothesisEvidenceItem(
                    source_kind="static_inference",
                    summary=f"Graph ranked {top.interaction_id} ({top.category.value})",
                )
            )
        if classification:
            items.append(
                HypothesisEvidenceItem(
                    source_kind="runtime_observation",
                    summary=f"Four-revision dev classification={classification}",
                )
            )

        return HypothesisRecord(
            hypothesis_id=output.hypothesis_id,
            expected_failure_mechanism=output.expected_failure_mechanism,
            affected_symbols=output.affected_symbols,
            suspected_resources=output.suspected_resources,
            evidence_state=initial_state,
            uncertainty_statement=output.uncertainty_statement,
            evidence_items=tuple(items),
            requested_probe=output.requested_diagnostic_probe,
            probe_result=None,
            unresolved_questions=output.unresolved_questions,
        )

    def apply_diagnostic_result(
        self,
        hypothesis: HypothesisRecord,
        probe: DiagnosticProbeResult,
    ) -> HypothesisRecord:
        """Update HypothesisRecord strictly according to executed probe relevance/support."""
        if not probe.executed or not probe.relevant_to_hypothesis:
            new_state = HypothesisEvidenceState.INCONCLUSIVE
        elif probe.supports_hypothesis is True:
            new_state = HypothesisEvidenceState.PROBE_SUPPORTED
        elif probe.supports_hypothesis is False:
            new_state = HypothesisEvidenceState.PROBE_REJECTED
        else:
            new_state = HypothesisEvidenceState.INCONCLUSIVE

        new_item = HypothesisEvidenceItem(
            source_kind="runtime_observation",
            summary=f"[{probe.probe_id}] {probe.observed_summary}",
            supports=probe.supports_hypothesis,
            relevant=probe.relevant_to_hypothesis,
        )
        return HypothesisRecord(
            hypothesis_id=hypothesis.hypothesis_id,
            expected_failure_mechanism=hypothesis.expected_failure_mechanism,
            affected_symbols=hypothesis.affected_symbols,
            suspected_resources=hypothesis.suspected_resources,
            evidence_state=new_state,
            uncertainty_statement=(
                f"{hypothesis.uncertainty_statement} | Probe state={new_state.value}: "
                f"{probe.observed_summary}"
            ),
            evidence_items=(*hypothesis.evidence_items, new_item),
            requested_probe=hypothesis.requested_probe,
            probe_result=probe,
            unresolved_questions=hypothesis.unresolved_questions,
        )

    def build_summary(
        self,
        *,
        task: SanitizedTaskExport,
        config: AgentConfiguration,
        hypotheses: tuple[HypothesisRecord, ...],
    ) -> InvestigationSummary:
        """Assemble structured Investigator handoff for the Joint Reconciler."""
        observed_facts: list[str] = []
        static_inf: list[str] = []
        runtime_obs: list[str] = []
        speculation: list[str] = []
        questions: list[str] = []

        for hyp in hypotheses:
            for item in hyp.evidence_items:
                if item.source_kind == "observed_source_fact":
                    observed_facts.append(item.summary)
                elif item.source_kind == "static_inference":
                    static_inf.append(item.summary)
                elif item.source_kind == "runtime_observation":
                    runtime_obs.append(item.summary)
                else:
                    speculation.append(item.summary)
            questions.extend(hyp.unresolved_questions)
            if hyp.evidence_state == HypothesisEvidenceState.STATIC_SUSPECTED:
                speculation.append(
                    f"{hyp.hypothesis_id} remains unconfirmed static hypothesis: "
                    f"{hyp.expected_failure_mechanism}"
                )

        summary_text = (
            f"Scenario {task.scenario_id} ({config.strategy_name.value}, "
            f"graph_context={strategy_uses_graph(config.strategy_name)}): "
            f"{len(hypotheses)} hypothesis record(s); mechanisms="
            + "; ".join(h.expected_failure_mechanism for h in hypotheses)
        )
        return InvestigationSummary(
            scenario_id=task.scenario_id,
            strategy_name=config.strategy_name,
            hypotheses=hypotheses,
            observed_facts=tuple(dict.fromkeys(observed_facts)),
            static_inferences=tuple(dict.fromkeys(static_inf)),
            runtime_observations=tuple(dict.fromkeys(runtime_obs)),
            speculation=tuple(dict.fromkeys(speculation)),
            unresolved_questions=tuple(dict.fromkeys(questions)),
            summary_text=summary_text,
        )
