"""Stronger CP3 experiment provenance manifest binding all code, specs, and configs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from mergeflow.agents.models import AgentConfiguration
from mergeflow.agents.prompts import (
    AST_GUIDED_REPAIR_SCHEMA,
    CONTROLLER_ACTION_SCHEMA,
    CP5_PROMPT_VERSION,
    CP5_SCHEMA_VERSION,
    INVESTIGATION_RESPONSE_SCHEMA,
    PROMPT_VERSION,
    REPAIR_RESPONSE_SCHEMA,
    RESPONSE_SCHEMA_VERSION,
    STRUCTURED_EDIT_REPAIR_SCHEMA,
)
from mergeflow.agents.tools import ALLOWED_TOOL_NAMES
from mergeflow.execution.models import (
    ExecutionPolicy,
    ProtectedFinalEvaluationSpec,
    RepairRepresentation,
    SanitizedTaskExport,
)
from mergeflow.execution.phase_specs import render_phase_spec_source
from mergeflow.models import serialize_value

EXPERIMENT_PROTOCOL_VERSION = "cp5-v1.0.0"

_PACKAGE_ROOT = Path(__file__).resolve().parents[1]


def _sha256_json(payload: Any) -> str:
    canonical = json.dumps(serialize_value(payload), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hash_package_files(rel_paths: tuple[str, ...]) -> dict[str, str]:
    digests: dict[str, str] = {}
    for rel in rel_paths:
        p = _PACKAGE_ROOT / rel
        if p.is_file():
            digests[f"src/mergeflow/{rel}"] = hashlib.sha256(p.read_bytes()).hexdigest()
    return digests


def build_cp3_experiment_manifest(
    *,
    task: SanitizedTaskExport,
    final_spec: ProtectedFinalEvaluationSpec,
    config: AgentConfiguration,
    execution_policy: ExecutionPolicy,
    provider_capabilities: dict[str, Any],
) -> dict[str, Any]:
    """Construct complete SHA-256 experiment provenance across all 15 CP3 categories.

    Protected final evaluation contents remain isolated under
    ``protected_final_manifest`` and are stripped by
    ``build_model_visible_manifest_summary`` before any model-visible exposure.
    """
    dev_phase_hash = hashlib.sha256(
        render_phase_spec_source("dev_correctness").encode("utf-8")
    ).hexdigest()
    final_phase_hash = hashlib.sha256(
        render_phase_spec_source("final_correctness").encode("utf-8")
    ).hexdigest()

    controller_hashes = _hash_package_files(
        (
            "agents/models.py",
            "agents/controller.py",
            "agents/investigator.py",
            "agents/reconciler.py",
            "agents/memory.py",
            "agents/budgets.py",
            "agents/context_manager.py",
            "agents/diversity.py",
            "agents/performance_feedback.py",
            "agents/repair_planner.py",
        )
    )
    policy_hashes = _hash_package_files(
        (
            "agents/strategies.py",
            "search/base.py",
            "search/baselines.py",
            "search/joint.py",
        )
    )
    instrumentation_hashes = _hash_package_files(
        (
            "evaluation/query_counter.py",
            "execution/worker.py",
            "execution/protocol.py",
            "execution/resource_broker.py",
            "execution/candidate_worker.py",
        )
    )
    execution_hashes = _hash_package_files(
        (
            "execution/models.py",
            "execution/policy.py",
            "execution/patch_validator.py",
            "execution/source_anchors.py",
            "execution/ast_edits.py",
            "execution/structured_edits.py",
            "execution/workspace.py",
            "execution/container_runner.py",
            "execution/trusted_evaluator.py",
            "execution/integrity.py",
            "execution/runner.py",
            "verification/models.py",
            "verification/acceptance.py",
            "verification/receipts.py",
            "verification/independent_grader.py",
            "performance/models.py",
            "performance/workload.py",
            "performance/statistics.py",
            "performance/benchmark.py",
            "performance/comparison.py",
        )
    )
    prompt_hashes = _hash_package_files(("agents/prompts.py",))
    tool_hashes = _hash_package_files(("agents/tools.py",))

    public_components = {
        "protocol_version": EXPERIMENT_PROTOCOL_VERSION,
        "scenario_id": task.scenario_id,
        "scenario_source_sha256": _sha256_json(
            {
                "base_files": dict(task.base_files),
                "branch_x_files": dict(task.branch_x_files),
                "branch_y_files": dict(task.branch_y_files),
                "combined_files": dict(task.combined_files),
            }
        ),
        "immutable_revision_identities": dict(task.revisions),
        "development_correctness_specs": {
            "checks": serialize_value(task.dev_checks),
            "required_combined_checks": list(task.required_combined_checks),
            "dev_harness_source_sha256": dev_phase_hash,
        },
        "development_workloads": {
            "workload_id": task.dev_workload_id,
            "metric_type": task.dev_workload_metric.value,
            "description": task.dev_workload_description,
            "dev_harness_source_sha256": dev_phase_hash,
        },
        "budgets": {
            "dev_query_budget": task.dev_query_budget,
            "agent_budget": serialize_value(config.budget),
        },
        "instrumentation_implementation": instrumentation_hashes,
        "agent_controller_implementation": controller_hashes,
        "search_policies": policy_hashes,
        "model_prompts": {
            "prompt_version": (
                CP5_PROMPT_VERSION
                if config.repair_representation == RepairRepresentation.AST_GUIDED
                else PROMPT_VERSION
            ),
            "source_hashes": prompt_hashes,
        },
        "model_configuration": {
            "provider_name": config.provider_name,
            "model_id": config.model_id,
            "is_mock_provider": config.is_mock_provider,
            "temperature": config.temperature,
            "max_output_tokens": config.max_output_tokens,
            "request_timeout_seconds": config.request_timeout_seconds,
            "seed": config.seed,
            "strategy_name": config.strategy_name.value,
            "repair_representation": config.repair_representation.value,
            "num_ctx": config.num_ctx,
            "keep_alive": config.keep_alive,
        },
        "tool_schemas": {
            "response_schema_version": (
                CP5_SCHEMA_VERSION
                if config.repair_representation == RepairRepresentation.AST_GUIDED
                else RESPONSE_SCHEMA_VERSION
            ),
            "allowed_tools": list(ALLOWED_TOOL_NAMES),
            "response_schemas_sha256": _sha256_json(
                {
                    "investigation": INVESTIGATION_RESPONSE_SCHEMA,
                    "repair": REPAIR_RESPONSE_SCHEMA,
                    "structured_edit_repair": STRUCTURED_EDIT_REPAIR_SCHEMA,
                    "ast_guided_repair": AST_GUIDED_REPAIR_SCHEMA,
                    "controller_action": CONTROLLER_ACTION_SCHEMA,
                }
            ),
            "source_hashes": tool_hashes,
        },
        "execution_configuration": {
            "execution_backend": config.execution_backend.value,
            "policy": serialize_value(execution_policy),
            "source_hashes": execution_hashes,
        },
        "model_provider_identity": {
            "provider_capabilities_sha256": _sha256_json(provider_capabilities),
            "provider_name": provider_capabilities.get("provider_name"),
            "version": provider_capabilities.get("version"),
            "recommended_model": provider_capabilities.get("recommended_model"),
        },
    }

    protected_final_manifest = {
        "final_correctness_specs_sha256": _sha256_json(
            {
                "scenario_id": final_spec.scenario_id,
                "final_check_ids": list(final_spec.final_check_ids),
                "final_harness_source_sha256": final_phase_hash,
            }
        ),
        "final_workload_specs_sha256": _sha256_json(
            {
                "workload_id": final_spec.final_workload_id,
                "metric_type": final_spec.final_workload_metric.value,
                "final_query_budget": final_spec.final_query_budget,
                "final_harness_source_sha256": final_phase_hash,
            }
        ),
        "final_query_budget": final_spec.final_query_budget,
        "final_check_ids": list(final_spec.final_check_ids),
        "final_workload_id": final_spec.final_workload_id,
        "cp4_trusted_evaluator_sources_sha256": _sha256_json(
            _hash_package_files(
                (
                    "execution/trusted_evaluator.py",
                    "verification/independent_grader.py",
                    "verification/acceptance.py",
                    "verification/receipts.py",
                )
            )
        ),
    }

    manifest: dict[str, Any] = {
        **public_components,
        "protected_final_manifest": protected_final_manifest,
        "provenance_disclaimer": (
            "SHA-256 digests establish artifact identity and support reproducibility audits; "
            "hashing alone does not provide OS isolation or prevent information leakage."
        ),
    }
    manifest["experiment_manifest_sha256"] = _sha256_json(manifest)
    return manifest


def build_model_visible_manifest_summary(full_manifest: dict[str, Any]) -> dict[str, Any]:
    """Strip protected final evaluation details before exposing manifest metadata."""
    return {k: v for k, v in full_manifest.items() if k != "protected_final_manifest"}
