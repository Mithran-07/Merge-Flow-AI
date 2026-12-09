"""Tests for symbol indexing and Git-hunk-to-AST changed-symbol localization."""

from __future__ import annotations

from pathlib import Path

from mergeflow.intelligence.ast_analyzer import parse_python_module
from mergeflow.intelligence.diff_analyzer import extract_branch_diff
from mergeflow.intelligence.models import BranchSide, ResolutionStatus, SymbolChangeKind, SymbolKind
from mergeflow.intelligence.symbol_index import (
    build_revision_symbol_index,
    localize_symbol_changes,
)
from mergeflow.repository.git import SYNTHETIC_AUTHOR_EMAIL, SYNTHETIC_AUTHOR_NAME, run_git


def _setup_two_commits(
    tmp_path: Path, base_code: str, x_code: str, *, rel_path: str = "app/mod.py"
) -> tuple[Path, str, str]:
    repo = tmp_path / "repo"
    repo.mkdir()
    run_git(["init", "-b", "main"], cwd=repo)
    run_git(["config", "user.name", SYNTHETIC_AUTHOR_NAME], cwd=repo)
    run_git(["config", "user.email", SYNTHETIC_AUTHOR_EMAIL], cwd=repo)
    run_git(["config", "commit.gpgsign", "false"], cwd=repo)

    f = repo / rel_path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(base_code, encoding="utf-8")
    run_git(["add", "-A"], cwd=repo)
    run_git(["commit", "-m", "base"], cwd=repo)
    base_sha = run_git(["rev-parse", "HEAD"], cwd=repo).stdout.strip()

    f.write_text(x_code, encoding="utf-8")
    run_git(["add", "-A"], cwd=repo)
    run_git(["commit", "-m", "x"], cwd=repo)
    x_sha = run_git(["rev-parse", "HEAD"], cwd=repo).stdout.strip()
    return repo, base_sha, x_sha


def _localize(
    repo: Path, base_sha: str, x_sha: str, base_code: str, x_code: str, rel_path: str = "app/mod.py"
):
    diff = extract_branch_diff(
        repo, branch=BranchSide.BRANCH_X, base_sha=base_sha, target_sha=x_sha
    )
    idx_b = build_revision_symbol_index(
        revision_sha=base_sha,
        branch=BranchSide.BASE,
        parsed_modules=[
            parse_python_module(
                source_text=base_code, revision_sha=base_sha, branch=BranchSide.BASE, path=rel_path
            )
        ],
    )
    idx_x = build_revision_symbol_index(
        revision_sha=x_sha,
        branch=BranchSide.BRANCH_X,
        parsed_modules=[
            parse_python_module(
                source_text=x_code, revision_sha=x_sha, branch=BranchSide.BRANCH_X, path=rel_path
            )
        ],
    )
    return localize_symbol_changes(
        branch=BranchSide.BRANCH_X, diff_summary=diff, base_index=idx_b, branch_index=idx_x
    )


def test_changed_line_localization_excludes_unchanged_siblings_and_enclosing_class(
    tmp_path: Path,
) -> None:
    """Verify localization selects touched methods only, skipping siblings & parent ClassDef."""
    base_code = """class Store:
    def untouched(self) -> int:
        return 1

    def target(self, x: int) -> int:
        return x + 1

    def to_remove(self) -> int:
        return 0
"""
    x_code = """class Store:
    def untouched(self) -> int:
        return 1

    def target(self, x: int) -> int:
        return x + 10

    def newly_added(self) -> int:
        return 42
"""
    repo, b_sha, x_sha = _setup_two_commits(tmp_path, base_code, x_code)
    changes = _localize(repo, b_sha, x_sha, base_code, x_code)
    by_name = {c.qualified_name: c for c in changes}

    assert "app.mod.Store" not in by_name
    assert "app.mod.Store.untouched" not in by_name
    assert by_name["app.mod.Store.target"].change_kind == SymbolChangeKind.MODIFIED
    assert by_name["app.mod.Store.target"].structural_changed is True
    assert by_name["app.mod.Store.to_remove"].change_kind == SymbolChangeKind.REMOVED
    assert by_name["app.mod.Store.newly_added"].change_kind == SymbolChangeKind.ADDED


def test_formatting_only_and_potential_rename_detection(tmp_path: Path) -> None:
    """Verify whitespace/comment edits differ cleanly from structural & renamed symbols."""
    base_code = """def alpha(x: int) -> int:
    return x + 1

def old_name(val: int) -> int:
    return val * 2
"""
    x_code = """def alpha(
    x: int,  # formatting and comment only
) -> int:
    return (x + 1)


def new_name(val: int) -> int:
    return val * 2
"""
    repo, b_sha, x_sha = _setup_two_commits(tmp_path, base_code, x_code)
    changes = _localize(repo, b_sha, x_sha, base_code, x_code)
    by_name = {c.qualified_name: c for c in changes}

    fmt = by_name["app.mod.alpha"]
    assert fmt.change_kind == SymbolChangeKind.FORMATTING_ONLY
    assert fmt.textual_changed is True
    assert fmt.structural_changed is False
    assert "not proven" in fmt.uncertainty

    ren = by_name["app.mod.new_name"]
    assert ren.change_kind == SymbolChangeKind.POTENTIALLY_RENAMED
    assert ren.renamed_from == "app.mod.old_name"
    assert ren.resolution_status == ResolutionStatus.PARTIAL


def test_module_top_level_import_change_is_localized(tmp_path: Path) -> None:
    """Verify changes outside functions/classes localize to MODULE symbol."""
    base_code = "import json\n\ndef fn() -> int:\n    return 1\n"
    x_code = "import json\nimport math\n\ndef fn() -> int:\n    return 1\n"
    repo, b_sha, x_sha = _setup_two_commits(tmp_path, base_code, x_code)
    changes = _localize(repo, b_sha, x_sha, base_code, x_code)
    assert len(changes) == 1
    assert changes[0].kind == SymbolKind.MODULE
    assert changes[0].qualified_name == "app.mod"
    assert changes[0].change_kind == SymbolChangeKind.MODIFIED
