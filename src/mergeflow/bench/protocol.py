"""Versioned campaign protocol freeze and planning for MergeFlow-Bench (§68–§73)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mergeflow.agents.models import AgentBudget, StrategyName
from mergeflow.agents.prompts import (
    AST_GUIDED_REPAIR_SCHEMA,
    CONTROLLER_ACTION_SCHEMA,
    CP5_PROMPT_VERSION,
    CP5_SCHEMA_VERSION,
    INVESTIGATION_RESPONSE_SCHEMA,
    REPAIR_RESPONSE_SCHEMA,
    STRUCTURED_EDIT_REPAIR_SCHEMA,
)
from mergeflow.agents.tools import ALLOWED_TOOL_NAMES
from mergeflow.bench.dataset import build_dataset_manifest
from mergeflow.bench.models import DatasetSplit, FrozenCampaignProtocol
from mergeflow.bench.registry import list_benchmark_tasks
from mergeflow.bench.scheduler import build_matched_execution_schedule
from mergeflow.execution.models import ExecutionPolicy, RepairRepresentation
from mergeflow.execution.resource_broker import CP4_MEASUREMENT_CONVENTION_ID
from mergeflow.models import serialize_value


def _sha256_json(obj: Any) -> str:
    payload = json.dumps(
        serialize_value(obj), sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _source_hashes_for_protocol() -> dict[str, str]:
    root = Path(__file__).resolve().parents[1]
    targets = (
        "agents/controller.py",
        "agents/reconciler.py",
        "agents/investigator.py",
        "agents/prompts.py",
        "agents/repair_planner.py",
        "agents/diversity.py",
        "agents/performance_feedback.py",
        "agents/context_manager.py",
        "execution/ast_edits.py",
        "execution/source_anchors.py",
        "execution/trusted_evaluator.py",
        "verification/independent_grader.py",
        "verification/acceptance.py",
        "verification/receipts.py",
    )
    hashes: dict[str, str] = {}
    for rel in targets:
        fp = root / rel
        if fp.is_file():
            hashes[rel] = hashlib.sha256(fp.read_bytes()).hexdigest()
    return hashes


def freeze_campaign_protocol(
    *,
    protocol_id: str,
    protocol_version: str = "1.0.0",
    dataset_split: str = DatasetSplit.HELD_OUT.value,
    selected_task_ids: tuple[str, ...] | None = None,
    control_task_ids: tuple[str, ...] | None = None,
    model_identifier: str = "qwen2.5-coder:7b",
    model_digest: str = "unknown",
    provider_name: str = "ollama",
    provider_version: str = "unknown",
    temperature: float = 0.0,
    max_output_tokens: int = 1800,
    num_ctx: int = 16384,
    keep_alive: str = "5m",
    repair_representation: RepairRepresentation = RepairRepresentation.AST_GUIDED,
    budget: AgentBudget | None = None,
    request_timeout_seconds: float = 180.0,
    run_deadline_seconds: float = 420.0,
    campaign_deadline_seconds: float = 14400.0,
    max_live_runs: int = 26,
    max_cumulative_charged_units: int = 400,
    max_infra_retries_per_run: int = 1,
    order_seed: int = 202605,
    base_model_seed: int = 42,
    execution_policy: ExecutionPolicy | None = None,
) -> FrozenCampaignProtocol:
    """Create and hash an immutable FrozenCampaignProtocol binding all 32 factors (§72)."""
    manifest = build_dataset_manifest()
    all_tasks = {t.task_id: t for t in list_benchmark_tasks()}
    if selected_task_ids is None:
        selected = tuple(
            t.task_id for t in list_benchmark_tasks(split=dataset_split) if t.is_repair_eligible
        )
    else:
        selected = tuple(selected_task_ids)
    if control_task_ids is None:
        controls = tuple(
            t.task_id
            for t in list_benchmark_tasks(split=dataset_split)
            if t.is_negative_control
            and t.scenario_classification.value != "UNSUPPORTED_TEXTUAL_CONFLICT"
        )
    else:
        controls = tuple(control_task_ids)

    families = {
        tid: all_tasks[tid].task_family for tid in (*selected, *controls) if tid in all_tasks
    }
    b = budget or AgentBudget(
        max_candidates=4,
        max_model_calls=12,
        max_validation_retries=3,
        max_correctness_runs=4,
        max_workload_runs=4,
        max_diagnostic_runs=2,
        max_tool_calls=16,
        max_total_units=12,
        max_wall_clock_seconds=run_deadline_seconds,
    )
    pol = execution_policy or ExecutionPolicy()
    src_hashes = _source_hashes_for_protocol()

    prompt_ver = CP5_PROMPT_VERSION
    schema_ver = CP5_SCHEMA_VERSION
    gen_settings = {
        "temperature": temperature,
        "max_output_tokens": max_output_tokens,
        "num_ctx": num_ctx,
        "keep_alive": keep_alive,
        "structured_json_format": True,
    }
    ctx_limits = {
        "max_prompt_chars": 12000,
        "max_source_chars": 4800,
        "max_anchor_catalog_chars": 1800,
        "max_diff_chars": 1800,
        "max_graph_chars": 1600,
        "max_history_chars": 1400,
        "max_perf_chars": 1200,
    }
    strategy_versions = {
        StrategyName.DIFF_SEQUENTIAL.value: "S1-diff-seq-v2",
        StrategyName.DIFF_JOINT.value: "S2-diff-joint-v2",
        StrategyName.GRAPH_SEQUENTIAL.value: "S3-graph-seq-v2",
        StrategyName.GRAPH_JOINT.value: "S4-graph-joint-v2",
    }
    stat_plan = {
        "primary_comparison": "S4 vs S1 (paired binary final VERIFIED_FOR_SCOPE)",
        "secondary_comparisons": ["S3 vs S1", "S4 vs S2", "S2 vs S1", "S4 vs S3"],
        "factorial_contrasts": ["graph_effect", "feedback_effect", "interaction"],
        "exact_test": "exact_two_sided_mcnemar_binomial",
        "multiple_comparison_adjustment": "holm_bonferroni_on_secondary_comparisons",
        "bootstrap_resamples": 2000,
    }
    excl_rules = (
        "All scheduled repair-eligible runs remain in primary all-scheduled denominator.",
        "Model timeouts, invalid patches, and budget exhaustion count as agent failures.",
        "Negative controls and UNSUPPORTED textual conflicts are excluded from repair denominator.",
        "Infrastructure/protocol failures are reported explicitly and never silently dropped.",
    )
    retry_rules = {
        "max_infra_retries_per_run": max_infra_retries_per_run,
        "retryable_statuses": ["FAILED_INFRASTRUCTURE", "INTERRUPTED"],
        "non_retryable_statuses": ["COMPLETED", "FAILED_AGENT"],
        "preserve_previous_attempt_evidence": True,
    }
    seeds = {
        "order_seed": order_seed,
        "base_model_seed": base_model_seed,
        "bootstrap_seed": 202605,
    }

    body = {
        "protocol_id": protocol_id,
        "protocol_version": protocol_version,
        "dataset_id": manifest.dataset_id,
        "dataset_version": manifest.dataset_version,
        "dataset_sha256": manifest.dataset_sha256,
        "dataset_split": dataset_split,
        "selected_task_ids": list(selected),
        "control_task_ids": list(controls),
        "task_family_identities": families,
        "model_identifier": model_identifier,
        "model_digest": model_digest,
        "provider_name": provider_name,
        "provider_version": provider_version,
        "generation_settings": gen_settings,
        "context_limits": ctx_limits,
        "prompt_version": prompt_ver,
        "response_schema_version": schema_ver,
        "response_schemas_sha256": _sha256_json(
            {
                "investigation": INVESTIGATION_RESPONSE_SCHEMA,
                "repair": REPAIR_RESPONSE_SCHEMA,
                "structured_edit_repair": STRUCTURED_EDIT_REPAIR_SCHEMA,
                "ast_guided_repair": AST_GUIDED_REPAIR_SCHEMA,
                "controller_action": CONTROLLER_ACTION_SCHEMA,
            }
        ),
        "repair_representation": repair_representation.value,
        "search_strategy_versions": strategy_versions,
        "tool_definitions": list(ALLOWED_TOOL_NAMES),
        "candidate_budget": b.max_candidates,
        "model_call_budget": b.max_model_calls,
        "validation_retry_budget": b.max_validation_retries,
        "correctness_run_budget": b.max_correctness_runs,
        "workload_run_budget": b.max_workload_runs,
        "diagnostic_budget": b.max_diagnostic_runs,
        "tool_call_budget": b.max_tool_calls,
        "total_charged_unit_budget": b.max_total_units,
        "request_timeout_seconds": request_timeout_seconds,
        "run_deadline_seconds": run_deadline_seconds,
        "campaign_deadline_seconds": campaign_deadline_seconds,
        "execution_image_identity": pol.container_image,
        "trusted_evaluator_identity": "cp4-trusted-evaluator-v1",
        "resource_measurement_convention": CP4_MEASUREMENT_CONVENTION_ID,
        "final_acceptance_policy": "query_budget_only",
        "statistical_analysis_plan": stat_plan,
        "exclusion_rules": list(excl_rules),
        "retry_rules": retry_rules,
        "randomization_seeds": seeds,
        "max_live_runs": max_live_runs,
        "max_cumulative_charged_units": max_cumulative_charged_units,
        "source_bindings_sha256": src_hashes,
    }
    proto_sha = _sha256_json(body)
    return FrozenCampaignProtocol(
        protocol_id=protocol_id,
        protocol_version=protocol_version,
        created_at_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        dataset_id=manifest.dataset_id,
        dataset_version=manifest.dataset_version,
        dataset_sha256=manifest.dataset_sha256,
        dataset_split=dataset_split,
        selected_task_ids=selected,
        control_task_ids=controls,
        task_family_identities=families,
        model_identifier=model_identifier,
        model_digest=model_digest,
        provider_name=provider_name,
        provider_version=provider_version,
        generation_settings=gen_settings,
        context_limits=ctx_limits,
        prompt_version=prompt_ver,
        response_schema_version=schema_ver,
        repair_representation=repair_representation.value,
        search_strategy_versions=strategy_versions,
        tool_definitions=ALLOWED_TOOL_NAMES,
        candidate_budget=b.max_candidates,
        model_call_budget=b.max_model_calls,
        validation_retry_budget=b.max_validation_retries,
        correctness_run_budget=b.max_correctness_runs,
        workload_run_budget=b.max_workload_runs,
        diagnostic_budget=b.max_diagnostic_runs,
        tool_call_budget=b.max_tool_calls,
        total_charged_unit_budget=b.max_total_units,
        request_timeout_seconds=request_timeout_seconds,
        run_deadline_seconds=run_deadline_seconds,
        campaign_deadline_seconds=campaign_deadline_seconds,
        execution_image_identity=pol.container_image,
        trusted_evaluator_identity="cp4-trusted-evaluator-v1",
        resource_measurement_convention=CP4_MEASUREMENT_CONVENTION_ID,
        final_acceptance_policy="query_budget_only",
        statistical_analysis_plan=stat_plan,
        exclusion_rules=excl_rules,
        retry_rules=retry_rules,
        randomization_seeds=seeds,
        max_live_runs=max_live_runs,
        max_cumulative_charged_units=max_cumulative_charged_units,
        max_infra_retries_per_run=max_infra_retries_per_run,
        source_bindings_sha256=src_hashes,
        protocol_sha256=proto_sha,
    )


def verify_protocol_hash(protocol: FrozenCampaignProtocol) -> bool:
    """Recompute and verify ``protocol.protocol_sha256`` against its fields."""
    rebuilt = freeze_campaign_protocol(
        protocol_id=protocol.protocol_id,
        protocol_version=protocol.protocol_version,
        dataset_split=protocol.dataset_split,
        selected_task_ids=protocol.selected_task_ids,
        control_task_ids=protocol.control_task_ids,
        model_identifier=protocol.model_identifier,
        model_digest=protocol.model_digest,
        provider_name=protocol.provider_name,
        provider_version=protocol.provider_version,
        temperature=float(protocol.generation_settings["temperature"]),
        max_output_tokens=int(protocol.generation_settings["max_output_tokens"]),
        num_ctx=int(protocol.generation_settings["num_ctx"]),
        keep_alive=str(protocol.generation_settings["keep_alive"]),
        repair_representation=RepairRepresentation(protocol.repair_representation),
        budget=AgentBudget(
            max_candidates=protocol.candidate_budget,
            max_model_calls=protocol.model_call_budget,
            max_validation_retries=protocol.validation_retry_budget,
            max_correctness_runs=protocol.correctness_run_budget,
            max_workload_runs=protocol.workload_run_budget,
            max_diagnostic_runs=protocol.diagnostic_budget,
            max_tool_calls=protocol.tool_call_budget,
            max_total_units=protocol.total_charged_unit_budget,
            max_wall_clock_seconds=protocol.run_deadline_seconds,
        ),
        request_timeout_seconds=protocol.request_timeout_seconds,
        run_deadline_seconds=protocol.run_deadline_seconds,
        campaign_deadline_seconds=protocol.campaign_deadline_seconds,
        max_live_runs=protocol.max_live_runs,
        max_cumulative_charged_units=protocol.max_cumulative_charged_units,
        max_infra_retries_per_run=protocol.max_infra_retries_per_run,
        order_seed=int(protocol.randomization_seeds["order_seed"]),
        base_model_seed=int(protocol.randomization_seeds["base_model_seed"]),
        execution_policy=ExecutionPolicy(container_image=protocol.execution_image_identity),
    )
    return rebuilt.protocol_sha256 == protocol.protocol_sha256


def save_protocol(protocol: FrozenCampaignProtocol, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(serialize_value(protocol), indent=2) + "\n", encoding="utf-8")
    return path


def load_protocol(path: Path) -> FrozenCampaignProtocol:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return FrozenCampaignProtocol(
        protocol_id=str(raw["protocol_id"]),
        protocol_version=str(raw["protocol_version"]),
        created_at_utc=str(raw["created_at_utc"]),
        dataset_id=str(raw["dataset_id"]),
        dataset_version=str(raw["dataset_version"]),
        dataset_sha256=str(raw["dataset_sha256"]),
        dataset_split=str(raw["dataset_split"]),
        selected_task_ids=tuple(raw["selected_task_ids"]),
        control_task_ids=tuple(raw["control_task_ids"]),
        task_family_identities=dict(raw["task_family_identities"]),
        model_identifier=str(raw["model_identifier"]),
        model_digest=str(raw["model_digest"]),
        provider_name=str(raw["provider_name"]),
        provider_version=str(raw["provider_version"]),
        generation_settings=dict(raw["generation_settings"]),
        context_limits=dict(raw["context_limits"]),
        prompt_version=str(raw["prompt_version"]),
        response_schema_version=str(raw["response_schema_version"]),
        repair_representation=str(raw["repair_representation"]),
        search_strategy_versions=dict(raw["search_strategy_versions"]),
        tool_definitions=tuple(raw["tool_definitions"]),
        candidate_budget=int(raw["candidate_budget"]),
        model_call_budget=int(raw["model_call_budget"]),
        validation_retry_budget=int(raw["validation_retry_budget"]),
        correctness_run_budget=int(raw["correctness_run_budget"]),
        workload_run_budget=int(raw["workload_run_budget"]),
        diagnostic_budget=int(raw["diagnostic_budget"]),
        tool_call_budget=int(raw["tool_call_budget"]),
        total_charged_unit_budget=int(raw["total_charged_unit_budget"]),
        request_timeout_seconds=float(raw["request_timeout_seconds"]),
        run_deadline_seconds=float(raw["run_deadline_seconds"]),
        campaign_deadline_seconds=float(raw["campaign_deadline_seconds"]),
        execution_image_identity=str(raw["execution_image_identity"]),
        trusted_evaluator_identity=str(raw["trusted_evaluator_identity"]),
        resource_measurement_convention=str(raw["resource_measurement_convention"]),
        final_acceptance_policy=str(raw["final_acceptance_policy"]),
        statistical_analysis_plan=dict(raw["statistical_analysis_plan"]),
        exclusion_rules=tuple(raw["exclusion_rules"]),
        retry_rules=dict(raw["retry_rules"]),
        randomization_seeds=dict(raw["randomization_seeds"]),
        max_live_runs=int(raw["max_live_runs"]),
        max_cumulative_charged_units=int(raw["max_cumulative_charged_units"]),
        max_infra_retries_per_run=int(raw["max_infra_retries_per_run"]),
        source_bindings_sha256=dict(raw["source_bindings_sha256"]),
        protocol_sha256=str(raw["protocol_sha256"]),
    )


def build_campaign_plan(
    *,
    split: str = DatasetSplit.HELD_OUT.value,
    task_ids: tuple[str, ...] | None = None,
    seed: int = 202605,
    protocol_id: str = "cp5-campaign-plan",
) -> dict[str, Any]:
    """Generate a dry campaign execution schedule without launching any LLM calls."""
    protocol = freeze_campaign_protocol(
        protocol_id=protocol_id,
        dataset_split=split,
        selected_task_ids=task_ids,
        order_seed=seed,
    )
    schedule = build_matched_execution_schedule(protocol)
    return {
        "planning_only": True,
        "executed_runs": 0,
        "protocol_id": protocol.protocol_id,
        "protocol_sha256": protocol.protocol_sha256,
        "dataset_sha256": protocol.dataset_sha256,
        "split": split,
        "repair_task_ids": list(protocol.selected_task_ids),
        "control_task_ids": list(protocol.control_task_ids),
        "scheduled_runs_count": len(schedule),
        "max_live_runs": protocol.max_live_runs,
        "schedule": serialize_value(schedule),
    }
