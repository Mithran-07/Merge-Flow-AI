"""Subprocess-array Git utilities and disposable workspace boundary guards."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from mergeflow.errors import GitOperationError, InfrastructureError

SYNTHETIC_AUTHOR_NAME = "MergeFlow Synthetic Fixture"
SYNTHETIC_AUTHOR_EMAIL = "synthetic-fixture@mergeflow.invalid"
SYNTHETIC_COMMIT_DATE = "2026-12-02T00:00:00+00:00"
DEFAULT_GIT_TIMEOUT_SECONDS = 15.0


@dataclass(frozen=True)
class GitCommandResult:
    """Captured output from a single Git subprocess execution."""

    command: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str


def default_main_repo_root() -> Path:
    """Resolve the MergeFlow AI project root directory from package location."""
    return Path(__file__).resolve().parents[3]


def assert_disposable_fixture_path(
    target_path: Path,
    main_repo_root: Path | None = None,
) -> Path:
    """Verify that a path for mutating Git fixture operations is strictly disposable.

    Permits paths outside the main project repository (for example, system temp
    directories) or strictly beneath ``<main_repo_root>/tmp/``. Raises
    ``InfrastructureError`` if a mutating Git command would target the main project
    repository or a filesystem root/home directory.
    """
    resolved_target = target_path.resolve()
    resolved_main = (main_repo_root or default_main_repo_root()).resolve()
    allowed_repo_tmp = (resolved_main / "tmp").resolve()

    if resolved_target in {Path("/"), Path.home().resolve()}:
        raise InfrastructureError(
            f"Refusing Git fixture mutation on protected system path: {resolved_target}"
        )

    if resolved_target == resolved_main:
        raise InfrastructureError(
            "Refusing mutating Git fixture operation directly on the main project workspace."
        )

    is_inside_main = (
        resolved_main in resolved_target.parents and resolved_target != allowed_repo_tmp
    )
    is_inside_allowed_tmp = (
        allowed_repo_tmp in resolved_target.parents or resolved_target == allowed_repo_tmp
    )
    if is_inside_main and not is_inside_allowed_tmp:
        raise InfrastructureError(
            f"Refusing Git fixture mutation inside main project tree: {resolved_target}"
        )

    return resolved_target


def run_git(
    args: Sequence[str],
    cwd: Path,
    *,
    timeout: float = DEFAULT_GIT_TIMEOUT_SECONDS,
    env: Mapping[str, str] | None = None,
    input_text: str | None = None,
    check: bool = True,
) -> GitCommandResult:
    """Execute Git with an argument list, explicit timeout, and captured streams."""
    git_exe = shutil.which("git")
    if git_exe is None:
        raise InfrastructureError("git executable is not available on PATH")

    cmd = [git_exe, *args]
    merged_env = os.environ.copy()
    merged_env["GIT_TERMINAL_PROMPT"] = "0"
    if env is not None:
        merged_env.update(env)

    try:
        completed = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=merged_env,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = (
            exc.stdout.decode("utf-8", errors="replace")
            if isinstance(exc.stdout, bytes)
            else (exc.stdout or "")
        )
        stderr = (
            exc.stderr.decode("utf-8", errors="replace")
            if isinstance(exc.stderr, bytes)
            else (exc.stderr or "")
        )
        raise GitOperationError(
            f"Git command timed out after {timeout:.1f}s: {' '.join(args)}",
            command=cmd,
            returncode=None,
            stdout=stdout,
            stderr=stderr,
            timed_out=True,
        ) from exc
    except OSError as exc:
        raise InfrastructureError(f"Failed to launch Git executable {git_exe}: {exc}") from exc

    result = GitCommandResult(
        command=tuple(cmd),
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        raise GitOperationError(
            f"Git command failed (rc={result.returncode}): {' '.join(args)} — {detail}",
            command=result.command,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
            timed_out=False,
        )
    return result
