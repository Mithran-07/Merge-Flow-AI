"""Allowlisted evidence registry and sanitized artifact viewing/export service."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mergeflow.studio.config import StudioConfig
from mergeflow.studio.errors import StudioError
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.security import sanitize_payload, sanitize_text_for_client

SENSITIVE_FILENAME_PARTS: tuple[str, ...] = (
    "protected",
    "reference",
    "secret",
    "credential",
    ".env",
    ".pem",
    ".key",
)


class ArtifactService:
    """Provides safe read/download over allowlisted artifacts without raw FS exposure."""

    def __init__(self, *, config: StudioConfig, persistence: StudioPersistence) -> None:
        self._cfg = config
        self._db = persistence

    def _root(self) -> Path:
        return self._cfg.resolved_workspace_root()

    def list_artifacts(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        artifact_type: str | None = None,
        checkpoint: str | None = None,
        query: str | None = None,
    ) -> dict[str, Any]:
        items, total = self._db.list_artifacts(
            limit=limit,
            offset=offset,
            artifact_type=artifact_type,
            checkpoint=checkpoint,
            query=query,
        )
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def _resolve_allowlisted_path(self, artifact_id: str) -> tuple[dict[str, Any], Path]:
        rec = self._db.get_artifact(artifact_id)
        if rec is None:
            raise StudioError(
                code="ARTIFACT_NOT_FOUND",
                message=f"Unknown artifact: {artifact_id}",
                status_code=404,
            )
        rel = str(rec["rel_path"])
        low = rel.lower()
        if ".." in Path(rel).parts or any(tok in low for tok in SENSITIVE_FILENAME_PARTS):
            raise StudioError(
                code="ARTIFACT_FORBIDDEN",
                message="Artifact fails safety boundary validation.",
                status_code=403,
            )
        root = self._root()
        target = (root / rel).resolve()
        if not target.is_relative_to(root) or not target.exists() or not target.is_file():
            raise StudioError(
                code="ARTIFACT_MISSING",
                message="Artifact file could not be located on disk.",
                status_code=404,
            )
        return rec, target

    def read_artifact(self, artifact_id: str) -> dict[str, Any]:
        rec, target = self._resolve_allowlisted_path(artifact_id)
        root = self._root()
        raw_text = target.read_text(encoding="utf-8", errors="replace")[:524288]
        sanitized_text = sanitize_text_for_client(raw_text, workspace_root=root)
        parsed: Any = None
        if target.suffix == ".json":
            try:
                parsed = sanitize_payload(json.loads(raw_text), workspace_root=root)
            except json.JSONDecodeError:
                parsed = None
        return {
            "artifact": rec,
            "content_type": target.suffix.lstrip(".") or "txt",
            "sanitized_derived_view": sanitized_text != raw_text,
            "parsed_json": parsed,
            "text_preview": sanitized_text,
        }

    def prepare_download(self, artifact_id: str) -> tuple[str, bytes, str, bool]:
        """Return (filename, sanitized_bytes, media_type, was_sanitized)."""
        rec, target = self._resolve_allowlisted_path(artifact_id)
        root = self._root()
        raw_text = target.read_text(encoding="utf-8", errors="replace")
        sanitized = sanitize_text_for_client(raw_text, workspace_root=root)
        was_sanitized = sanitized != raw_text
        if target.suffix == ".json":
            media = "application/json"
        elif target.suffix == ".csv":
            media = "text/csv"
        elif target.suffix == ".md":
            media = "text/markdown"
        else:
            media = "text/plain"
        return target.name, sanitized.encode("utf-8"), media, was_sanitized
