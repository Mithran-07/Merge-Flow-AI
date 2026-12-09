"""Agent runs, live launch validation, candidate details, diffs, and lineage graphs."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from mergeflow.agents.models import StrategyName
from mergeflow.bench.registry import get_benchmark_task
from mergeflow.execution.models import RepairRepresentation
from mergeflow.studio.config import STUDIO_API_PREFIX, StudioConfig
from mergeflow.studio.errors import StudioError
from mergeflow.studio.jobs import StudioJobManager
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import (
    AgentRunSummary,
    CreateAgentRunRequest,
    JobState,
    ProvenanceCategory,
    RepositoryMode,
    RunLaunchResponse,
)
from mergeflow.studio.security import sanitize_payload
from mergeflow.studio.services.runtime_service import RuntimeService


class AgentService:
    """Enforces hardened execution preflight and exposes full candidate lineage and diffs."""

    def __init__(
        self,
        *,
        config: StudioConfig,
        persistence: StudioPersistence,
        job_manager: StudioJobManager,
        runtime_service: RuntimeService,
    ) -> None:
        self._cfg = config
        self._db = persistence
        self._jobs = job_manager
        self._runtime = runtime_service

    def list_runs(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        scenario_id: str | None = None,
        provenance: str | None = None,
        strategy_name: str | None = None,
    ) -> list[AgentRunSummary]:
        rows = self._db.list_agent_runs(
            limit=limit,
            offset=offset,
            scenario_id=scenario_id,
            provenance=provenance,
            strategy_name=strategy_name,
        )
        return [self._to_summary(r) for r in rows]

    @staticmethod
    def _to_summary(row: dict[str, Any]) -> AgentRunSummary:
        s = row.get("summary", {})
        return AgentRunSummary(
            run_id=row["run_id"],
            scenario_id=row["scenario_id"],
            strategy_name=row["strategy_name"],
            provider_name=row["provider_name"],
            model_id=row["model_id"],
            provenance=ProvenanceCategory(row["provenance"]),
            checkpoint=row["checkpoint"],
            protocol_version=row.get("protocol_version", ""),
            dataset_split=row.get("dataset_split"),
            repair_representation=row.get("repair_representation", ""),
            final_state=row["final_state"],
            outcome=row["outcome"],
            termination_reason=row.get("termination_reason", ""),
            verified_for_scope=bool(row.get("verified_for_scope", False)),
            is_mock_run=bool(row.get("is_mock_run", False)),
            is_control=bool(row.get("is_control", False)),
            created_utc=row["created_utc"],
            model_calls=int(s.get("model_calls", 0) or 0),
            tool_calls=int(s.get("tool_calls", 0) or 0),
            candidate_attempts=int(s.get("candidate_attempts", 0) or 0),
            charged_units=int(s.get("charged_units", 0) or 0),
            wall_clock_seconds=s.get("wall_clock_seconds"),
            measured_dev_cost=s.get("measured_dev_cost"),
            measured_final_cost=s.get("measured_final_cost"),
            receipt_id=s.get("receipt_id"),
            job_id=row.get("job_id"),
        )

    def launch_agent_run(self, req: CreateAgentRunRequest) -> RunLaunchResponse:
        # Enforce strict separation: arbitrary local repos cannot execute live repair jobs
        if req.repository_id:
            repo = self._db.get_repository(req.repository_id)
            if repo is None:
                raise StudioError(
                    code="REPOSITORY_NOT_FOUND",
                    message=f"Unknown repository: {req.repository_id}",
                    status_code=404,
                )
            if repo["mode"] != RepositoryMode.CONTROLLED_BENCHMARK.value:
                raise StudioError(
                    code="UNSUPPORTED_REPOSITORY_MODE",
                    message=(
                        "Arbitrary local repositories only support read-only CP2 static "
                        "analysis. Autonomous repair requires a controlled benchmark task."
                    ),
                    status_code=400,
                )

        task = get_benchmark_task(req.task_id)
        if task.execution_adapter == "unsupported_textual_conflict":
            raise StudioError(
                code="UNSUPPORTED_SCENARIO",
                message=(
                    f"Task {task.task_id} contains an unsupported Git textual merge conflict and "
                    "is excluded from clean-merge autonomous repair."
                ),
                status_code=400,
            )

        try:
            strategy = StrategyName(req.strategy_name)
        except ValueError as exc:
            raise StudioError(
                code="INVALID_STRATEGY",
                message=f"Unsupported strategy: {req.strategy_name!r}",
                status_code=400,
            ) from exc

        raw_rep = req.repair_representation.strip()
        if raw_rep == "ast-guided":
            raw_rep = RepairRepresentation.AST_GUIDED.value
        try:
            rep = RepairRepresentation(raw_rep)
        except ValueError as exc:
            raise StudioError(
                code="INVALID_REPAIR_REPRESENTATION",
                message=f"Unsupported repair_representation: {req.repair_representation!r}",
                status_code=400,
            ) from exc

        provider_name = req.provider_name.strip().lower()
        if provider_name not in {"ollama", "mock"}:
            raise StudioError(
                code="UNSUPPORTED_PROVIDER",
                message="Only local 'ollama' and test-double 'mock' providers are permitted.",
                status_code=400,
            )

        if provider_name == "ollama":
            readiness = self._runtime.get_readiness()
            if not readiness.ready_for_live_execution:
                raise StudioError(
                    code="EXECUTION_UNAVAILABLE",
                    message=(
                        "Live model execution blocked: "
                        + ("; ".join(readiness.blocker_reasons) or "Runtime prerequisites unready.")
                    ),
                    status_code=503,
                )
            models_resp = self._runtime.get_models()
            if req.model_id not in models_resp.installed_models:
                raise StudioError(
                    code="MODEL_NOT_INSTALLED",
                    message=(
                        f"Requested model {req.model_id!r} is not installed locally. "
                        "Automatic model downloads are disabled."
                    ),
                    status_code=400,
                )

        run_id = f"{task.task_id}_{strategy.value}_studio_{uuid.uuid4().hex[:8]}"
        run_dir = (self._cfg.resolved_data_dir() / "runs" / run_id).resolve()
        provenance = (
            ProvenanceCategory.MOCK_TEST_RUN.value
            if provider_name == "mock"
            else ProvenanceCategory.NEW_LIVE_MODEL_RUN.value
        )

        spec = {
            "run_id": run_id,
            "task_id": task.task_id,
            "dataset_split": task.dataset_split.value,
            "is_control": task.is_negative_control,
            "provider_name": provider_name,
            "model_id": req.model_id,
            "strategy_name": strategy.value,
            "repair_representation": rep.value,
            "max_candidates": req.max_candidates,
            "max_model_calls": req.max_model_calls,
            "max_correctness_runs": req.max_correctness_runs,
            "max_workload_runs": req.max_workload_runs,
            "max_diagnostic_runs": req.max_diagnostic_runs,
            "max_tool_calls": req.max_tool_calls,
            "max_total_units": req.max_total_units,
            "wall_clock_seconds": req.wall_clock_seconds,
            "seed": req.seed,
            "protocol_label": req.protocol_label,
            "run_dir": str(run_dir),
        }
        job = self._jobs.submit_job(
            job_type="agent_run",
            target_id=run_id,
            provenance=provenance,
            timeout_seconds=float(req.wall_clock_seconds) + 30.0,
            spec=spec,
        )
        root = self._cfg.resolved_workspace_root()
        rel_run_dir = (
            run_dir.relative_to(root).as_posix() if run_dir.is_relative_to(root) else str(run_dir)
        )
        from mergeflow.studio.persistence import utc_now_iso

        self._db.upsert_agent_run(
            {
                "run_id": run_id,
                "scenario_id": task.task_id,
                "strategy_name": strategy.value,
                "provider_name": provider_name,
                "model_id": req.model_id,
                "provenance": provenance,
                "checkpoint": "CP6",
                "protocol_version": req.protocol_label,
                "dataset_split": task.dataset_split.value,
                "repair_representation": rep.value,
                "final_state": "INITIALIZING",
                "outcome": "IN_PROGRESS",
                "termination_reason": "",
                "verified_for_scope": False,
                "is_mock_run": provider_name == "mock",
                "is_control": task.is_negative_control,
                "created_utc": utc_now_iso(),
                "run_dir": rel_run_dir,
                "summary": {
                    "budget": {
                        "max_candidates": req.max_candidates,
                        "max_model_calls": req.max_model_calls,
                        "max_total_units": req.max_total_units,
                        "wall_clock_seconds": req.wall_clock_seconds,
                    }
                },
                "job_id": job["job_id"],
            }
        )
        return RunLaunchResponse(
            job_id=job["job_id"],
            run_id=run_id,
            status=JobState(job["status"]),
            provenance=ProvenanceCategory(provenance),
            protocol_label=req.protocol_label,
            stream_url=f"{STUDIO_API_PREFIX}/agent-runs/{run_id}/events",
        )

    def _resolve_run_dir(self, run_row: dict[str, Any]) -> Path:
        root = self._cfg.resolved_workspace_root()
        rdir = Path(run_row["run_dir"])
        if not rdir.is_absolute():
            rdir = (root / rdir).resolve()
        return rdir

    def get_run_detail(self, run_id: str) -> dict[str, Any]:
        row = self._db.get_agent_run(run_id)
        if row is None:
            raise StudioError(
                code="RUN_NOT_FOUND", message=f"Unknown agent run: {run_id}", status_code=404
            )
        rdir = self._resolve_run_dir(row)
        root = self._cfg.resolved_workspace_root()
        manifest = self._load_json(rdir / "manifest.json", {})
        final_eval = self._load_json(rdir / "final_evaluation.json", {})
        recommendation = ""
        if (rdir / "recommendation.md").exists():
            recommendation = (rdir / "recommendation.md").read_text(
                encoding="utf-8", errors="replace"
            )
        job = self._db.get_job(row["job_id"]) if row.get("job_id") else None
        return sanitize_payload(
            {
                "run": self._to_summary(row).model_dump(),
                "job": job,
                "budget_consumption": manifest.get("budget_consumption", {}),
                "context_summary": manifest.get("context_summary", {}),
                "lineage_summary": manifest.get("lineage_summary", {}),
                "config": manifest.get("config", {}),
                "final_evaluation": final_eval.get("final_evaluation"),
                "structured_acceptance": final_eval.get("structured_acceptance"),
                "recommendation": final_eval.get("recommendation"),
                "recommendation_markdown": recommendation,
            },
            workspace_root=root,
        )

    def get_run_hypotheses(self, run_id: str) -> dict[str, Any]:
        row = self._db.get_agent_run(run_id)
        if row is None:
            raise StudioError(
                code="RUN_NOT_FOUND", message=f"Unknown agent run: {run_id}", status_code=404
            )
        rdir = self._resolve_run_dir(row)
        root = self._cfg.resolved_workspace_root()
        data = self._load_json(rdir / "hypotheses.json", {"run_id": run_id, "hypotheses": []})
        return sanitize_payload(data, workspace_root=root)

    def get_run_candidates(self, run_id: str) -> dict[str, Any]:
        row = self._db.get_agent_run(run_id)
        if row is None:
            raise StudioError(
                code="RUN_NOT_FOUND", message=f"Unknown agent run: {run_id}", status_code=404
            )
        rdir = self._resolve_run_dir(row)
        root = self._cfg.resolved_workspace_root()
        cands = self._load_json(rdir / "candidates.json", [])
        exps = self._load_json(rdir / "experiments.json", [])
        exp_by_id = {str(e.get("candidate_id")): e for e in exps if isinstance(e, dict)}
        enriched: list[dict[str, Any]] = []
        for idx, c in enumerate(cands if isinstance(cands, list) else []):
            cid = str(c.get("candidate_id"))
            exp = exp_by_id.get(cid, {})
            corr = exp.get("correctness") or {}
            wl = exp.get("workload") or {}
            elig = exp.get("eligibility") or {}
            meas = wl.get("measurement") or {}
            fin = exp.get("final_evaluation") or {}
            stage_status = self._classify_candidate_state(c, exp, fin)
            enriched.append(
                {
                    "attempt_index": idx + 1,
                    "candidate_id": cid,
                    "parent_candidate_id": c.get("lineage_parent_id")
                    or c.get("parent_identity")
                    or "XY",
                    "repair_action_mode": c.get("repair_action_mode", ""),
                    "repair_representation": c.get("repair_representation", ""),
                    "proposed_hypothesis": c.get("proposed_hypothesis", ""),
                    "mechanism_signature": c.get("mechanism_signature", ""),
                    "mechanism_tags": c.get("mechanism_tags", []),
                    "modified_files": c.get("modified_files", []),
                    "validation_passed": bool(c.get("validation_passed", False)),
                    "validation_errors": c.get("validation_errors", []),
                    "rejected_reason": exp.get("rejected_reason") or c.get("rejected_reason") or "",
                    "diversity_status": exp.get("diversity_status")
                    or c.get("diversity_status")
                    or "",
                    "correctness_passed": corr.get("all_required_passed") if corr else None,
                    "workload_valid": wl.get("valid") if wl else None,
                    "query_cost": meas.get("primary_cost") if meas else None,
                    "dev_eligible": elig.get("eligible") if elig else None,
                    "selected_for_final": bool(c.get("selected_for_final", False)),
                    "final_outcome": fin.get("outcome") if fin else None,
                    "stage_status": stage_status,
                    "ast_edits": c.get("ast_edits", []),
                    "structured_edits": c.get("structured_edits", []),
                    "patch_hash": c.get("patch_hash", ""),
                    "content_hash": c.get("content_hash", ""),
                    "performance_feedback": exp.get("performance_feedback"),
                }
            )
        return sanitize_payload({"run_id": run_id, "candidates": enriched}, workspace_root=root)

    @staticmethod
    def _classify_candidate_state(
        cand: dict[str, Any], exp: dict[str, Any], fin: dict[str, Any]
    ) -> str:
        rej = str(exp.get("rejected_reason") or cand.get("rejected_reason") or "")
        if fin and fin.get("outcome") == "VERIFIED_FOR_SCOPE":
            return "VERIFIED_FOR_SCOPE"
        if fin and fin.get("executed"):
            return "FINAL_REJECTED"
        if "duplicate" in rej:
            return "DUPLICATE"
        if not cand.get("validation_passed", False):
            return "INVALID_EDIT"
        elig = exp.get("eligibility") or {}
        if elig.get("eligible"):
            return "DEVELOPMENT_ELIGIBLE"
        corr = exp.get("correctness") or {}
        if corr.get("all_required_passed"):
            return "CORRECT_OVER_BUDGET"
        if corr:
            return "EXECUTED_INCORRECT"
        return "PROPOSED_NOT_APPLIED"

    def get_candidate_detail(self, run_id: str, candidate_id: str) -> dict[str, Any]:
        payload = self.get_run_candidates(run_id)
        for c in payload["candidates"]:
            if c["candidate_id"] == candidate_id:
                return c
        raise StudioError(
            code="CANDIDATE_NOT_FOUND",
            message=f"Candidate {candidate_id!r} not found in run {run_id!r}.",
            status_code=404,
        )

    def get_candidate_diff(self, run_id: str, candidate_id: str) -> dict[str, Any]:
        row = self._db.get_agent_run(run_id)
        if row is None:
            raise StudioError(
                code="RUN_NOT_FOUND", message=f"Unknown agent run: {run_id}", status_code=404
            )
        rdir = self._resolve_run_dir(row)
        root = self._cfg.resolved_workspace_root()
        cands = self._load_json(rdir / "candidates.json", [])
        for c in cands if isinstance(cands, list) else []:
            if str(c.get("candidate_id")) == candidate_id:
                return sanitize_payload(
                    {
                        "run_id": run_id,
                        "candidate_id": candidate_id,
                        "validation_passed": bool(c.get("validation_passed", False)),
                        "validation_errors": c.get("validation_errors", []),
                        "rejected_reason": c.get("rejected_reason", ""),
                        "patch_hash": c.get("patch_hash", ""),
                        "content_hash": c.get("content_hash", ""),
                        "modified_files": c.get("modified_files", []),
                        "patch_diff": c.get("patch_diff", ""),
                        "incremental_diff": c.get("incremental_diff", ""),
                        "ast_edits": c.get("ast_edits", []),
                        "structured_edits": c.get("structured_edits", []),
                    },
                    workspace_root=root,
                )
        raise StudioError(
            code="CANDIDATE_NOT_FOUND",
            message=f"Candidate {candidate_id!r} not found in run {run_id!r}.",
            status_code=404,
        )

    def get_run_lineage(self, run_id: str) -> dict[str, Any]:
        cand_payload = self.get_run_candidates(run_id)
        nodes: list[dict[str, Any]] = [
            {
                "id": "XY",
                "label": "Merged Revision (XY)",
                "node_type": "ROOT_XY",
                "status": "BASELINE",
            }
        ]
        edges: list[dict[str, Any]] = []
        known_ids = {"XY"}
        for c in cand_payload["candidates"]:
            cid = str(c["candidate_id"])
            known_ids.add(cid)
            nodes.append(
                {
                    "id": cid,
                    "label": f"{cid} ({c['stage_status']})",
                    "node_type": "CANDIDATE",
                    "status": c["stage_status"],
                    "mode": c["repair_action_mode"],
                    "query_cost": c["query_cost"],
                    "selected_for_final": c["selected_for_final"],
                }
            )
        for c in cand_payload["candidates"]:
            cid = str(c["candidate_id"])
            pid = str(c.get("parent_candidate_id") or "XY")
            if pid not in known_ids:
                pid = "XY"
            edges.append(
                {
                    "id": f"e-{pid}-{cid}",
                    "source": pid,
                    "target": cid,
                    "label": c.get("repair_action_mode") or "proposal",
                }
            )
        return {
            "run_id": run_id,
            "nodes": nodes,
            "edges": edges,
            "candidates": cand_payload["candidates"],
        }

    @staticmethod
    def _load_json(path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError:
            return default
