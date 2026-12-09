"""Tests for import, call, and scoped shared-state dependency analyzers."""

from __future__ import annotations

from mergeflow.intelligence.ast_analyzer import parse_python_module
from mergeflow.intelligence.dependency_analyzer import analyze_revision_dependencies
from mergeflow.intelligence.models import BranchSide, ResolutionStatus, StateAccessKind
from mergeflow.intelligence.symbol_index import build_revision_symbol_index


def test_imports_calls_dynamic_unresolved_and_scoped_shared_state() -> None:
    """Verify local/aliased/relative/external imports, calls, unresolved dispatch, state scope."""
    rev = "c" * 40
    helper_src = "def step_one(x: int) -> int:\n    return x + 1\n"
    sub_src = """import json
from . import helper as h_mod
from .helper import step_one as s1
from .missing_mod import nope

GLOBAL_STORE = {}

class Alpha:
    def __init__(self) -> None:
        self._cache = {}
        self.counter = 0

    def local_method(self, v: int) -> int:
        return v + 1

    def run(self, obj: object, attr: str) -> int:
        global GLOBAL_STORE
        self.counter += 1
        GLOBAL_STORE["k"] = s1(1)
        h_mod.step_one(2)
        self.local_method(3)
        getattr(obj, attr)()
        return int(self._cache.get("k", 0))

class Beta:
    def __init__(self) -> None:
        self._cache = {}

    def mutate(self) -> None:
        self._cache["x"] = 10
        self._cache.clear()
"""
    tracked = ("pkg/__init__.py", "pkg/helper.py", "pkg/sub.py")
    mods = [
        parse_python_module(
            source_text="", revision_sha=rev, branch=BranchSide.BRANCH_X, path="pkg/__init__.py"
        ),
        parse_python_module(
            source_text=helper_src,
            revision_sha=rev,
            branch=BranchSide.BRANCH_X,
            path="pkg/helper.py",
        ),
        parse_python_module(
            source_text=sub_src, revision_sha=rev, branch=BranchSide.BRANCH_X, path="pkg/sub.py"
        ),
    ]
    idx = build_revision_symbol_index(
        revision_sha=rev, branch=BranchSide.BRANCH_X, parsed_modules=mods
    )
    bundle = analyze_revision_dependencies(
        revision_sha=rev, branch=BranchSide.BRANCH_X, tracked_paths=tracked, symbol_index=idx
    )

    imp_map = {(i.imported_module, i.imported_symbol): i for i in bundle.imports}
    assert imp_map[("json", None)].resolution_status == ResolutionStatus.EXTERNAL
    assert imp_map[("pkg", "helper")].resolution_status == ResolutionStatus.RESOLVED
    assert imp_map[("pkg", "helper")].resolved_target == "pkg.helper"
    assert imp_map[("pkg.helper", "step_one")].resolution_status == ResolutionStatus.RESOLVED
    assert imp_map[("pkg.helper", "step_one")].resolved_target == "pkg.helper.step_one"
    assert imp_map[("pkg.missing_mod", "nope")].resolution_status == ResolutionStatus.UNRESOLVED

    resolved_targets = {
        c.target_symbol for c in bundle.calls if c.resolution_status == ResolutionStatus.RESOLVED
    }
    assert "pkg.helper.step_one" in resolved_targets
    assert "pkg.sub.Alpha.local_method" in resolved_targets

    unresolved_calls = [
        c for c in bundle.calls if c.resolution_status == ResolutionStatus.UNRESOLVED
    ]
    assert any("getattr" in c.call_expression and c.is_dynamic for c in unresolved_calls)

    alpha_cache_ids = {s.resource_id for s in bundle.shared_states if "Alpha" in s.scope_name}
    beta_cache_ids = {s.resource_id for s in bundle.shared_states if "Beta" in s.scope_name}
    assert "state:pkg.sub.Alpha._cache" in alpha_cache_ids
    assert "state:pkg.sub.Beta._cache" in beta_cache_ids
    assert alpha_cache_ids.isdisjoint(beta_cache_ids)

    alpha_kinds = {s.access_kind for s in bundle.shared_states if s.symbol == "pkg.sub.Alpha.run"}
    assert StateAccessKind.MUTATE in alpha_kinds
    assert StateAccessKind.COLLECTION_UPDATE in alpha_kinds
    beta_kinds = {s.access_kind for s in bundle.shared_states if s.symbol == "pkg.sub.Beta.mutate"}
    assert StateAccessKind.CLEAR in beta_kinds
