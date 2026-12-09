"""Matched CP3 experimental workflows (S1-S4) and strategy comparison runner."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mergeflow.agents.controller import BoundedAgentController
from mergeflow.agents.models import (
    AgentBudget,
    AgentConfiguration,
    AgentEvent,
    AgentRun,
    StrategyName,
)
from mergeflow.agents.providers.base import ModelProvider
from mergeflow.agents.providers.mock import MockModelProvider
from mergeflow.agents.providers.ollama import OllamaProvider
from mergeflow.execution.models import ExecutionPolicy, RepairRepresentation
from mergeflow.execution.runner import (
    CandidateExecutionRunner,
    HardenedCandidateExecutionRunner,
    MockCandidateExecutionRunner,
    RestrictedCandidateExecutionRunner,
)


@dataclass(frozen=True)
class StrategyDefinition:
    """Explicit factorial strategy configuration separating graph and feedback effects."""

    strategy_name: StrategyName
    code_label: str
    graph_context_enabled: bool
    joint_feedback_enabled: bool
    description: str


STRATEGY_DEFINITIONS: dict[StrategyName, StrategyDefinition] = {
    StrategyName.DIFF_SEQUENTIAL: StrategyDefinition(
        strategy_name=StrategyName.DIFF_SEQUENTIAL,
        code_label="S1",
        graph_context_enabled=False,
        joint_feedback_enabled=False,
        description="Diff-only context + strong sequential correctness-then-optimize feedback.",
    ),
    StrategyName.DIFF_JOINT: StrategyDefinition(
        strategy_name=StrategyName.DIFF_JOINT,
        code_label="S2",
        graph_context_enabled=False,
        joint_feedback_enabled=True,
        description="Diff-only context + early joint correctness and query feedback.",
    ),
    StrategyName.GRAPH_SEQUENTIAL: StrategyDefinition(
        strategy_name=StrategyName.GRAPH_SEQUENTIAL,
        code_label="S3",
        graph_context_enabled=True,
        joint_feedback_enabled=False,
        description=(
            "Graph-assisted context + strong sequential correctness-then-optimize feedback."
        ),
    ),
    StrategyName.GRAPH_JOINT: StrategyDefinition(
        strategy_name=StrategyName.GRAPH_JOINT,
        code_label="S4",
        graph_context_enabled=True,
        joint_feedback_enabled=True,
        description=(
            "Graph-assisted context + early joint correctness and query feedback (MergeFlow)."
        ),
    ),
}

DEFAULT_MATCHED_BUDGET = AgentBudget(
    name="cp3_matched_default",
    max_candidates=4,
    max_model_calls=12,
    max_validation_retries=4,
    max_correctness_runs=4,
    max_workload_runs=4,
    max_total_units=8,
    max_diagnostic_runs=2,
    max_tool_calls=24,
    max_duplicate_proposals=2,
    max_wall_clock_seconds=120.0,
)


def build_provider_and_runner(
    *,
    provider_name: str,
    model_id: str | None = None,
    execution_policy: ExecutionPolicy | None = None,
    request_timeout_seconds: float | None = None,
    execution_backend: str | None = None,
) -> tuple[ModelProvider, CandidateExecutionRunner, str]:
    """Construct matching provider + execution runner enforcing safety boundaries."""
    norm = provider_name.strip().lower()
    if norm == "mock":
        chosen_model = model_id or "mock-deterministic-v1"
        return (
            MockModelProvider(model_id=chosen_model),
            MockCandidateExecutionRunner(),
            chosen_model,
        )
    if norm == "ollama":
        prov = OllamaProvider(
            default_timeout=request_timeout_seconds if request_timeout_seconds is not None else 45.0
        )
        caps = prov.inspect_capabilities()
        chosen_model = model_id or caps.recommended_model or "qwen2.5-coder:7b"
        backend_choice = (execution_backend or "hardened").strip().lower()
        if backend_choice == "legacy-cp3":
            runner: CandidateExecutionRunner = RestrictedCandidateExecutionRunner(
                policy=execution_policy
            )
        elif backend_choice == "hardened":
            runner = HardenedCandidateExecutionRunner(policy=execution_policy)
        else:
            raise ValueError(f"Unsupported execution backend: {execution_backend!r}")
        return prov, runner, chosen_model
    raise ValueError(f"Unsupported model provider: {provider_name!r}")


def run_agent_scenario(
    *,
    scenario_id: str,
    strategy_name: StrategyName = StrategyName.GRAPH_JOINT,
    provider_name: str = "mock",
    model_id: str | None = None,
    budget: AgentBudget | None = None,
    provider: ModelProvider | None = None,
    execution_runner: CandidateExecutionRunner | None = None,
    execution_policy: ExecutionPolicy | None = None,
    run_id: str | None = None,
    seed: int | None = 42,
    request_timeout_seconds: float | None = None,
    repair_representation: RepairRepresentation | None = None,
    execution_backend: str | None = None,
    max_output_tokens: int = 1200,
    num_ctx: int = 12288,
    keep_alive: str | None = None,
    on_event: Callable[[AgentEvent], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> AgentRun:
    """Execute one matched single-strategy CP3/CP4 agent run."""
    if provider is None or execution_runner is None:
        prov, runner, resolved_model = build_provider_and_runner(
            provider_name=provider_name,
            model_id=model_id,
            execution_policy=execution_policy,
            request_timeout_seconds=request_timeout_seconds,
            execution_backend=execution_backend,
        )
    else:
        prov = provider
        runner = execution_runner
        resolved_model = model_id or (
            prov.inspect_capabilities().recommended_model or "custom-model"
        )

    eff_rep = (
        repair_representation
        if repair_representation is not None
        else (
            RepairRepresentation.UNIFIED_DIFF
            if prov.is_mock
            else RepairRepresentation.STRUCTURED_EDITS
        )
    )
    eff_budget = budget or DEFAULT_MATCHED_BUDGET
    config = AgentConfiguration(
        scenario_id=scenario_id,
        strategy_name=strategy_name,
        provider_name=prov.provider_name,
        model_id=resolved_model,
        is_mock_provider=prov.is_mock,
        execution_backend=runner.backend_kind,
        budget=eff_budget,
        max_output_tokens=max_output_tokens,
        request_timeout_seconds=(
            request_timeout_seconds if request_timeout_seconds is not None else 45.0
        ),
        seed=seed,
        repair_representation=eff_rep,
        num_ctx=num_ctx,
        keep_alive=keep_alive,
    )
    controller = BoundedAgentController(execution_policy=execution_policy)
    return controller.run(
        config=config,
        provider=prov,
        execution_runner=runner,
        run_id=run_id,
        on_event=on_event,
        should_cancel=should_cancel,
    )


def compare_agent_strategies(
    *,
    scenario_id: str,
    provider_name: str = "mock",
    model_id: str | None = None,
    budget: AgentBudget | None = None,
    execution_policy: ExecutionPolicy | None = None,
    seed: int | None = 42,
    request_timeout_seconds: float | None = None,
    repair_representation: RepairRepresentation | None = None,
    execution_backend: str | None = None,
    max_output_tokens: int = 1200,
    num_ctx: int = 12288,
    keep_alive: str | None = None,
    strategies: tuple[StrategyName, ...] = (
        StrategyName.DIFF_SEQUENTIAL,
        StrategyName.DIFF_JOINT,
        StrategyName.GRAPH_SEQUENTIAL,
        StrategyName.GRAPH_JOINT,
    ),
) -> dict[str, Any]:
    """Run matched factorial strategy comparison (S1-S4) with isolated run states."""
    eff_budget = budget or DEFAULT_MATCHED_BUDGET
    runs: dict[str, AgentRun] = {}
    summary_rows: list[dict[str, Any]] = []

    for strat in strategies:
        run_res = run_agent_scenario(
            scenario_id=scenario_id,
            strategy_name=strat,
            provider_name=provider_name,
            model_id=model_id,
            budget=eff_budget,
            execution_policy=execution_policy,
            seed=seed,
            request_timeout_seconds=request_timeout_seconds,
            repair_representation=repair_representation,
            execution_backend=execution_backend,
            max_output_tokens=max_output_tokens,
            num_ctx=num_ctx,
            keep_alive=keep_alive,
        )
        runs[strat.value] = run_res
        sdef = STRATEGY_DEFINITIONS[strat]
        summary_rows.append(
            {
                "strategy_code": sdef.code_label,
                "strategy_name": strat.value,
                "run_id": run_res.run_id,
                "is_mock": run_res.is_mock_run,
                "graph_context_enabled": sdef.graph_context_enabled,
                "joint_feedback_enabled": sdef.joint_feedback_enabled,
                "final_state": run_res.final_state.value,
                "outcome": run_res.recommendation.outcome.value,
                "termination_reason": run_res.termination_reason.value,
                "selected_candidate_id": run_res.recommendation.selected_candidate_id,
                "attempts": len(run_res.candidates),
                "units_charged": run_res.budget_consumption.total_units_charged,
                "model_calls": run_res.budget_consumption.model_calls,
                "measured_dev_cost": run_res.recommendation.measured_dev_cost,
                "measured_final_cost": run_res.recommendation.measured_final_cost,
            }
        )

    return {
        "scenario_id": scenario_id,
        "provider_name": provider_name,
        "model_id": model_id or ("mock-deterministic-v1" if provider_name == "mock" else ""),
        "is_mock_comparison": provider_name == "mock",
        "budget_name": eff_budget.name,
        "runs": runs,
        "summary": summary_rows,
    }
