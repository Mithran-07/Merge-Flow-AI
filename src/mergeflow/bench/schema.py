"""Schema validation helpers for MergeFlow-Bench tasks and workloads (CP5)."""

from __future__ import annotations

from collections.abc import Sequence

from mergeflow.bench.models import BenchmarkTaskSpec, WorkloadSpecRecord

_FORBIDDEN_PUBLIC_KEYS = frozenset(
    {
        "candidates",
        "reference_patch",
        "reference_solution",
        "patched_source",
        "final_checks",
        "final_check_source",
        "final_query_budget",
        "protected_final_checks",
        "negative_candidates",
        "positive_candidates",
    }
)


def validate_workload_spec_record(spec: WorkloadSpecRecord) -> list[str]:
    """Verify all required workload specification fields (§48) are populated."""
    errors: list[str] = []
    if not spec.dataset_generation_method.strip():
        errors.append("missing_dataset_generation_method")
    if spec.dataset_seed <= 0:
        errors.append("invalid_dataset_seed")
    if not spec.data_size.strip():
        errors.append("missing_data_size")
    if not spec.required_operations:
        errors.append("missing_required_operations")
    if not spec.expected_logical_behavior.strip():
        errors.append("missing_expected_logical_behavior")
    if not spec.initialization_procedure.strip():
        errors.append("missing_initialization_procedure")
    if not spec.cache_state.strip():
        errors.append("missing_cache_state")
    if spec.measured_phase != "measured":
        errors.append(f"invalid_measured_phase:{spec.measured_phase}")
    if not spec.resource_counting_convention.strip():
        errors.append("missing_resource_counting_convention")
    if spec.performance_threshold <= 0:
        errors.append("invalid_performance_threshold")
    if not spec.final_workload_variation.strip():
        errors.append("missing_final_workload_variation")
    return errors


def validate_task_schema(task: BenchmarkTaskSpec) -> list[str]:
    """Validate structural completeness of a BenchmarkTaskSpec (§47)."""
    errors: list[str] = []
    if not task.task_id.strip():
        errors.append("missing_task_id")
    if not task.task_version.strip():
        errors.append("missing_task_version")
    if not task.task_family.strip():
        errors.append("missing_task_family")
    if not task.difficulty_label.strip():
        errors.append("missing_difficulty_label")
    if not task.base_revision or not task.branch_x_revision or not task.branch_y_revision:
        errors.append("missing_git_revisions")
    if not task.authorized_production_paths:
        errors.append("missing_authorized_production_paths")
    if not task.development_check_identity:
        errors.append("missing_development_check_identity")
    if not task.development_workload_identity.strip():
        errors.append("missing_development_workload_identity")
    if task.development_resource_budget <= 0:
        errors.append("invalid_development_resource_budget")
    if not task.protected_final_spec_identity.strip():
        errors.append("missing_protected_final_spec_identity")
    if not task.protected_final_workload_identity.strip():
        errors.append("missing_protected_final_workload_identity")
    if not task.protected_final_resource_budget_identity.strip():
        errors.append("missing_protected_final_resource_budget_identity")
    if not task.measurement_convention.strip():
        errors.append("missing_measurement_convention")
    if not task.execution_adapter.strip():
        errors.append("missing_execution_adapter")
    if not task.reference_annotation_identity.strip():
        errors.append("missing_reference_annotation_identity")
    errors.extend(validate_workload_spec_record(task.workload_spec))
    return errors


def validate_registry_uniqueness(tasks: Sequence[BenchmarkTaskSpec]) -> list[str]:
    """Ensure unique task IDs across the entire benchmark registry."""
    errors: list[str] = []
    seen: set[str] = set()
    for task in tasks:
        if task.task_id in seen:
            errors.append(f"duplicate_task_id:{task.task_id}")
        seen.add(task.task_id)
    return errors


def find_forbidden_leak_keys(payload: object, *, prefix: str = "") -> list[str]:
    """Recursively detect protected grading or reference keys inside public structures."""
    hits: list[str] = []
    if isinstance(payload, dict):
        for k, v in payload.items():
            key_str = str(k)
            low = key_str.lower()
            loc = f"{prefix}.{key_str}" if prefix else key_str
            if low in _FORBIDDEN_PUBLIC_KEYS:
                hits.append(f"forbidden_key:{loc}")
            hits.extend(find_forbidden_leak_keys(v, prefix=loc))
    elif isinstance(payload, (list, tuple)):
        for idx, item in enumerate(payload):
            hits.extend(find_forbidden_leak_keys(item, prefix=f"{prefix}[{idx}]"))
    return hits
