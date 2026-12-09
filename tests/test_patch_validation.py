"""Tests for CP3 candidate patch validation and post-application workspace inspection."""

from __future__ import annotations

from pathlib import Path

import pytest

from mergeflow.errors import PatchValidationError
from mergeflow.execution.models import ExecutionPolicy
from mergeflow.execution.patch_validator import (
    compute_sha256,
    validate_candidate_patch,
    verify_applied_workspace,
)
from mergeflow.execution.workspace import prepare_candidate_workspace
from mergeflow.repository.workspace import compute_unified_diff


def test_patch_validation_allows_clean_diff_and_rejects_disallowed_or_oversized() -> None:
    """Validate unified diffs against allowlists, traversal, size, and parent consistency."""
    policy = ExecutionPolicy(max_patch_bytes=2048, max_changed_files=1, max_changed_lines=10)
    before = "def price():\n    return 100\n"
    after = "def price():\n    return 150\n"
    good_diff = compute_unified_diff({"app/store.py": before}, {"app/store.py": after})

    res_ok = validate_candidate_patch(
        good_diff,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy-1",
        expected_parent_ref="sha-xy-1",
    )
    assert res_ok.valid is True
    assert res_ok.target_paths == ("app/store.py",)
    assert res_ok.changed_files_count == 1
    assert res_ok.changed_lines_count == 2

    # Duplicate patch hash flagged
    res_dup = validate_candidate_patch(
        good_diff,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy-1",
        expected_parent_ref="sha-xy-1",
        seen_patch_hashes={compute_sha256(good_diff)},
    )
    assert res_dup.is_duplicate_patch is True

    # Parent mismatch
    res_bad_parent = validate_candidate_patch(
        good_diff,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="wrong-sha",
        expected_parent_ref="sha-xy-1",
    )
    assert res_bad_parent.valid is False
    assert any("parent_ref_mismatch" in r for r in res_bad_parent.rejection_reasons)

    # Disallowed/protected paths rejected
    for forbidden_path in (
        "src/mergeflow/pilot/scenarios.py",
        "src/mergeflow/verification/gate.py",
        ".env",
        "checkpoints/CP1/protocol.json",
        ".git/config",
        "../escape.py",
    ):
        bad_diff = f"--- a/{forbidden_path}\n+++ b/{forbidden_path}\n@@ -1 +1 @@\n-old\n+new\n"
        res = validate_candidate_patch(
            bad_diff,
            allowed_paths=("app/store.py",),
            policy=policy,
            parent_ref="sha-xy-1",
        )
        assert res.valid is False

    # Oversized changed lines rejected
    many_lines = "\n".join(f"x_{i} = {i}" for i in range(25)) + "\n"
    big_diff = compute_unified_diff({"app/store.py": before}, {"app/store.py": many_lines})
    res_big = validate_candidate_patch(
        big_diff,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="sha-xy-1",
    )
    assert res_big.valid is False
    assert any("exceeds_max_changed_lines" in r for r in res_big.rejection_reasons)


def test_workspace_verification_catches_syntax_errors_and_unauthorized_files(
    tmp_path: Path,
) -> None:
    """Inspect applied workspace files for unauthorized writes, syntax errors, and cleanup."""
    base_files = {"app/store.py": "def ok():\n    return 1\n"}
    bad_syntax_diff = compute_unified_diff(base_files, {"app/store.py": "def ok(:\n    return 1\n"})
    with (
        pytest.raises(PatchValidationError, match="python syntax error"),
        prepare_candidate_workspace(
            candidate_id="bad_syn",
            parent_ref="xy",
            parent_files=base_files,
            patch_diff=bad_syntax_diff,
            patch_hash=compute_sha256(bad_syntax_diff),
            allowed_paths=("app/store.py",),
        ),
    ):
        pass

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "app").mkdir()
    (ws / "app" / "store.py").write_text("def ok():\n    return 2\n", encoding="utf-8")
    (ws / ".env").write_text("SECRET=leak\n", encoding="utf-8")
    ok, _h, err, _mods = verify_applied_workspace(
        base_files=base_files,
        workspace_dir=ws,
        allowed_paths=("app/store.py",),
    )
    assert ok is False
    assert "forbidden file" in err


def test_prepare_candidate_workspace_normalizes_missing_trailing_newline() -> None:
    """Valid unified diffs missing a final newline apply cleanly via git apply."""
    base_files = {"app/store.py": "def ok():\n    return 1\n"}
    diff = compute_unified_diff(base_files, {"app/store.py": "def ok():\n    return 2\n"}).rstrip(
        "\n"
    )
    assert not diff.endswith("\n")
    with prepare_candidate_workspace(
        candidate_id="no_eof_nl",
        parent_ref="xy",
        parent_files=base_files,
        patch_diff=diff,
        patch_hash=compute_sha256(diff),
        allowed_paths=("app/store.py",),
    ) as (ws_dir, spec):
        assert (ws_dir / "app" / "store.py").read_text(
            encoding="utf-8"
        ) == "def ok():\n    return 2\n"
        assert spec.modified_paths == ("app/store.py",)


def test_patch_validation_rejects_dev_null_headers_but_allows_dev_null_in_hunks() -> None:
    """Reject /dev/null file headers while permitting /dev/null strings in hunks."""
    policy = ExecutionPolicy(max_patch_bytes=4096, max_changed_files=1, max_changed_lines=10)

    bare_delete_diff = (
        "--- a/app/store.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-def ok():\n-    return 1\n"
    )
    res_del = validate_candidate_patch(
        bare_delete_diff,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="xy",
    )
    assert res_del.valid is False
    assert any("+++ /dev/null" in r for r in res_del.rejection_reasons)

    bare_create_diff = (
        "--- /dev/null\t2026-12-08 00:00:00\n"
        "+++ b/app/store.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+def ok():\n"
        "+    return 1\n"
    )
    res_cre = validate_candidate_patch(
        bare_create_diff,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="xy",
    )
    assert res_cre.valid is False
    assert any("--- /dev/null" in r for r in res_cre.rejection_reasons)

    git_deleted_mode_diff = (
        "diff --git a/app/store.py b/app/store.py\n"
        "deleted file mode 100644\n"
        "--- a/app/store.py\n"
        "+++ /dev/null\n"
        "@@ -1 +0,0 @@\n"
        "-x = 1\n"
    )
    res_git_del = validate_candidate_patch(
        git_deleted_mode_diff,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="xy",
    )
    assert res_git_del.valid is False
    assert any("deleted file mode" in r for r in res_git_del.rejection_reasons)

    harmless_code_diff = (
        "--- a/app/store.py\n"
        "+++ b/app/store.py\n"
        "@@ -1,2 +1,2 @@\n"
        "-TARGET = '/tmp/out'\n"
        "+TARGET = '/dev/null'\n"
        " def ok(): return TARGET\n"
    )
    res_harmless = validate_candidate_patch(
        harmless_code_diff,
        allowed_paths=("app/store.py",),
        policy=policy,
        parent_ref="xy",
    )
    assert res_harmless.valid is True
