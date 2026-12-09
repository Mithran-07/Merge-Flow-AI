"""Change Intelligence explorer service (graphs, interactions, changes, safe source viewer)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from mergeflow.agents.reporting import build_sanitized_task_export
from mergeflow.execution.source_anchors import build_source_anchor_table
from mergeflow.studio.config import StudioConfig
from mergeflow.studio.errors import StudioError
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import RepositoryMode
from mergeflow.studio.security import sanitize_payload, validate_safe_repo_relative_path


class IntelligenceService:
    """Serves Change-Impact graphs, interactions, diffs, and escaped-safe source files."""

    def __init__(self, *, config: StudioConfig, persistence: StudioPersistence) -> None:
        self._cfg = config
        self._db = persistence

    def list_analyses(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        return self._db.list_analyses(limit=limit, offset=offset)

    def get_analysis(self, analysis_id: str) -> dict[str, Any]:
        row = self._db.get_analysis(analysis_id)
        if row is None:
            raise StudioError(
                code="ANALYSIS_NOT_FOUND",
                message=f"Unknown analysis: {analysis_id}",
                status_code=404,
            )
        return row

    def _bundle_dir_and_files(self, analysis: dict[str, Any]) -> tuple[Path | None, dict[str, Any]]:
        root = self._cfg.resolved_workspace_root()
        bundle_rel = str(analysis.get("summary", {}).get("bundle_dir", ""))
        if bundle_rel:
            bdir = (root / bundle_rel).resolve()
            if bdir.exists():
                return bdir, {}
        payload_path = analysis.get("payload_path")
        if payload_path:
            p = (root / str(payload_path)).resolve()
            if p.exists():
                return p.parent, {"graph_file": p}
        return None, {}

    def get_graph(self, analysis_id: str) -> dict[str, Any]:
        row = self.get_analysis(analysis_id)
        root = self._cfg.resolved_workspace_root()
        if row["checkpoint"] == "CP2" and row.get("scenario_id"):
            gf = root / "checkpoints" / "CP2" / "graphs" / f"{row['scenario_id']}.json"
            if gf.exists():
                return sanitize_payload(json.loads(gf.read_text()), workspace_root=root)
        bundle_dir, extra = self._bundle_dir_and_files(row)
        gf = extra.get("graph_file") or (bundle_dir / "graph.json" if bundle_dir else None)
        if gf is not None and Path(gf).exists():
            return sanitize_payload(json.loads(Path(gf).read_text()), workspace_root=root)
        return {
            "schema_version": "cp2-change-impact-graph-v1",
            "summary": row.get("summary", {}),
            "nodes": [],
            "edges": [],
        }

    def get_interactions(self, analysis_id: str) -> dict[str, Any]:
        row = self.get_analysis(analysis_id)
        root = self._cfg.resolved_workspace_root()
        bundle_dir, _ = self._bundle_dir_and_files(row)
        if bundle_dir and (bundle_dir / "report.json").exists():
            rpt = json.loads((bundle_dir / "report.json").read_text())
            return sanitize_payload(
                {
                    "analysis_id": analysis_id,
                    "priority_label": "heuristic_priority_score (non-probabilistic)",
                    "interactions": rpt.get("interactions", []),
                    "hypotheses": rpt.get("hypotheses", []),
                    "diagnostics": rpt.get("diagnostics", []),
                },
                workspace_root=root,
            )
        if row.get("scenario_id"):
            cf = root / "checkpoints" / "CP2" / "contexts" / f"{row['scenario_id']}.json"
            if cf.exists():
                ctx = json.loads(cf.read_text())
                return sanitize_payload(
                    {
                        "analysis_id": analysis_id,
                        "priority_label": "heuristic_priority_score (non-probabilistic)",
                        "interactions": ctx.get("interactions", []),
                        "hypotheses": [],
                        "diagnostics": ctx.get("diagnostics", []),
                    },
                    workspace_root=root,
                )
        return {
            "analysis_id": analysis_id,
            "priority_label": "heuristic_priority_score (non-probabilistic)",
            "interactions": [],
            "hypotheses": [],
            "diagnostics": [],
        }

    def get_changes(self, analysis_id: str) -> dict[str, Any]:
        row = self.get_analysis(analysis_id)
        root = self._cfg.resolved_workspace_root()
        bundle_dir, _ = self._bundle_dir_and_files(row)
        if bundle_dir and (bundle_dir / "context.json").exists():
            ctx = json.loads((bundle_dir / "context.json").read_text())
            return sanitize_payload(
                {
                    "analysis_id": analysis_id,
                    "revisions": ctx.get("revisions", row.get("revisions", {})),
                    "changed_files": ctx.get("changed_files", []),
                    "selected_symbols": ctx.get("selected_symbols", []),
                    "truncated": ctx.get("truncated", False),
                    "truncation_summary": ctx.get("truncation_summary", {}),
                },
                workspace_root=root,
            )
        if row.get("scenario_id"):
            cf = root / "checkpoints" / "CP2" / "contexts" / f"{row['scenario_id']}.json"
            if cf.exists():
                ctx = json.loads(cf.read_text())
                return sanitize_payload(
                    {
                        "analysis_id": analysis_id,
                        "revisions": ctx.get("revisions", {}),
                        "changed_files": ctx.get("changed_files", []),
                        "selected_symbols": ctx.get("selected_symbols", []),
                        "truncated": ctx.get("truncated", False),
                        "truncation_summary": ctx.get("truncation_summary", {}),
                    },
                    workspace_root=root,
                )
        return {
            "analysis_id": analysis_id,
            "revisions": row.get("revisions", {}),
            "changed_files": [],
            "selected_symbols": [],
        }

    def get_source(
        self,
        analysis_id: str,
        *,
        rel_path: str | None = None,
        revision: str = "XY",
    ) -> dict[str, Any]:
        row = self.get_analysis(analysis_id)
        repo = self._db.get_repository(row["repository_id"])
        rev_key = revision.upper()

        if (
            repo
            and repo["mode"] == RepositoryMode.CONTROLLED_BENCHMARK.value
            and repo.get("task_id")
        ):
            task_id = str(repo["task_id"])
            task, _ = build_sanitized_task_export(task_id)
            rev_map = {
                "B": task.base_files,
                "X": task.branch_x_files,
                "Y": task.branch_y_files,
                "XY": task.combined_files,
            }
            files_map = rev_map.get(rev_key, task.combined_files)
            if not files_map:
                files_map = task.combined_files or task.branch_x_files or task.base_files
            try:
                target_path = (
                    validate_safe_repo_relative_path(rel_path)
                    if rel_path
                    else (
                        task.allowed_patch_paths[0]
                        if task.allowed_patch_paths
                        else next(iter(sorted(files_map.keys())), "")
                    )
                )
            except ValueError as exc:
                raise StudioError(
                    code="INVALID_SOURCE_PATH",
                    message=str(exc),
                    status_code=400,
                ) from exc
            if target_path not in files_map:
                raise StudioError(
                    code="SOURCE_PATH_NOT_FOUND",
                    message=(
                        f"Authorized path {target_path!r} unavailable for {task_id}@{rev_key}."
                    ),
                    status_code=404,
                )
            content = files_map[target_path]
            anchors_tbl = build_source_anchor_table(
                files_by_path={target_path: content},
                parent_ref=task.revisions.get(rev_key) or rev_key,
                allowed_paths=task.allowed_production_paths
                if hasattr(task, "allowed_production_paths")
                else task.allowed_patch_paths,
            )
            anchors = [
                {
                    "anchor_id": a.anchor_id,
                    "symbol": a.symbol,
                    "kind": str(a.node_type),
                    "start_line": a.line_start,
                    "end_line": a.line_end,
                    "source_sha256_prefix": a.source_sha256[:12],
                }
                for a in anchors_tbl.anchors
            ]
            return {
                "analysis_id": analysis_id,
                "path": target_path,
                "revision": rev_key,
                "revision_sha": task.revisions.get(rev_key),
                "available_paths": sorted(files_map.keys()),
                "anchors": anchors,
                "content": content,
                "line_count": len(content.splitlines()),
            }

        # Read-only immutable git show for authorized local Git repository
        if repo is None:
            raise StudioError(
                code="REPOSITORY_NOT_FOUND",
                message="Repository record missing for analysis.",
                status_code=404,
            )
        if not rel_path:
            changes = self.get_changes(analysis_id)
            cf = changes.get("changed_files", [])
            if not cf:
                raise StudioError(
                    code="SOURCE_PATH_REQUIRED",
                    message="Specify a safe repository-relative file path.",
                    status_code=400,
                )
            rel_path = str(cf[0]["path"])
        try:
            safe_rel = validate_safe_repo_relative_path(rel_path)
        except ValueError as exc:
            raise StudioError(
                code="INVALID_SOURCE_PATH",
                message=str(exc),
                status_code=400,
            ) from exc
        repo_path = Path(repo["canonical_path"]).resolve()
        revs = row.get("revisions", {})
        git_ref = revs.get(rev_key) or revs.get("XY") or revs.get("X") or "HEAD"
        proc = subprocess.run(
            ["git", "-C", str(repo_path), "show", f"{git_ref}:{safe_rel}"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0:
            raise StudioError(
                code="SOURCE_PATH_NOT_FOUND",
                message=f"Could not read {safe_rel} at revision {rev_key}.",
                status_code=404,
            )
        content = proc.stdout[:262144]
        return {
            "analysis_id": analysis_id,
            "path": safe_rel,
            "revision": rev_key,
            "revision_sha": str(git_ref),
            "available_paths": [safe_rel],
            "anchors": [],
            "content": content,
            "line_count": len(content.splitlines()),
        }
