"""Disposable, isolated candidate workspace construction and guaranteed cleanup."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from mergeflow.errors import GitOperationError, PatchApplicationError, PatchValidationError
from mergeflow.execution.models import CandidateWorkspaceSpec
from mergeflow.execution.patch_validator import verify_applied_workspace
from mergeflow.repository.git import (
    SYNTHETIC_AUTHOR_EMAIL,
    SYNTHETIC_AUTHOR_NAME,
    SYNTHETIC_COMMIT_DATE,
    run_git,
)

_STAGE_GIT_ENV = {
    "GIT_AUTHOR_NAME": SYNTHETIC_AUTHOR_NAME,
    "GIT_AUTHOR_EMAIL": SYNTHETIC_AUTHOR_EMAIL,
    "GIT_AUTHOR_DATE": SYNTHETIC_COMMIT_DATE,
    "GIT_COMMITTER_NAME": SYNTHETIC_AUTHOR_NAME,
    "GIT_COMMITTER_EMAIL": SYNTHETIC_AUTHOR_EMAIL,
    "GIT_COMMITTER_DATE": SYNTHETIC_COMMIT_DATE,
}


def make_mount_tree_readable(root: Path) -> None:
    """Ensure read-only mounted temp trees are traversable and readable by non-root UIDs."""
    root.chmod(0o755)
    for item in root.rglob("*"):
        if item.is_symlink():
            continue
        if item.is_dir():
            item.chmod(0o755)
        elif item.is_file():
            item.chmod(0o644)


@contextmanager
def prepare_candidate_workspace(
    *,
    candidate_id: str,
    parent_ref: str,
    parent_files: Mapping[str, str],
    patch_diff: str,
    patch_hash: str,
    allowed_paths: Collection[str],
) -> Iterator[tuple[Path, CandidateWorkspaceSpec]]:
    """Materialize an isolated candidate workspace without any ``.git`` or host secrets.

    Applies ``patch_diff`` inside a separate scratch Git directory, copies ONLY the
    clean resulting files into ``mount_dir``, verifies post-application workspace state
    and Python syntax, yields ``(mount_dir, spec)``, and removes all temporary dirs.
    """
    temp_root = Path(tempfile.mkdtemp(prefix="mergeflow_cand_ws_"))
    stage_dir = temp_root / "git_stage"
    mount_dir = temp_root / "workspace"
    stage_dir.mkdir(parents=True, exist_ok=True)
    mount_dir.mkdir(parents=True, exist_ok=True)

    try:
        for rel_path, content in parent_files.items():
            dest = stage_dir / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")

        run_git(["init", "-b", "main"], cwd=stage_dir)
        run_git(["config", "user.name", SYNTHETIC_AUTHOR_NAME], cwd=stage_dir)
        run_git(["config", "user.email", SYNTHETIC_AUTHOR_EMAIL], cwd=stage_dir)
        run_git(["config", "commit.gpgsign", "false"], cwd=stage_dir)
        run_git(["add", "-A"], cwd=stage_dir)
        run_git(
            ["commit", "--allow-empty", "-m", f"{candidate_id}: parent snapshot"],
            cwd=stage_dir,
            env=_STAGE_GIT_ENV,
        )

        apply_diff = (
            patch_diff if not patch_diff or patch_diff.endswith("\n") else f"{patch_diff}\n"
        )
        try:
            run_git(["apply", "--check", "-"], cwd=stage_dir, input_text=apply_diff)
            run_git(["apply", "-"], cwd=stage_dir, input_text=apply_diff)
        except GitOperationError as exc:
            raise PatchApplicationError(f"Failed to apply candidate patch: {exc}") from exc

        for item in stage_dir.rglob("*"):
            if ".git" in item.parts:
                continue
            rel = item.relative_to(stage_dir)
            target = mount_dir / rel
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            elif item.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, target)

        valid_ws, content_hash, ws_err, modified_paths = verify_applied_workspace(
            base_files=parent_files,
            workspace_dir=mount_dir,
            allowed_paths=allowed_paths,
        )
        if not valid_ws:
            raise PatchValidationError(f"Post-patch workspace verification failed: {ws_err}")

        make_mount_tree_readable(mount_dir)
        spec = CandidateWorkspaceSpec(
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            allowed_paths=tuple(sorted(allowed_paths)),
            patch_hash=patch_hash,
            content_hash=content_hash,
            modified_paths=modified_paths,
        )
        yield mount_dir, spec
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)
