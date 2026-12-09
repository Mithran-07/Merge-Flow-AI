"""MergeFlow-Bench dataset, split validation, statistics, and campaign planning service."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from mergeflow.bench.models import DatasetSplit
from mergeflow.bench.protocol import freeze_campaign_protocol
from mergeflow.bench.registry import get_benchmark_task, inspect_public_task, list_benchmark_tasks
from mergeflow.bench.scheduler import build_matched_execution_schedule
from mergeflow.studio.config import StudioConfig
from mergeflow.studio.errors import StudioError
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import CreateCampaignPlanRequest
from mergeflow.studio.security import sanitize_payload


class BenchmarkService:
    """Serves sanitized MergeFlow-Bench data, strategy matrices, stats, and dry-run plans."""

    def __init__(self, *, config: StudioConfig, persistence: StudioPersistence) -> None:
        self._cfg = config
        self._db = persistence

    def _root(self) -> Path:
        return self._cfg.resolved_workspace_root()

    @staticmethod
    def _load_json(path: Path, default: Any = None) -> Any:
        if not path.exists():
            return {} if default is None else default
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))

    def get_dataset_overview(self) -> dict[str, Any]:
        root = self._root()
        manifest = self._load_json(
            root / "benchmarks" / "mergeflow_bench" / "dataset_manifest.json", {}
        )
        split_val = self._load_json(
            root / "checkpoints" / "CP5" / "results" / "split_validation.json", {}
        )
        ds_val = self._load_json(
            root / "checkpoints" / "CP5" / "results" / "dataset_validation.json", {}
        )
        fam_sum = self._load_json(
            root / "checkpoints" / "CP5" / "results" / "task_family_summary.json", {}
        )
        return sanitize_payload(
            {
                "dataset_id": manifest.get("dataset_id", "mergeflow-bench"),
                "dataset_version": manifest.get("dataset_version", "mergeflow-bench-v1.0.0"),
                "dataset_sha256": manifest.get("dataset_sha256", ""),
                "release_scope": manifest.get(
                    "release_scope", "reduced_scope_18_task_controlled_benchmark"
                ),
                "target_size_note": manifest.get("target_size_note", ""),
                "total_tasks": manifest.get("total_tasks", len(list_benchmark_tasks())),
                "family_count": manifest.get("family_count", 18),
                "split_counts": manifest.get("split_counts", split_val.get("split_counts", {})),
                "zero_family_overlap": split_val.get("zero_family_overlap", True),
                "honest_blindness_note": split_val.get("honest_blindness_note", ""),
                "validation_status_counts": ds_val.get("status_counts", {}),
                "eligible_primary_repair_count": ds_val.get("eligible_primary_repair_count", 13),
                "validated_control_count": ds_val.get("validated_control_count", 4),
                "unsupported_count": ds_val.get("unsupported_count", 1),
                "zero_counter_drift_all": ds_val.get("zero_counter_drift_all", True),
                "protected_exclusion_all_clean": ds_val.get("protected_exclusion_all_clean", True),
                "families": fam_sum.get("families", {}),
            },
            workspace_root=root,
        )

    def list_tasks(
        self,
        *,
        split: str | None = None,
        family: str | None = None,
        validation_status: str | None = None,
        classification: str | None = None,
    ) -> list[dict[str, Any]]:
        root = self._root()
        ds_val = self._load_json(
            root / "checkpoints" / "CP5" / "results" / "dataset_validation.json", {}
        )
        val_by_id = {r["task_id"]: r for r in ds_val.get("reports", [])}

        items: list[dict[str, Any]] = []
        for spec in list_benchmark_tasks(split=split):
            pub = inspect_public_task(spec.task_id)
            vr = val_by_id.get(spec.task_id, {})
            vstatus = str(
                vr.get("status")
                or (
                    "UNSUPPORTED"
                    if spec.execution_adapter == "unsupported_textual_conflict"
                    else "VALIDATED"
                )
            )
            if family and spec.task_family != family:
                continue
            if validation_status and vstatus != validation_status:
                continue
            if classification and spec.scenario_classification.value != classification:
                continue
            items.append(
                {
                    **pub,
                    "validation_status": vstatus,
                    "eligible_for_primary_benchmark": bool(
                        vr.get("eligible_for_primary_benchmark", spec.is_repair_eligible)
                    ),
                    "exclusion_reason": vr.get("exclusion_reason", ""),
                    "max_counter_drift": vr.get("max_counter_drift"),
                    "reference_verified": vr.get("reference_verified"),
                }
            )
        return sanitize_payload(items, workspace_root=root)

    def get_task_detail(self, task_id: str) -> dict[str, Any]:
        root = self._root()
        try:
            spec = get_benchmark_task(task_id)
        except Exception as exc:
            raise StudioError(
                code="TASK_NOT_FOUND", message=f"Unknown benchmark task: {task_id}", status_code=404
            ) from exc
        pub = inspect_public_task(spec.task_id)
        ds_val = self._load_json(
            root / "checkpoints" / "CP5" / "results" / "dataset_validation.json", {}
        )
        val_report = next(
            (r for r in ds_val.get("reports", []) if r.get("task_id") == spec.task_id), None
        )
        runs = [
            {
                "run_id": r["run_id"],
                "strategy_name": r["strategy_name"],
                "provenance": r["provenance"],
                "checkpoint": r["checkpoint"],
                "protocol_version": r["protocol_version"],
                "final_state": r["final_state"],
                "outcome": r["outcome"],
                "verified_for_scope": r["verified_for_scope"],
            }
            for r in self._db.list_agent_runs(scenario_id=spec.task_id, limit=50)
        ]
        return sanitize_payload(
            {
                "task": pub,
                "validation": val_report,
                "runs": runs,
                "protected_boundary_note": (
                    "Protected final assertions, hidden final query limits, and reference patches "
                    "are strictly excluded from public task inspections."
                ),
            },
            workspace_root=root,
        )

    def list_campaigns(self) -> list[dict[str, Any]]:
        return self._db.list_campaigns()

    def get_campaign_detail(self, campaign_id: str) -> dict[str, Any]:
        row = self._db.get_campaign(campaign_id)
        if row is None:
            raise StudioError(
                code="CAMPAIGN_NOT_FOUND",
                message=f"Unknown campaign: {campaign_id}",
                status_code=404,
            )
        root = self._root()
        cs = self._load_json(root / "checkpoints" / "CP5" / "results" / "campaign_status.json", {})
        return sanitize_payload({"campaign": row, "status": cs}, workspace_root=root)

    def get_campaign_results(self, campaign_id: str) -> dict[str, Any]:
        row = self._db.get_campaign(campaign_id)
        if row is None:
            raise StudioError(
                code="CAMPAIGN_NOT_FOUND",
                message=f"Unknown campaign: {campaign_id}",
                status_code=404,
            )
        root = self._root()
        res_dir = root / "checkpoints" / "CP5" / "results"
        cs = self._load_json(res_dir / "campaign_status.json", {})
        strat = self._load_json(res_dir / "strategy_results.json", {})
        fail = self._load_json(res_dir / "failure_analysis.json", {})
        cal = self._load_json(res_dir / "calibration_results.json", {})
        dev = self._load_json(res_dir / "development_results.json", {})

        csv_rows: list[dict[str, str]] = []
        csv_path = res_dir / "summary.csv"
        if csv_path.exists():
            with csv_path.open(encoding="utf-8") as fh:
                csv_rows = list(csv.DictReader(fh))

        # Build explicit task-by-strategy held-out matrix
        held_out_tasks = sorted(
            {r.get("task_id") for r in cs.get("runs", []) if not r.get("is_control")}
        )
        arms = ["diff-sequential", "diff-joint", "graph-sequential", "graph-joint"]
        matrix: list[dict[str, Any]] = []
        run_lookup = {(r.get("task_id"), r.get("strategy_name")): r for r in cs.get("runs", [])}
        for tid in held_out_tasks:
            cells: dict[str, Any] = {}
            for arm in arms:
                match = run_lookup.get((tid, arm))
                if match:
                    cells[arm] = {
                        "run_id": match.get("run_id"),
                        "status": match.get("status"),
                        "outcome": match.get("run_outcome"),
                        "verified": bool(match.get("verified_for_scope", False)),
                        "dev_correctness": bool(match.get("dev_correctness_passed", False)),
                        "applicable_proposals": match.get("applicable_proposals", 0),
                        "total_proposals": match.get("total_proposals", 0),
                        "wall_clock_seconds": match.get("wall_clock_seconds"),
                        "earliest_failure": (match.get("failure_categories") or [""])[0],
                    }
                else:
                    cells[arm] = {"status": "MISSING", "outcome": "MISSING", "verified": False}
            matrix.append({"task_id": tid, "cells": cells})

        # Add MF-016, MF-017 controls and MF-018 unsupported explicitly
        controls = [r for r in cs.get("runs", []) if r.get("is_control")]
        return sanitize_payload(
            {
                "campaign_id": campaign_id,
                "protocol_id": cs.get("protocol_id"),
                "protocol_sha256": cs.get("protocol_sha256"),
                "dataset_sha256": cs.get("dataset_sha256"),
                "scheduled_total": cs.get("scheduled_total", 26),
                "completed_valid_total": cs.get("completed_valid_total", 26),
                "strategies": strat.get("strategies", {}),
                "control_accuracy": strat.get("control_accuracy"),
                "controls": controls,
                "unsupported_tasks": [
                    {
                        "task_id": "MF-018",
                        "status": "UNSUPPORTED",
                        "reason": "genuine_git_textual_merge_conflict:app/config_calc.py",
                    }
                ],
                "matrix": matrix,
                "failure_analysis": fail,
                "calibration_summary": cal,
                "development_summary": dev,
                "summary_rows": csv_rows,
            },
            workspace_root=root,
        )

    def get_campaign_statistics(self, campaign_id: str) -> dict[str, Any]:
        row = self._db.get_campaign(campaign_id)
        if row is None:
            raise StudioError(
                code="CAMPAIGN_NOT_FOUND",
                message=f"Unknown campaign: {campaign_id}",
                status_code=404,
            )
        root = self._root()
        res_dir = root / "checkpoints" / "CP5" / "results"
        return sanitize_payload(
            {
                "campaign_id": campaign_id,
                "statistical_analysis": self._load_json(res_dir / "statistical_analysis.json", {}),
                "paired_comparisons": self._load_json(res_dir / "paired_comparisons.json", {}),
                "factorial_analysis": self._load_json(res_dir / "factorial_analysis.json", {}),
                "resource_efficiency": self._load_json(res_dir / "resource_efficiency.json", {}),
                "hypothesis_verdicts": {
                    "HYP-A": "NO_DEMONSTRATED_ADVANTAGE",
                    "HYP-B": "NO_DEMONSTRATED_ADVANTAGE",
                    "HYP-C": "NO_DEMONSTRATED_ADVANTAGE",
                },
                "zero_floor_disclaimer": (
                    "All 4 strategies achieved 0/6 verified repairs over the 6 complete held-out "
                    "blocks; a [0, 0] bootstrap CI and undefined McNemar p-value reflect a zero "
                    "floor effect under 7B local inference, NOT proof of strategy equivalence."
                ),
            },
            workspace_root=root,
        )

    def plan_campaign(self, req: CreateCampaignPlanRequest) -> dict[str, Any]:
        valid_ids: list[str] = []
        excluded: list[dict[str, str]] = []
        for tid in req.task_ids:
            try:
                spec = get_benchmark_task(tid)
            except Exception as exc:
                raise StudioError(
                    code="TASK_NOT_FOUND", message=f"Unknown task {tid!r}", status_code=404
                ) from exc
            if spec.execution_adapter == "unsupported_textual_conflict":
                excluded.append({"task_id": tid, "reason": "UNSUPPORTED_TEXTUAL_CONFLICT"})
            else:
                valid_ids.append(spec.task_id)

        try:
            split_enum = DatasetSplit(req.split)
        except ValueError as exc:
            raise StudioError(
                code="INVALID_SPLIT", message=f"Invalid split {req.split!r}", status_code=400
            ) from exc

        proto = freeze_campaign_protocol(
            protocol_id=req.protocol_id,
            dataset_split=split_enum.value,
            selected_task_ids=tuple(valid_ids),
            control_task_ids=(),
            model_identifier=req.model_id,
            base_model_seed=req.seed,
            order_seed=req.seed,
        )
        schedule = build_matched_execution_schedule(proto)
        # Filter down to requested strategies if subset chosen
        strat_set = set(req.strategies)
        filtered = [
            {
                "run_id": r.run_id,
                "task_id": r.task_id,
                "task_family": r.task_family,
                "strategy_name": r.strategy_name,
                "run_seed": r.run_seed,
                "status": "PLANNED_ONLY",
            }
            for r in schedule
            if r.strategy_name in strat_set
        ]
        est_minutes_low = round(len(filtered) * 3.0, 1)
        est_minutes_high = round(len(filtered) * 6.5, 1)
        return {
            "planning_only": True,
            "executed_runs": 0,
            "protocol_id": req.protocol_id,
            "protocol_sha256": proto.protocol_sha256,
            "split": split_enum.value,
            "planned_runs_count": len(filtered),
            "excluded_tasks": excluded,
            "estimated_wall_clock_minutes": [est_minutes_low, est_minutes_high],
            "note": (
                "Planning-only schedule. Executing new runs against held-out tasks would "
                "constitute exploratory subsequent evidence and must never overwrite "
                "untouched CP5 cp5-held-out-v1."
            ),
            "schedule": filtered,
        }

    def request_campaign_execution(self, req: CreateCampaignPlanRequest) -> dict[str, Any]:
        if not req.confirm_execution:
            raise StudioError(
                code="CONFIRMATION_REQUIRED",
                message=(
                    "Campaign execution requires explicit confirmation (confirm_execution=true). "
                    "Use POST /api/v1/benchmarks/plans for dry-run planning."
                ),
                status_code=400,
            )
        raise StudioError(
            code="FULL_CAMPAIGN_DISABLED_IN_CP6",
            message=(
                "Multi-run benchmark campaign sweeps are disabled in CP6 single-developer Studio "
                "to preserve frozen CP5 held-out evidence; use Agent Control Center for bounded "
                "single-task execution."
            ),
            status_code=403,
        )
