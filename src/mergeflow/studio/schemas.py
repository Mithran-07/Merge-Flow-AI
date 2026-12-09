"""Typed Pydantic schemas and provenance enums for MergeFlow Studio API v1."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ProvenanceCategory(StrEnum):
    """Explicit origin classification preventing misattribution of historical vs live results."""

    HISTORICAL_LIVE_MODEL_RUN = "HISTORICAL_LIVE_MODEL_RUN"
    NEW_LIVE_MODEL_RUN = "NEW_LIVE_MODEL_RUN"
    CONTROLLED_REFERENCE_RUN = "CONTROLLED_REFERENCE_RUN"
    MOCK_TEST_RUN = "MOCK_TEST_RUN"
    STATIC_ANALYSIS_RESULT = "STATIC_ANALYSIS_RESULT"
    HISTORICAL_BENCHMARK_RESULT = "HISTORICAL_BENCHMARK_RESULT"


class RepositoryMode(StrEnum):
    """Explicit separation between controlled executable tasks and read-only local repos."""

    CONTROLLED_BENCHMARK = "CONTROLLED_BENCHMARK"
    AUTHORIZED_LOCAL_REPO = "AUTHORIZED_LOCAL_REPO"


class JobState(StrEnum):
    """Managed Studio background job states."""

    QUEUED = "QUEUED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    CANCELLING = "CANCELLING"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    INTERRUPTED = "INTERRUPTED"


class PageMeta(BaseModel):
    total: int
    limit: int
    offset: int


class SessionResponse(BaseModel):
    authenticated: bool
    csrf_token: str
    mode: str
    checkpoint: str
    api_version: str


class HealthResponse(BaseModel):
    status: str
    app_name: str
    subtitle: str
    package_version: str
    api_version: str
    checkpoint: str
    uptime_seconds: float


class ReadinessComponent(BaseModel):
    name: str
    ready: bool
    status: str
    detail: str


class ReadinessResponse(BaseModel):
    ready_for_live_execution: bool
    ready_for_static_analysis: bool
    hardened_execution_mandatory: bool = True
    allow_host_fallback: bool = False
    docker_ready: bool
    ollama_ready: bool
    worker_ready: bool
    database_ready: bool
    blocker_reasons: list[str] = Field(default_factory=list)
    components: list[ReadinessComponent] = Field(default_factory=list)


class RuntimeModelsResponse(BaseModel):
    ollama_available: bool
    ollama_version: str | None = None
    installed_models: list[str] = Field(default_factory=list)
    recommended_model: str | None = None
    mock_available: bool = True
    simulated_unavailable: bool = False


class RuntimeCapabilitiesResponse(BaseModel):
    python_version: str
    mergeflow_version: str
    api_version: str
    active_checkpoint: str
    execution_backend: str
    hardened_image: str
    max_concurrent_heavy_jobs: int
    active_heavy_jobs: int
    database_path: str
    database_size_bytes: int
    evidence_artifacts_count: int
    docker_version: str | None = None
    docker_daemon_running: bool = False
    ollama_version: str | None = None
    ollama_available: bool = False
    installed_models: list[str] = Field(default_factory=list)
    allowed_roots_count: int = 0
    limitations: list[str] = Field(default_factory=list)


class OverviewResponse(BaseModel):
    registered_repositories_count: int
    benchmark_tasks_total: int
    benchmark_tasks_validated: int
    benchmark_tasks_unsupported: int
    historical_agent_runs_count: int
    studio_live_runs_count: int
    studio_mock_runs_count: int
    verified_dev_repairs_historical: int
    verified_held_out_repairs_historical: int
    held_out_repair_runs_total: int
    held_out_control_accuracy: str
    hypothesis_verdicts: dict[str, str]
    active_jobs_count: int
    readiness: ReadinessResponse
    historical_cp5_verdict: str
    historical_repair_verdict: str
    provenance_note: str
    strategy_summary: list[dict[str, Any]] = Field(default_factory=list)
    outcome_distribution: dict[str, int] = Field(default_factory=dict)


class ActivityItem(BaseModel):
    activity_id: str
    category: str
    title: str
    status: str
    provenance: ProvenanceCategory
    checkpoint: str | None = None
    timestamp_utc: str
    target_route: str
    detail: str = ""


class ActivityResponse(BaseModel):
    items: list[ActivityItem]
    total: int


class RepositorySummary(BaseModel):
    repository_id: str
    name: str
    mode: RepositoryMode
    task_id: str | None = None
    display_path: str
    default_base_ref: str | None = None
    default_branch_x_ref: str | None = None
    default_branch_y_ref: str | None = None
    analysis_supported: bool = True
    live_repair_supported: bool = False
    unsupported_reason: str = ""
    registered_utc: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class RegisterRepositoryRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    local_path: str = Field(min_length=1, max_length=512)


class RepositoryRefsResponse(BaseModel):
    repository_id: str
    mode: RepositoryMode
    branches: list[dict[str, str]]
    revisions: dict[str, str | None]
    changed_files_summary: list[dict[str, Any]] = Field(default_factory=list)
    merge_base: str | None = None
    merge_clean: bool | None = None
    unsupported_conditions: list[str] = Field(default_factory=list)


class CreateAnalysisRequest(BaseModel):
    base_ref: str = Field(default="base", min_length=1, max_length=128)
    branch_x_ref: str = Field(default="branch_x", min_length=1, max_length=128)
    branch_y_ref: str = Field(default="branch_y", min_length=1, max_length=128)
    combined_ref: str | None = Field(default=None, max_length=128)
    ablation_level: str = Field(default="full_graph")
    max_hops: int = Field(default=4, ge=1, le=8)
    max_candidates: int = Field(default=24, ge=1, le=100)


class AnalysisSummary(BaseModel):
    analysis_id: str
    repository_id: str
    scenario_id: str | None = None
    provenance: ProvenanceCategory
    checkpoint: str
    status: str
    created_utc: str
    revisions: dict[str, str | None] = Field(default_factory=dict)
    summary: dict[str, Any] = Field(default_factory=dict)
    artifact_id: str | None = None
    job_id: str | None = None


class CreateAgentRunRequest(BaseModel):
    task_id: str = Field(min_length=2, max_length=32)
    repository_id: str | None = Field(default=None, max_length=128)
    provider_name: str = Field(default="ollama")
    model_id: str = Field(default="qwen2.5-coder:7b", min_length=1, max_length=128)
    strategy_name: str = Field(default="graph-joint")
    repair_representation: str = Field(default="ast-guided-v1")
    max_candidates: int = Field(default=2, ge=1, le=6)
    max_model_calls: int = Field(default=6, ge=1, le=16)
    max_correctness_runs: int = Field(default=3, ge=1, le=6)
    max_workload_runs: int = Field(default=3, ge=1, le=6)
    max_diagnostic_runs: int = Field(default=2, ge=0, le=4)
    max_tool_calls: int = Field(default=16, ge=1, le=32)
    max_total_units: int = Field(default=8, ge=1, le=16)
    wall_clock_seconds: float = Field(default=240.0, ge=15.0, le=450.0)
    seed: int = Field(default=42, ge=0, le=999999)
    protocol_label: str = Field(default="cp6-studio-demo-v1", max_length=64)


class RunLaunchResponse(BaseModel):
    job_id: str
    run_id: str
    status: JobState
    provenance: ProvenanceCategory
    protocol_label: str
    stream_url: str


class CreateTestJobRequest(BaseModel):
    duration_seconds: float = Field(default=15.0, ge=0.5, le=120.0)
    label: str = Field(default="studio-controlled-test", max_length=80)
    fail_after_seconds: float | None = Field(default=None, ge=0.1, le=60.0)


class AgentRunSummary(BaseModel):
    run_id: str
    scenario_id: str
    strategy_name: str
    provider_name: str
    model_id: str
    provenance: ProvenanceCategory
    checkpoint: str
    protocol_version: str = ""
    dataset_split: str | None = None
    repair_representation: str = ""
    final_state: str
    outcome: str
    termination_reason: str = ""
    verified_for_scope: bool = False
    is_mock_run: bool = False
    is_control: bool = False
    created_utc: str
    model_calls: int = 0
    tool_calls: int = 0
    candidate_attempts: int = 0
    charged_units: int = 0
    wall_clock_seconds: float | None = None
    measured_dev_cost: int | None = None
    measured_final_cost: int | None = None
    receipt_id: str | None = None
    job_id: str | None = None


class CreateCampaignPlanRequest(BaseModel):
    split: str = Field(default="held_out")
    task_ids: list[str] = Field(default_factory=lambda: ["MF-010"])
    strategies: list[str] = Field(
        default_factory=lambda: [
            "diff-sequential",
            "diff-joint",
            "graph-sequential",
            "graph-joint",
        ]
    )
    model_id: str = Field(default="qwen2.5-coder:7b")
    protocol_id: str = Field(default="cp6-exploratory-plan")
    seed: int = Field(default=42, ge=0, le=999999)
    confirm_execution: bool = False


class ReceiptReviewRequest(BaseModel):
    reviewed: bool = True
    reviewer_note: str = Field(default="", max_length=400)


class SettingsModel(BaseModel):
    theme: str = Field(default="light")
    default_model: str = Field(default="qwen2.5-coder:7b")
    default_strategy: str = Field(default="graph-joint")
    default_repair_representation: str = Field(default="ast-guided-v1")
    default_max_candidates: int = Field(default=2, ge=1, le=4)
    default_wall_clock_seconds: float = Field(default=240.0, ge=30.0, le=450.0)
    compact_tables: bool = Field(default=False)
    default_event_filter: str = Field(default="all")


class SettingsPatchRequest(BaseModel):
    theme: str | None = None
    default_model: str | None = None
    default_strategy: str | None = None
    default_repair_representation: str | None = None
    default_max_candidates: int | None = Field(default=None, ge=1, le=4)
    default_wall_clock_seconds: float | None = Field(default=None, ge=30.0, le=450.0)
    compact_tables: bool | None = None
    default_event_filter: str | None = None
