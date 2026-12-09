"""MergeFlow-Core CP3 bounded autonomous agentic investigation & reconciliation."""

from __future__ import annotations

from mergeflow.agents.budgets import AgentBudgetTracker
from mergeflow.agents.context_manager import ContextAllocationReport, ContextBudgetSpec
from mergeflow.agents.controller import BoundedAgentController
from mergeflow.agents.diversity import DiversityClassification, RepairMechanismRecord
from mergeflow.agents.investigator import InvestigatorRole
from mergeflow.agents.memory import AgentExperimentalMemory
from mergeflow.agents.models import (
    AgentBudget,
    AgentConfiguration,
    AgentEvent,
    AgentMemoryEntry,
    AgentRole,
    AgentRun,
    AgentState,
    BudgetConsumption,
    CandidateExperiment,
    CandidateProposal,
    ControllerActionType,
    EventType,
    FinalRecommendation,
    HypothesisRecord,
    InvestigationSummary,
    ModelRequest,
    ModelResponse,
    ModelUsage,
    StrategyName,
    TerminationReason,
    ToolRequest,
    ToolResult,
    ValidationStatus,
    assert_valid_transition,
)
from mergeflow.agents.performance_feedback import (
    PerformanceFeedbackValidity,
    StructuredPerformanceFeedback,
)
from mergeflow.agents.prompts import CP5_PROMPT_VERSION, CP5_SCHEMA_VERSION, PROMPT_VERSION
from mergeflow.agents.provenance import (
    EXPERIMENT_PROTOCOL_VERSION,
    build_cp3_experiment_manifest,
    build_model_visible_manifest_summary,
)
from mergeflow.agents.providers import (
    MockModelProvider,
    ModelProvider,
    OllamaProvider,
    ProviderCapabilities,
    inspect_ollama_capabilities,
)
from mergeflow.agents.reconciler import JointReconcilerRole
from mergeflow.agents.repair_planner import (
    BoundedRepairPlanner,
    CandidateLineageGraph,
    CandidateLineageNode,
    RepairActionMode,
)
from mergeflow.agents.reporting import (
    load_run_report,
    render_recommendation_markdown,
    write_cp3_evidence,
    write_run_artifacts,
)
from mergeflow.agents.strategies import (
    DEFAULT_MATCHED_BUDGET,
    STRATEGY_DEFINITIONS,
    build_provider_and_runner,
    compare_agent_strategies,
    run_agent_scenario,
)
from mergeflow.agents.tools import ALLOWED_TOOL_NAMES, AgentToolRegistry, make_tool_request

__all__ = [
    "ALLOWED_TOOL_NAMES",
    "AgentBudget",
    "AgentBudgetTracker",
    "AgentConfiguration",
    "AgentEvent",
    "AgentExperimentalMemory",
    "AgentMemoryEntry",
    "AgentRole",
    "AgentRun",
    "AgentState",
    "AgentToolRegistry",
    "BoundedAgentController",
    "BoundedRepairPlanner",
    "BudgetConsumption",
    "CP5_PROMPT_VERSION",
    "CP5_SCHEMA_VERSION",
    "CandidateExperiment",
    "CandidateLineageGraph",
    "CandidateLineageNode",
    "CandidateProposal",
    "ContextAllocationReport",
    "ContextBudgetSpec",
    "ControllerActionType",
    "DEFAULT_MATCHED_BUDGET",
    "DiversityClassification",
    "EXPERIMENT_PROTOCOL_VERSION",
    "EventType",
    "FinalRecommendation",
    "HypothesisRecord",
    "InvestigationSummary",
    "InvestigatorRole",
    "JointReconcilerRole",
    "MockModelProvider",
    "ModelProvider",
    "ModelRequest",
    "ModelResponse",
    "ModelUsage",
    "OllamaProvider",
    "PROMPT_VERSION",
    "PerformanceFeedbackValidity",
    "ProviderCapabilities",
    "RepairActionMode",
    "RepairMechanismRecord",
    "STRATEGY_DEFINITIONS",
    "StrategyName",
    "StructuredPerformanceFeedback",
    "TerminationReason",
    "ToolRequest",
    "ToolResult",
    "ValidationStatus",
    "assert_valid_transition",
    "build_cp3_experiment_manifest",
    "build_model_visible_manifest_summary",
    "build_provider_and_runner",
    "compare_agent_strategies",
    "inspect_ollama_capabilities",
    "load_run_report",
    "make_tool_request",
    "render_recommendation_markdown",
    "run_agent_scenario",
    "write_cp3_evidence",
    "write_run_artifacts",
]
