"""Typed, immutable domain models for restricted candidate execution and task export."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from mergeflow.models import (
    CorrectnessObservation,
    MetricType,
    RevisionRole,
    WorkloadObservation,
)


class ExecutionBackendKind(StrEnum):
    """Supported execution backends for candidate patch experiments."""

    HARDENED_TRUSTED_EVALUATOR = "hardened_trusted_evaluator"
    RESTRICTED_CONTAINER = "restricted_container"
    MOCK_NON_EXECUTING = "mock_non_executing"


class ExecutionStatus(StrEnum):
    """Explicit outcome statuses for a restricted candidate execution attempt."""

    COMPLETED = "completed"
    PATCH_REJECTED = "patch_rejected"
    EXECUTION_UNAVAILABLE = "execution_unavailable"
    TIMEOUT = "timeout"
    INVALID_EVIDENCE = "invalid_evidence"
    INFRASTRUCTURE_ERROR = "infrastructure_error"


class RepairRepresentation(StrEnum):
    """Supported repair payload formats emitted by Joint Reconciler models."""

    AST_GUIDED = "ast-guided-v1"
    STRUCTURED_EDITS = "structured_edits"
    UNIFIED_DIFF = "unified_diff"


class AstEditOperation(StrEnum):
    """Supported deterministic AST-guided anchored edit operations."""

    REPLACE_FUNCTION = "replace_function"
    REPLACE_METHOD = "replace_method"
    REPLACE_STATEMENT = "replace_statement"
    INSERT_BEFORE_STATEMENT = "insert_before_statement"
    INSERT_AFTER_STATEMENT = "insert_after_statement"


@dataclass(frozen=True)
class AstGuidedEdit:
    """Single evaluator-anchored AST-guided edit request."""

    operation: AstEditOperation
    anchor_id: str
    replacement_source: str
    expected_source_sha256: str | None = None


@dataclass(frozen=True)
class AstEditTransformResult:
    """Validated result of applying AST-guided edits and synthesizing deterministic Git diffs."""

    valid: bool
    parent_ref: str
    parent_content_sha256: str
    edits_applied_count: int
    modified_paths: tuple[str, ...]
    changed_anchor_ids: tuple[str, ...]
    changed_symbols: tuple[str, ...]
    unified_diff: str
    patch_hash: str
    cumulative_diff_from_xy: str
    cumulative_patch_hash_from_xy: str
    content_hash: str | None
    patch_validation: PatchValidationResult | None
    rejection_reasons: tuple[str, ...] = ()
    updated_files: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class StructuredFileEdit:
    """Single deterministic search-and-replace edit against an immutable source file."""

    path: str
    old_text: str
    new_text: str


@dataclass(frozen=True)
class StructuredEditTransformResult:
    """Validated result of converting structured edits into a deterministic unified diff."""

    valid: bool
    parent_ref: str
    edits_applied_count: int
    modified_paths: tuple[str, ...]
    unified_diff: str
    patch_hash: str
    content_hash: str | None
    patch_validation: PatchValidationResult | None
    rejection_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class ExecutionPolicy:
    """Mandatory container isolation and resource-limit constraints."""

    container_image: str = "python:3.11-slim"
    network_disabled: bool = True
    read_only_root_fs: bool = True
    drop_all_capabilities: bool = True
    no_new_privileges: bool = True
    non_root_user: str = "65534:65534"
    cpu_limit: str = "1.0"
    memory_limit: str = "256m"
    pids_limit: int = 64
    tmpfs_size: str = "64m"
    timeout_seconds: float = 15.0
    max_output_bytes: int = 65536
    max_patch_bytes: int = 32768
    max_changed_files: int = 4
    max_changed_lines: int = 200
    allow_host_fallback: bool = False
    allowed_env_vars: tuple[str, ...] = (
        "PYTHONUNBUFFERED",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONHASHSEED",
    )


@dataclass(frozen=True)
class IsolationCapabilities:
    """Read-only probe results describing local restricted-execution readiness."""

    backend_kind: ExecutionBackendKind
    executable_path: str | None
    docker_version: str | None
    daemon_running: bool
    server_version: str | None
    configured_image: str
    image_available: bool
    image_id: str | None
    app_bundle_present: bool
    policy_valid: bool
    ready_for_live_execution: bool
    blocker_reason: str | None = None
    manual_setup_commands: tuple[str, ...] = ()
    residual_limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class PatchValidationResult:
    """Outcome of strict structural, path, size, and workspace checks on a patch."""

    valid: bool
    patch_hash: str
    content_hash: str | None
    parent_ref: str
    target_paths: tuple[str, ...]
    changed_files_count: int
    changed_lines_count: int
    patch_bytes: int
    rejection_reasons: tuple[str, ...] = ()
    is_duplicate_patch: bool = False
    is_duplicate_content: bool = False


@dataclass(frozen=True)
class CandidateWorkspaceSpec:
    """Verified materialized disposable candidate workspace metadata."""

    candidate_id: str
    parent_ref: str
    allowed_paths: tuple[str, ...]
    patch_hash: str
    content_hash: str
    modified_paths: tuple[str, ...]


@dataclass(frozen=True)
class DiagnosticProbeDescriptor:
    """Developer-visible diagnostic probe metadata exposed to agent tools."""

    probe_id: str
    title: str
    description: str
    target_category: str


@dataclass(frozen=True)
class DiagnosticProbeResult:
    """Measured outcome from executing an approved development diagnostic probe."""

    probe_id: str
    executed: bool
    relevant_to_hypothesis: bool
    supports_hypothesis: bool | None
    observed_summary: str
    details: dict[str, Any] = field(default_factory=dict)
    execution_status: ExecutionStatus = ExecutionStatus.COMPLETED
    error_diagnostic: str = ""


@dataclass(frozen=True)
class CandidateCheckExecResult:
    """Result of executing development correctness checks on a candidate."""

    candidate_id: str
    execution_status: ExecutionStatus
    backend_kind: ExecutionBackendKind
    is_mock: bool
    patch_applied: bool
    correctness: CorrectnessObservation | None
    stdout_excerpt: str = ""
    stderr_excerpt: str = ""
    elapsed_seconds: float = 0.0
    error_diagnostic: str = ""


@dataclass(frozen=True)
class CandidateWorkloadExecResult:
    """Result of executing a development workload on a candidate."""

    candidate_id: str
    execution_status: ExecutionStatus
    backend_kind: ExecutionBackendKind
    is_mock: bool
    patch_applied: bool
    workload: WorkloadObservation | None
    canary_verified: bool = True
    stdout_excerpt: str = ""
    stderr_excerpt: str = ""
    elapsed_seconds: float = 0.0
    error_diagnostic: str = ""
    resource_attribution: Any | None = None


@dataclass(frozen=True)
class VisibleCheckSummary:
    """Developer-visible check metadata (zero runner code, zero final checks)."""

    test_id: str
    description: str
    protected: bool


@dataclass(frozen=True)
class SanitizedTaskExport:
    """Model-accessible sanitized task payload excluding candidate pools and final eval."""

    scenario_id: str
    title: str
    mechanism_summary: str
    allowed_patch_paths: tuple[str, ...]
    revisions: Mapping[str, str | None]
    base_files: Mapping[str, str]
    branch_x_files: Mapping[str, str]
    branch_y_files: Mapping[str, str]
    combined_files: Mapping[str, str]
    dev_checks: tuple[VisibleCheckSummary, ...]
    required_combined_checks: tuple[str, ...]
    inapplicable_combined_checks: tuple[str, ...]
    dev_workload_id: str
    dev_workload_metric: MetricType
    dev_workload_description: str
    dev_query_budget: int
    available_diagnostics: tuple[DiagnosticProbeDescriptor, ...]
    four_revision_dev_summary: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProtectedFinalEvaluationSpec:
    """Evaluator-only final verification payload never exposed to model context/tools."""

    scenario_id: str
    allowed_patch_paths: tuple[str, ...]
    combined_sha: str | None
    combined_files: Mapping[str, str]
    final_check_ids: tuple[str, ...]
    final_workload_id: str
    final_workload_metric: MetricType
    final_query_budget: int
    revision_role: RevisionRole = RevisionRole.COMBINED
