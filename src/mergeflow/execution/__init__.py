"""Restricted candidate execution, patch validation, and isolated grading package."""

from __future__ import annotations

from mergeflow.execution.ast_edits import apply_ast_guided_edits
from mergeflow.execution.container_runner import (
    ContainerExecutionRunner,
    build_docker_run_command,
    inspect_execution_capabilities,
)
from mergeflow.execution.integrity import (
    run_communication_integrity_probes,
    run_live_isolation_probes,
    run_measurement_compatibility_check,
)
from mergeflow.execution.models import (
    AstEditOperation,
    AstEditTransformResult,
    AstGuidedEdit,
    CandidateCheckExecResult,
    CandidateWorkloadExecResult,
    CandidateWorkspaceSpec,
    DiagnosticProbeDescriptor,
    DiagnosticProbeResult,
    ExecutionBackendKind,
    ExecutionPolicy,
    ExecutionStatus,
    IsolationCapabilities,
    PatchValidationResult,
    ProtectedFinalEvaluationSpec,
    RepairRepresentation,
    SanitizedTaskExport,
    StructuredEditTransformResult,
    StructuredFileEdit,
    VisibleCheckSummary,
)
from mergeflow.execution.patch_validator import (
    compute_sha256,
    compute_tree_content_hash,
    validate_candidate_patch,
    verify_applied_workspace,
)
from mergeflow.execution.policy import (
    build_sanitized_task_export,
    is_forbidden_path,
    validate_execution_policy,
)
from mergeflow.execution.protocol import (
    PROTOCOL_VERSION,
    MessageType,
    ProtocolEnvelope,
    ProtocolLimits,
    ProtocolViolationError,
)
from mergeflow.execution.resource_broker import (
    CP4_MEASUREMENT_CONVENTION_ID,
    BrokerLimits,
    BrokerMeasurementSnapshot,
    SQLiteResourceBroker,
)
from mergeflow.execution.runner import (
    CandidateExecutionRunner,
    HardenedCandidateExecutionRunner,
    MockCandidateExecutionRunner,
    RestrictedCandidateExecutionRunner,
)
from mergeflow.execution.source_anchors import (
    SourceAnchor,
    SourceAnchorTable,
    build_source_anchor_table,
    compute_files_content_sha256,
)
from mergeflow.execution.structured_edits import apply_structured_edits_to_diff
from mergeflow.execution.trusted_evaluator import (
    CheckOutcomeCategory,
    HardenedWorkerSession,
    TrustedEvaluator,
)
from mergeflow.execution.workspace import prepare_candidate_workspace

__all__ = [
    "AstEditOperation",
    "AstEditTransformResult",
    "AstGuidedEdit",
    "BrokerLimits",
    "BrokerMeasurementSnapshot",
    "CP4_MEASUREMENT_CONVENTION_ID",
    "CandidateCheckExecResult",
    "CandidateExecutionRunner",
    "CandidateWorkloadExecResult",
    "CandidateWorkspaceSpec",
    "CheckOutcomeCategory",
    "ContainerExecutionRunner",
    "DiagnosticProbeDescriptor",
    "DiagnosticProbeResult",
    "ExecutionBackendKind",
    "ExecutionPolicy",
    "ExecutionStatus",
    "HardenedCandidateExecutionRunner",
    "HardenedWorkerSession",
    "IsolationCapabilities",
    "MessageType",
    "MockCandidateExecutionRunner",
    "PROTOCOL_VERSION",
    "PatchValidationResult",
    "ProtectedFinalEvaluationSpec",
    "ProtocolEnvelope",
    "ProtocolLimits",
    "ProtocolViolationError",
    "RepairRepresentation",
    "RestrictedCandidateExecutionRunner",
    "SQLiteResourceBroker",
    "SanitizedTaskExport",
    "SourceAnchor",
    "SourceAnchorTable",
    "StructuredEditTransformResult",
    "StructuredFileEdit",
    "TrustedEvaluator",
    "VisibleCheckSummary",
    "apply_ast_guided_edits",
    "apply_structured_edits_to_diff",
    "build_docker_run_command",
    "build_sanitized_task_export",
    "build_source_anchor_table",
    "compute_files_content_sha256",
    "compute_sha256",
    "compute_tree_content_hash",
    "inspect_execution_capabilities",
    "is_forbidden_path",
    "prepare_candidate_workspace",
    "run_communication_integrity_probes",
    "run_live_isolation_probes",
    "run_measurement_compatibility_check",
    "validate_candidate_patch",
    "validate_execution_policy",
    "verify_applied_workspace",
]
