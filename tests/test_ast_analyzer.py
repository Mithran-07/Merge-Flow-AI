"""Tests for pure Python AST parsing, qualified symbols, and error diagnostics."""

from __future__ import annotations

from pathlib import Path

from mergeflow.intelligence.ast_analyzer import parse_python_module
from mergeflow.intelligence.diff_analyzer import read_blob_text
from mergeflow.intelligence.models import BranchSide, SymbolKind
from mergeflow.repository.git import SYNTHETIC_AUTHOR_EMAIL, SYNTHETIC_AUTHOR_NAME, run_git


def test_ast_extracts_nested_async_methods_decorators_and_qualified_ids() -> None:
    """Verify extraction of classes, async/sync functions, methods, nested defs, decorators."""
    source = '''"""Module header."""

from __future__ import annotations

def top_fn(a: int, b: str = "x") -> bool:
    def inner_helper(flag: int) -> int:
        return flag + 1
    return inner_helper(a) > 0

def cache_dec(fn):
    return fn

class Service:
    @cache_dec
    async def fetch_item(self, item_id: int) -> str:
        global CACHE_COUNTER
        CACHE_COUNTER += 1
        return str(item_id)
'''
    parsed = parse_python_module(
        source_text=source,
        revision_sha="abc12345" * 5,
        branch=BranchSide.BRANCH_X,
        path="app/svc.py",
    )
    assert parsed.parse_succeeded is True
    assert parsed.diagnostics == ()

    by_q = {s.identity.qualified_name: s for s in parsed.symbols}
    assert by_q["app.svc"].identity.kind == SymbolKind.MODULE
    assert by_q["app.svc.top_fn"].identity.kind == SymbolKind.FUNCTION
    assert by_q["app.svc.top_fn"].parameters == ("a", "b")
    assert by_q["app.svc.top_fn"].return_annotation == "bool"
    assert by_q["app.svc.top_fn.inner_helper"].identity.kind == SymbolKind.FUNCTION
    assert by_q["app.svc.Service"].identity.kind == SymbolKind.CLASS
    async_m = by_q["app.svc.Service.fetch_item"]
    assert async_m.identity.kind == SymbolKind.ASYNC_METHOD
    assert async_m.decorators == ("cache_dec",)
    assert async_m.global_names == ("CACHE_COUNTER",)


def test_duplicate_symbol_names_across_modules_remain_distinct() -> None:
    """Verify duplicate short function names keep module-qualified separation."""
    src_a = "def calculate(x: int) -> int:\n    return x + 1\n"
    src_b = "def calculate(x: int) -> int:\n    return x + 2\n"
    mod_a = parse_python_module(
        source_text=src_a, revision_sha="a" * 40, branch=BranchSide.BASE, path="alpha/calc.py"
    )
    mod_b = parse_python_module(
        source_text=src_b, revision_sha="a" * 40, branch=BranchSide.BASE, path="beta/calc.py"
    )
    q_a = {s.identity.qualified_name for s in mod_a.symbols}
    q_b = {s.identity.qualified_name for s in mod_b.symbols}
    assert "alpha.calc.calculate" in q_a
    assert "beta.calc.calculate" in q_b
    assert q_a.isdisjoint(q_b)


def test_syntax_decode_and_oversized_diagnostics(tmp_path: Path) -> None:
    """Verify invalid syntax, decode error, and oversized files emit explicit diagnostics."""
    bad = parse_python_module(
        source_text="def broken(:\n    pass\n",
        revision_sha="b" * 40,
        branch=BranchSide.BRANCH_Y,
        path="app/broken.py",
    )
    assert bad.parse_succeeded is False
    assert bad.symbols == ()
    assert len(bad.diagnostics) == 1
    assert bad.diagnostics[0].category == "python_syntax_error"

    repo = tmp_path / "repo"
    repo.mkdir()
    run_git(["init", "-b", "main"], cwd=repo)
    run_git(["config", "user.name", SYNTHETIC_AUTHOR_NAME], cwd=repo)
    run_git(["config", "user.email", SYNTHETIC_AUTHOR_EMAIL], cwd=repo)
    run_git(["config", "commit.gpgsign", "false"], cwd=repo)
    (repo / "bad_utf8.py").write_bytes(b"x = '\xff\xfe'\n")
    (repo / "huge.py").write_text("a = 1\n" * 200, encoding="utf-8")
    run_git(["add", "-A"], cwd=repo)
    run_git(["commit", "-m", "init"], cwd=repo)
    sha = run_git(["rev-parse", "HEAD"], cwd=repo).stdout.strip()

    dec_res = read_blob_text(repo, sha, "bad_utf8.py", branch=BranchSide.BRANCH_X)
    assert dec_res.decode_error is True
    assert dec_res.text is None
    assert dec_res.diagnostic is not None
    assert dec_res.diagnostic.category == "decode_failure"

    over_res = read_blob_text(repo, sha, "huge.py", branch=BranchSide.BRANCH_X, max_file_bytes=64)
    assert over_res.oversized is True
    assert over_res.text is None
    assert over_res.diagnostic is not None
    assert over_res.diagnostic.category == "oversized_input_file"
