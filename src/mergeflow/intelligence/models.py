"""Typed, immutable domain models for the MergeFlow AI CP2 Change Intelligence Engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class BranchSide(StrEnum):
    """Revision or branch side attribution for an extracted observation."""

    BASE = "B"
    BRANCH_X = "X"
    BRANCH_Y = "Y"
    COMBINED = "XY"
    SHARED = "SHARED"


class FileChangeType(StrEnum):
    """Git diff file-level change classification."""

    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"
    COPIED = "copied"
    TYPE_CHANGED = "type_changed"


class SymbolKind(StrEnum):
    """Statically extracted Python symbol categories."""

    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    ASYNC_FUNCTION = "async_function"
    METHOD = "method"
    ASYNC_METHOD = "async_method"


class SymbolChangeKind(StrEnum):
    """Localization status of a symbol across Base B -> Branch X or Y."""

    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"
    FORMATTING_ONLY = "formatting_only"
    POTENTIALLY_RENAMED = "potentially_renamed"
    UNCHANGED = "unchanged"


class ResolutionStatus(StrEnum):
    """Explicit static-analysis certainty classification."""

    RESOLVED = "resolved"
    PARTIAL = "partial"
    EXTERNAL = "external"
    UNRESOLVED = "unresolved"


class ProvenanceKind(StrEnum):
    """How a graph node or edge relationship was established."""

    DIRECT_AST_GIT = "direct_ast_or_git"
    STATICALLY_RESOLVED = "statically_resolved"
    HEURISTICALLY_INFERRED = "heuristically_inferred"
    UNRESOLVED = "unresolved"
    RUNTIME_EVALUATOR = "runtime_evaluator"


class StateAccessKind(StrEnum):
    """Categories of static shared-state variable or attribute access."""

    INIT = "init"
    READ = "read"
    WRITE = "write"
    MUTATE = "mutate"
    DELETE = "delete"
    CLEAR = "clear"
    COLLECTION_UPDATE = "collection_update"


class SqlOperationKind(StrEnum):
    """Supported SQL statement categories (plus DDL/dynamic/unsupported)."""

    SELECT = "SELECT"
    INSERT = "INSERT"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    REPLACE = "REPLACE"
    JOIN_SELECT = "JOIN_SELECT"
    DDL = "DDL"
    DYNAMIC_UNRESOLVED = "DYNAMIC_UNRESOLVED"
    UNSUPPORTED = "UNSUPPORTED"


class CacheOperationKind(StrEnum):
    """Static cache-operation patterns recognized by cache intelligence."""

    LOOKUP = "lookup"
    POPULATE = "populate"
    INVALIDATE = "invalidate"
    CLEAR = "clear"


class GraphNodeType(StrEnum):
    """Typed nodes supported in the Shared Change-Impact Graph."""

    REVISION = "REVISION"
    BRANCH_CHANGE = "BRANCH_CHANGE"
    FILE = "FILE"
    MODULE = "MODULE"
    SYMBOL = "SYMBOL"
    SQL_RESOURCE = "SQL_RESOURCE"
    SHARED_STATE = "SHARED_STATE"
    CACHE_RESOURCE = "CACHE_RESOURCE"
    UNRESOLVED_RESOURCE = "UNRESOLVED_RESOURCE"


class GraphEdgeType(StrEnum):
    """Typed directed relationships in the Shared Change-Impact Graph."""

    CHANGES = "CHANGES"
    DEFINES = "DEFINES"
    CONTAINS = "CONTAINS"
    IMPORTS = "IMPORTS"
    CALLS = "CALLS"
    READS = "READS"
    WRITES = "WRITES"
    MUTATES = "MUTATES"
    CACHE_LOOKUP = "CACHE_LOOKUP"
    CACHE_POPULATE = "CACHE_POPULATE"
    CACHE_INVALIDATE = "CACHE_INVALIDATE"
    POSSIBLE_DATA_DEPENDENCY = "POSSIBLE_DATA_DEPENDENCY"


class InteractionCategory(StrEnum):
    """Cross-branch dependency and interaction families."""

    CACHE_CONSISTENCY = "cache_consistency"
    DB_READ_WRITE = "db_read_write"
    DB_WRITE_WRITE = "db_write_write"
    SHARED_DB_RESOURCE = "shared_db_resource"
    SHARED_MUTABLE_STATE = "shared_mutable_state"
    CALLER_CALLEE = "caller_callee"
    IMPORT_DEPENDENCY = "import_dependency"
    CHANGED_SYMBOL_DEFINITION = "changed_symbol_definition"
    SHARED_DATA_TRANSFORMATION = "shared_data_transformation"
    INDIRECT_DEPENDENCY = "indirect_dependency"


class HypothesisEvidenceState(StrEnum):
    """Fine-grained epistemic confirmation state for an individual hypothesis (CP3+).

    A scenario-level test failure alone never promotes an individual hypothesis to
    ``PROBE_SUPPORTED``; only a relevant executed diagnostic probe can confirm or
    reject a specific mechanism.
    """

    STATIC_SUSPECTED = "static_suspected"
    SCENARIO_FAILURE_OBSERVED = "scenario_failure_observed"
    PROBE_SUPPORTED = "probe_supported"
    PROBE_REJECTED = "probe_rejected"
    INCONCLUSIVE = "inconclusive"


class InteractionStatus(StrEnum):
    """Explicit epistemic status separating static suspicion from runtime outcomes."""

    POTENTIAL_INTERACTION = "potential_interaction"
    STATIC_SUSPECTED = "static_suspected"
    SCENARIO_FAILURE_OBSERVED = "scenario_failure_observed"
    PROBE_SUPPORTED = "probe_supported"
    PROBE_REJECTED = "probe_rejected"
    INCONCLUSIVE = "inconclusive"
    # Legacy CP2 serialized values retained only for backward parsing compatibility;
    # CP3+ reconciliation emits SCENARIO_FAILURE_OBSERVED, PROBE_SUPPORTED,
    # PROBE_REJECTED, or INCONCLUSIVE.
    RUNTIME_CONFIRMED_FAILURE = "runtime_confirmed_failure"
    RUNTIME_REJECTED_HYPOTHESIS = "runtime_rejected_hypothesis"
    INCONCLUSIVE_HYPOTHESIS = "inconclusive_hypothesis"


class DiagnosticSeverity(StrEnum):
    """Severity levels for explicit analysis diagnostics."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class AblationLevel(StrEnum):
    """Four static-analysis feature levels compared in CP2 graph ablation."""

    DIFF_ONLY = "diff_only"
    DIFF_AST = "diff_ast"
    AST_CALLS_IMPORTS = "ast_calls_imports"
    FULL_GRAPH = "full_graph"


