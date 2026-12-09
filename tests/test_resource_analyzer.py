"""Tests for conservative static SQL resource and cache intelligence extractors."""

from __future__ import annotations

from mergeflow.intelligence.ast_analyzer import parse_python_module
from mergeflow.intelligence.graph import ChangeImpactGraph, populate_revision_into_graph
from mergeflow.intelligence.models import (
    BranchSide,
    CacheOperationKind,
    GraphEdgeType,
    ResolutionStatus,
    SqlOperationKind,
)
from mergeflow.intelligence.resource_analyzer import analyze_revision_resources
from mergeflow.intelligence.symbol_index import build_revision_symbol_index


def test_sql_verbs_comments_join_dynamic_and_scoped_db_contexts() -> None:
    """Verify SQL verbs, comments, JOINs, literal DB contexts, and dynamic SQL handling."""
    rev = "d" * 40
    source = """import sqlite3

class Repo:
    def __init__(self) -> None:
        self.conn_a = sqlite3.connect("orders.db")
        self.conn_b = sqlite3.connect("archive.db")

    def read_join(self) -> None:
        self.conn_a.execute(
            \"\"\"
            /* block comment */
            SELECT o.id, i.sku -- inline comment
            FROM   orders o
            JOIN   order_items i ON i.order_id = o.id
            \"\"\"
        )

    def write_ops(self) -> None:
        self.conn_a.execute("INSERT INTO orders (id) VALUES (?)", (1,))
        self.conn_a.execute("UPDATE orders SET id = 2 WHERE id = 1")
        self.conn_a.execute("REPLACE INTO order_items (id) VALUES (?)", (1,))
        self.conn_a.execute("DELETE FROM orders WHERE id = 2")
        self.conn_b.execute("SELECT id FROM orders")

    def fstring_dynamic_table(self, tbl: str, val: int) -> None:
        self.conn_a.execute(f"SELECT id FROM {tbl} WHERE v = ?", (val,))
        self.conn_a.execute(f"SELECT id FROM static_tbl WHERE v = {val}")
"""
    parsed = parse_python_module(
        source_text=source, revision_sha=rev, branch=BranchSide.BRANCH_X, path="app/repo.py"
    )
    idx = build_revision_symbol_index(
        revision_sha=rev, branch=BranchSide.BRANCH_X, parsed_modules=[parsed]
    )
    bundle = analyze_revision_resources(
        revision_sha=rev,
        branch=BranchSide.BRANCH_X,
        symbol_index=idx,
        source_texts_by_path={"app/repo.py": source},
    )

    ops = {(s.operation, s.resource_id, s.resolution_status) for s in bundle.sql_accesses}
    assert (
        SqlOperationKind.JOIN_SELECT,
        "sql_table:orders.db::orders",
        ResolutionStatus.RESOLVED,
    ) in ops
    assert (
        SqlOperationKind.JOIN_SELECT,
        "sql_table:orders.db::order_items",
        ResolutionStatus.RESOLVED,
    ) in ops
    assert (
        SqlOperationKind.INSERT,
        "sql_table:orders.db::orders",
        ResolutionStatus.RESOLVED,
    ) in ops
    assert (
        SqlOperationKind.UPDATE,
        "sql_table:orders.db::orders",
        ResolutionStatus.RESOLVED,
    ) in ops
    assert (
        SqlOperationKind.REPLACE,
        "sql_table:orders.db::order_items",
        ResolutionStatus.RESOLVED,
    ) in ops
    assert (
        SqlOperationKind.DELETE,
        "sql_table:orders.db::orders",
        ResolutionStatus.RESOLVED,
    ) in ops
    assert (
        SqlOperationKind.SELECT,
        "sql_table:archive.db::orders",
        ResolutionStatus.RESOLVED,
    ) in ops
    assert (
        SqlOperationKind.SELECT,
        "sql_table:orders.db::static_tbl",
        ResolutionStatus.PARTIAL,
    ) in ops

    dyn = [s for s in bundle.sql_accesses if s.operation == SqlOperationKind.DYNAMIC_UNRESOLVED]
    assert len(dyn) == 1
    assert dyn[0].table_name is None
    assert dyn[0].resolution_status == ResolutionStatus.UNRESOLVED
    assert any(d.category == "partial_or_unresolved_sql" for d in bundle.diagnostics)


def test_cache_operations_distinct_identities_and_possible_data_dependency() -> None:
    """Verify cache lookup/populate/invalidate/clear and POSSIBLE_DATA_DEPENDENCY graph edge."""
    rev = "e" * 40
    source = """class AStore:
    def __init__(self, conn) -> None:
        self.conn = conn
        self._cache = {}

    def load(self, k: int) -> int:
        if k in self._cache:
            return self._cache[k]
        row = self.conn.execute("SELECT val FROM items WHERE id = ?", (k,)).fetchone()
        self._cache[k] = int(row[0])
        return self._cache[k]

    def drop_one(self, k: int) -> None:
        self._cache.pop(k, None)

    def reset_all(self) -> None:
        self._cache.clear()

class BStore:
    def __init__(self) -> None:
        self._cache = {}

    def set_val(self, k: str, v: str) -> None:
        self._cache[k] = v
"""
    parsed = parse_python_module(
        source_text=source, revision_sha=rev, branch=BranchSide.BRANCH_X, path="app/caches.py"
    )
    idx = build_revision_symbol_index(
        revision_sha=rev, branch=BranchSide.BRANCH_X, parsed_modules=[parsed]
    )
    res = analyze_revision_resources(
        revision_sha=rev,
        branch=BranchSide.BRANCH_X,
        symbol_index=idx,
        source_texts_by_path={"app/caches.py": source},
    )
    seen = {(c.cache_resource_id, c.operation) for c in res.cache_accesses}
    assert ("state:app.caches.AStore._cache", CacheOperationKind.LOOKUP) in seen
    assert ("state:app.caches.AStore._cache", CacheOperationKind.POPULATE) in seen
    assert ("state:app.caches.AStore._cache", CacheOperationKind.INVALIDATE) in seen
    assert ("state:app.caches.AStore._cache", CacheOperationKind.CLEAR) in seen
    assert ("state:app.caches.BStore._cache", CacheOperationKind.POPULATE) in seen

    g = ChangeImpactGraph()
    populate_revision_into_graph(
        graph=g,
        revision_sha=rev,
        branch=BranchSide.BRANCH_X,
        symbol_index=idx,
        sql_accesses=res.sql_accesses,
        cache_accesses=res.cache_accesses,
    )
    p_edges = [e for e in g.edges() if e.edge_type == GraphEdgeType.POSSIBLE_DATA_DEPENDENCY]
    assert len(p_edges) == 1
    assert p_edges[0].source_id == "sql:sql_table:items"
    assert p_edges[0].target_id == "cache:state:app.caches.AStore._cache"
