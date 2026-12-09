"""Immutable Git diff and object reader for read-only change extraction."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from mergeflow.errors import GitOperationError, InfrastructureError
from mergeflow.intelligence.models import (
    AnalysisDiagnostic,
    BranchDiffSummary,
    BranchSide,
    DiagnosticSeverity,
    DiffHunk,
    FileChange,
    FileChangeType,
    ResolutionStatus,
)
from mergeflow.repository.git import DEFAULT_GIT_TIMEOUT_SECONDS, run_git

DEFAULT_MAX_FILE_BYTES = 512 * 1024

_HUNK_HEADER_RE = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? "
    r"\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@(?P<tail>.*)$"
)


@dataclass(frozen=True)
class BlobReadResult:
    """Result of reading an immutable file blob from Git object storage."""

    path: str
    revision_sha: str
    exists: bool
    is_binary: bool
    oversized: bool
    decode_error: bool
    byte_size: int
    text: str | None
    diagnostic: AnalysisDiagnostic | None = None


def _run_git_bytes(
    args: list[str],
    cwd: Path,
    *,
    timeout: float = DEFAULT_GIT_TIMEOUT_SECONDS,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    git_exe = shutil.which("git")
    if git_exe is None:
        raise InfrastructureError("git executable is not available on PATH")

    cmd = [git_exe, *args]
    merged_env = os.environ.copy()
    merged_env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=merged_env,
            capture_output=True,
            text=False,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitOperationError(
            f"Git command timed out after {timeout:.1f}s: {' '.join(args)}",
            command=cmd,
            returncode=None,
            timed_out=True,
        ) from exc
    except OSError as exc:
        raise InfrastructureError(f"Failed to launch Git executable {git_exe}: {exc}") from exc

    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).decode("utf-8", errors="replace").strip()
        raise GitOperationError(
            f"Git command failed (rc={completed.returncode}): {' '.join(args)} — {detail}",
            command=cmd,
            returncode=completed.returncode,
            stderr=detail,
            timed_out=False,
        )
    return completed


def resolve_commit_sha(repo_dir: Path, ref: str) -> str:
    """Resolve and validate a Git ref to an immutable full commit SHA without mutating repo."""
    if not repo_dir.is_dir():
        raise InfrastructureError(f"Repository directory does not exist: {repo_dir}")
    res = run_git(["rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=repo_dir)
    return res.stdout.strip()


def resolve_merge_base_sha(repo_dir: Path, ref_x: str, ref_y: str) -> str:
    """Resolve the immutable common merge-base commit SHA of two commits."""
    res = run_git(["merge-base", ref_x, ref_y], cwd=repo_dir)
    return res.stdout.strip()


def list_tree_paths(repo_dir: Path, revision_sha: str) -> tuple[str, ...]:
    """List tracked repository-relative POSIX file paths in an immutable commit tree."""
    completed = _run_git_bytes(
        ["ls-tree", "-r", "-z", "--name-only", revision_sha],
        cwd=repo_dir,
    )
    paths: list[str] = []
    for raw in completed.stdout.split(b"\x00"):
        if not raw:
            continue
        paths.append(raw.decode("utf-8", errors="surrogateescape"))
    return tuple(sorted(paths))


def read_blob_text(
    repo_dir: Path,
    revision_sha: str,
    rel_path: str,
    *,
    branch: BranchSide = BranchSide.SHARED,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
) -> BlobReadResult:
    """Read immutable file text directly from Git object store (never reads working tree)."""
    spec = f"{revision_sha}:{rel_path}"
    completed = _run_git_bytes(["cat-file", "blob", spec], cwd=repo_dir, check=False)
    if completed.returncode != 0:
        err = completed.stderr.decode("utf-8", errors="replace").strip()
        diag = AnalysisDiagnostic(
            diagnostic_id=f"missing:{branch.value}:{revision_sha[:8]}:{rel_path}",
            severity=DiagnosticSeverity.WARNING,
            category="missing_source_file",
            revision_sha=revision_sha,
            branch=branch,
            path=rel_path,
            location=None,
            message=f"Git blob not found for {rel_path} at {revision_sha[:8]}: {err}",
            partial_analysis_used=False,
        )
        return BlobReadResult(
            path=rel_path,
            revision_sha=revision_sha,
            exists=False,
            is_binary=False,
            oversized=False,
            decode_error=False,
            byte_size=0,
            text=None,
            diagnostic=diag,
        )

    raw = completed.stdout
    byte_size = len(raw)
    if b"\x00" in raw[:8192]:
        diag = AnalysisDiagnostic(
            diagnostic_id=f"binary:{branch.value}:{revision_sha[:8]}:{rel_path}",
            severity=DiagnosticSeverity.INFO,
            category="binary_file",
            revision_sha=revision_sha,
            branch=branch,
            path=rel_path,
            location=None,
            message=f"Binary content detected in {rel_path} ({byte_size} bytes); AST skipped.",
            partial_analysis_used=False,
        )
        return BlobReadResult(
            path=rel_path,
            revision_sha=revision_sha,
            exists=True,
            is_binary=True,
            oversized=False,
            decode_error=False,
            byte_size=byte_size,
            text=None,
            diagnostic=diag,
        )

    if byte_size > max_file_bytes:
        diag = AnalysisDiagnostic(
            diagnostic_id=f"oversized:{branch.value}:{revision_sha[:8]}:{rel_path}",
            severity=DiagnosticSeverity.WARNING,
            category="oversized_input_file",
            revision_sha=revision_sha,
            branch=branch,
            path=rel_path,
            location=None,
            message=(
                f"File {rel_path} is {byte_size} bytes (limit {max_file_bytes}); "
                "AST parsing skipped."
            ),
            partial_analysis_used=False,
        )
        return BlobReadResult(
            path=rel_path,
            revision_sha=revision_sha,
            exists=True,
            is_binary=False,
            oversized=True,
            decode_error=False,
            byte_size=byte_size,
            text=None,
            diagnostic=diag,
        )

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        diag = AnalysisDiagnostic(
            diagnostic_id=f"decode:{branch.value}:{revision_sha[:8]}:{rel_path}",
            severity=DiagnosticSeverity.WARNING,
            category="decode_failure",
            revision_sha=revision_sha,
            branch=branch,
            path=rel_path,
            location=None,
            message=f"UTF-8 decoding failed for {rel_path}: {exc}",
            partial_analysis_used=False,
        )
        return BlobReadResult(
            path=rel_path,
            revision_sha=revision_sha,
            exists=True,
            is_binary=False,
            oversized=False,
            decode_error=True,
            byte_size=byte_size,
            text=None,
            diagnostic=diag,
        )

    return BlobReadResult(
        path=rel_path,
        revision_sha=revision_sha,
        exists=True,
        is_binary=False,
        oversized=False,
        decode_error=False,
        byte_size=byte_size,
        text=text,
        diagnostic=None,
    )


def _parse_numstat_binary_map(raw_bytes: bytes) -> dict[tuple[str | None, str | None], bool]:
    """Parse ``git diff --numstat -z -M -C`` output to flag binary entries accurately."""
    tokens = raw_bytes.split(b"\x00")
    if tokens and tokens[-1] == b"":
        tokens = tokens[:-1]
    result: dict[tuple[str | None, str | None], bool] = {}
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx].decode("utf-8", errors="replace")
        parts = entry.split("\t", 2)
        if len(parts) < 3:
            idx += 1
            continue
        added, deleted, path_part = parts
        is_bin = added == "-" and deleted == "-"
        if path_part == "" and idx + 2 < len(tokens):
            old_p = tokens[idx + 1].decode("utf-8", errors="replace")
            new_p = tokens[idx + 2].decode("utf-8", errors="replace")
            result[(old_p, new_p)] = is_bin
            idx += 3
        else:
            result[(path_part, path_part)] = is_bin
            result[(None, path_part)] = is_bin
            result[(path_part, None)] = is_bin
            idx += 1
    return result


def _parse_raw_entries(
    raw_bytes: bytes,
) -> list[tuple[FileChangeType, str | None, str | None, int | None]]:
    """Parse ``git diff --raw -z -M -C`` into normalized file change entries."""
    tokens = raw_bytes.split(b"\x00")
    if tokens and tokens[-1] == b"":
        tokens = tokens[:-1]

    entries: list[tuple[FileChangeType, str | None, str | None, int | None]] = []
    idx = 0
    while idx < len(tokens):
        header = tokens[idx].decode("utf-8", errors="replace")
        if not header.startswith(":"):
            idx += 1
            continue
        meta = header[1:].split(" ")
        status_tok = meta[4] if len(meta) >= 5 else "M"
        letter = status_tok[0]
        similarity = (
            int(status_tok[1:]) if len(status_tok) > 1 and status_tok[1:].isdigit() else None
        )

        if letter in {"R", "C"} and idx + 2 < len(tokens):
            old_p = tokens[idx + 1].decode("utf-8", errors="replace")
            new_p = tokens[idx + 2].decode("utf-8", errors="replace")
            ctype = FileChangeType.RENAMED if letter == "R" else FileChangeType.COPIED
            entries.append((ctype, old_p, new_p, similarity))
            idx += 3
        elif letter == "A" and idx + 1 < len(tokens):
            new_p = tokens[idx + 1].decode("utf-8", errors="replace")
            entries.append((FileChangeType.ADDED, None, new_p, similarity))
            idx += 2
        elif letter == "D" and idx + 1 < len(tokens):
            old_p = tokens[idx + 1].decode("utf-8", errors="replace")
            entries.append((FileChangeType.DELETED, old_p, None, similarity))
            idx += 2
        elif idx + 1 < len(tokens):
            same_p = tokens[idx + 1].decode("utf-8", errors="replace")
            ctype = FileChangeType.TYPE_CHANGED if letter == "T" else FileChangeType.MODIFIED
            entries.append((ctype, same_p, same_p, similarity))
            idx += 2
        else:
            idx += 1
    return entries


def _parse_file_hunks(diff_text: str) -> tuple[bool, tuple[DiffHunk, ...]]:
    """Parse unified -U0 hunks from a single-file Git diff snippet."""
    is_binary = False
    hunks: list[DiffHunk] = []
    current_header: str | None = None
    cur_old_start = 0
    cur_old_count = 0
    cur_new_start = 0
    cur_new_count = 0
    added: list[str] = []
    removed: list[str] = []

    def _flush() -> None:
        if current_header is None:
            return
        hunks.append(
            DiffHunk(
                old_start=cur_old_start,
                old_count=cur_old_count,
                new_start=cur_new_start,
                new_count=cur_new_count,
                header=current_header,
                added_lines=tuple(added),
                removed_lines=tuple(removed),
            )
        )

    for line in diff_text.splitlines():
        if line.startswith("Binary files ") and " differ" in line:
            is_binary = True
            continue
        if line.startswith("GIT binary patch"):
            is_binary = True
            continue
        match = _HUNK_HEADER_RE.match(line)
        if match:
            _flush()
            current_header = line
            cur_old_start = int(match.group("old_start"))
            cur_old_count = (
                int(match.group("old_count")) if match.group("old_count") is not None else 1
            )
            cur_new_start = int(match.group("new_start"))
            cur_new_count = (
                int(match.group("new_count")) if match.group("new_count") is not None else 1
            )
            added = []
            removed = []
            continue
        if current_header is not None:
            if line.startswith("+") and not line.startswith("+++ "):
                added.append(line[1:])
            elif line.startswith("-") and not line.startswith("--- "):
                removed.append(line[1:])

    _flush()
    return is_binary, tuple(hunks)


def _extract_hunks_for_entry(
    repo_dir: Path,
    base_sha: str,
    target_sha: str,
    change_type: FileChangeType,
    old_path: str | None,
    new_path: str | None,
) -> tuple[bool, tuple[DiffHunk, ...]]:
    """Run targeted -U0 diff for one file entry using exact pathspecs."""
    if change_type in {FileChangeType.RENAMED, FileChangeType.COPIED} and old_path and new_path:
        pathspecs = [old_path, new_path]
        extra = ["-M", "-C"]
    elif new_path:
        pathspecs = [new_path]
        extra = []
    elif old_path:
        pathspecs = [old_path]
        extra = []
    else:
        return False, ()

    res = run_git(
        [
            "-c",
            "core.quotePath=false",
            "diff",
            "--no-color",
            "--no-ext-diff",
            "-U0",
            *extra,
            base_sha,
            target_sha,
            "--",
            *pathspecs,
        ],
        cwd=repo_dir,
    )
    return _parse_file_hunks(res.stdout)


def extract_branch_diff(
    repo_dir: Path,
    *,
    branch: BranchSide,
    base_sha: str,
    target_sha: str,
) -> BranchDiffSummary:
    """Extract immutable file changes and diff hunks between ``base_sha`` and ``target_sha``."""
    raw_res = _run_git_bytes(
        ["diff", "--raw", "-z", "-M", "-C", base_sha, target_sha],
        cwd=repo_dir,
    )
    numstat_res = _run_git_bytes(
        ["diff", "--numstat", "-z", "-M", "-C", base_sha, target_sha],
        cwd=repo_dir,
    )
    binary_map = _parse_numstat_binary_map(numstat_res.stdout)
    raw_entries = _parse_raw_entries(raw_res.stdout)

    file_changes: list[FileChange] = []
    added_files: list[str] = []
    modified_files: list[str] = []
    deleted_files: list[str] = []
    renamed_files: list[tuple[str, str]] = []
    copied_files: list[tuple[str, str]] = []
    binary_files: list[str] = []

    for ctype, old_p, new_p, similarity in raw_entries:
        numstat_bin = binary_map.get((old_p, new_p), False)
        diff_bin, hunks = _extract_hunks_for_entry(
            repo_dir,
            base_sha,
            target_sha,
            ctype,
            old_p,
            new_p,
        )
        is_binary = numstat_bin or diff_bin
        uncertainty = ""
        res_status = ResolutionStatus.RESOLVED
        if is_binary:
            res_status = ResolutionStatus.PARTIAL
            uncertainty = "Binary file diff hunks omitted; AST extraction skipped."

        fc = FileChange(
            branch=branch,
            base_sha=base_sha,
            revision_sha=target_sha,
            change_type=ctype,
            old_path=old_p,
            new_path=new_p,
            is_binary=is_binary,
            similarity=similarity,
            hunks=() if is_binary else hunks,
            resolution_status=res_status,
            uncertainty=uncertainty,
        )
        file_changes.append(fc)

        eff = fc.effective_path
        if is_binary:
            binary_files.append(eff)
        if ctype == FileChangeType.ADDED and new_p:
            added_files.append(new_p)
        elif ctype == FileChangeType.MODIFIED and new_p:
            modified_files.append(new_p)
        elif ctype == FileChangeType.DELETED and old_p:
            deleted_files.append(old_p)
        elif ctype == FileChangeType.RENAMED and old_p and new_p:
            renamed_files.append((old_p, new_p))
        elif ctype == FileChangeType.COPIED and old_p and new_p:
            copied_files.append((old_p, new_p))

    file_changes.sort(key=lambda item: (item.effective_path, item.change_type.value))
    return BranchDiffSummary(
        branch=branch,
        base_sha=base_sha,
        revision_sha=target_sha,
        file_changes=tuple(file_changes),
        added_files=tuple(sorted(added_files)),
        modified_files=tuple(sorted(modified_files)),
        deleted_files=tuple(sorted(deleted_files)),
        renamed_files=tuple(sorted(renamed_files)),
        copied_files=tuple(sorted(copied_files)),
        binary_files=tuple(sorted(binary_files)),
    )
