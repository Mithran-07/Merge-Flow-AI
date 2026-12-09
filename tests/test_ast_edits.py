"""Tests for CP5 immutable AST source anchors and AST-guided diff synthesis."""

from __future__ import annotations

import hashlib

from mergeflow.execution.ast_edits import apply_ast_guided_edits
from mergeflow.execution.models import (
    AstEditOperation,
    AstGuidedEdit,
    ExecutionPolicy,
)
from mergeflow.execution.source_anchors import (
    build_source_anchor_table,
    compute_files_content_sha256,
)
from mergeflow.execution.workspace import prepare_candidate_workspace

SAMPLE_STORE = '''"""Sample store module."""


def helper_sum(a: int, b: int) -> int:
    total = a + b
    return total


def log_calls(fn):
    return fn


class PriceService:
    """Service class."""

    def __init__(self, conn) -> None:
        self.conn = conn
        self.cache: dict[int, int] = {}

    @log_calls
    def get_price(self, pid: int) -> int:
        if pid in self.cache:
            return self.cache[pid]
        val = pid * 10
        self.cache[pid] = val
        return val

    def update_bulk(self, ids: list[int], delta: int) -> int:
        for pid in ids:
            self.cache[pid] = self.cache.get(pid, 0) + delta
        return len(ids)
'''


def _find_anchor(table, *, suffix: str, scope: str | None = None):
    matches = [
        a
        for a in table.anchors
        if a.symbol.endswith(suffix) and (scope is None or a.scope_kind == scope)
    ]
    assert matches, f"Missing anchor ending with {suffix!r}"
    return matches[0]


def test_anchor_table_extracts_functions_methods_and_statements() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(
        files_by_path=files, parent_ref="XY", allowed_paths=("app/store.py",)
    )
    fn_anc = _find_anchor(table, suffix=".helper_sum", scope="function")
    meth_anc = _find_anchor(table, suffix=".PriceService.get_price", scope="method")
    stmts = table.statement_anchors(symbol_prefix="app.store.PriceService.update_bulk")
    assert fn_anc.operation_hint == "replace_function"
    assert meth_anc.operation_hint == "replace_method"
    assert meth_anc.has_decorators is True
    assert len(stmts) >= 2
    assert fn_anc.to_model_dict()["source_sha256"] == fn_anc.source_sha256


def test_anchor_ids_and_hashes_are_deterministic_across_dict_order() -> None:
    files_a = {
        "b.py": "def f_b() -> int:\n    return 2\n",
        "a.py": "def f_a() -> int:\n    return 1\n",
    }
    files_b = {"a.py": files_a["a.py"], "b.py": files_a["b.py"]}
    t1 = build_source_anchor_table(files_by_path=files_a, parent_ref="XY")
    t2 = build_source_anchor_table(files_by_path=files_b, parent_ref="XY")
    assert [a.anchor_id for a in t1.anchors] == [a.anchor_id for a in t2.anchors]
    assert [a.stable_key for a in t1.anchors] == [a.stable_key for a in t2.anchors]
    assert t1.parent_content_sha256 == t2.parent_content_sha256


def test_utf8_multibyte_column_mapping_and_crlf_preservation() -> None:
    src_crlf = 'def greet() -> str:\r\n    msg = "héllo — 世界"\r\n    return msg\r\n'
    files = {"app/i18n.py": src_crlf}
    table = build_source_anchor_table(
        files_by_path=files, parent_ref="XY", allowed_paths=("app/i18n.py",)
    )
    fn_anc = _find_anchor(table, suffix=".greet", scope="function")
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fn_anc.anchor_id,
                expected_source_sha256=fn_anc.source_sha256,
                replacement_source=(
                    'def greet() -> str:\n    msg = "updated — 世界"\n    return msg'
                ),
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/i18n.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is True
    assert 'msg = "updated — 世界"\r\n' in res.updated_files["app/i18n.py"]


def test_decorator_preservation_on_replace_method() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(
        files_by_path=files, parent_ref="XY", allowed_paths=("app/store.py",)
    )
    meth = _find_anchor(table, suffix=".get_price", scope="method")
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth.anchor_id,
                expected_source_sha256=meth.source_sha256,
                replacement_source=(
                    "def get_price(self, pid: int) -> int:\n"
                    "    return self.cache.setdefault(pid, pid * 10)"
                ),
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is True
    assert (
        "@log_calls\n    def get_price(self, pid: int) -> int:" in res.updated_files["app/store.py"]
    )

    # Supplying duplicate decorator in replacement must be rejected cleanly
    bad = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth.anchor_id,
                replacement_source=(
                    "@log_calls\ndef get_price(self, pid: int) -> int:\n    return 1"
                ),
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert bad.valid is False
    assert any("decorators_preserved_outside_anchor" in r for r in bad.rejection_reasons)


