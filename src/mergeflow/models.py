"""Typed, immutable domain models for MergeFlow AI CP1."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum, StrEnum
from typing import Any


class RunOutcome(StrEnum):
    """Explicit classification of scenario or policy evaluation outcomes."""

    VERIFIED_FOR_SCOPE = "VERIFIED_FOR_SCOPE"
    NO_REPAIR_REQUIRED = "NO_REPAIR_REQUIRED"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    NO_FEASIBLE_CANDIDATE_FOUND = "NO_FEASIBLE_CANDIDATE_FOUND"
    HELD_OUT_FAILED = "HELD_OUT_FAILED"
    SINGLE_BRANCH_FAILURE = "SINGLE_BRANCH_FAILURE"
    PREEXISTING_FAILURE = "PREEXISTING_FAILURE"
    UNSUPPORTED_TEXTUAL_CONFLICT = "UNSUPPORTED_TEXTUAL_CONFLICT"
    INVALID_EVIDENCE = "INVALID_EVIDENCE"
    INFRASTRUCTURE_ERROR = "INFRASTRUCTURE_ERROR"
    INCONCLUSIVE = "INCONCLUSIVE"
    CANCELLED = "CANCELLED"


class RevisionRole(StrEnum):
    """The four Git revisions evaluated in a two-branch integration scenario."""

    BASE = "B"
    BRANCH_X = "X"
    BRANCH_Y = "Y"
    COMBINED = "XY"


class TestApplicability(StrEnum):
    """Whether a test requirement is applicable to a given revision."""

    APPLICABLE = "applicable"
    INAPPLICABLE = "inapplicable"


class TestOutcomeStatus(StrEnum):
    """Explicit verification status for a single requirement check."""

    PASSED = "passed"
    FAILED = "failed"
    INAPPLICABLE = "inapplicable"
    MISSING = "missing"
    ERROR = "error"


class MetricType(StrEnum):
    """Controlled SQLite query-count metrics."""

    READ_QUERIES = "read_queries"
    DML_QUERIES = "dml_queries"


class SemanticClassification(StrEnum):
    """Four-revision semantic interference classifications."""

    NO_CONFLICT_DETECTED = "no_conflict_detected"
    PREEXISTING_BASE_FAILURE = "preexisting_base_failure"
    BRANCH_X_FAILURE = "branch_x_failure"
    BRANCH_Y_FAILURE = "branch_y_failure"
    COMBINED_ONLY_SEMANTIC_INTERFERENCE = "combined_only_semantic_interference"
    COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED = "combination_requirement_failure_unattributed"
    INVALID_OR_INCOMPLETE_EVIDENCE = "invalid_or_incomplete_evidence"


class RejectionReason(StrEnum):
    """Structured rejection reasons returned by the verification gate."""

    CORRECTNESS_FAILURE = "correctness_failure"
    PERFORMANCE_BUDGET_EXCEEDED = "performance_budget_exceeded"
    INVALID_WORKLOAD = "invalid_workload"
    MISSING_REQUIRED_MEASUREMENT = "missing_required_measurement"
    PROTECTED_FEATURE_VIOLATION = "protected_feature_violation"
    PATCH_APPLICATION_FAILURE = "patch_application_failure"
    INFRASTRUCTURE_FAILURE = "infrastructure_failure"


class ContinuationVerdict(StrEnum):
    """Pilot research continuation decision options."""

    CONTINUE = "CONTINUE"
    REVISE = "REVISE"
    INCONCLUSIVE = "INCONCLUSIVE"
    STOP_SPECIALIZED_SEARCH = "STOP_SPECIALIZED_SEARCH"


def serialize_value(value: Any) -> Any:
    """Convert dataclasses, Enums, tuples, and mappings into JSON-safe primitives."""
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {k: serialize_value(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): serialize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serialize_value(item) for item in value]
    return value


@dataclass(frozen=True)
class RevisionRef:
    """Immutable pointer to a named Git revision."""

    role: RevisionRole
    branch_name: str
    commit_sha: str | None


@dataclass(frozen=True)
class FixtureRepoInfo:
    """Provenance and commit identities for a synthetic four-revision Git repository."""

    scenario_id: str
    repo_dir: str
    base_sha: str
    branch_x_sha: str
    branch_y_sha: str
    merge_base_sha: str
    combined_sha: str | None
    merge_clean: bool
    outcome: RunOutcome | None = None
    conflict_files: tuple[str, ...] = ()
    diagnostics: str = ""

    def sha_for_role(self, role: RevisionRole) -> str | None:
        """Return the commit SHA for the given revision role."""
        mapping = {
            RevisionRole.BASE: self.base_sha,
            RevisionRole.BRANCH_X: self.branch_x_sha,
            RevisionRole.BRANCH_Y: self.branch_y_sha,
            RevisionRole.COMBINED: self.combined_sha,
        }
        return mapping[role]


@dataclass(frozen=True)
class TestCaseResult:
    """Outcome of executing or validating a single requirement check."""

    test_id: str
    applicability: TestApplicability
    status: TestOutcomeStatus
    protected: bool = False
    detail: str = ""


@dataclass(frozen=True)
class CorrectnessObservation:
    """Aggregated correctness observation for a revision or candidate."""

    target_id: str
    execution_valid: bool
    all_required_passed: bool
    protected_preserved: bool
    applicable_tests: tuple[str, ...]
    passed_tests: tuple[str, ...]
    failed_tests: tuple[str, ...]
    inapplicable_tests: tuple[str, ...]
    missing_tests: tuple[str, ...]
    results: tuple[TestCaseResult, ...]
    error_diagnostic: str = ""


@dataclass(frozen=True)
class QueryMeasurement:
    """Structured SQLite statement counts captured under a single workload phase."""

    metric_type: MetricType
    primary_cost: int
    reads: int
    inserts: int
    updates: int
    deletes: int
    writes: int
    transactions: int
    ddl_or_pragma: int
    other: int
    total_measured_statements: int
    setup_statements: int
    warmup_statements: int
    convention_id: str
    phase_breakdown: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class WorkloadObservation:
    """Result of executing a controlled performance workload."""

    target_id: str
    workload_id: str
    valid: bool
    measurement: QueryMeasurement | None
    error_diagnostic: str = ""


@dataclass(frozen=True)
class RevisionEvaluation:
    """Complete evaluation record for one of B, X, Y, or XY."""

    scenario_id: str
    role: RevisionRole
    commit_sha: str | None
    correctness: CorrectnessObservation
    workload: WorkloadObservation
    environment_metadata: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class PerformanceContrast:
    """Four-revision performance interaction contrast and budget evaluation."""

    scenario_id: str
    comparable: bool
    metric_type: MetricType | None
    q_base: int | None
    q_x: int | None
    q_y: int | None
    q_xy: int | None
    query_budget: int
    interaction_contrast: int | None
    additive_expected_cost: int | None
    absolute_budget_excess: int | None
    interpretation: str
    budget_violated: bool | None
    note: str = ""


@dataclass(frozen=True)
class InterferenceAnalysis:
    """Combined semantic classification and performance contrast for a scenario."""

    scenario_id: str
    classification: SemanticClassification
    run_outcome: RunOutcome
    repair_applicable: bool
    performance_contrast: PerformanceContrast
    attribution_summary: str
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class CandidateStaticMetadata:
    """Static candidate metadata visible to search policies (no hidden outcomes)."""

    candidate_id: str
    scenario_id: str
    starting_revision: RevisionRole
    strategy_family: str
    operation_kind: str
    hypothesis: str
    modified_files: tuple[str, ...]
    patch_hash: str
    refines_candidate_id: str | None = None
    related_candidate_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class CandidatePatch:
    """Reviewed source transformation paired with its static metadata."""

    metadata: CandidateStaticMetadata
    patch_diff: str


@dataclass(frozen=True)
class ExperimentBudget:
    """Frozen experiment budget shared equally across compared search policies."""

    name: str
    max_candidates: int
    max_correctness_runs: int
    max_workload_runs: int
    max_total_units: int
    correctness_unit_cost: int = 1
    workload_unit_cost: int = 1


@dataclass(frozen=True)
class BudgetUsage:
    """Observed resource usage charged to a policy run."""

    proposals: int
    correctness_runs: int
    workload_runs: int
    total_units_charged: int
    candidates_touched: int
    elapsed_seconds: float
    budget_exhausted: bool


@dataclass(frozen=True)
class EligibilityResult:
    """Output of applying the deterministic joint eligibility rule."""

    eligible: bool
    valid_execution: bool
    required_correctness_checks_pass: bool
    within_query_budget: bool
    protected_requirements_preserved: bool
    measured_query_cost: int | None
    frozen_query_budget: int
    rejection_reasons: tuple[RejectionReason, ...] = ()


@dataclass(frozen=True)
class CandidateExecutionRecord:
    """Measured outcome for a single candidate evaluated against development checks."""

    candidate_id: str
    scenario_id: str
    patch_applied: bool
    patch_error: str
    correctness: CorrectnessObservation | None
    workload: WorkloadObservation | None
    eligibility: EligibilityResult


@dataclass(frozen=True)
class FinalEvaluationResult:
    """Result of independent held-out final verification on a selected candidate."""

    scenario_id: str
    candidate_id: str | None
    executed: bool
    outcome: RunOutcome
    correctness: CorrectnessObservation | None
    workload: WorkloadObservation | None
    eligibility: EligibilityResult | None
    final_workload_id: str
    final_query_budget: int
    error_diagnostic: str = ""


@dataclass(frozen=True)
class PolicyResult:
    """Result of running a single search policy on one scenario under a budget."""

    policy_name: str
    scenario_id: str
    applicable_task: bool
    evaluation_sequence: tuple[str, ...]
    action_log: tuple[str, ...]
    selected_candidate_id: str | None
    search_outcome: RunOutcome
    dev_eligibility: EligibilityResult | None
    candidate_records: tuple[CandidateExecutionRecord, ...]
    budget_usage: BudgetUsage
    final_evaluation: FinalEvaluationResult | None


@dataclass(frozen=True)
class FullPoolReference:
    """Diagnostic exhaustive evaluation of the complete reviewed candidate pool."""

    scenario_id: str
    pool_size: int
    dev_correct_count: int
    within_budget_count: int
    dev_eligible_count: int
    final_verified_count: int
    feasible_candidate_ids: tuple[str, ...]
    records: tuple[CandidateExecutionRecord, ...]
    final_results: tuple[FinalEvaluationResult, ...]


@dataclass(frozen=True)
class ScenarioComparisonResult:
    """Complete comparative evaluation of a single CP1 benchmark scenario."""

    scenario_id: str
    title: str
    is_repair_control: bool
    control_expectation: str
    revisions: dict[str, RevisionEvaluation] = field(default_factory=dict)
    interference: InterferenceAnalysis | None = None
    baseline_a: PolicyResult | None = None
    full_pool_reference: FullPoolReference | None = None
    policy_results: dict[str, PolicyResult] = field(default_factory=dict)
    pair_summary: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ContinuationDecision:
    """Structured pilot continuation verdict separated from engineering gate checks."""

    verdict: ContinuationVerdict
    engineering_checks_valid: bool
    controls_all_correct: bool
    fair_comparison_valid: bool
    final_verification_valid: bool
    applicable_tasks_count: int
    joint_final_verified: int
    sequential_final_verified: int
    joint_pass_rate: float
    sequential_pass_rate: float
    success_wins_joint: int
    success_wins_sequential: int
    success_ties: int
    efficiency_wins_joint: int
    efficiency_wins_sequential: int
    efficiency_ties: int
    rationale: str
