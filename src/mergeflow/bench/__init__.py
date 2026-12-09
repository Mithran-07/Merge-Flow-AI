"""MergeFlow-Bench package for dataset construction, validation, campaign execution, and stats."""

from mergeflow.bench.dataset import build_dataset_manifest, materialize_benchmark_files
from mergeflow.bench.models import (
    BenchmarkTaskSpec,
    BenchScenarioClassification,
    CampaignRunRecord,
    CampaignRunStatus,
    CampaignState,
    DatasetManifest,
    DatasetSplit,
    FailureCategory,
    FrozenCampaignProtocol,
    TaskValidationCheck,
    TaskValidationReport,
    TaskValidationStatus,
    WorkloadSpecRecord,
)
from mergeflow.bench.protocol import (
    build_campaign_plan,
    freeze_campaign_protocol,
    load_protocol,
    save_protocol,
    verify_protocol_hash,
)
from mergeflow.bench.registry import (
    BENCHMARK_DATASET_ID,
    BENCHMARK_DATASET_VERSION,
    get_benchmark_task,
    get_family_registry,
    inspect_public_task,
    list_benchmark_tasks,
    resolve_scenario_spec,
)
from mergeflow.bench.reporting import (
    analyze_and_export_campaign,
    render_campaign_markdown_report,
)
from mergeflow.bench.runner import ResumableCampaignRunner, load_campaign_state
from mergeflow.bench.scheduler import PRIMARY_STRATEGIES, build_matched_execution_schedule
from mergeflow.bench.splits import validate_splits_and_leakage
from mergeflow.bench.statistics import (
    compute_denominators_and_strategy_summary,
    compute_factorial_analysis,
    compute_paired_comparisons,
    compute_resource_efficiency,
    compute_statistical_analysis,
)
from mergeflow.bench.task_export import (
    check_task_export_isolation,
    scan_all_task_exports_for_leakage,
)
from mergeflow.bench.validation import validate_all_benchmark_tasks, validate_benchmark_task

__all__ = [
    "BENCHMARK_DATASET_ID",
    "BENCHMARK_DATASET_VERSION",
    "PRIMARY_STRATEGIES",
    "BenchScenarioClassification",
    "BenchmarkTaskSpec",
    "CampaignRunRecord",
    "CampaignRunStatus",
    "CampaignState",
    "DatasetManifest",
    "DatasetSplit",
    "FailureCategory",
    "FrozenCampaignProtocol",
    "ResumableCampaignRunner",
    "TaskValidationCheck",
    "TaskValidationReport",
    "TaskValidationStatus",
    "WorkloadSpecRecord",
    "analyze_and_export_campaign",
    "build_campaign_plan",
    "build_dataset_manifest",
    "build_matched_execution_schedule",
    "check_task_export_isolation",
    "compute_denominators_and_strategy_summary",
    "compute_factorial_analysis",
    "compute_paired_comparisons",
    "compute_resource_efficiency",
    "compute_statistical_analysis",
    "freeze_campaign_protocol",
    "get_benchmark_task",
    "get_family_registry",
    "inspect_public_task",
    "list_benchmark_tasks",
    "load_campaign_state",
    "load_protocol",
    "materialize_benchmark_files",
    "render_campaign_markdown_report",
    "resolve_scenario_spec",
    "save_protocol",
    "scan_all_task_exports_for_leakage",
    "validate_all_benchmark_tasks",
    "validate_benchmark_task",
    "validate_splits_and_leakage",
    "verify_protocol_hash",
]
