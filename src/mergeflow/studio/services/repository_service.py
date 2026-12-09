"""Repository registration, ref inspection, and analysis job triggering."""

from __future__ import annotations

import hashlib
import subprocess
import uuid
from pathlib import Path
from typing import Any

from mergeflow.agents.reporting import build_sanitized_task_export
from mergeflow.studio.config import StudioConfig
from mergeflow.studio.errors import StudioError
from mergeflow.studio.jobs import StudioJobManager
from mergeflow.studio.persistence import StudioPersistence, utc_now_iso
from mergeflow.studio.schemas import (
    CreateAnalysisRequest,
    ProvenanceCategory,
    RegisterRepositoryRequest,
    RepositoryMode,
    RepositoryRefsResponse,
    RepositorySummary,
)
from mergeflow.studio.security import sanitize_text_for_client, validate_allowed_repo_path


class RepositoryService:
    """Enforces allowed-root boundaries and read-only Git inspection for repositories."""

    def __init__(
        self,
        *,
        config: StudioConfig,
        persistence: StudioPersistence,
        job_manager: StudioJobManager,
    ) -> None:
        self._cfg = config
        self._db = persistence
        self._jobs = job_manager

    def list_repositories(self) -> list[RepositorySummary]:
        rows = self._db.list_repositories()
        return [
            RepositorySummary(
                repository_id=r["repository_id"],
                name=r["name"],
                mode=RepositoryMode(r["mode"]),
                task_id=r.get("task_id"),
                display_path=r["display_path"],
                default_base_ref=r.get("default_base_ref"),
                default_branch_x_ref=r.get("default_branch_x_ref"),
                default_branch_y_ref=r.get("default_branch_y_ref"),
                analysis_supported=bool(r.get("analysis_supported", True)),
                live_repair_supported=bool(r.get("live_repair_supported", False)),
                unsupported_reason=str(r.get("unsupported_reason", "")),
                registered_utc=r["registered_utc"],
                metadata=r.get("metadata", {}),
            )
            for r in rows
        ]

    def get_repository(self, repository_id: str) -> RepositorySummary:
        row = self._db.get_repository(repository_id)
        if row is None:
            raise StudioError(
                code="REPOSITORY_NOT_FOUND",
                message=f"Unknown repository: {repository_id}",
                status_code=404,
            )
        return RepositorySummary(
            repository_id=row["repository_id"],
            name=row["name"],
            mode=RepositoryMode(row["mode"]),
            task_id=row.get("task_id"),
            display_path=row["display_path"],
            default_base_ref=row.get("default_base_ref"),
            default_branch_x_ref=row.get("default_branch_x_ref"),
            default_branch_y_ref=row.get("default_branch_y_ref"),
            analysis_supported=bool(row.get("analysis_supported", True)),
            live_repair_supported=bool(row.get("live_repair_supported", False)),
            unsupported_reason=str(row.get("unsupported_reason", "")),
            registered_utc=row["registered_utc"],
            metadata=row.get("metadata", {}),
        )

    def register_local_repository(self, req: RegisterRepositoryRequest) -> RepositorySummary:
        roots = self._cfg.resolved_allowed_roots()
        try:
            resolved = validate_allowed_repo_path(req.local_path, allowed_roots=roots)
        except PermissionError as exc:
            raise StudioError(
                code="REPOSITORY_OUTSIDE_ALLOWED_ROOTS",
                message=str(exc),
                status_code=403,
            ) from exc
        except ValueError as exc:
            raise StudioError(
                code="INVALID_REPOSITORY_PATH",
                message=str(exc),
                status_code=400,
            ) from exc

        repo_id = "local:" + hashlib.sha256(str(resolved).encode("utf-8")).hexdigest()[:12]
        display = sanitize_text_for_client(
            str(resolved), workspace_root=self._cfg.resolved_workspace_root()
        )
        branches = self._read_git_branches(resolved)
        def_base = (
            "main"
            if any(b["name"] == "main" for b in branches)
            else (branches[0]["name"] if branches else None)
        )
        def_x = branches[1]["name"] if len(branches) > 1 else def_base
        def_y = branches[2]["name"] if len(branches) > 2 else def_base

        self._db.upsert_repository(
            {
                "repository_id": repo_id,
                "name": req.name.strip(),
                "mode": RepositoryMode.AUTHORIZED_LOCAL_REPO.value,
                "task_id": None,
                "canonical_path": str(resolved),
                "display_path": display,
                "default_base_ref": def_base,
                "default_branch_x_ref": def_x,
                "default_branch_y_ref": def_y,
                "analysis_supported": True,
                "live_repair_supported": False,
                "unsupported_reason": (
                    "Read-only CP2 static analysis supported; autonomous live repair requires a "
                    "validated controlled benchmark task and host TrustedEvaluator specification."
                ),
                "registered_utc": utc_now_iso(),
                "metadata": {"branches": branches},
            }
        )
        return self.get_repository(repo_id)

    def get_refs(self, repository_id: str) -> RepositoryRefsResponse:
        raw = self._db.get_repository(repository_id)
        if raw is None:
            raise StudioError(
                code="REPOSITORY_NOT_FOUND",
                message=f"Unknown repository: {repository_id}",
                status_code=404,
            )
        mode = RepositoryMode(raw["mode"])
        if mode == RepositoryMode.CONTROLLED_BENCHMARK and raw.get("task_id"):
            task_id = str(raw["task_id"])
            task, _ = build_sanitized_task_export(task_id)
            revs = dict(task.revisions)
            branches = [
                {"name": role, "sha": str(sha or "")}
                for role, sha in revs.items()
                if sha is not None
            ]
            changed = []
            for p in task.allowed_patch_paths:
                changed.append(
                    {"path": p, "in_x": p in task.branch_x_files, "in_y": p in task.branch_y_files}
                )
            four_rev = dict(task.four_revision_dev_summary)
            merge_clean = bool(four_rev.get("merge_clean", True))
            unsupported: list[str] = []
            if not raw.get("live_repair_supported", False) and raw.get("unsupported_reason"):
                unsupported.append(str(raw["unsupported_reason"]))
            return RepositoryRefsResponse(
                repository_id=repository_id,
                mode=mode,
                branches=branches,
                revisions=revs,
                changed_files_summary=changed,
                merge_base=revs.get("B"),
                merge_clean=merge_clean,
                unsupported_conditions=unsupported,
            )

        repo_path = Path(raw["canonical_path"]).resolve()
        branches = self._read_git_branches(repo_path)
        head_sha = self._git_rev_parse(repo_path, "HEAD")
        revs = {"HEAD": head_sha}
        return RepositoryRefsResponse(
            repository_id=repository_id,
            mode=mode,
            branches=branches,
            revisions=revs,
            changed_files_summary=[],
            merge_base=None,
            merge_clean=None,
            unsupported_conditions=[str(raw.get("unsupported_reason", ""))]
            if raw.get("unsupported_reason")
            else [],
        )

    def start_analysis(self, repository_id: str, req: CreateAnalysisRequest) -> dict[str, Any]:
        raw = self._db.get_repository(repository_id)
        if raw is None:
            raise StudioError(
                code="REPOSITORY_NOT_FOUND",
                message=f"Unknown repository: {repository_id}",
                status_code=404,
            )
        analysis_id = f"anl-{uuid.uuid4().hex[:10]}"
        out_dir = (self._cfg.resolved_data_dir() / "analyses" / analysis_id).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        mode = str(raw["mode"])
        if mode == RepositoryMode.AUTHORIZED_LOCAL_REPO.value:
            repo_path = Path(raw["canonical_path"]).resolve()
            for ref in (req.base_ref, req.branch_x_ref, req.branch_y_ref):
                if self._git_rev_parse(repo_path, ref) is None:
                    raise StudioError(
                        code="INVALID_GIT_REF",
                        message=f"Git ref {ref!r} could not be resolved in {raw['name']}.",
                        status_code=400,
                    )

        self._db.upsert_analysis(
            {
                "analysis_id": analysis_id,
                "repository_id": repository_id,
                "scenario_id": raw.get("task_id"),
                "provenance": ProvenanceCategory.STATIC_ANALYSIS_RESULT.value,
                "checkpoint": "CP6",
                "status": "STARTING",
                "created_utc": utc_now_iso(),
                "revisions": {
                    "B": req.base_ref,
                    "X": req.branch_x_ref,
                    "Y": req.branch_y_ref,
                },
                "summary": {},
                "payload_path": None,
                "artifact_id": None,
            }
        )
        job = self._jobs.submit_job(
            job_type="intelligence_analysis",
            target_id=analysis_id,
            provenance=ProvenanceCategory.STATIC_ANALYSIS_RESULT.value,
            timeout_seconds=120.0,
            spec={
                "analysis_id": analysis_id,
                "repository_id": repository_id,
                "mode": mode,
                "task_id": raw.get("task_id"),
                "canonical_path": raw["canonical_path"],
                "output_dir": str(out_dir),
                "base_ref": req.base_ref,
                "branch_x_ref": req.branch_x_ref,
                "branch_y_ref": req.branch_y_ref,
                "combined_ref": req.combined_ref,
                "ablation_level": req.ablation_level,
                "max_hops": req.max_hops,
                "max_candidates": req.max_candidates,
            },
        )
        return {
            "analysis_id": analysis_id,
            "job_id": job["job_id"],
            "status": job["status"],
            "repository_id": repository_id,
        }

    @staticmethod
    def _read_git_branches(repo_path: Path) -> list[dict[str, str]]:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(repo_path),
                "for-each-ref",
                "--format=%(refname:short) %(objectname)",
                "refs/heads",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        items: list[dict[str, str]] = []
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                parts = line.strip().split(maxsplit=1)
                if len(parts) == 2:
                    items.append({"name": parts[0], "sha": parts[1]})
        return items

    @staticmethod
    def _git_rev_parse(repo_path: Path, ref: str) -> str | None:
        proc = subprocess.run(
            ["git", "-C", str(repo_path), "rev-parse", "--verify", ref],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip() or None
        return None
