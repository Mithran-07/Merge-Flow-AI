"""Typed immutable domain models and frozen schemas for MergeFlow-Bench (CP5)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class DatasetSplit(StrEnum):
    """Experimental dataset split keeping development, calibration, and held-out isolated."""

    DEVELOPMENT = "development"
    CALIBRATION = "calibration"
    HELD_OUT = "held_out"


class TaskValidationStatus(StrEnum):
    """Benchmark task quality-assurance outcome classification."""

    VALIDATED = "VALIDATED"
    CONDITIONALLY_VALIDATED = "CONDITIONALLY_VALIDATED"
    REJECTED = "REJECTED"
    UNSUPPORTED = "UNSUPPORTED"


class BenchScenarioClassification(StrEnum):
    """Explicit MergeFlow-Bench integration interference classification taxonomy."""

    COMBINED_ONLY_SEMANTIC_INTERFERENCE = "COMBINED_ONLY_SEMANTIC_INTERFERENCE"
    COMBINED_ONLY_PERFORMANCE_INTERFERENCE = "COMBINED_ONLY_PERFORMANCE_INTERFERENCE"
    COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE = (
        "COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE"
    )
    COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED = "COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED"
    CLEAN_INTEGRATION = "CLEAN_INTEGRATION"
    SINGLE_BRANCH_FAILURE = "SINGLE_BRANCH_FAILURE"
    PREEXISTING_FAILURE = "PREEXISTING_FAILURE"
    UNSUPPORTED_TEXTUAL_CONFLICT = "UNSUPPORTED_TEXTUAL_CONFLICT"
    INVALID_EVIDENCE = "INVALID_EVIDENCE"


class CampaignRunStatus(StrEnum):
    """Persistent execution status for each scheduled benchmark run."""

    SCHEDULED = "SCHEDULED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED_AGENT = "FAILED_AGENT"
    FAILED_INFRASTRUCTURE = "FAILED_INFRASTRUCTURE"
    INVALID_PROTOCOL = "INVALID_PROTOCOL"
    INTERRUPTED = "INTERRUPTED"
    NOT_RUN = "NOT_RUN"


class FailureCategory(StrEnum):
    """Consistent CP5 unsuccessful-run failure taxonomy preserving earliest failure."""

    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    RESPONSE_SCHEMA_FAILURE = "RESPONSE_SCHEMA_FAILURE"
    CONTEXT_LIMIT_EXCEEDED = "CONTEXT_LIMIT_EXCEEDED"
    ANCHOR_RESOLUTION_FAILURE = "ANCHOR_RESOLUTION_FAILURE"
    INVALID_SOURCE_EDIT = "INVALID_SOURCE_EDIT"
    PATCH_VALIDATION_FAILURE = "PATCH_VALIDATION_FAILURE"
    DUPLICATE_PROPOSAL_EXHAUSTION = "DUPLICATE_PROPOSAL_EXHAUSTION"
    FUNCTIONAL_REPAIR_FAILURE = "FUNCTIONAL_REPAIR_FAILURE"
    PERFORMANCE_BUDGET_EXCEEDED = "PERFORMANCE_BUDGET_EXCEEDED"
    FINAL_CORRECTNESS_FAILURE = "FINAL_CORRECTNESS_FAILURE"
    FINAL_PERFORMANCE_FAILURE = "FINAL_PERFORMANCE_FAILURE"
    MEASUREMENT_INVALID = "MEASUREMENT_INVALID"
    INFRASTRUCTURE_FAILURE = "INFRASTRUCTURE_FAILURE"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"
    EXPLICIT_ESCALATION = "EXPLICIT_ESCALATION"


@dataclass(frozen=True)
class WorkloadSpecRecord:
    """Explicit specification recording how a benchmark workload is constructed and measured."""

    dataset_generation_method: str
    dataset_seed: int
    data_size: str
    required_operations: tuple[str, ...]
    expected_logical_behavior: str
    initialization_procedure: str
    cache_state: str
    measured_phase: str
    resource_counting_convention: str
    performance_threshold: int
    final_workload_variation: str


@dataclass(frozen=True)
class BenchmarkTaskSpec:
    """Validated public+structural metadata record for one MergeFlow-Bench task.

    Protected final assertions, reference patches, and negative-candidate source
    texts are never embedded inside this export record.
    """

    task_id: str
    task_version: str
    task_family: str
    difficulty_label: str
    scenario_classification: BenchScenarioClassification
    base_revision: str
    branch_x_revision: str
    branch_y_revision: str
    merged_revision: str | None
    authorized_production_paths: tuple[str, ...]
    visible_feature_requirements: tuple[str, ...]
    development_check_identity: tuple[str, ...]
    development_workload_identity: str
    development_resource_budget: int
    protected_final_spec_identity: str
    protected_final_workload_identity: str
    protected_final_resource_budget_identity: str
    measurement_convention: str
    execution_adapter: str
    reference_annotation_identity: str
    dataset_split: DatasetSplit
    known_limitations: tuple[str, ...]
    workload_spec: WorkloadSpecRecord
    is_repair_eligible: bool
    is_negative_control: bool
    author_exposure_note: str
    title: str = ""
    mechanism_summary: str = ""
    source_hashes: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskValidationCheck:
    """Single QA verification sub-check executed during benchmark validation."""

    check_name: str
    passed: bool
    detail: str
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TaskValidationReport:
    """Complete quality-assurance report for a single MergeFlow-Bench task."""

    task_id: str
    task_family: str
    dataset_split: DatasetSplit
    status: TaskValidationStatus
    eligible_for_primary_benchmark: bool
    backend_used: str
    exclusion_reason: str
    checks: tuple[TaskValidationCheck, ...]
    source_hashes: Mapping[str, str] = field(default_factory=dict)
    max_counter_drift: int | None = None
    reproducible_git_init: bool = False
    reference_verified: bool | None = None
    negative_candidates_rejected: int = 0
    protected_exclusion_verified: bool = False


@dataclass(frozen=True)
class DatasetManifest:
    """Versioned immutable identity manifest for MergeFlow-Bench."""

    dataset_id: str
    dataset_version: str
    release_scope: str
    target_size_note: str
    total_tasks: int
    split_counts: Mapping[str, int]
    family_count: int
    task_ids: tuple[str, ...]
    family_registry: Mapping[str, tuple[str, ...]]
    split_manifest: Mapping[str, tuple[str, ...]]
    source_hashes: Mapping[str, str]
    workload_hashes: Mapping[str, str]
    evaluation_spec_hashes: Mapping[str, str]
    protected_artifact_manifest: Mapping[str, Any]
    dataset_sha256: str


@dataclass(frozen=True)
class FrozenCampaignProtocol:
    """Immutable frozen experiment protocol covering all 32 CP5 experimental factors."""

    protocol_id: str
    protocol_version: str
    created_at_utc: str
    dataset_id: str
    dataset_version: str
    dataset_sha256: str
    dataset_split: str
    selected_task_ids: tuple[str, ...]
    control_task_ids: tuple[str, ...]
    task_family_identities: Mapping[str, str]
    model_identifier: str
    model_digest: str
    provider_name: str
    provider_version: str
    generation_settings: Mapping[str, Any]
    context_limits: Mapping[str, Any]
    prompt_version: str
    response_schema_version: str
    repair_representation: str
    search_strategy_versions: Mapping[str, str]
    tool_definitions: tuple[str, ...]
    candidate_budget: int
    model_call_budget: int
    validation_retry_budget: int
    correctness_run_budget: int
    workload_run_budget: int
    diagnostic_budget: int
    tool_call_budget: int
    total_charged_unit_budget: int
    request_timeout_seconds: float
    run_deadline_seconds: float
    campaign_deadline_seconds: float
    execution_image_identity: str
    trusted_evaluator_identity: str
    resource_measurement_convention: str
    final_acceptance_policy: str
    statistical_analysis_plan: Mapping[str, Any]
    exclusion_rules: tuple[str, ...]
    retry_rules: Mapping[str, Any]
    randomization_seeds: Mapping[str, Any]
    max_live_runs: int
    max_cumulative_charged_units: int
    max_infra_retries_per_run: int
    source_bindings_sha256: Mapping[str, str]
    protocol_sha256: str


@dataclass(frozen=True)
class CampaignRunRecord:
    """Persistent execution state record for a single scheduled campaign run."""

    run_id: str
    task_id: str
    task_family: str
    is_control: bool
    block_index: int
    strategy_name: str
    protocol_id: str
    protocol_sha256: str
    run_seed: int
    status: CampaignRunStatus
    start_timestamp: str | None = None
    end_timestamp: str | None = None
    artifact_location: str = ""
    termination_reason: str = ""
    run_outcome: str = ""
    failure_categories: tuple[str, ...] = ()
    verified_for_scope: bool = False
    dev_correctness_passed: bool = False
    dev_joint_eligible: bool = False
    applicable_proposals: int = 0
    total_proposals: int = 0
    correctness_runs: int = 0
    workload_runs: int = 0
    diagnostic_runs: int = 0
    model_calls: int = 0
    charged_units: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    wall_clock_seconds: float = 0.0
    dev_metric_cost: int | None = None
    final_metric_cost: int | None = None
    final_budget: int | None = None
    receipt_id: str | None = None
    receipt_verified: bool | None = None
    retry_attempts: int = 0
    error_detail: str = ""


@dataclass(frozen=True)
class CampaignState:
    """Atomic resumable campaign state tracking scheduled/completed runs & resource totals."""

    campaign_id: str
    protocol_id: str
    protocol_sha256: str
    dataset_sha256: str
    model_identifier: str
    model_digest: str
    execution_backend: str
    created_at_utc: str
    updated_at_utc: str
    execution_order: tuple[str, ...]
    runs: tuple[CampaignRunRecord, ...]
    cumulative_wall_clock_seconds: float = 0.0
    cumulative_charged_units: int = 0
    interruptions: tuple[dict[str, Any], ...] = ()
    stopped_due_to_limit: str = ""
