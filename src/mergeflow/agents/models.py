"""Typed domain models, state machine transitions, and event records for CP3 agents."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from mergeflow.errors import InvalidStateTransitionError
from mergeflow.execution.models import (
    AstGuidedEdit,
    DiagnosticProbeResult,
    ExecutionBackendKind,
    PatchValidationResult,
    RepairRepresentation,
    StructuredFileEdit,
)
from mergeflow.intelligence.models import HypothesisEvidenceState
from mergeflow.models import (
    CorrectnessObservation,
    EligibilityResult,
    FinalEvaluationResult,
    RunOutcome,
    WorkloadObservation,
)


class AgentRole(StrEnum):
    """Logical roles participating in bounded CP3 integration reconciliation."""

    INVESTIGATOR = "investigator"
    JOINT_RECONCILER = "joint_reconciler"
    CONTROLLER = "controller"


class AgentState(StrEnum):
    """Explicit bounded controller states."""

    INITIALIZING = "INITIALIZING"
    CONTEXT_READY = "CONTEXT_READY"
    INVESTIGATING = "INVESTIGATING"
    HYPOTHESIS_FORMED = "HYPOTHESIS_FORMED"
    PROPOSING_REPAIR = "PROPOSING_REPAIR"
    VALIDATING_PATCH = "VALIDATING_PATCH"
    RUNNING_DEVELOPMENT_EXPERIMENT = "RUNNING_DEVELOPMENT_EXPERIMENT"
    REVIEWING_FEEDBACK = "REVIEWING_FEEDBACK"
    DEVELOPMENT_ELIGIBLE = "DEVELOPMENT_ELIGIBLE"
    FINAL_EVALUATION = "FINAL_EVALUATION"
    VERIFIED_FOR_SCOPE = "VERIFIED_FOR_SCOPE"
    ESCALATED = "ESCALATED"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    INVALID_EVIDENCE = "INVALID_EVIDENCE"
    EXECUTION_UNAVAILABLE = "EXECUTION_UNAVAILABLE"


TERMINAL_AGENT_STATES: frozenset[AgentState] = frozenset(
    {
        AgentState.VERIFIED_FOR_SCOPE,
        AgentState.ESCALATED,
        AgentState.BUDGET_EXHAUSTED,
        AgentState.PROVIDER_FAILURE,
        AgentState.INVALID_EVIDENCE,
        AgentState.EXECUTION_UNAVAILABLE,
    }
)

VALID_STATE_TRANSITIONS: dict[AgentState, frozenset[AgentState]] = {
    AgentState.INITIALIZING: frozenset(
        {
            AgentState.CONTEXT_READY,
            AgentState.EXECUTION_UNAVAILABLE,
            AgentState.ESCALATED,
            AgentState.INVALID_EVIDENCE,
            AgentState.VERIFIED_FOR_SCOPE,
        }
    ),
    AgentState.CONTEXT_READY: frozenset(
        {
            AgentState.INVESTIGATING,
            AgentState.EXECUTION_UNAVAILABLE,
            AgentState.PROVIDER_FAILURE,
            AgentState.BUDGET_EXHAUSTED,
            AgentState.ESCALATED,
        }
    ),
    AgentState.INVESTIGATING: frozenset(
        {
            AgentState.INVESTIGATING,
            AgentState.HYPOTHESIS_FORMED,
            AgentState.PROVIDER_FAILURE,
            AgentState.BUDGET_EXHAUSTED,
            AgentState.EXECUTION_UNAVAILABLE,
            AgentState.INVALID_EVIDENCE,
            AgentState.ESCALATED,
        }
    ),
    AgentState.HYPOTHESIS_FORMED: frozenset(
        {
            AgentState.PROPOSING_REPAIR,
            AgentState.BUDGET_EXHAUSTED,
            AgentState.ESCALATED,
        }
    ),
    AgentState.PROPOSING_REPAIR: frozenset(
        {
            AgentState.VALIDATING_PATCH,
            AgentState.PROPOSING_REPAIR,
            AgentState.PROVIDER_FAILURE,
            AgentState.BUDGET_EXHAUSTED,
            AgentState.EXECUTION_UNAVAILABLE,
            AgentState.INVALID_EVIDENCE,
            AgentState.ESCALATED,
        }
    ),
    AgentState.VALIDATING_PATCH: frozenset(
        {
            AgentState.RUNNING_DEVELOPMENT_EXPERIMENT,
            AgentState.REVIEWING_FEEDBACK,
            AgentState.BUDGET_EXHAUSTED,
            AgentState.ESCALATED,
        }
    ),
    AgentState.RUNNING_DEVELOPMENT_EXPERIMENT: frozenset(
        {
            AgentState.REVIEWING_FEEDBACK,
            AgentState.DEVELOPMENT_ELIGIBLE,
            AgentState.EXECUTION_UNAVAILABLE,
            AgentState.INVALID_EVIDENCE,
            AgentState.BUDGET_EXHAUSTED,
            AgentState.ESCALATED,
        }
    ),
    AgentState.REVIEWING_FEEDBACK: frozenset(
        {
            AgentState.DEVELOPMENT_ELIGIBLE,
            AgentState.PROPOSING_REPAIR,
            AgentState.INVESTIGATING,
            AgentState.BUDGET_EXHAUSTED,
            AgentState.ESCALATED,
        }
    ),
    AgentState.DEVELOPMENT_ELIGIBLE: frozenset(
        {
            AgentState.FINAL_EVALUATION,
            AgentState.EXECUTION_UNAVAILABLE,
        }
    ),
    # Strict single-shot final evaluation: NEVER transitions back to search.
    AgentState.FINAL_EVALUATION: frozenset(
        {
            AgentState.VERIFIED_FOR_SCOPE,
            AgentState.ESCALATED,
            AgentState.INVALID_EVIDENCE,
            AgentState.EXECUTION_UNAVAILABLE,
        }
    ),
    **{state: frozenset() for state in TERMINAL_AGENT_STATES},
}


def assert_valid_transition(current: AgentState, target: AgentState) -> AgentState:
    """Enforce explicit controller state transitions."""
    allowed = VALID_STATE_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal controller state transition: {current.value} -> {target.value}"
        )
    return target


class StrategyName(StrEnum):
    """Four matched CP3 experimental workflows (S1-S4)."""

    DIFF_SEQUENTIAL = "diff-sequential"
    DIFF_JOINT = "diff-joint"
    GRAPH_SEQUENTIAL = "graph-sequential"
    GRAPH_JOINT = "graph-joint"


class ControllerActionType(StrEnum):
    """Permitted controller-mediated actions requested by structured model responses."""

    INSPECT_SOURCE = "inspect_source"
    INSPECT_DEPENDENCIES = "inspect_dependencies"
    REQUEST_DIAGNOSTIC = "request_diagnostic"
    PROPOSE_CANDIDATE = "propose_candidate"
    EVALUATE_CANDIDATE = "evaluate_candidate"
    MEASURE_QUERIES = "measure_queries"
    RECOMMEND_CANDIDATE = "recommend_candidate"
    ESCALATE = "escalate"


class ValidationStatus(StrEnum):
    """Schema validation result for structured model outputs."""

    VALID = "valid"
    MALFORMED_JSON = "malformed_json"
    SCHEMA_ERROR = "schema_error"
    PROVIDER_ERROR = "provider_error"
    TIMEOUT = "timeout"


class TerminationReason(StrEnum):
    """Structured termination explanations."""

    VERIFIED_FOR_SCOPE = "verified_for_scope"
    FINAL_VERIFICATION_FAILED = "final_verification_failed"
    NO_REPAIR_REQUIRED = "no_repair_required"
    SINGLE_BRANCH_FAILURE = "single_branch_failure"
    PREEXISTING_FAILURE = "preexisting_failure"
    UNSUPPORTED_TEXTUAL_CONFLICT = "unsupported_textual_conflict"
    CANDIDATE_ATTEMPT_BUDGET_EXHAUSTED = "candidate_attempt_budget_exhausted"
    MODEL_CALL_BUDGET_EXHAUSTED = "model_call_budget_exhausted"
    TOOL_CALL_BUDGET_EXHAUSTED = "tool_call_budget_exhausted"
    EXPERIMENT_UNIT_BUDGET_EXHAUSTED = "experiment_unit_budget_exhausted"
    WALL_CLOCK_DEADLINE = "wall_clock_deadline"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    REPEATED_INVALID_OUTPUTS = "repeated_invalid_outputs"
    REPEATED_DUPLICATE_PROPOSALS = "repeated_duplicate_proposals"
    INVALID_EVIDENCE = "invalid_evidence"
    EXECUTION_UNAVAILABLE = "execution_unavailable"
    INFRASTRUCTURE_FAILURE = "infrastructure_failure"
    NO_ADMISSIBLE_ACTION = "no_admissible_action"
    EXPLICIT_ESCALATION = "explicit_escalation"
    CANCELLED_BY_USER = "cancelled_by_user"


class EventType(StrEnum):
    """Structured agent event timeline categories suitable for MergeFlow Studio."""

    RUN_STARTED = "RUN_STARTED"
    CONTEXT_BUILT = "CONTEXT_BUILT"
    MODEL_REQUESTED = "MODEL_REQUESTED"
    MODEL_RESPONDED = "MODEL_RESPONDED"
    HYPOTHESIS_CREATED = "HYPOTHESIS_CREATED"
    TOOL_REQUESTED = "TOOL_REQUESTED"
    TOOL_REJECTED = "TOOL_REJECTED"
    DIAGNOSTIC_EXECUTED = "DIAGNOSTIC_EXECUTED"
    PATCH_PROPOSED = "PATCH_PROPOSED"
    PATCH_REJECTED = "PATCH_REJECTED"
    CANDIDATE_PREPARED = "CANDIDATE_PREPARED"
    CORRECTNESS_EXECUTED = "CORRECTNESS_EXECUTED"
    WORKLOAD_EXECUTED = "WORKLOAD_EXECUTED"
    CANDIDATE_ACCEPTED_FOR_DEVELOPMENT = "CANDIDATE_ACCEPTED_FOR_DEVELOPMENT"
    CANDIDATE_REJECTED = "CANDIDATE_REJECTED"
    BUDGET_UPDATED = "BUDGET_UPDATED"
    SEARCH_TERMINATED = "SEARCH_TERMINATED"
    FINAL_EVALUATION_STARTED = "FINAL_EVALUATION_STARTED"
    FINAL_EVALUATION_COMPLETED = "FINAL_EVALUATION_COMPLETED"
    RUN_COMPLETED = "RUN_COMPLETED"
    RUN_CANCELLED = "RUN_CANCELLED"


@dataclass(frozen=True)
class ModelUsage:
    """Explicitly attributed token/usage telemetry from a model call."""

    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    usage_source: str  # "provider_reported", "estimated", or "unknown"


@dataclass(frozen=True)
class ModelRequest:
    """Provider-independent structured inference request."""

    request_id: str
    role: AgentRole
    model_id: str
    system_instructions: str
    task_context: dict[str, Any]
    response_schema_name: str
    response_schema: dict[str, Any]
    available_tools: tuple[str, ...]
    experiment_history: tuple[dict[str, Any], ...]
    generation_params: dict[str, Any]
    timeout_seconds: float
    max_output_tokens: int


@dataclass(frozen=True)
class ModelResponse:
    """Provider-independent structured inference result."""

    request_id: str
    provider_name: str
    is_mock: bool
    requested_model_id: str
    observed_model_id: str | None
    structured_output: dict[str, Any] | None
    raw_output: str
    finish_reason: str
    latency_ms: float
    usage: ModelUsage
    validation_status: ValidationStatus
    error_message: str = ""


@dataclass(frozen=True)
class StructuredInvestigationOutput:
    """Validated schema for an Investigator reasoning step."""

    hypothesis_id: str
    affected_symbols: tuple[str, ...]
    suspected_resources: tuple[str, ...]
    evidence_references: tuple[str, ...]
    expected_failure_mechanism: str
    requested_diagnostic_probe: str | None
    uncertainty_statement: str
    observed_facts: tuple[str, ...] = ()
    static_inferences: tuple[str, ...] = ()
    unresolved_questions: tuple[str, ...] = ()


@dataclass(frozen=True)
class StructuredRepairOutput:
    """Validated schema for a Joint Reconciler candidate patch, structured edit, or AST edit."""

    candidate_id: str
    parent_identity: str
    repair_hypothesis: str
    unified_diff: str
    expected_behavioral_effect: str
    expected_resource_effect: str
    requested_development_checks: tuple[str, ...]
    known_risks: tuple[str, ...]
    edits: tuple[StructuredFileEdit, ...] = ()
    repair_representation: RepairRepresentation = RepairRepresentation.UNIFIED_DIFF
    ast_edits: tuple[AstGuidedEdit, ...] = ()
    parent_candidate_id: str = "XY"
    mechanism_explanation: str = ""


@dataclass(frozen=True)
class StructuredControllerAction:
    """Validated schema for an explicit controller turn decision."""

    action: ControllerActionType
    rationale: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolRequest:
    """Structured tool invocation submitted through controller mediation."""

    tool_name: str
    arguments: dict[str, Any]
    requested_in_state: AgentState
    role: AgentRole


@dataclass(frozen=True)
class ToolResult:
    """Bounded result returned by AgentToolRegistry."""

    tool_name: str
    allowed: bool
    payload: dict[str, Any]
    rejected_reason: str = ""


@dataclass(frozen=True)
class HypothesisEvidenceItem:
    """Individually categorized evidence datum for a hypothesis."""

    source_kind: (
        str  # "observed_source_fact", "static_inference", "runtime_observation", "speculation"
    )
    summary: str
    supports: bool | None = None
    relevant: bool = True


@dataclass(frozen=True)
class HypothesisRecord:
    """Tracked investigation hypothesis with strict confirmation state."""

    hypothesis_id: str
    expected_failure_mechanism: str
    affected_symbols: tuple[str, ...]
    suspected_resources: tuple[str, ...]
    evidence_state: HypothesisEvidenceState
    uncertainty_statement: str
    evidence_items: tuple[HypothesisEvidenceItem, ...] = ()
    requested_probe: str | None = None
    probe_result: DiagnosticProbeResult | None = None
    unresolved_questions: tuple[str, ...] = ()


@dataclass(frozen=True)
class InvestigationSummary:
    """Structured Investigator handoff consumed by the Joint Reconciler."""

    scenario_id: str
    strategy_name: StrategyName
    hypotheses: tuple[HypothesisRecord, ...]
    observed_facts: tuple[str, ...]
    static_inferences: tuple[str, ...]
    runtime_observations: tuple[str, ...]
    speculation: tuple[str, ...]
    unresolved_questions: tuple[str, ...]
    summary_text: str


@dataclass(frozen=True)
class CandidateProposal:
    """Full provenance record for an original candidate repair proposal."""

    candidate_id: str
    parent_candidate_id: str
    base_commit: str
    patch_diff: str
    patch_hash: str
    modified_paths: tuple[str, ...]
    model_request_id: str
    generation_strategy: StrategyName
    repair_hypothesis: str
    expected_behavioral_effect: str
    expected_resource_effect: str
    known_risks: tuple[str, ...]
    validation_result: PatchValidationResult
    structured_edits: tuple[StructuredFileEdit, ...] = ()
    repair_representation: RepairRepresentation = RepairRepresentation.UNIFIED_DIFF
    ast_edits: tuple[AstGuidedEdit, ...] = ()
    lineage_parent_id: str = "XY"
    repair_action_mode: str = "new_from_xy"
    incremental_diff: str = ""
    incremental_patch_hash: str = ""
    resulting_content_sha256: str | None = None
    changed_anchor_ids: tuple[str, ...] = ()
    changed_symbols: tuple[str, ...] = ()
    mechanism_explanation: str = ""
    context_allocation: dict[str, Any] | None = None
    updated_files: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CandidateExperiment:
    """Recorded evaluation results for one candidate proposal under dev gate."""

    candidate_id: str
    patch_hash: str
    content_hash: str | None
    parent_identity: str
    proposed_hypothesis: str
    modified_files: tuple[str, ...]
    validation_passed: bool
    validation_errors: tuple[str, ...]
    correctness: CorrectnessObservation | None
    workload: WorkloadObservation | None
    eligibility: EligibilityResult | None
    rejected_reason: str
    charged_units: int
    diagnostics: tuple[str, ...]
    patch_diff: str = ""
    repair_representation: RepairRepresentation = RepairRepresentation.UNIFIED_DIFF
    structured_edits: tuple[StructuredFileEdit, ...] = ()
    selected_for_final: bool = False
    final_evaluation: FinalEvaluationResult | None = None
    lineage_parent_id: str = "XY"
    repair_action_mode: str = "new_from_xy"
    ast_edits: tuple[AstGuidedEdit, ...] = ()
    incremental_diff: str = ""
    mechanism_signature: str = ""
    mechanism_tags: tuple[str, ...] = ()
    diversity_status: str = "unique"
    diversity_warning: str = ""
    resource_attribution: dict[str, Any] | None = None
    performance_feedback: dict[str, Any] | None = None
    context_allocation: dict[str, Any] | None = None
    sampling_seed: int | None = None
    sampling_temperature: float | None = None


@dataclass(frozen=True)
class ExperimentObservation:
    """Structured observation added to isolated run memory."""

    step_index: int
    kind: str
    summary: str
    candidate_id: str | None = None
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentBudget:
    """Frozen matched resource limits enforced per single agent run."""

    name: str = "cp3_matched_default"
    max_candidates: int = 4
    max_model_calls: int = 12
    max_validation_retries: int = 4
    max_correctness_runs: int = 4
    max_workload_runs: int = 4
    max_total_units: int = 8
    max_diagnostic_runs: int = 2
    max_tool_calls: int = 24
    max_duplicate_proposals: int = 2
    max_wall_clock_seconds: float = 120.0
    correctness_unit_cost: int = 1
    workload_unit_cost: int = 1


@dataclass(frozen=True)
class BudgetConsumption:
    """Observed resource usage charged to a single run."""

    model_calls: int
    validation_retries: int
    candidate_proposals: int
    unique_accepted_patches: int
    correctness_runs: int
    diagnostic_runs: int
    workload_runs: int
    total_units_charged: int
    tool_calls: int
    duplicate_proposals: int
    elapsed_seconds: float
    reported_input_tokens: int | None
    reported_output_tokens: int | None
    estimated_input_tokens: int | None
    estimated_output_tokens: int | None
    exhausted: bool
    exhaustion_reason: str = ""


@dataclass(frozen=True)
class AgentMemoryEntry:
    """Single immutable entry in scoped experimental run memory."""

    entry_id: str
    run_id: str
    scenario_id: str
    strategy_name: StrategyName
    category: str
    summary: str
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentEvent:
    """Chronological event suitable for audit logs and future MergeFlow Studio views."""

    event_id: str
    run_id: str
    sequence_number: int
    event_type: EventType
    state: AgentState
    timestamp_utc: str
    artifact_refs: tuple[str, ...] = ()
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FinalRecommendation:
    """Structured final outcome and human review report."""

    success: bool
    outcome: RunOutcome
    termination_reason: TerminationReason
    selected_candidate_id: str | None
    selected_patch_diff: str | None
    selected_patch_hash: str | None
    revision_provenance: Mapping[str, str | None]
    supporting_evidence: tuple[str, ...]
    executed_checks: tuple[str, ...]
    measured_dev_cost: int | None
    measured_final_cost: int | None
    final_evaluation: FinalEvaluationResult | None
    attempted_hypotheses: tuple[str, ...]
    attempted_candidates_count: int
    observed_failures: tuple[str, ...]
    remaining_uncertainty: tuple[str, ...]
    infrastructure_or_model_limitations: tuple[str, ...]
    human_review_required: bool
    suggested_human_direction: str


@dataclass(frozen=True)
class AgentConfiguration:
    """Frozen configuration for one CP3/CP4 agent run."""

    scenario_id: str
    strategy_name: StrategyName
    provider_name: str
    model_id: str
    is_mock_provider: bool
    execution_backend: ExecutionBackendKind
    budget: AgentBudget = field(default_factory=AgentBudget)
    temperature: float = 0.0
    max_output_tokens: int = 1200
    request_timeout_seconds: float = 45.0
    seed: int | None = 42
    repair_representation: RepairRepresentation = RepairRepresentation.UNIFIED_DIFF
    num_ctx: int = 12288
    keep_alive: str | None = None


@dataclass(frozen=True)
class AgentRun:
    """Complete immutable output bundle of one bounded CP3/CP4 agent execution."""

    run_id: str
    config: AgentConfiguration
    final_state: AgentState
    termination_reason: TerminationReason
    is_mock_run: bool
    provider_capabilities_snapshot: dict[str, Any]
    execution_capabilities_snapshot: dict[str, Any]
    context_summary: dict[str, Any]
    investigation_summary: InvestigationSummary | None
    hypotheses: tuple[HypothesisRecord, ...]
    candidates: tuple[CandidateExperiment, ...]
    events: tuple[AgentEvent, ...]
    budget_consumption: BudgetConsumption
    final_evaluation: FinalEvaluationResult | None
    recommendation: FinalRecommendation
    model_requests_summary: tuple[dict[str, Any], ...]
    model_responses_summary: tuple[dict[str, Any], ...]
    rejected_tool_requests: tuple[dict[str, Any], ...]
    memory_entries_count: int
    experiment_manifest_sha256: str
    structured_acceptance: Any | None = None
    verification_receipt: Any | None = None
    lineage_summary: dict[str, Any] | None = None
    prompt_version: str = ""
    schema_version: str = ""
