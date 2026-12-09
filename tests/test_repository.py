"""Tests for synthetic Git fixture creation, merge conflict handling, and safety."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from mergeflow.errors import (
    GitOperationError,
    InfrastructureError,
    PatchApplicationError,
    PatchValidationError,
)
from mergeflow.models import RunOutcome
from mergeflow.repository.git import (
    SYNTHETIC_AUTHOR_EMAIL,
    SYNTHETIC_AUTHOR_NAME,
    assert_disposable_fixture_path,
    run_git,
)
from mergeflow.repository.workspace import (
    RepositoryManager,
    SyntheticRepoBuilder,
    compute_unified_diff,
)


def test_synthetic_repo_build_and_ancestry(tmp_path: Path) -> None:
    """Verify real Git B, X, Y, XY commits, merge-base, and independent ancestry."""
    builder = SyntheticRepoBuilder()
    repo_dir = tmp_path / "fixture_repo"
    info = builder.build_fixture_repo(
        scenario_id="TEST-001",
        repo_dir=repo_dir,
        base_files={"app.py": "def a():\n    return 1\n\ndef b():\n    return 2\n"},
        branch_x_files={"app.py": "def a():\n    return 10\n\ndef b():\n    return 2\n"},
        branch_y_files={"app.py": "def a():\n    return 1\n\ndef b():\n    return 20\n"},
    )
    assert info.merge_clean is True
    assert info.combined_sha is not None
    assert info.merge_base_sha == info.base_sha
    assert len({info.base_sha, info.branch_x_sha, info.branch_y_sha, info.combined_sha}) == 4

    rm = RepositoryManager(repo_dir)
    ok, detail = rm.validate_independent_ancestry("branch-x", "branch-y", expected_base="main")
    assert ok is True
    assert detail == "independent_branches"

    author = run_git(["log", "-1", "--format=%an <%ae>", info.branch_x_sha], cwd=repo_dir).stdout
    assert author.strip() == f"{SYNTHETIC_AUTHOR_NAME} <{SYNTHETIC_AUTHOR_EMAIL}>"


def test_textual_conflict_detected_without_resolution(tmp_path: Path) -> None:
    """Verify overlapping edits return UNSUPPORTED_TEXTUAL_CONFLICT cleanly."""
    builder = SyntheticRepoBuilder()
    repo_dir = tmp_path / "conflict_repo"
    info = builder.build_fixture_repo(
        scenario_id="CONFLICT-001",
        repo_dir=repo_dir,
        base_files={"app.py": "VALUE = 1\n"},
        branch_x_files={"app.py": "VALUE = 2\n"},
        branch_y_files={"app.py": "VALUE = 3\n"},
    )
    assert info.merge_clean is False
    assert info.combined_sha is None
    assert info.outcome == RunOutcome.UNSUPPORTED_TEXTUAL_CONFLICT
    assert "app.py" in info.conflict_files


def test_invalid_git_ref_raises(tmp_path: Path) -> None:
    """Resolving a nonexistent Git ref should raise GitOperationError."""
    builder = SyntheticRepoBuilder()
    repo_dir = tmp_path / "ref_repo"
    builder.build_fixture_repo(
        scenario_id="REF-001",
        repo_dir=repo_dir,
        base_files={"app.py": "X = 1\n"},
        branch_x_files={"app.py": "X = 1\nY = 2\n"},
        branch_y_files={"app.py": "Z = 3\nX = 1\n"},
    )
    rm = RepositoryManager(repo_dir)
    with pytest.raises(GitOperationError):
        rm.resolve_ref("nonexistent-branch-name")


def test_patch_validation_and_application_failures(tmp_path: Path) -> None:
    """Verify path-traversal/disallowed paths and broken diffs fail explicitly."""
    builder = SyntheticRepoBuilder()
    repo_dir = tmp_path / "patch_repo"
    info = builder.build_fixture_repo(
        scenario_id="PATCH-001",
        repo_dir=repo_dir,
        base_files={"app/mod.py": "def f():\n    return 1\n\ndef g():\n    return 2\n"},
        branch_x_files={"app/mod.py": "def f():\n    return 10\n\ndef g():\n    return 2\n"},
        branch_y_files={"app/mod.py": "def f():\n    return 1\n\ndef g():\n    return 20\n"},
    )
    rm = RepositoryManager(repo_dir)
    assert info.combined_sha is not None

    with rm.checkout_disposable_snapshot(info.combined_sha) as snap:
        traversal_diff = (
            "diff --git a/../evil.py b/../evil.py\n"
            "--- a/../evil.py\n+++ b/../evil.py\n@@ -1 +1 @@\n-a\n+b\n"
        )
        with pytest.raises(PatchValidationError):
            rm.apply_candidate_patch(snap, traversal_diff, allowed_paths=("app/mod.py",))

        disallowed_diff = compute_unified_diff(
            {"tests/secret.py": "A = 1\n"},
            {"tests/secret.py": "A = 2\n"},
        )
        with pytest.raises(PatchValidationError):
            rm.apply_candidate_patch(snap, disallowed_diff, allowed_paths=("app/mod.py",))

        broken_diff = (
            "diff --git a/app/mod.py b/app/mod.py\n"
            "--- a/app/mod.py\n+++ b/app/mod.py\n@@ -1,2 +1,2 @@\n-NONEXISTENT\n+OTHER\n"
        )
        with pytest.raises(PatchApplicationError):
            rm.apply_candidate_patch(snap, broken_diff, allowed_paths=("app/mod.py",))


def test_main_workspace_mutation_blocked_and_preserved() -> None:
    """Assert disposable fixture guard refuses the main project workspace and src/."""
    main_root = Path(__file__).resolve().parents[1]
    with pytest.raises(InfrastructureError):
        assert_disposable_fixture_path(main_root, main_repo_root=main_root)
    with pytest.raises(InfrastructureError):
        assert_disposable_fixture_path(main_root / "src", main_repo_root=main_root)

    # Confirm allowed inside tmp/
    allowed = assert_disposable_fixture_path(
        main_root / "tmp" / "synthetic_test",
        main_repo_root=main_root,
    )
    assert allowed.name == "synthetic_test"


def test_git_command_timeout_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify subprocess timeouts surface explicitly as timed_out GitOperationError."""

    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=["git", "status"], timeout=0.1)

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(GitOperationError) as exc_info:
        run_git(["status"], cwd=tmp_path, timeout=0.1)
    assert exc_info.value.timed_out is True
