"""Typed, structured acceptance and verification receipt domain models (CP4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class PerformanceGatePolicy(StrEnum):
    """Explicit candidate performance acceptance policy modes."""

    QUERY_BUDGET_ONLY = "query_budget_only"
    QUERY_BUDGET_AND_LATENCY = "query_budget_and_latency"
    QUERY_BUDGET_EXPLORATORY_LATENCY = "query_budget_exploratory_latency"


class VerificationRejectionReason(StrEnum):
    """Explicit structured rejection and failure categories (§47)."""

    PATCH_INVALID = "PATCH_INVALID"
    CANDIDATE_IDENTITY_MISMATCH = "CANDIDATE_IDENTITY_MISMATCH"
    EXECUTION_POLICY_INVALID = "EXECUTION_POLICY_INVALID"
    CORRECTNESS_FAILED = "CORRECTNESS_FAILED"
    PROTECTED_REQUIREMENT_FAILED = "PROTECTED_REQUIREMENT_FAILED"
    WORKLOAD_FAILED = "WORKLOAD_FAILED"
    RESOURCE_BUDGET_EXCEEDED = "RESOURCE_BUDGET_EXCEEDED"
    MEASUREMENT_INVALID = "MEASUREMENT_INVALID"
    LATENCY_REGRESSION = "LATENCY_REGRESSION"
    LATENCY_INCONCLUSIVE = "LATENCY_INCONCLUSIVE"
    PROTOCOL_VIOLATION = "PROTOCOL_VIOLATION"
    EVALUATOR_INTEGRITY_FAILURE = "EVALUATOR_INTEGRITY_FAILURE"
    INFRASTRUCTURE_ERROR = "INFRASTRUCTURE_ERROR"
    EXECUTION_UNAVAILABLE = "EXECUTION_UNAVAILABLE"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"


class ReceiptVerificationStatus(StrEnum):
    """Result codes returned by independent VerificationReceipt inspection."""

    RECEIPT_VALID = "RECEIPT_VALID"
    RECEIPT_INVALID = "RECEIPT_INVALID"
    ARTIFACT_MISSING = "ARTIFACT_MISSING"
    HASH_MISMATCH = "HASH_MISMATCH"
    VERDICT_INCONSISTENT = "VERDICT_INCONSISTENT"
    UNSUPPORTED_SCHEMA = "UNSUPPORTED_SCHEMA"


@dataclass(frozen=True)
class AcceptanceConditions:
    """Explicit 9-clause conjunction required before VERIFIED_FOR_SCOPE (§46)."""

    candidate_identity_valid: bool
    execution_policy_valid: bool
    evaluator_integrity_valid: bool
    required_correctness_checks_pass: bool
    protected_requirements_preserved: bool
    required_workload_completed: bool
    authoritative_measurements_valid: bool
    primary_resource_budget_satisfied: bool
    all_required_secondary_policies_satisfied: bool


@dataclass(frozen=True)
class StructuredAcceptanceResult:
    """Full explicit acceptance gate verdict replacing ambiguous success booleans."""

    verified_for_scope: bool
    verdict_label: str
    performance_policy: PerformanceGatePolicy
    conditions: AcceptanceConditions
    measured_query_cost: int | None
    frozen_query_budget: int
    rejection_reasons: tuple[VerificationRejectionReason, ...] = ()
    latency_decision: str | None = None
    human_review_required: bool = True
    notes: str = ""


@dataclass(frozen=True)
class VerificationReceipt:
    """Deterministic, evidence-bound verification receipt produced after final grading."""

    receipt_schema_version: str
    receipt_id: str
    run_id: str
    scenario_id: str
    strategy_name: str
    provider_name: str
    model_id: str
    model_artifact_identity: dict[str, Any]
    immutable_revision_identities: dict[str, str | None]
    selected_candidate_id: str
    selected_patch_hash: str
    candidate_content_hash: str
    source_manifest_identity: str
    experiment_protocol_hash: str
    dev_spec_identity: str
    final_spec_identity: str
    workload_identities: dict[str, str]
    execution_environment_identity: dict[str, Any]
    resource_measurement_convention: str
    correctness_observations: dict[str, Any]
    resource_measurements: dict[str, Any]
    statistical_performance_evidence: dict[str, Any] | None
    acceptance_policy: str
    acceptance_conditions: dict[str, bool]
    final_verdict: str
    verified_for_scope: bool
    rejection_reasons: tuple[str, ...]
    artifact_hashes: dict[str, str]
    verification_limitations: tuple[str, ...]
    human_review_required: bool = True
    generated_utc: str = ""
    signature_disclaimer: str = (
        "Unkeyed SHA-256 digest verifies internal and artifact consistency against a trusted "
        "digest; it does not prove creator authenticity against full filesystem write access."
    )
    receipt_digest: str = ""


@dataclass(frozen=True)
class ReceiptVerificationResult:
    """Structured audit report produced by verify_receipt."""

    status: ReceiptVerificationStatus
    valid: bool
    receipt_id: str | None
    expected_digest: str | None
    computed_digest: str | None
    recomputed_verified_for_scope: bool | None
    stored_verified_for_scope: bool | None
    failures: tuple[str, ...] = ()
    checked_artifacts: dict[str, str] = field(default_factory=dict)