@dataclass(frozen=True)
class SourceLocation:
    """Repository-relative 1-based line and optional column span."""

    path: str
    start_line: int
    end_line: int
    start_col: int | None = None
    end_col: int | None = None


@dataclass(frozen=True)
class EvidenceReference:
    """Structured provenance record backing an analysis observation."""

    revision_sha: str
    branch: BranchSide
    path: str
    location: SourceLocation | None
    extraction_method: str
    summary: str
    resolution_status: ResolutionStatus
    uncertainty: str = ""


@dataclass(frozen=True)
class DiffHunk:
    """Single unified-diff hunk using 1-based line numbers."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header: str = ""
    added_lines: tuple[str, ...] = ()
    removed_lines: tuple[str, ...] = ()

    @property
    def old_end(self) -> int:
        """Return inclusive old line end (or old_start - 1 when count == 0)."""
        if self.old_count <= 0:
            return max(0, self.old_start)
        return self.old_start + self.old_count - 1

    @property
    def new_end(self) -> int:
        """Return inclusive new line end (or new_start when count == 0)."""
        if self.new_count <= 0:
            return max(0, self.new_start)
        return self.new_start + self.new_count - 1


@dataclass(frozen=True)
class FileChange:
    """Immutable Git file-level change record between Base B and a branch revision."""

    branch: BranchSide
    base_sha: str
    revision_sha: str
    change_type: FileChangeType
    old_path: str | None
    new_path: str | None
    is_binary: bool
    similarity: int | None = None
    hunks: tuple[DiffHunk, ...] = ()
    extraction_method: str = "git_diff_raw_u0"
    resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED
    uncertainty: str = ""

    @property
    def effective_path(self) -> str:
        """Return the primary repo-relative path for reporting."""
        return self.new_path or self.old_path or ""


@dataclass(frozen=True)
class BranchDiffSummary:
    """Complete immutable Git diff summary for one branch (B -> X or B -> Y)."""

    branch: BranchSide
    base_sha: str
    revision_sha: str
    file_changes: tuple[FileChange, ...]
    added_files: tuple[str, ...]
    modified_files: tuple[str, ...]
    deleted_files: tuple[str, ...]
    renamed_files: tuple[tuple[str, str], ...]
    copied_files: tuple[tuple[str, str], ...]
    binary_files: tuple[str, ...]


@dataclass(frozen=True)
class SymbolIdentity:
    """Stable qualified symbol identifier derived from repo-relative module path."""

    qualified_name: str
    module_name: str
    short_name: str
    kind: SymbolKind
    parent_qualified_name: str | None = None


@dataclass(frozen=True)
class SymbolDefinition:
    """AST-extracted Python definition inside a specific Git revision."""

    identity: SymbolIdentity
    revision_sha: str
    branch: BranchSide
    path: str
    location: SourceLocation
    ast_fingerprint: str
    body_fingerprint: str = ""
    decorators: tuple[str, ...] = ()
    parameters: tuple[str, ...] = ()
    return_annotation: str | None = None
    global_names: tuple[str, ...] = ()
    nonlocal_names: tuple[str, ...] = ()
    extraction_method: str = "python_ast"
    resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED
    uncertainty: str = ""


@dataclass(frozen=True)
class SymbolChange:
    """Localized symbol-level change across B -> X or B -> Y."""

    branch: BranchSide
    base_sha: str
    revision_sha: str
    qualified_name: str
    kind: SymbolKind
    change_kind: SymbolChangeKind
    path: str
    old_path: str | None
    old_location: SourceLocation | None
    new_location: SourceLocation | None
    textual_changed: bool
    structural_changed: bool
    renamed_from: str | None = None
    extraction_method: str = "git_hunk_ast_localization"
    evidence: tuple[EvidenceReference, ...] = ()
    resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED
    uncertainty: str = ""


@dataclass(frozen=True)
class ImportDependency:
    """Statically extracted Python import edge."""

    revision_sha: str
    branch: BranchSide
    source_module: str
    source_path: str
    location: SourceLocation
    imported_module: str
    imported_symbol: str | None
    alias: str | None
    is_relative: bool
    resolved_target: str | None
    extraction_method: str = "python_ast_import"
    evidence: tuple[EvidenceReference, ...] = ()
    resolution_status: ResolutionStatus = ResolutionStatus.UNRESOLVED
    uncertainty: str = ""


@dataclass(frozen=True)
class CallDependency:
    """Statically extracted function or method call relationship."""

    revision_sha: str
    branch: BranchSide
    caller_symbol: str
    path: str
    location: SourceLocation
    call_expression: str
    target_symbol: str | None
    in_loop: bool = False
    is_dynamic: bool = False
    extraction_method: str = "python_ast_call"
    evidence: tuple[EvidenceReference, ...] = ()
    resolution_status: ResolutionStatus = ResolutionStatus.UNRESOLVED
    uncertainty: str = ""


@dataclass(frozen=True)
class SharedStateAccess:
    """Statically extracted attribute or module-global state access."""

    revision_sha: str
    branch: BranchSide
    symbol: str
    resource_id: str
    scope_name: str
    attribute_or_var: str
    access_kind: StateAccessKind
    path: str
    location: SourceLocation
    is_handle_receiver: bool = False
    extraction_method: str = "python_ast_state"
    evidence: tuple[EvidenceReference, ...] = ()
    resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED
    uncertainty: str = ""


@dataclass(frozen=True)
class ResourceAccess:
    """Statically extracted SQL resource observation from a Python symbol."""

    revision_sha: str
    branch: BranchSide
    symbol: str
    resource_id: str
    table_name: str | None
    operation: SqlOperationKind
    is_read: bool
    is_write: bool
    in_loop: bool
    path: str
    location: SourceLocation
    sql_preview: str
    database_context: str = "unresolved_connection"
    extraction_method: str = "conservative_static_sql"
    evidence: tuple[EvidenceReference, ...] = ()
    resolution_status: ResolutionStatus = ResolutionStatus.UNRESOLVED
    uncertainty: str = ""


@dataclass(frozen=True)
class CacheAccess:
    """Statically extracted cache access or invalidation operation."""

    revision_sha: str
    branch: BranchSide
    symbol: str
    cache_resource_id: str
    operation: CacheOperationKind
    key_expression: str | None
    path: str
    location: SourceLocation
    extraction_method: str = "python_ast_cache"
    evidence: tuple[EvidenceReference, ...] = ()
    resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED
    uncertainty: str = ""


@dataclass(frozen=True)
class GraphNode:
    """Typed node in the Shared Change-Impact Graph with provenance."""

    node_id: str
    node_type: GraphNodeType
    label: str
    revisions: tuple[str, ...]
    branches: tuple[BranchSide, ...]
    path: str | None = None
    location: SourceLocation | None = None
    resolution_status: ResolutionStatus = ResolutionStatus.RESOLVED
    uncertainty: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GraphEdge:
    """Directed typed edge in the Shared Change-Impact Graph with revision awareness."""

    edge_id: str
    source_id: str
    target_id: str
    edge_type: GraphEdgeType
    provenance: ProvenanceKind
    resolution_status: ResolutionStatus
    revisions: tuple[str, ...]
    branches: tuple[BranchSide, ...]
    removed_in_branches: tuple[BranchSide, ...] = ()
    evidence: tuple[EvidenceReference, ...] = ()
    uncertainty: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class InvestigationHypothesis:
    """Structured deterministic hypothesis + unexecuted suggested diagnostic probes."""

    hypothesis_id: str
    category: InteractionCategory
    status: InteractionStatus
    summary: str
    direct_evidence: tuple[str, ...]
    inferred_evidence: tuple[str, ...]
    suggested_probes: tuple[dict[str, Any], ...]
    known_limitations: tuple[str, ...]
    runtime_status_note: str = "Potential interaction; runtime verification required."
    evidence_state: HypothesisEvidenceState = HypothesisEvidenceState.STATIC_SUSPECTED


@dataclass(frozen=True)
class InteractionCandidate:
    """Ranked cross-branch interaction candidate connecting X and Y changes."""

    interaction_id: str
    category: InteractionCategory
    branch_x_symbol: str
    branch_y_symbol: str
    shared_resource_or_dependency: str
    supporting_graph_path: tuple[str, ...]
    supporting_edge_ids: tuple[str, ...]
    source_locations: tuple[SourceLocation, ...]
    direct_evidence: tuple[EvidenceReference, ...]
    inferred_evidence: tuple[str, ...]
    resolution_status: ResolutionStatus
    status: InteractionStatus
    priority_score: float
    score_components: dict[str, float]
    score_explanation: str
    hypothesis: InvestigationHypothesis
    known_limitations: tuple[str, ...]
    uncertainty: str = ""
    evidence_state: HypothesisEvidenceState = HypothesisEvidenceState.STATIC_SUSPECTED


@dataclass(frozen=True)
class AnalysisDiagnostic:
    """Explicit failure, parse error, unsupported SQL, or unresolved uncertainty record."""

    diagnostic_id: str
    severity: DiagnosticSeverity
    category: str
    revision_sha: str
    branch: BranchSide
    path: str | None
    location: SourceLocation | None
    message: str
    partial_analysis_used: bool = False


@dataclass(frozen=True)
class ContextBudgetConfig:
    """Configurable character, item, and byte limits for CP3 context construction."""

    max_changed_files: int = 8
    max_selected_symbols: int = 16
    max_interactions: int = 8
    max_dependency_edges: int = 32
    max_snippet_chars: int = 600
    max_serialized_bytes: int = 16384


@dataclass(frozen=True)
class ContextTruncationSummary:
    """Explicit accounting of items excluded by context budgeting."""

    truncated: bool
    excluded_files: int
    excluded_symbols: int
    excluded_interactions: int
    excluded_edges: int
    excluded_snippets: int
    excluded_diagnostics: int
    serialized_bytes: int
    max_serialized_bytes: int
    measurement_note: str = "Bytes measure UTF-8 JSON size, not model tokenizer counts."


@dataclass(frozen=True)
class InvestigationContext:
    """Provider-independent, sanitized investigation package prepared for CP3."""

    schema_version: str
    revisions: dict[str, str | None]
    changed_files: tuple[dict[str, Any], ...]
    selected_symbols: tuple[dict[str, Any], ...]
    important_edges: tuple[dict[str, Any], ...]
    shared_resources: tuple[str, ...]
    ranked_interactions: tuple[dict[str, Any], ...]
    suggested_probes: tuple[dict[str, Any], ...]
    untrusted_source_snippets: tuple[dict[str, Any], ...]
    system_observations: dict[str, Any]
    dev_runtime_observations: dict[str, Any] | None
    unresolved_questions: tuple[str, ...]
    analysis_limitations: tuple[str, ...]
    truncation_summary: ContextTruncationSummary
    security_boundaries: tuple[str, ...]


@dataclass(frozen=True)
class TimingBreakdown:
    """Descriptive local wall-clock measurements for CP2 analysis stages (milliseconds)."""

    git_diff_ms: float
    ast_symbol_ms: float
    dependency_resource_ms: float
    graph_build_ms: float
    interaction_ranking_ms: float
    context_build_ms: float
    total_ms: float


@dataclass(frozen=True)
class ChangeIntelligenceReport:
    """Complete deterministic Change Intelligence output for one two-branch repository."""

    analysis_label: str
    revisions: dict[str, str | None]
    branch_x_diff: BranchDiffSummary
    branch_y_diff: BranchDiffSummary
    symbol_changes_x: tuple[SymbolChange, ...]
    symbol_changes_y: tuple[SymbolChange, ...]
    imports: tuple[ImportDependency, ...]
    calls: tuple[CallDependency, ...]
    shared_state_accesses: tuple[SharedStateAccess, ...]
    sql_accesses: tuple[ResourceAccess, ...]
    cache_accesses: tuple[CacheAccess, ...]
    diagnostics: tuple[AnalysisDiagnostic, ...]
    graph_summary: dict[str, Any]
    interactions: tuple[InteractionCandidate, ...]
    traversal_truncated: bool
    investigation_context: InvestigationContext
    timing_ms: TimingBreakdown
    cp1_runtime_reconciliation: dict[str, Any] | None = None