def test_inline_shared_line_statement_detection_and_rejection() -> None:
    files = {"app/inline.py": "def fn(x: int) -> int:\n    a = x + 1; b = a * 2\n    return b\n"}
    table = build_source_anchor_table(
        files_by_path=files, parent_ref="XY", allowed_paths=("app/inline.py",)
    )
    stmts = table.statement_anchors(symbol_prefix="app.inline.fn")
    inline_stmts = [s for s in stmts if s.inline_shared_line]
    assert len(inline_stmts) >= 2
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.INSERT_AFTER_STATEMENT,
                anchor_id=inline_stmts[0].anchor_id,
                replacement_source="c = 1",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/inline.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is False
    assert any("ambiguous_inline_statement_span" in r for r in res.rejection_reasons)


def test_replace_function_and_method_indentation_normalization() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(
        files_by_path=files, parent_ref="XY", allowed_paths=("app/store.py",)
    )
    meth = _find_anchor(table, suffix=".update_bulk", scope="method")
    # Pre-indented replacement (4 spaces) should normalize cleanly just like 0-indented code
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth.anchor_id,
                replacement_source=(
                    "    def update_bulk(self, ids: list[int], delta: int) -> int:\n"
                    "        return len(ids)"
                ),
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is True
    assert (
        "    def update_bulk(self, ids: list[int], delta: int) -> int:\n        return len(ids)"
        in (res.updated_files["app/store.py"])
    )

    # Also test 0-space def with 8-space body for a 4-space class method (normalizes to 8 spaces)
    res_body8 = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth.anchor_id,
                expected_source_sha256=meth.source_sha256[:12],
                replacement_source=(
                    "def update_bulk(self, ids: list[int], delta: int) -> int:\n"
                    "        self.cache.clear()\n"
                    "        return len(ids)"
                ),
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res_body8.valid is True
    assert (
        "        self.cache.clear()\n        return len(ids)"
        in (res_body8.updated_files["app/store.py"])
    )
    assert "            self.cache.clear()" not in res_body8.updated_files["app/store.py"]


def test_replace_statement_insert_before_and_after_statement() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(
        files_by_path=files, parent_ref="XY", allowed_paths=("app/store.py",)
    )
    stmts = table.statement_anchors(symbol_prefix="app.store.helper_sum")
    assign_stmt = stmts[0]
    ret_stmt = stmts[1]
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_STATEMENT,
                anchor_id=assign_stmt.anchor_id,
                replacement_source="total = (a + b) * 1",
            ),
            AstGuidedEdit(
                operation=AstEditOperation.INSERT_BEFORE_STATEMENT,
                anchor_id=ret_stmt.anchor_id,
                replacement_source="assert total >= 0 or True",
            ),
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is True
    updated = res.updated_files["app/store.py"]
    assert "total = (a + b) * 1\n    assert total >= 0 or True\n    return total" in updated

    res_after = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.INSERT_AFTER_STATEMENT,
                anchor_id=assign_stmt.anchor_id,
                replacement_source="total += 0",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res_after.valid is True
    assert (
        "total = a + b\n    total += 0\n    return total" in res_after.updated_files["app/store.py"]
    )


def test_multi_edit_bottom_up_application_in_single_file() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(
        files_by_path=files, parent_ref="XY", allowed_paths=("app/store.py",)
    )
    fn_anc = _find_anchor(table, suffix=".helper_sum", scope="function")
    meth_anc = _find_anchor(table, suffix=".update_bulk", scope="method")
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth_anc.anchor_id,
                replacement_source=(
                    "def update_bulk(self, ids: list[int], delta: int) -> int:\n"
                    "    self.cache.clear()\n"
                    "    return len(ids)"
                ),
            ),
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fn_anc.anchor_id,
                replacement_source="def helper_sum(a: int, b: int) -> int:\n    return a + b",
            ),
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is True
    assert res.edits_applied_count == 2


def test_reject_syntax_error_in_replacement_source() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(files_by_path=files, parent_ref="XY")
    fn_anc = _find_anchor(table, suffix=".helper_sum", scope="function")
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fn_anc.anchor_id,
                replacement_source="def helper_sum(:\n    pass",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is False
    assert any("invalid_replacement_syntax" in r for r in res.rejection_reasons)


