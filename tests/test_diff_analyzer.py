"""Tests for immutable Git diff extraction and file-change classification."""

from __future__ import annotations

from pathlib import Path

import pytest

from mergeflow.errors import GitOperationError
from mergeflow.intelligence.diff_analyzer import (
    extract_branch_diff,
    read_blob_text,
    resolve_commit_sha,
)
from mergeflow.intelligence.models import BranchSide, FileChangeType
from mergeflow.repository.git import SYNTHETIC_AUTHOR_EMAIL, SYNTHETIC_AUTHOR_NAME, run_git


def _init_git_repo(repo_dir: Path) -> None:
    run_git(["init", "-b", "main"], cwd=repo_dir)
    run_git(["config", "user.name", SYNTHETIC_AUTHOR_NAME], cwd=repo_dir)
    run_git(["config", "user.email", SYNTHETIC_AUTHOR_EMAIL], cwd=repo_dir)
    run_git(["config", "commit.gpgsign", "false"], cwd=repo_dir)


def _commit_files(
    repo_dir: Path,
    files: dict[str, bytes | str],
    message: str,
    *,
    remove: tuple[str, ...] = (),
) -> str:
    for rel in remove:
        target = repo_dir / rel
        if target.exists():
            target.unlink()
    for rel, content in files.items():
        dest = repo_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            dest.write_bytes(content)
        else:
            dest.write_text(content, encoding="utf-8")
    run_git(["add", "-A"], cwd=repo_dir)
    run_git(["commit", "-m", message], cwd=repo_dir)
    return run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()


def test_git_diff_added_deleted_modified_renamed_and_spaces(tmp_path: Path) -> None:
    """Verify A/D/M/R file classifications, multi-hunks, and spaces in filenames."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    rename_body = "\n".join([f"def line_{i}() -> int:\n    return {i}\n" for i in range(12)])
    multi_hunk_base = "\n".join([f"line_{i} = {i}" for i in range(1, 25)]) + "\n"
    base_sha = _commit_files(
        repo_dir,
        {
            "app/old name.py": rename_body,
            "app/remove_me.py": "x = 1\n",
            "app/spaced dir/multi_hunk.py": multi_hunk_base,
        },
        "base",
    )

    multi_hunk_x = multi_hunk_base.replace("line_2 = 2", "line_2 = 200").replace(
        "line_22 = 22", "line_22 = 220"
    )
    run_git(["mv", "app/old name.py", "app/new name.py"], cwd=repo_dir)
    x_sha = _commit_files(
        repo_dir,
        {
            "app/spaced dir/added file.py": "def added_fn() -> int:\n    return 7\n",
            "app/spaced dir/multi_hunk.py": multi_hunk_x,
        },
        "branch-x",
        remove=("app/remove_me.py",),
    )

    diff = extract_branch_diff(
        repo_dir, branch=BranchSide.BRANCH_X, base_sha=base_sha, target_sha=x_sha
    )
    assert "app/spaced dir/added file.py" in diff.added_files
    assert "app/remove_me.py" in diff.deleted_files
    assert "app/spaced dir/multi_hunk.py" in diff.modified_files
    assert ("app/old name.py", "app/new name.py") in diff.renamed_files

    hunk_entry = next(
        fc for fc in diff.file_changes if fc.effective_path == "app/spaced dir/multi_hunk.py"
    )
    assert hunk_entry.change_type == FileChangeType.MODIFIED
    assert len(hunk_entry.hunks) == 2
    assert hunk_entry.hunks[0].new_start == 2
    assert hunk_entry.hunks[1].new_start == 22


def test_git_diff_binary_invalid_ref_and_immutable_object_reads(tmp_path: Path) -> None:
    """Verify binary detection, invalid ref errors, and dirty working tree isolation."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)

    base_sha = _commit_files(
        repo_dir,
        {
            "mod.py": "def val() -> int:\n    return 1\n",
            "assets/icon.bin": b"\x89PNG\r\n\x1a\n\x00\x01\x02",
        },
        "base",
    )
    x_sha = _commit_files(
        repo_dir,
        {
            "mod.py": "def val() -> int:\n    return 2\n",
            "assets/icon.bin": b"\x89PNG\r\n\x1a\n\x00\xff\xfe",
        },
        "branch-x",
    )

    # Dirty working tree must never leak into immutable Git object reads
    (repo_dir / "mod.py").write_text("UNCOMMITTED_DIRTY = 999\n", encoding="utf-8")

    diff = extract_branch_diff(
        repo_dir, branch=BranchSide.BRANCH_X, base_sha=base_sha, target_sha=x_sha
    )
    assert "assets/icon.bin" in diff.binary_files
    bin_fc = next(fc for fc in diff.file_changes if fc.effective_path == "assets/icon.bin")
    assert bin_fc.is_binary is True
    assert bin_fc.hunks == ()

    blob_x = read_blob_text(repo_dir, x_sha, "mod.py", branch=BranchSide.BRANCH_X)
    assert blob_x.exists is True
    assert "return 2" in (blob_x.text or "")
    assert "UNCOMMITTED_DIRTY" not in (blob_x.text or "")

    blob_bin = read_blob_text(repo_dir, x_sha, "assets/icon.bin", branch=BranchSide.BRANCH_X)
    assert blob_bin.is_binary is True
    assert blob_bin.text is None
    assert blob_bin.diagnostic is not None

    with pytest.raises(GitOperationError):
        resolve_commit_sha(repo_dir, "nonexistent-ref-xyz")