def test_reject_symbol_rename_and_scope_mismatch() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(files_by_path=files, parent_ref="XY")
    meth = _find_anchor(table, suffix=".update_bulk", scope="method")
    bad_rename = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth.anchor_id,
                replacement_source="def renamed_method(self):\n    return 0",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert bad_rename.valid is False
    assert any("protected_symbol_name_changed" in r for r in bad_rename.rejection_reasons)

    bad_scope = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=meth.anchor_id,
                replacement_source=(
                    "def update_bulk(self, ids: list[int], delta: int) -> int:\n    return 0"
                ),
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert bad_scope.valid is False
    assert any("operation_anchor_scope_mismatch" in r for r in bad_scope.rejection_reasons)


def test_reject_out_of_allowlist_and_forbidden_paths() -> None:
    files = {
        "app/store.py": SAMPLE_STORE,
        ".env": "SECRET=1\n",
        "app/other.py": "def x():\n    return 1\n",
    }
    table = build_source_anchor_table(files_by_path=files, parent_ref="XY")
    other_anc = _find_anchor(table, suffix="other.x", scope="function")
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=other_anc.anchor_id,
                replacement_source="def x():\n    return 2",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is False
    assert any("disallowed_target_path" in r for r in res.rejection_reasons)


def test_reject_unknown_anchor_hash_mismatch_and_stale_table() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(files_by_path=files, parent_ref="XY")
    fn_anc = _find_anchor(table, suffix=".helper_sum", scope="function")

    unknown = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id="anchor-999",
                replacement_source="def helper_sum(a, b):\n    return 0",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert unknown.valid is False
    assert any("unknown_source_anchor" in r for r in unknown.rejection_reasons)

    bad_sha = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fn_anc.anchor_id,
                expected_source_sha256="0" * 64,
                replacement_source="def helper_sum(a, b):\n    return 0",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert bad_sha.valid is False
    assert any("expected_source_sha256_mismatch" in r for r in bad_sha.rejection_reasons)

    short_sha = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fn_anc.anchor_id,
                expected_source_sha256=fn_anc.source_sha256[:6],
                replacement_source="def helper_sum(a, b):\n    return 0",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert short_sha.valid is False
    assert any("expected_source_sha256_mismatch" in r for r in short_sha.rejection_reasons)

    mutated_files = {"app/store.py": SAMPLE_STORE + "\n# changed\n"}
    stale = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fn_anc.anchor_id,
                replacement_source="def helper_sum(a, b):\n    return 0",
            )
        ],
        anchor_table=table,
        parent_files=mutated_files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert stale.valid is False
    assert any("stale_anchor_table_parent_content_mismatch" in r for r in stale.rejection_reasons)


def test_reject_overlapping_and_same_point_insertion_conflicts() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(files_by_path=files, parent_ref="XY")
    meth = _find_anchor(table, suffix=".update_bulk", scope="method")
    inner_stmt = table.statement_anchors(symbol_prefix="app.store.PriceService.update_bulk")[0]

    overlap = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth.anchor_id,
                replacement_source=(
                    "def update_bulk(self, ids: list[int], delta: int) -> int:\n    return 0"
                ),
            ),
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_STATEMENT,
                anchor_id=inner_stmt.anchor_id,
                replacement_source="return 1",
            ),
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert overlap.valid is False
    assert any("overlapping_or_conflicting_anchors" in r for r in overlap.rejection_reasons)

    # Same-point insertion using insert_after(s1) and insert_before(s2) when consecutive lines
    fn_stmts = table.statement_anchors(symbol_prefix="app.store.helper_sum")
    same_pt = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.INSERT_AFTER_STATEMENT,
                anchor_id=fn_stmts[0].anchor_id,
                replacement_source="x = 1",
            ),
            AstGuidedEdit(
                operation=AstEditOperation.INSERT_BEFORE_STATEMENT,
                anchor_id=fn_stmts[1].anchor_id,
                replacement_source="y = 2",
            ),
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert same_pt.valid is False
    assert any("ambiguous_same_point_insertions" in r for r in same_pt.rejection_reasons)


def test_reject_empty_edits_and_noop_diff() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(files_by_path=files, parent_ref="XY")
    fn_anc = _find_anchor(table, suffix=".helper_sum", scope="function")

    empty = apply_ast_guided_edits(
        edits=[],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert empty.valid is False
    assert "empty_ast_edits_list" in empty.rejection_reasons

    noop = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fn_anc.anchor_id,
                replacement_source=fn_anc.source_excerpt,
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert noop.valid is False
    assert any("no_op_ast_edit" in r for r in noop.rejection_reasons)


def test_reject_parent_ref_mismatch_on_anchor_table() -> None:
    files = {"app/store.py": SAMPLE_STORE}
    table = build_source_anchor_table(files_by_path=files, parent_ref="CAND-001")
    fn_anc = _find_anchor(table, suffix=".helper_sum", scope="function")
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fn_anc.anchor_id,
                replacement_source="def helper_sum(a: int, b: int) -> int:\n    return a - b",
            )
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert res.valid is False
    assert any("anchor_table_parent_ref_mismatch" in r for r in res.rejection_reasons)


def test_reject_exceeding_max_patch_bytes_and_max_changed_files() -> None:
    files = {
        "a.py": "def fa() -> int:\n    return 1\n",
        "b.py": "def fb() -> int:\n    return 2\n",
    }
    table = build_source_anchor_table(files_by_path=files, parent_ref="XY")
    fa = _find_anchor(table, suffix=".fa", scope="function")
    fb = _find_anchor(table, suffix=".fb", scope="function")
    res = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fa.anchor_id,
                replacement_source="def fa() -> int:\n    return 10",
            ),
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_FUNCTION,
                anchor_id=fb.anchor_id,
                replacement_source="def fb() -> int:\n    return 20",
            ),
        ],
        anchor_table=table,
        parent_files=files,
        allowed_paths=("a.py", "b.py"),
        policy=ExecutionPolicy(max_changed_files=1, max_patch_bytes=20),
        parent_ref="XY",
    )
    assert res.valid is False
    assert any("exceeds_max_changed_files" in r for r in res.rejection_reasons)
    assert any("ast_edits_exceed_max_bytes" in r for r in res.rejection_reasons)


def test_cumulative_xy_diff_synthesis_across_parent_lineage() -> None:
    xy_files = {"app/store.py": SAMPLE_STORE}
    xy_table = build_source_anchor_table(
        files_by_path=xy_files, parent_ref="XY", allowed_paths=("app/store.py",)
    )
    meth_xy = _find_anchor(xy_table, suffix=".update_bulk", scope="method")
    step1 = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth_xy.anchor_id,
                expected_source_sha256=meth_xy.source_sha256,
                replacement_source=(
                    "def update_bulk(self, ids: list[int], delta: int) -> int:\n"
                    "    self.cache.clear()\n"
                    "    return len(ids)"
                ),
            )
        ],
        anchor_table=xy_table,
        parent_files=xy_files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="XY",
    )
    assert step1.valid is True
    c1_files = dict(step1.updated_files)
    c1_table = build_source_anchor_table(
        files_by_path=c1_files, parent_ref="CAND-001", allowed_paths=("app/store.py",)
    )
    meth_c1 = _find_anchor(c1_table, suffix=".update_bulk", scope="method")
    step2 = apply_ast_guided_edits(
        edits=[
            AstGuidedEdit(
                operation=AstEditOperation.REPLACE_METHOD,
                anchor_id=meth_c1.anchor_id,
                expected_source_sha256=meth_c1.source_sha256,
                replacement_source=(
                    "def update_bulk(self, ids: list[int], delta: int) -> int:\n"
                    "    for pid in ids:\n"
                    "        self.cache.pop(pid, None)\n"
                    "    return len(ids)"
                ),
            )
        ],
        anchor_table=c1_table,
        parent_files=c1_files,
        allowed_paths=("app/store.py",),
        policy=ExecutionPolicy(),
        parent_ref="CAND-001",
        base_xy_files=xy_files,
        base_xy_ref="XY",
        seen_patch_hashes=(step1.patch_hash,),
    )
    assert step2.valid is True
    assert step2.unified_diff != step2.cumulative_diff_from_xy
    assert "self.cache.clear()" in step2.unified_diff
    assert "self.cache.clear()" not in step2.cumulative_diff_from_xy

    # Applying cumulative_diff_from_xy directly to XY reproduces CAND-002 byte-for-byte
    with prepare_candidate_workspace(
        candidate_id="CAND-002",
        parent_ref="XY",
        parent_files=xy_files,
        patch_diff=step2.cumulative_diff_from_xy,
        patch_hash=step2.cumulative_patch_hash_from_xy,
        allowed_paths=("app/store.py",),
    ) as (ws_dir, ws_spec):
        materialized = (ws_dir / "app/store.py").read_text(encoding="utf-8")
        assert materialized == step2.updated_files["app/store.py"]
        assert ws_spec.content_hash == step2.content_hash
        assert (
            compute_files_content_sha256({"app/store.py": materialized})
            == hashlib.sha256(
                ('[["app/store.py",' + __import__("json").dumps(materialized) + "]]").encode(
                    "utf-8"
                )
            ).hexdigest()
        )
