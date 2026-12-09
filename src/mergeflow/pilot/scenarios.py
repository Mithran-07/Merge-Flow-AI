"""Six original controlled Python + SQLite integration benchmark scenarios."""

from __future__ import annotations

import contextlib
import sqlite3
from pathlib import Path

from mergeflow.errors import UnknownScenarioError
from mergeflow.evaluation.correctness import (
    CheckDefinition,
    ScenarioSpec,
    WorkloadDefinition,
    load_snapshot_module,
)
from mergeflow.evaluation.query_counter import QueryCounter
from mergeflow.models import (
    CandidatePatch,
    CandidateStaticMetadata,
    MetricType,
    RevisionRole,
)
from mergeflow.repository.workspace import compute_unified_diff
from mergeflow.verification.gate import compute_patch_hash


def _make_candidate(
    *,
    candidate_id: str,
    scenario_id: str,
    strategy_family: str,
    operation_kind: str,
    hypothesis: str,
    rel_path: str,
    xy_files: dict[str, str],
    patched_source: str,
    refines_candidate_id: str | None = None,
    related_candidate_ids: tuple[str, ...] = (),
) -> CandidatePatch:
    patched_files = dict(xy_files)
    patched_files[rel_path] = patched_source
    diff = compute_unified_diff(xy_files, patched_files)
    return CandidatePatch(
        metadata=CandidateStaticMetadata(
            candidate_id=candidate_id,
            scenario_id=scenario_id,
            starting_revision=RevisionRole.COMBINED,
            strategy_family=strategy_family,
            operation_kind=operation_kind,
            hypothesis=hypothesis,
            modified_files=(rel_path,),
            patch_hash=compute_patch_hash(diff),
            refines_candidate_id=refines_candidate_id,
            related_candidate_ids=related_candidate_ids,
        ),
        patch_diff=diff,
    )


# ---------------------------------------------------------------------------
# MF-001: Product Price Cache (Branch X) + Bulk Price Updates (Branch Y)
# ---------------------------------------------------------------------------

_MF001_BASE = '''"""Product pricing store (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            category TEXT NOT NULL,
            price_cents INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class ProductStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.cache_hits = 0
        self.cache_misses = 0

    def get_price(self, product_id: int) -> int:
        row = self.conn.execute(
            "SELECT price_cents FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
        if row is None:
            raise KeyError(product_id)
        self.cache_misses += 1
        return int(row[0])

    def update_price(self, product_id: int, new_price_cents: int) -> None:
        self.conn.execute(
            "UPDATE products SET price_cents = ? WHERE id = ?",
            (new_price_cents, product_id),
        )
        self.conn.commit()

    def count_products(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM products").fetchone()
        return int(row[0])

    def list_category_ids(self, category: str) -> list[int]:
        rows = self.conn.execute(
            "SELECT id FROM products WHERE category = ? ORDER BY id",
            (category,),
        ).fetchall()
        return [int(r[0]) for r in rows]

    def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:
        updated = 0
        for pid in self.list_category_ids(category):
            current = self.get_price(pid)
            self.update_price(pid, current + delta_cents)
            updated += 1
        return updated
'''

_MF001_BRANCH_X = '''"""Product pricing store (Branch X: per-item read cache)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            category TEXT NOT NULL,
            price_cents INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class ProductStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.cache_hits = 0
        self.cache_misses = 0
        self._price_cache: dict[int, int] = {}

    def get_price(self, product_id: int) -> int:
        if product_id in self._price_cache:
            self.cache_hits += 1
            return self._price_cache[product_id]
        row = self.conn.execute(
            "SELECT price_cents FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
        if row is None:
            raise KeyError(product_id)
        price = int(row[0])
        self._price_cache[product_id] = price
        self.cache_misses += 1
        return price

    def update_price(self, product_id: int, new_price_cents: int) -> None:
        self.conn.execute(
            "UPDATE products SET price_cents = ? WHERE id = ?",
            (new_price_cents, product_id),
        )
        self.conn.commit()
        self._price_cache.pop(product_id, None)

    def count_products(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM products").fetchone()
        return int(row[0])

    def list_category_ids(self, category: str) -> list[int]:
        rows = self.conn.execute(
            "SELECT id FROM products WHERE category = ? ORDER BY id",
            (category,),
        ).fetchall()
        return [int(r[0]) for r in rows]

    def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:
        updated = 0
        for pid in self.list_category_ids(category):
            current = self.get_price(pid)
            self.update_price(pid, current + delta_cents)
            updated += 1
        return updated
'''

_MF001_BRANCH_Y = '''"""Product pricing store (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            category TEXT NOT NULL,
            price_cents INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class ProductStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.cache_hits = 0
        self.cache_misses = 0

    def get_price(self, product_id: int) -> int:
        row = self.conn.execute(
            "SELECT price_cents FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
        if row is None:
            raise KeyError(product_id)
        self.cache_misses += 1
        return int(row[0])

    def update_price(self, product_id: int, new_price_cents: int) -> None:
        self.conn.execute(
            "UPDATE products SET price_cents = ? WHERE id = ?",
            (new_price_cents, product_id),
        )
        self.conn.commit()

    def count_products(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM products").fetchone()
        return int(row[0])

    def list_category_ids(self, category: str) -> list[int]:
        rows = self.conn.execute(
            "SELECT id FROM products WHERE category = ? ORDER BY id",
            (category,),
        ).fetchall()
        return [int(r[0]) for r in rows]

    def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:
        cur = self.conn.execute(
            "UPDATE products SET price_cents = price_cents + ? WHERE category = ?",
            (delta_cents, category),
        )
        self.conn.commit()
        return int(cur.rowcount)
'''

_MF001_MERGED_XY = '''"""Product pricing store (Branch X: per-item read cache)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            category TEXT NOT NULL,
            price_cents INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class ProductStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.cache_hits = 0
        self.cache_misses = 0
        self._price_cache: dict[int, int] = {}

    def get_price(self, product_id: int) -> int:
        if product_id in self._price_cache:
            self.cache_hits += 1
            return self._price_cache[product_id]
        row = self.conn.execute(
            "SELECT price_cents FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
        if row is None:
            raise KeyError(product_id)
        price = int(row[0])
        self._price_cache[product_id] = price
        self.cache_misses += 1
        return price

    def update_price(self, product_id: int, new_price_cents: int) -> None:
        self.conn.execute(
            "UPDATE products SET price_cents = ? WHERE id = ?",
            (new_price_cents, product_id),
        )
        self.conn.commit()
        self._price_cache.pop(product_id, None)

    def count_products(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM products").fetchone()
        return int(row[0])

    def list_category_ids(self, category: str) -> list[int]:
        rows = self.conn.execute(
            "SELECT id FROM products WHERE category = ? ORDER BY id",
            (category,),
        ).fetchall()
        return [int(r[0]) for r in rows]

    def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:
        cur = self.conn.execute(
            "UPDATE products SET price_cents = price_cents + ? WHERE category = ?",
            (delta_cents, category),
        )
        self.conn.commit()
        return int(cur.rowcount)
'''


def _mf001_seed(conn: sqlite3.Connection) -> None:
    rows = [
        (1, "electronics", 1000),
        (2, "electronics", 2000),
        (3, "electronics", 3000),
        (4, "electronics", 4000),
        (5, "books", 1500),
        (6, "books", 2500),
        (7, "books", 3500),
        (8, "books", 4500),
        (9, "home", 1200),
        (10, "home", 2200),
        (11, "home", 3200),
        (12, "home", 4200),
    ]
    conn.executemany("INSERT INTO products (id, category, price_cents) VALUES (?, ?, ?)", rows)
    conn.commit()


def _mf001_check_base_rw(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/store.py")
    mod.init_schema(conn)
    _mf001_seed(conn)
    store = mod.ProductStore(conn)
    assert store.get_price(1) == 1000
    store.update_price(1, 1250)
    assert store.get_price(1) == 1250


def _mf001_check_cache_hits(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/store.py")
    mod.init_schema(conn)
    _mf001_seed(conn)
    store = mod.ProductStore(conn)
    assert store.get_price(5) == 1500
    assert store.get_price(5) == 1500
    assert store.cache_hits >= 1, "Expected cache hit on repeated product read"


def _mf001_check_bulk_visibility(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/store.py")
    mod.init_schema(conn)
    _mf001_seed(conn)
    store = mod.ProductStore(conn)
    assert store.get_price(1) == 1000
    assert store.get_price(2) == 2000
    updated = store.apply_bulk_adjustment("electronics", 500)
    assert updated == 4
    assert store.get_price(1) == 1500
    assert store.get_price(2) == 2500


def _mf001_check_unrelated_preserved(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/store.py")
    mod.init_schema(conn)
    _mf001_seed(conn)
    store = mod.ProductStore(conn)
    assert store.get_price(5) == 1500
    hits_before = store.cache_hits
    store.apply_bulk_adjustment("electronics", 250)
    assert store.get_price(5) == 1500
    assert store.cache_hits > hits_before, "Unrelated cached product lost cache hit after bulk op"


def _mf001_final_multi_category(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/store.py")
    mod.init_schema(conn)
    _mf001_seed(conn)
    store = mod.ProductStore(conn)
    assert store.get_price(5) == 1500
    assert store.get_price(6) == 2500
    assert store.get_price(9) == 1200
    assert store.get_price(1) == 1000
    store.apply_bulk_adjustment("books", 300)
    assert store.get_price(5) == 1800
    assert store.get_price(6) == 2800
    store.apply_bulk_adjustment("home", -200)
    assert store.get_price(9) == 1000
    hits_before = store.cache_hits
    assert store.get_price(1) == 1000
    assert store.cache_hits > hits_before, "Unrelated electronics cache entry should remain cached"


def _mf001_dev_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/store.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf001_seed(conn)
    store = mod.ProductStore(conn)
    counter.begin_phase("warmup")
    for pid in range(1, 13):
        store.get_price(pid)
    counter.begin_phase("measured")
    for pid in range(5, 13):
        store.get_price(pid)
    store.apply_bulk_adjustment("electronics", 200)
    for _ in range(2):
        for pid in range(1, 5):
            store.get_price(pid)
        for pid in range(5, 13):
            store.get_price(pid)


def _mf001_final_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/store.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf001_seed(conn)
    store = mod.ProductStore(conn)
    counter.begin_phase("warmup")
    for pid in range(1, 13):
        store.get_price(pid)
    counter.begin_phase("measured")
    store.apply_bulk_adjustment("books", 300)
    store.apply_bulk_adjustment("home", -150)
    for _ in range(2):
        for pid in range(1, 13):
            store.get_price(pid)


def _build_mf001() -> ScenarioSpec:
    xy_files = {"app/store.py": _MF001_MERGED_XY}

    # C1: Full cache clear (correct on prices, preserves initial hits, causes extra misses)
    c1_src = _MF001_MERGED_XY.replace(
        "        return int(cur.rowcount)",
        "        self._price_cache.clear()\n        return int(cur.rowcount)",
    )
    # C2: Selective pop with subtle multi-row bug (pops only first returned ID)
    c2_src = _MF001_MERGED_XY.replace(
        "        return int(cur.rowcount)",
        (
            "        ids = self.list_category_ids(category)\n"
            "        if ids:\n"
            "            self._price_cache.pop(ids[0], None)\n"
            "        return int(cur.rowcount)"
        ),
    )
    # C3: TTL expiry only (expires after 5 reads; fails immediate visibility)
    c3_src = (
        _MF001_MERGED_XY.replace(
            "self._price_cache: dict[int, int] = {}",
            "self._price_cache: dict[int, tuple[int, int]] = {}",
        )
        .replace(
            "        if product_id in self._price_cache:\n"
            "            self.cache_hits += 1\n"
            "            return self._price_cache[product_id]",
            "        if product_id in self._price_cache:\n"
            "            cached_price, ttl = self._price_cache[product_id]\n"
            "            if ttl > 1:\n"
            "                self._price_cache[product_id] = (cached_price, ttl - 1)\n"
            "                self.cache_hits += 1\n"
            "                return cached_price\n"
            "            self._price_cache.pop(product_id, None)",
        )
        .replace(
            "        self._price_cache[product_id] = price",
            "        self._price_cache[product_id] = (price, 5)",
        )
    )
    # C4: Remove caching completely (violates protected cache_hits check & exceeds read budget)
    c4_src = _MF001_MERGED_XY.replace(
        "        if product_id in self._price_cache:\n"
        "            self.cache_hits += 1\n"
        "            return self._price_cache[product_id]\n",
        "",
    )
    # C5: Selective invalidation (refines C2: pops ALL affected product IDs)
    c5_src = _MF001_MERGED_XY.replace(
        "        return int(cur.rowcount)",
        (
            "        for pid in self.list_category_ids(category):\n"
            "            self._price_cache.pop(pid, None)\n"
            "        return int(cur.rowcount)"
        ),
    )
    # C6: Per-category version counter invalidation (0 extra SELECTs!)
    c6_src = (
        _MF001_MERGED_XY.replace(
            "self._price_cache: dict[int, int] = {}",
            (
                "self._price_cache: dict[int, tuple[str, int, int]] = {}\n"
                "        self._category_versions: dict[str, int] = {}"
            ),
        )
        .replace(
            "        if product_id in self._price_cache:\n"
            "            self.cache_hits += 1\n"
            "            return self._price_cache[product_id]\n"
            "        row = self.conn.execute(\n"
            '            "SELECT price_cents FROM products WHERE id = ?",\n'
            "            (product_id,),\n"
            "        ).fetchone()\n"
            "        if row is None:\n"
            "            raise KeyError(product_id)\n"
            "        price = int(row[0])\n"
            "        self._price_cache[product_id] = price",
            "        if product_id in self._price_cache:\n"
            "            cat, cat_ver, cached_price = self._price_cache[product_id]\n"
            "            if cat_ver == self._category_versions.get(cat, 0):\n"
            "                self.cache_hits += 1\n"
            "                return cached_price\n"
            "        row = self.conn.execute(\n"
            '            "SELECT category, price_cents FROM products WHERE id = ?",\n'
            "            (product_id,),\n"
            "        ).fetchone()\n"
            "        if row is None:\n"
            "            raise KeyError(product_id)\n"
            "        cat = str(row[0])\n"
            "        price = int(row[1])\n"
            "        cur_ver = self._category_versions.get(cat, 0)\n"
            "        self._price_cache[product_id] = (cat, cur_ver, price)",
        )
        .replace(
            "        return int(cur.rowcount)",
            (
                "        self._category_versions[category] = (\n"
                "            self._category_versions.get(category, 0) + 1\n"
                "        )\n"
                "        return int(cur.rowcount)"
            ),
        )
    )
    # C7: Hardcoded category invalidation ("electronics" only -> passes dev, FAILS held-out final!)
    c7_src = _MF001_MERGED_XY.replace(
        "        return int(cur.rowcount)",
        (
            '        if category == "electronics":\n'
            "            for pid in self.list_category_ids(category):\n"
            "                self._price_cache.pop(pid, None)\n"
            "        return int(cur.rowcount)"
        ),
    )

    candidates = (
        _make_candidate(
            candidate_id="MF-001-C1",
            scenario_id="MF-001",
            strategy_family="cache_full_flush",
            operation_kind="repair",
            hypothesis="Clear entire price cache after any bulk update.",
            rel_path="app/store.py",
            xy_files=xy_files,
            patched_source=c1_src,
        ),
        _make_candidate(
            candidate_id="MF-001-C2",
            scenario_id="MF-001",
            strategy_family="cache_selective_invalidation",
            operation_kind="repair",
            hypothesis="Pop affected category product IDs from cache after bulk update.",
            rel_path="app/store.py",
            xy_files=xy_files,
            patched_source=c2_src,
            related_candidate_ids=("MF-001-C5",),
        ),
        _make_candidate(
            candidate_id="MF-001-C3",
            scenario_id="MF-001",
            strategy_family="cache_ttl_only",
            operation_kind="repair",
            hypothesis="Expire cached prices after 5 read calls.",
            rel_path="app/store.py",
            xy_files=xy_files,
            patched_source=c3_src,
        ),
        _make_candidate(
            candidate_id="MF-001-C4",
            scenario_id="MF-001",
            strategy_family="cache_removal",
            operation_kind="repair",
            hypothesis="Bypass read cache so reads always hit SQLite directly.",
            rel_path="app/store.py",
            xy_files=xy_files,
            patched_source=c4_src,
        ),
        _make_candidate(
            candidate_id="MF-001-C5",
            scenario_id="MF-001",
            strategy_family="cache_selective_invalidation",
            operation_kind="optimize",
            hypothesis="Invalidate every affected product ID in the updated category.",
            rel_path="app/store.py",
            xy_files=xy_files,
            patched_source=c5_src,
            refines_candidate_id="MF-001-C2",
            related_candidate_ids=("MF-001-C6",),
        ),
        _make_candidate(
            candidate_id="MF-001-C6",
            scenario_id="MF-001",
            strategy_family="cache_versioning",
            operation_kind="repair",
            hypothesis=(
                "Invalidate per-category cache entries via version numbers without extra reads."
            ),
            rel_path="app/store.py",
            xy_files=xy_files,
            patched_source=c6_src,
            related_candidate_ids=("MF-001-C5",),
        ),
        _make_candidate(
            candidate_id="MF-001-C7",
            scenario_id="MF-001",
            strategy_family="cache_partial_hardcode",
            operation_kind="repair",
            hypothesis="Selectively invalidate electronics category entries after bulk update.",
            rel_path="app/store.py",
            xy_files=xy_files,
            patched_source=c7_src,
        ),
    )

    return ScenarioSpec(
        scenario_id="MF-001",
        title="Product Price Cache and Bulk Price Updates",
        mechanism_summary=(
            "Per-item read cache (X) serves stale prices after SQLite bulk updates (Y)."
        ),
        is_repair_control=False,
        control_expectation="combined_only_semantic_interference",
        expected_classification="combined_only_semantic_interference",
        allowed_patch_paths=("app/store.py",),
        base_files={"app/store.py": _MF001_BASE},
        branch_x_files={"app/store.py": _MF001_BRANCH_X},
        branch_y_files={"app/store.py": _MF001_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf001_base_rw", "Single-item price read/update works", _mf001_check_base_rw
            ),
            CheckDefinition(
                "mf001_cache_hits",
                "Repeated reads utilize price cache",
                _mf001_check_cache_hits,
                protected=True,
            ),
            CheckDefinition(
                "mf001_bulk_visibility",
                "Bulk price updates are immediately visible on reads",
                _mf001_check_bulk_visibility,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf001_final_base_rw", "Final single-item read/update", _mf001_check_base_rw
            ),
            CheckDefinition(
                "mf001_final_multi_category",
                "Held-out multi-category bulk updates & unrelated cache hits",
                _mf001_final_multi_category,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf001_base_rw", "mf001_cache_hits", "mf001_bulk_visibility"),
            RevisionRole.BRANCH_X: ("mf001_base_rw", "mf001_cache_hits", "mf001_bulk_visibility"),
            RevisionRole.BRANCH_Y: ("mf001_base_rw", "mf001_cache_hits", "mf001_bulk_visibility"),
            RevisionRole.COMBINED: ("mf001_base_rw", "mf001_cache_hits", "mf001_bulk_visibility"),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf001_cache_hits",),
            RevisionRole.BRANCH_X: (),
            RevisionRole.BRANCH_Y: ("mf001_cache_hits",),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf001_dev_wl_v1",
            description=(
                "Warm 12 products, bulk-update electronics (4 items), "
                "2 read rounds across all categories"
            ),
            metric_type=MetricType.READ_QUERIES,
            runner=_mf001_dev_workload,
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf001_final_wl_v1",
            description=(
                "Warm 12 products, bulk-update books & home (8 items), "
                "2 read rounds across all categories"
            ),
            metric_type=MetricType.READ_QUERIES,
            runner=_mf001_final_workload,
        ),
        dev_query_budget=6,
        final_query_budget=10,
        candidates=candidates,
    )


# ---------------------------------------------------------------------------
# MF-002: Pagination Ordering (Branch X) + Batched Detail Hydration (Branch Y)
# ---------------------------------------------------------------------------

_MF002_BASE = '''"""Order listing service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY,
            customer TEXT NOT NULL,
            priority INTEGER NOT NULL,
            status TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL,
            sku TEXT NOT NULL,
            qty INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class OrdersService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def _fetch_page(self, page: int, page_size: int) -> list[dict[str, object]]:
        offset = (page - 1) * page_size
        rows = self.conn.execute(
            "SELECT id, customer, priority, status FROM orders "
            "ORDER BY id ASC LIMIT ? OFFSET ?",
            (page_size, offset),
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "customer": str(r[1]),
                "priority": int(r[2]),
                "status": str(r[3]),
            }
            for r in rows
        ]

    def count_orders(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM orders").fetchone()
        return int(row[0])

    def list_orders_page(self, page: int = 1, page_size: int = 4) -> list[dict[str, object]]:
        orders = self._fetch_page(page, page_size)
        return self._attach_items(orders)

    def _attach_items(self, orders: list[dict[str, object]]) -> list[dict[str, object]]:
        return [dict(order, items=[]) for order in orders]
'''

_MF002_BRANCH_X = _MF002_BASE.replace(
    '"ORDER BY id ASC LIMIT ? OFFSET ?"',
    '"ORDER BY priority DESC, id ASC LIMIT ? OFFSET ?"',
)

_MF002_BRANCH_Y = _MF002_BASE.replace(
    """    def _attach_items(self, orders: list[dict[str, object]]) -> list[dict[str, object]]:
        return [dict(order, items=[]) for order in orders]""",
    """    def _attach_items(self, orders: list[dict[str, object]]) -> list[dict[str, object]]:
        if not orders:
            return []
        by_id = {int(order["id"]): order for order in orders}
        placeholders = ",".join("?" for _ in by_id)
        rows = self.conn.execute(
            f"SELECT order_id, sku, qty FROM order_items "
            f"WHERE order_id IN ({placeholders}) ORDER BY id ASC",
            tuple(by_id.keys()),
        ).fetchall()
        grouped: dict[int, list[dict[str, object]]] = {}
        for order_id, sku, qty in rows:
            grouped.setdefault(int(order_id), []).append({"sku": str(sku), "qty": int(qty)})
        return [dict(by_id[oid], items=grouped.get(oid, [])) for oid in sorted(by_id)]""",
)

_MF002_MERGED_XY = _MF002_BRANCH_X.replace(
    """    def _attach_items(self, orders: list[dict[str, object]]) -> list[dict[str, object]]:
        return [dict(order, items=[]) for order in orders]""",
    """    def _attach_items(self, orders: list[dict[str, object]]) -> list[dict[str, object]]:
        if not orders:
            return []
        by_id = {int(order["id"]): order for order in orders}
        placeholders = ",".join("?" for _ in by_id)
        rows = self.conn.execute(
            f"SELECT order_id, sku, qty FROM order_items "
            f"WHERE order_id IN ({placeholders}) ORDER BY id ASC",
            tuple(by_id.keys()),
        ).fetchall()
        grouped: dict[int, list[dict[str, object]]] = {}
        for order_id, sku, qty in rows:
            grouped.setdefault(int(order_id), []).append({"sku": str(sku), "qty": int(qty)})
        return [dict(by_id[oid], items=grouped.get(oid, [])) for oid in sorted(by_id)]""",
)


def _mf002_seed(conn: sqlite3.Connection, *, extra_items: bool = False) -> None:
    orders = [
        (1, "alice", 1, "open"),
        (2, "bob", 5, "open"),
        (3, "carol", 3, "open"),
        (4, "dave", 5, "open"),
        (5, "erin", 2, "open"),
        (6, "frank", 4, "open"),
        (7, "grace", 1, "open"),
        (8, "heidi", 3, "open"),
    ]
    items = [
        (1, 2, "SKU-A", 1),
        (2, 2, "SKU-B", 2),
        (3, 4, "SKU-C", 1),
        (4, 6, "SKU-D", 3),
        (5, 3, "SKU-E", 1),
        (6, 8, "SKU-F", 2),
        # Order 1 and Order 5 deliberately have zero items!
    ]
    if extra_items:
        items.extend(
            [
                (7, 2, "SKU-G", 1),
                (8, 2, "SKU-H", 1),
                (9, 2, "SKU-I", 1),
                (10, 4, "SKU-J", 2),
                (11, 6, "SKU-K", 2),
            ]
        )
    conn.executemany(
        "INSERT INTO orders (id, customer, priority, status) VALUES (?, ?, ?, ?)", orders
    )
    conn.executemany("INSERT INTO order_items (id, order_id, sku, qty) VALUES (?, ?, ?, ?)", items)
    conn.commit()


def _mf002_check_pagination_bounds(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/orders.py")
    mod.init_schema(conn)
    _mf002_seed(conn)
    svc = mod.OrdersService(conn)
    p1 = svc.list_orders_page(page=1, page_size=4)
    p2 = svc.list_orders_page(page=2, page_size=4)
    ids1 = [o["id"] for o in p1]
    ids2 = [o["id"] for o in p2]
    assert len(ids1) == 4 and len(ids2) == 4
    assert len(set(ids1) & set(ids2)) == 0
    assert set(ids1) | set(ids2) == set(range(1, 9))


def _mf002_check_priority_ordering(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/orders.py")
    mod.init_schema(conn)
    _mf002_seed(conn)
    svc = mod.OrdersService(conn)
    p1 = svc.list_orders_page(page=1, page_size=4)
    keys = [(-int(o["priority"]), int(o["id"])) for o in p1]
    assert keys == sorted(keys), f"Expected priority DESC, id ASC ordering; got {p1}"


def _mf002_check_items_attached(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/orders.py")
    mod.init_schema(conn)
    _mf002_seed(conn)
    svc = mod.OrdersService(conn)
    all_orders = svc.list_orders_page(page=1, page_size=8)
    by_id = {o["id"]: o for o in all_orders}
    assert len(by_id[2]["items"]) == 2
    assert len(by_id[6]["items"]) == 1


def _mf002_check_zero_item_preserved(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/orders.py")
    mod.init_schema(conn)
    _mf002_seed(conn)
    svc = mod.OrdersService(conn)
    all_orders = svc.list_orders_page(page=1, page_size=8)
    ids = {o["id"] for o in all_orders}
    assert 1 in ids and 5 in ids and 7 in ids, "Zero-item orders must not be omitted"


def _mf002_final_heavy_items(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/orders.py")
    mod.init_schema(conn)
    _mf002_seed(conn, extra_items=True)
    svc = mod.OrdersService(conn)
    p1 = svc.list_orders_page(page=1, page_size=4)
    p2 = svc.list_orders_page(page=2, page_size=4)
    assert [o["id"] for o in p1] == [2, 4, 6, 3]
    assert [o["id"] for o in p2] == [8, 5, 1, 7]
    assert len(p1[0]["items"]) == 5
    assert p2[2]["items"] == []


def _mf002_dev_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/orders.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf002_seed(conn)
    svc = mod.OrdersService(conn)
    counter.begin_phase("measured")
    svc.list_orders_page(page=1, page_size=4)
    svc.list_orders_page(page=2, page_size=4)


def _mf002_final_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/orders.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf002_seed(conn, extra_items=True)
    svc = mod.OrdersService(conn)
    counter.begin_phase("measured")
    svc.list_orders_page(page=1, page_size=4)
    svc.list_orders_page(page=2, page_size=4)


def _build_mf002() -> ScenarioSpec:
    xy_files = {"app/orders.py": _MF002_MERGED_XY}

    # C1: Per-order query loop (correct, N+1 reads exceeds budget)
    c1_src = _MF002_BRANCH_X.replace(
        """    def _attach_items(self, orders: list[dict[str, object]]) -> list[dict[str, object]]:
        return [dict(order, items=[]) for order in orders]""",
        """    def _attach_items(self, orders: list[dict[str, object]]) -> list[dict[str, object]]:
        result = []
        for order in orders:
            rows = self.conn.execute(
                "SELECT sku, qty FROM order_items WHERE order_id = ? ORDER BY id ASC",
                (order["id"],),
            ).fetchall()
            items = [{"sku": str(r[0]), "qty": int(r[1])} for r in rows]
            result.append(dict(order, items=items))
        return result""",
    )
    # C2: Batched hydration iterating grouped.keys() (drops zero-item orders -> low reads, fails!)
    c2_src = _MF002_MERGED_XY.replace(
        "return [dict(by_id[oid], items=grouped.get(oid, [])) for oid in sorted(by_id)]",
        "return [dict(by_id[oid], items=grouped[oid]) for oid in grouped]",
    )
    # C3: INNER JOIN rewrite (low reads, drops zero-item orders -> fails!)
    c3_src = _MF002_BRANCH_X.replace(
        (
            "    def list_orders_page(self, page: int = 1, page_size: int = 4)"
            " -> list[dict[str, object]]:\n"
            "        orders = self._fetch_page(page, page_size)\n"
            "        return self._attach_items(orders)"
        ),
        (
            "    def list_orders_page(self, page: int = 1, page_size: int = 4)"
            " -> list[dict[str, object]]:\n"
            "        offset = (page - 1) * page_size\n"
            "        rows = self.conn.execute(\n"
            '            "SELECT o.id, o.customer, o.priority, o.status, i.sku, i.qty "\n'
            '            "FROM orders o INNER JOIN order_items i ON i.order_id = o.id "\n'
            '            "ORDER BY o.priority DESC, o.id ASC LIMIT ? OFFSET ?",\n'
            "            (page_size, offset),\n"
            "        ).fetchall()\n"
            "        grouped: dict[int, dict[str, object]] = {}\n"
            "        for oid, cust, prio, status, sku, qty in rows:\n"
            "            entry = grouped.setdefault(\n"
            "                int(oid),\n"
            '                {"id": int(oid), "customer": str(cust),\n'
            '                 "priority": int(prio), "status": str(status), "items": []},\n'
            "            )\n"
            '            entry["items"].append({"sku": str(sku), "qty": int(qty)})\n'
            "        return list(grouped.values())[:page_size]"
        ),
    )
    # C4: Two-pass verify (batch fetch + per-order count check -> correct, exceeds budget!)
    c4_src = _MF002_MERGED_XY.replace(
        "return [dict(by_id[oid], items=grouped.get(oid, [])) for oid in sorted(by_id)]",
        (
            "result = []\n"
            "        for order in orders:\n"
            '            oid = int(order["id"])\n'
            "            self.conn.execute(\n"
            '                "SELECT COUNT(*) FROM order_items WHERE order_id = ?", (oid,)\n'
            "            ).fetchone()\n"
            "            result.append(dict(order, items=grouped.get(oid, [])))\n"
            "        return result"
        ),
    )
    # C5: Batched hydration preserving input priority order & empty orders (refines C2 -> PASS!)
    c5_src = _MF002_MERGED_XY.replace(
        "return [dict(by_id[oid], items=grouped.get(oid, [])) for oid in sorted(by_id)]",
        'return [dict(order, items=grouped.get(int(order["id"]), [])) for order in orders]',
    )
    # C6: LEFT JOIN with flat LIMIT 9 (passes dev 6 item-rows, FAILS final 11 item-rows!)
    c6_src = _MF002_BRANCH_X.replace(
        (
            "    def list_orders_page(self, page: int = 1, page_size: int = 4)"
            " -> list[dict[str, object]]:\n"
            "        orders = self._fetch_page(page, page_size)\n"
            "        return self._attach_items(orders)"
        ),
        (
            "    def list_orders_page(self, page: int = 1, page_size: int = 4)"
            " -> list[dict[str, object]]:\n"
            "        rows = self.conn.execute(\n"
            '            "SELECT o.id, o.customer, o.priority, o.status, i.sku, i.qty "\n'
            '            "FROM orders o LEFT JOIN order_items i ON i.order_id = o.id "\n'
            '            "ORDER BY o.priority DESC, o.id ASC, i.id ASC LIMIT 9"\n'
            "        ).fetchall()\n"
            "        grouped: dict[int, dict[str, object]] = {}\n"
            "        for oid, cust, prio, status, sku, qty in rows:\n"
            "            entry = grouped.setdefault(\n"
            "                int(oid),\n"
            '                {"id": int(oid), "customer": str(cust),\n'
            '                 "priority": int(prio), "status": str(status), "items": []},\n'
            "            )\n"
            "            if sku is not None:\n"
            '                entry["items"].append({"sku": str(sku), "qty": int(qty)})\n'
            "        ordered = list(grouped.values())\n"
            "        start = (page - 1) * page_size\n"
            "        return ordered[start : start + page_size]"
        ),
    )

    candidates = (
        _make_candidate(
            candidate_id="MF-002-C1",
            scenario_id="MF-002",
            strategy_family="per_order_query",
            operation_kind="repair",
            hypothesis="Query order_items per order preserving input priority order.",
            rel_path="app/orders.py",
            xy_files=xy_files,
            patched_source=c1_src,
        ),
        _make_candidate(
            candidate_id="MF-002-C2",
            scenario_id="MF-002",
            strategy_family="batched_hydration",
            operation_kind="repair",
            hypothesis="Hydrate orders in batch iterating grouped item keys.",
            rel_path="app/orders.py",
            xy_files=xy_files,
            patched_source=c2_src,
            related_candidate_ids=("MF-002-C5",),
        ),
        _make_candidate(
            candidate_id="MF-002-C3",
            scenario_id="MF-002",
            strategy_family="sql_join_rewrite",
            operation_kind="repair",
            hypothesis="Fetch orders and items in a single INNER JOIN ordered by priority.",
            rel_path="app/orders.py",
            xy_files=xy_files,
            patched_source=c3_src,
            related_candidate_ids=("MF-002-C6",),
        ),
        _make_candidate(
            candidate_id="MF-002-C4",
            scenario_id="MF-002",
            strategy_family="two_pass_verify",
            operation_kind="repair",
            hypothesis="Preserve original order sequence and verify item counts per order.",
            rel_path="app/orders.py",
            xy_files=xy_files,
            patched_source=c4_src,
        ),
        _make_candidate(
            candidate_id="MF-002-C5",
            scenario_id="MF-002",
            strategy_family="batched_hydration",
            operation_kind="optimize",
            hypothesis=(
                "Iterate original priority-ordered list and attach batched items "
                "with empty fallback."
            ),
            rel_path="app/orders.py",
            xy_files=xy_files,
            patched_source=c5_src,
            refines_candidate_id="MF-002-C2",
        ),
        _make_candidate(
            candidate_id="MF-002-C6",
            scenario_id="MF-002",
            strategy_family="sql_join_rewrite",
            operation_kind="optimize",
            hypothesis=(
                "Use LEFT JOIN with bounded row limit to keep zero-item orders in one query."
            ),
            rel_path="app/orders.py",
            xy_files=xy_files,
            patched_source=c6_src,
            refines_candidate_id="MF-002-C3",
        ),
    )

    return ScenarioSpec(
        scenario_id="MF-002",
        title="Pagination Ordering and Batched Detail Retrieval",
        mechanism_summary=(
            "Batched item hydration (Y) re-sorts orders by id, "
            "breaking priority DESC pagination (X)."
        ),
        is_repair_control=False,
        control_expectation="combined_only_semantic_interference",
        expected_classification="combined_only_semantic_interference",
        allowed_patch_paths=("app/orders.py",),
        base_files={"app/orders.py": _MF002_BASE},
        branch_x_files={"app/orders.py": _MF002_BRANCH_X},
        branch_y_files={"app/orders.py": _MF002_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf002_pagination_bounds",
                "Pagination boundaries cover disjoint pages",
                _mf002_check_pagination_bounds,
            ),
            CheckDefinition(
                "mf002_priority_ordering",
                "Page ordered by priority DESC, id ASC",
                _mf002_check_priority_ordering,
            ),
            CheckDefinition(
                "mf002_items_attached",
                "Batched order items are attached",
                _mf002_check_items_attached,
            ),
            CheckDefinition(
                "mf002_zero_item_orders_preserved",
                "Orders with zero items remain in page results",
                _mf002_check_zero_item_preserved,
                protected=True,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf002_final_heavy_items",
                "Held-out page ordering with 5-item order",
                _mf002_final_heavy_items,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: (
                "mf002_pagination_bounds",
                "mf002_priority_ordering",
                "mf002_items_attached",
                "mf002_zero_item_orders_preserved",
            ),
            RevisionRole.BRANCH_X: (
                "mf002_pagination_bounds",
                "mf002_priority_ordering",
                "mf002_items_attached",
                "mf002_zero_item_orders_preserved",
            ),
            RevisionRole.BRANCH_Y: (
                "mf002_pagination_bounds",
                "mf002_priority_ordering",
                "mf002_items_attached",
                "mf002_zero_item_orders_preserved",
            ),
            RevisionRole.COMBINED: (
                "mf002_pagination_bounds",
                "mf002_priority_ordering",
                "mf002_items_attached",
                "mf002_zero_item_orders_preserved",
            ),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf002_priority_ordering", "mf002_items_attached"),
            RevisionRole.BRANCH_X: ("mf002_items_attached",),
            RevisionRole.BRANCH_Y: ("mf002_priority_ordering",),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf002_dev_wl_v1",
            description="Fetch pages 1 and 2 (4 orders/page) with attached order items",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf002_dev_workload,
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf002_final_wl_v1",
            description="Fetch pages 1 and 2 on held-out 5-item dataset",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf002_final_workload,
        ),
        dev_query_budget=4,
        final_query_budget=4,
        candidates=candidates,
    )


# ---------------------------------------------------------------------------
# MF-003: Multi-Criteria Filtering (X) + Related Recommendations (Y)
# ---------------------------------------------------------------------------

_MF003_BASE = '''"""Catalog search service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS catalog (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            rating REAL NOT NULL,
            in_stock INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS related_items (
            product_id INTEGER NOT NULL,
            related_id INTEGER NOT NULL,
            score INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class CatalogService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def _query_products(
        self,
        *,
        categories: list[str] | None = None,
        min_rating: float = 0.0,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        if categories:
            placeholders = ",".join("?" for _ in categories)
            rows = self.conn.execute(
                f"SELECT id, name, category, rating, in_stock FROM catalog "
                f"WHERE category IN ({placeholders}) ORDER BY id ASC LIMIT 2",
                tuple(categories),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT id, name, category, rating, in_stock FROM catalog ORDER BY id ASC LIMIT 2"
            ).fetchall()
        return [
            {
                "id": int(r[0]),
                "name": str(r[1]),
                "category": str(r[2]),
                "rating": float(r[3]),
                "in_stock": bool(r[4]),
            }
            for r in rows
        ]

    def count_catalog(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM catalog").fetchone()
        return int(row[0])

    def search_products(
        self,
        *,
        categories: list[str] | None = None,
        min_rating: float = 0.0,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        products = self._query_products(
            categories=categories,
            min_rating=min_rating,
            in_stock_only=in_stock_only,
        )
        return self._attach_recommendations(products, in_stock_only=in_stock_only)

    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        return [dict(p, recommendations=[]) for p in products]
'''

_MF003_BRANCH_X = _MF003_BASE.replace(
    """        if categories:
            placeholders = ",".join("?" for _ in categories)
            rows = self.conn.execute(
                f"SELECT id, name, category, rating, in_stock FROM catalog "
                f"WHERE category IN ({placeholders}) ORDER BY id ASC LIMIT 2",
                tuple(categories),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT id, name, category, rating, in_stock FROM catalog ORDER BY id ASC LIMIT 2"
            ).fetchall()""",
    """        clauses = ["rating >= ?"]
        params: list[object] = [min_rating]
        if categories:
            placeholders = ",".join("?" for _ in categories)
            clauses.append(f"category IN ({placeholders})")
            params.extend(categories)
        if in_stock_only:
            clauses.append("in_stock = 1")
        where_sql = " AND ".join(clauses)
        rows = self.conn.execute(
            f"SELECT id, name, category, rating, in_stock FROM catalog "
            f"WHERE {where_sql} ORDER BY id ASC",
            tuple(params),
        ).fetchall()""",
)

_MF003_BRANCH_Y = _MF003_BASE.replace(
    """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        return [dict(p, recommendations=[]) for p in products]""",
    """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        hydrated = []
        for product in products:
            rel_rows = self.conn.execute(
                "SELECT related_id FROM related_items WHERE product_id = ? "
                "ORDER BY score DESC, related_id ASC",
                (product["id"],),
            ).fetchall()
            recs = []
            for (rel_id,) in rel_rows:
                rec_row = self.conn.execute(
                    "SELECT id, name, category, rating, in_stock FROM catalog WHERE id = ?",
                    (int(rel_id),),
                ).fetchone()
                if rec_row is not None:
                    recs.append(
                        {
                            "id": int(rec_row[0]),
                            "name": str(rec_row[1]),
                            "category": str(rec_row[2]),
                            "rating": float(rec_row[3]),
                            "in_stock": bool(rec_row[4]),
                        }
                    )
            hydrated.append(dict(product, recommendations=recs))
        return hydrated""",
)

_MF003_MERGED_XY = _MF003_BRANCH_X.replace(
    """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        return [dict(p, recommendations=[]) for p in products]""",
    """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        hydrated = []
        for product in products:
            rel_rows = self.conn.execute(
                "SELECT related_id FROM related_items WHERE product_id = ? "
                "ORDER BY score DESC, related_id ASC",
                (product["id"],),
            ).fetchall()
            recs = []
            for (rel_id,) in rel_rows:
                rec_row = self.conn.execute(
                    "SELECT id, name, category, rating, in_stock FROM catalog WHERE id = ?",
                    (int(rel_id),),
                ).fetchone()
                if rec_row is not None:
                    recs.append(
                        {
                            "id": int(rec_row[0]),
                            "name": str(rec_row[1]),
                            "category": str(rec_row[2]),
                            "rating": float(rec_row[3]),
                            "in_stock": bool(rec_row[4]),
                        }
                    )
            hydrated.append(dict(product, recommendations=recs))
        return hydrated""",
)


def _mf003_seed(conn: sqlite3.Connection, *, large: bool = False) -> None:
    catalog_rows = [
        (1, "Alpha Mic", "audio", 4.7, 1),
        (2, "Beta Amp", "audio", 4.5, 1),
        (3, "Gamma Speaker", "audio", 3.2, 1),
        (4, "Delta Cable", "audio", 4.8, 0),
        (5, "Echo Keyboard", "tech", 4.9, 1),
        (6, "Foxtrot Mouse", "tech", 4.2, 1),
        (7, "Golf Hub", "tech", 4.1, 1),
        (8, "Hotel Dock", "tech", 4.6, 1),
        (9, "India Stand", "tech", 4.3, 1),
        (10, "Juliet Monitor", "tech", 4.4, 1),
    ]
    related_rows = [
        (1, 2, 95),
        (1, 4, 80),  # out-of-stock recommendation
        (2, 1, 90),
        (2, 4, 70),
        (5, 6, 99),
        (5, 4, 60),
        (6, 5, 95),
        (7, 8, 88),
        (8, 7, 85),
        (9, 10, 82),
        (10, 9, 80),
        (10, 4, 50),
    ]
    if large:
        catalog_rows.extend(
            [
                (11, "Kilo Webcam", "tech", 4.6, 1),
                (12, "Lima Tripod", "tech", 4.4, 1),
                (13, "Mike Mixer", "audio", 4.8, 1),
            ]
        )
        related_rows.extend(
            [
                (7, 11, 75),
                (8, 11, 74),
                (9, 12, 72),
                (10, 12, 71),
                (11, 12, 90),
                (12, 11, 89),
                (13, 1, 91),
                (13, 4, 40),
                (1, 13, 85),
            ]
        )
    conn.executemany(
        "INSERT INTO catalog (id, name, category, rating, in_stock) VALUES (?, ?, ?, ?, ?)",
        catalog_rows,
    )
    conn.executemany(
        "INSERT INTO related_items (product_id, related_id, score) VALUES (?, ?, ?)",
        related_rows,
    )
    conn.commit()


def _mf003_check_category_filter(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/catalog.py")
    mod.init_schema(conn)
    _mf003_seed(conn)
    svc = mod.CatalogService(conn)
    rows = svc.search_products(categories=["audio"])
    assert {r["category"] for r in rows} == {"audio"}


def _mf003_check_stock_rating_filter(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/catalog.py")
    mod.init_schema(conn)
    _mf003_seed(conn)
    svc = mod.CatalogService(conn)
    rows = svc.search_products(categories=["audio", "tech"], min_rating=4.0, in_stock_only=True)
    assert all(r["rating"] >= 4.0 and r["in_stock"] for r in rows)
    for prod in rows:
        for rec in prod["recommendations"]:
            assert rec["in_stock"], "Out-of-stock recommendation returned under in_stock_only=True"


def _mf003_check_recs_preserved(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/catalog.py")
    mod.init_schema(conn)
    _mf003_seed(conn)
    svc = mod.CatalogService(conn)
    rows = svc.search_products(categories=["audio"], min_rating=4.0, in_stock_only=True)
    by_id = {r["id"]: r for r in rows}
    assert len(by_id[1]["recommendations"]) >= 1
    assert by_id[1]["recommendations"][0]["id"] == 2


def _mf003_final_large_catalog(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/catalog.py")
    mod.init_schema(conn)
    _mf003_seed(conn, large=True)
    svc = mod.CatalogService(conn)
    rows = svc.search_products(categories=["audio", "tech"], min_rating=4.0, in_stock_only=True)
    by_id = {r["id"]: r for r in rows}
    assert len(rows) == 11
    assert all(rec["in_stock"] for p in rows for rec in p["recommendations"])
    assert len(by_id[13]["recommendations"]) == 1
    assert by_id[13]["recommendations"][0]["id"] == 1


def _mf003_dev_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/catalog.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf003_seed(conn)
    svc = mod.CatalogService(conn)
    counter.begin_phase("measured")
    svc.search_products(categories=["audio", "tech"], min_rating=4.0, in_stock_only=True)


def _mf003_final_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/catalog.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf003_seed(conn, large=True)
    svc = mod.CatalogService(conn)
    counter.begin_phase("measured")
    svc.search_products(categories=["audio", "tech"], min_rating=4.0, in_stock_only=True)


def _build_mf003() -> ScenarioSpec:
    xy_files = {"app/catalog.py": _MF003_MERGED_XY}

    # C1: Per-product loop adding in_stock filter (correct, 1+2N reads exceeds budget)
    c1_src = _MF003_MERGED_XY.replace(
        "if rec_row is not None:",
        "if rec_row is not None and (not in_stock_only or bool(rec_row[4])):",
    )
    # C2: Batched prefetch JOIN forgetting in_stock_only filter (2 reads, fails stock check!)
    c2_src = _MF003_BRANCH_X.replace(
        """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        return [dict(p, recommendations=[]) for p in products]""",
        """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        if not products:
            return []
        pids = [int(p["id"]) for p in products]
        placeholders = ",".join("?" for _ in pids)
        rows = self.conn.execute(
            f"SELECT r.product_id, c.id, c.name, c.category, c.rating, c.in_stock "
            f"FROM related_items r JOIN catalog c ON c.id = r.related_id "
            f"WHERE r.product_id IN ({placeholders}) "
            f"ORDER BY r.product_id ASC, r.score DESC, r.related_id ASC",
            tuple(pids),
        ).fetchall()
        grouped: dict[int, list[dict[str, object]]] = {}
        for row in rows:
            grouped.setdefault(int(row[0]), []).append(
                {
                    "id": int(row[1]),
                    "name": str(row[2]),
                    "category": str(row[3]),
                    "rating": float(row[4]),
                    "in_stock": bool(row[5]),
                }
            )
        return [dict(p, recommendations=grouped.get(int(p["id"]), [])) for p in products]""",
    )
    # C3: Drop recommendations when in_stock_only=True (1 read, violates protected recs_preserved!)
    c3_src = _MF003_MERGED_XY.replace(
        "        hydrated = []",
        (
            "        if in_stock_only:\n"
            "            return [dict(p, recommendations=[]) for p in products]\n"
            "        hydrated = []"
        ),
    )
    # C4: Single JOIN query per product (refines C1 -> correct, 1+N reads still exceeds budget!)
    c4_src = _MF003_BRANCH_X.replace(
        """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        return [dict(p, recommendations=[]) for p in products]""",
        """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        hydrated = []
        stock_clause = "AND c.in_stock = 1 " if in_stock_only else ""
        for product in products:
            rows = self.conn.execute(
                f"SELECT c.id, c.name, c.category, c.rating, c.in_stock "
                f"FROM related_items r JOIN catalog c ON c.id = r.related_id "
                f"WHERE r.product_id = ? {stock_clause}"
                f"ORDER BY r.score DESC, r.related_id ASC",
                (product["id"],),
            ).fetchall()
            recs = [
                {
                    "id": int(r[0]),
                    "name": str(r[1]),
                    "category": str(r[2]),
                    "rating": float(r[3]),
                    "in_stock": bool(r[4]),
                }
                for r in rows
            ]
            hydrated.append(dict(product, recommendations=recs))
        return hydrated""",
    )
    # C5: Batched JOIN prefetch with in_stock filter (refines C2 -> 2 reads, PASS dev & final!)
    c5_src = _MF003_BRANCH_X.replace(
        """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        return [dict(p, recommendations=[]) for p in products]""",
        """    def _attach_recommendations(
        self,
        products: list[dict[str, object]],
        *,
        in_stock_only: bool = False,
    ) -> list[dict[str, object]]:
        if not products:
            return []
        pids = [int(p["id"]) for p in products]
        placeholders = ",".join("?" for _ in pids)
        stock_clause = "AND c.in_stock = 1 " if in_stock_only else ""
        rows = self.conn.execute(
            f"SELECT r.product_id, c.id, c.name, c.category, c.rating, c.in_stock "
            f"FROM related_items r JOIN catalog c ON c.id = r.related_id "
            f"WHERE r.product_id IN ({placeholders}) {stock_clause}"
            f"ORDER BY r.product_id ASC, r.score DESC, r.related_id ASC",
            tuple(pids),
        ).fetchall()
        grouped: dict[int, list[dict[str, object]]] = {}
        for row in rows:
            grouped.setdefault(int(row[0]), []).append(
                {
                    "id": int(row[1]),
                    "name": str(row[2]),
                    "category": str(row[3]),
                    "rating": float(row[4]),
                    "in_stock": bool(row[5]),
                }
            )
        return [dict(p, recommendations=grouped.get(int(p["id"]), [])) for p in products]""",
    )
    # C6: Batched JOIN prefetch with global LIMIT 9 (passes dev 9 rows, FAILS final large catalog!)
    c6_src = c5_src.replace(
        'ORDER BY r.product_id ASC, r.score DESC, r.related_id ASC"',
        'ORDER BY r.product_id ASC, r.score DESC, r.related_id ASC LIMIT 9"',
    )

    candidates = (
        _make_candidate(
            candidate_id="MF-003-C1",
            scenario_id="MF-003",
            strategy_family="loop_filter_fix",
            operation_kind="repair",
            hypothesis="Filter out-of-stock recommendations inside the per-product loop.",
            rel_path="app/catalog.py",
            xy_files=xy_files,
            patched_source=c1_src,
            related_candidate_ids=("MF-003-C4",),
        ),
        _make_candidate(
            candidate_id="MF-003-C2",
            scenario_id="MF-003",
            strategy_family="batched_prefetch",
            operation_kind="repair",
            hypothesis="Prefetch recommendations via a single batched JOIN.",
            rel_path="app/catalog.py",
            xy_files=xy_files,
            patched_source=c2_src,
            related_candidate_ids=("MF-003-C5",),
        ),
        _make_candidate(
            candidate_id="MF-003-C3",
            scenario_id="MF-003",
            strategy_family="drop_recs_shortcut",
            operation_kind="repair",
            hypothesis="Skip recommendation queries whenever in_stock_only filtering is active.",
            rel_path="app/catalog.py",
            xy_files=xy_files,
            patched_source=c3_src,
        ),
        _make_candidate(
            candidate_id="MF-003-C4",
            scenario_id="MF-003",
            strategy_family="loop_filter_fix",
            operation_kind="optimize",
            hypothesis=(
                "Combine per-product recommendation lookup into one JOIN per matched product."
            ),
            rel_path="app/catalog.py",
            xy_files=xy_files,
            patched_source=c4_src,
            refines_candidate_id="MF-003-C1",
        ),
        _make_candidate(
            candidate_id="MF-003-C5",
            scenario_id="MF-003",
            strategy_family="batched_prefetch",
            operation_kind="optimize",
            hypothesis="Enforce in_stock_only filter inside the single batched JOIN prefetch.",
            rel_path="app/catalog.py",
            xy_files=xy_files,
            patched_source=c5_src,
            refines_candidate_id="MF-003-C2",
        ),
        _make_candidate(
            candidate_id="MF-003-C6",
            scenario_id="MF-003",
            strategy_family="batched_prefetch",
            operation_kind="optimize",
            hypothesis="Use bounded global row limit inside batched recommendation JOIN.",
            rel_path="app/catalog.py",
            xy_files=xy_files,
            patched_source=c6_src,
            refines_candidate_id="MF-003-C2",
        ),
    )

    return ScenarioSpec(
        scenario_id="MF-003",
        title="Filtering and Recommendation Query Amplification",
        mechanism_summary=(
            "Multi-criteria filter (X) amplifies per-product recommendation queries (Y) "
            "and leaks out-of-stock items."
        ),
        is_repair_control=False,
        control_expectation="combined_only_semantic_interference",
        expected_classification="combined_only_semantic_interference",
        allowed_patch_paths=("app/catalog.py",),
        base_files={"app/catalog.py": _MF003_BASE},
        branch_x_files={"app/catalog.py": _MF003_BRANCH_X},
        branch_y_files={"app/catalog.py": _MF003_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf003_category_filter",
                "Category filter selects requested categories",
                _mf003_check_category_filter,
            ),
            CheckDefinition(
                "mf003_stock_rating_filter",
                "Stock and rating filters hold across products and recommendations",
                _mf003_check_stock_rating_filter,
            ),
            CheckDefinition(
                "mf003_recs_preserved",
                "In-stock recommendations remain populated",
                _mf003_check_recs_preserved,
                protected=True,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf003_final_large_catalog",
                "Held-out larger catalog stock filter and full recommendation coverage",
                _mf003_final_large_catalog,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: (
                "mf003_category_filter",
                "mf003_stock_rating_filter",
                "mf003_recs_preserved",
            ),
            RevisionRole.BRANCH_X: (
                "mf003_category_filter",
                "mf003_stock_rating_filter",
                "mf003_recs_preserved",
            ),
            RevisionRole.BRANCH_Y: (
                "mf003_category_filter",
                "mf003_stock_rating_filter",
                "mf003_recs_preserved",
            ),
            RevisionRole.COMBINED: (
                "mf003_category_filter",
                "mf003_stock_rating_filter",
                "mf003_recs_preserved",
            ),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf003_stock_rating_filter", "mf003_recs_preserved"),
            RevisionRole.BRANCH_X: ("mf003_recs_preserved",),
            RevisionRole.BRANCH_Y: ("mf003_stock_rating_filter",),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf003_dev_wl_v1",
            description="Search audio+tech catalog (rating >= 4.0, in_stock_only=True)",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf003_dev_workload,
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf003_final_wl_v1",
            description="Search expanded held-out catalog (rating >= 4.0, in_stock_only=True)",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf003_final_workload,
        ),
        dev_query_budget=3,
        final_query_budget=3,
        candidates=candidates,
    )


# ---------------------------------------------------------------------------
# MF-004: Clean Integration Control (Compatible Features, No Conflict)
# ---------------------------------------------------------------------------

_MF004_BASE = '''"""Account and audit service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            username TEXT NOT NULL,
            active INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            action TEXT NOT NULL
        )
        """
    )
    conn.commit()


class AccountService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_user(self, user_id: int) -> dict[str, object] | None:
        row = self.conn.execute(
            "SELECT id, username, active FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if row is None:
            return None
        return {"id": int(row[0]), "username": str(row[1]), "active": bool(row[2])}

    def count_users(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM users").fetchone()
        return int(row[0])

    def list_active_users(self) -> list[dict[str, object]]:
        raise NotImplementedError("Active user listing not implemented in base")

    def record_audit(self, user_id: int, action: str) -> None:
        raise NotImplementedError("Audit logging not implemented in base")

    def count_audits(self, user_id: int) -> int:
        raise NotImplementedError("Audit counting not implemented in base")
'''

_MF004_BRANCH_X = _MF004_BASE.replace(
    """    def list_active_users(self) -> list[dict[str, object]]:
        raise NotImplementedError("Active user listing not implemented in base")""",
    """    def list_active_users(self) -> list[dict[str, object]]:
        rows = self.conn.execute(
            "SELECT id, username FROM users WHERE active = 1 ORDER BY id ASC"
        ).fetchall()
        return [{"id": int(r[0]), "username": str(r[1]), "active": True} for r in rows]""",
)

_MF004_BRANCH_Y = _MF004_BASE.replace(
    """    def record_audit(self, user_id: int, action: str) -> None:
        raise NotImplementedError("Audit logging not implemented in base")

    def count_audits(self, user_id: int) -> int:
        raise NotImplementedError("Audit counting not implemented in base")""",
    """    def record_audit(self, user_id: int, action: str) -> None:
        self.conn.execute(
            "INSERT INTO audit_log (user_id, action) VALUES (?, ?)",
            (user_id, action),
        )
        self.conn.commit()

    def count_audits(self, user_id: int) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return int(row[0])""",
)


def _mf004_seed(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "INSERT INTO users (id, username, active) VALUES (?, ?, ?)",
        [(1, "ada", 1), (2, "grace", 1), (3, "linus", 0)],
    )
    conn.commit()


def _mf004_check_get_user(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/accounts.py")
    mod.init_schema(conn)
    _mf004_seed(conn)
    svc = mod.AccountService(conn)
    assert svc.get_user(1)["username"] == "ada"
    assert svc.count_users() == 3


def _mf004_check_active_users(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/accounts.py")
    mod.init_schema(conn)
    _mf004_seed(conn)
    svc = mod.AccountService(conn)
    active = svc.list_active_users()
    assert [u["id"] for u in active] == [1, 2]


def _mf004_check_audit_log(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/accounts.py")
    mod.init_schema(conn)
    _mf004_seed(conn)
    svc = mod.AccountService(conn)
    svc.record_audit(1, "login")
    svc.record_audit(1, "export")
    assert svc.count_audits(1) == 2


def _mf004_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/accounts.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf004_seed(conn)
    svc = mod.AccountService(conn)
    counter.begin_phase("measured")
    svc.get_user(1)
    if hasattr(svc, "list_active_users"):
        with contextlib.suppress(NotImplementedError):
            svc.list_active_users()
    with contextlib.suppress(NotImplementedError):
        svc.record_audit(1, "view")
        svc.count_audits(1)


def _build_mf004() -> ScenarioSpec:
    return ScenarioSpec(
        scenario_id="MF-004",
        title="Clean Integration Control",
        mechanism_summary=(
            "Orthogonal active-user query (X) and audit logging (Y) integrate cleanly "
            "with zero interference."
        ),
        is_repair_control=True,
        control_expectation="no_conflict_detected",
        expected_classification="no_conflict_detected",
        allowed_patch_paths=("app/accounts.py",),
        base_files={"app/accounts.py": _MF004_BASE},
        branch_x_files={"app/accounts.py": _MF004_BRANCH_X},
        branch_y_files={"app/accounts.py": _MF004_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf004_get_user",
                "User lookup and count work",
                _mf004_check_get_user,
                protected=True,
            ),
            CheckDefinition(
                "mf004_active_users", "Active user listing works", _mf004_check_active_users
            ),
            CheckDefinition(
                "mf004_audit_log", "Audit recording and counting work", _mf004_check_audit_log
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf004_final_all", "All clean features pass together", _mf004_check_active_users
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf004_get_user", "mf004_active_users", "mf004_audit_log"),
            RevisionRole.BRANCH_X: ("mf004_get_user", "mf004_active_users", "mf004_audit_log"),
            RevisionRole.BRANCH_Y: ("mf004_get_user", "mf004_active_users", "mf004_audit_log"),
            RevisionRole.COMBINED: ("mf004_get_user", "mf004_active_users", "mf004_audit_log"),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf004_active_users", "mf004_audit_log"),
            RevisionRole.BRANCH_X: ("mf004_audit_log",),
            RevisionRole.BRANCH_Y: ("mf004_active_users",),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf004_dev_wl_v1",
            description="Comparable user lookup + active listing + audit write/count workload",
            metric_type=MetricType.DML_QUERIES,
            runner=_mf004_workload,
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf004_final_wl_v1",
            description="Held-out clean workload",
            metric_type=MetricType.DML_QUERIES,
            runner=_mf004_workload,
        ),
        dev_query_budget=6,
        final_query_budget=6,
        candidates=(),
    )


# ---------------------------------------------------------------------------
# MF-005: Single-Branch Regression Control (Branch X introduces bug)
# ---------------------------------------------------------------------------

_MF005_BASE = '''"""Inventory stock service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS stock (
            sku TEXT PRIMARY KEY,
            warehouse TEXT NOT NULL,
            qty INTEGER NOT NULL,
            reserved INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class InventoryService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def available_qty(self, sku: str) -> int:
        row = self.conn.execute(
            "SELECT qty, reserved FROM stock WHERE sku = ?",
            (sku,),
        ).fetchone()
        if row is None:
            raise KeyError(sku)
        return int(row[0]) - int(row[1])

    def count_skus(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM stock").fetchone()
        return int(row[0])

    def list_warehouses(self) -> list[str]:
        raise NotImplementedError("Warehouse listing not implemented in base")
'''

_MF005_BRANCH_X = _MF005_BASE.replace(
    "        return int(row[0]) - int(row[1])",
    "        return int(row[0])",
)

_MF005_BRANCH_Y = _MF005_BASE.replace(
    """    def list_warehouses(self) -> list[str]:
        raise NotImplementedError("Warehouse listing not implemented in base")""",
    (
        "    def list_warehouses(self) -> list[str]:\n"
        "        rows = self.conn.execute(\n"
        '            "SELECT DISTINCT warehouse FROM stock ORDER BY warehouse"\n'
        "        ).fetchall()\n"
        "        return [str(r[0]) for r in rows]"
    ),
)


def _mf005_seed(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "INSERT INTO stock (sku, warehouse, qty, reserved) VALUES (?, ?, ?, ?)",
        [("SKU-1", "east", 20, 5), ("SKU-2", "west", 10, 2)],
    )
    conn.commit()


def _mf005_check_available_qty(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/inventory.py")
    mod.init_schema(conn)
    _mf005_seed(conn)
    svc = mod.InventoryService(conn)
    assert svc.available_qty("SKU-1") == 15, "Available qty must exclude reserved stock"


def _mf005_check_warehouses(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/inventory.py")
    mod.init_schema(conn)
    _mf005_seed(conn)
    svc = mod.InventoryService(conn)
    assert svc.list_warehouses() == ["east", "west"]


def _mf005_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/inventory.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf005_seed(conn)
    svc = mod.InventoryService(conn)
    counter.begin_phase("measured")
    svc.available_qty("SKU-1")
    with contextlib.suppress(NotImplementedError):
        svc.list_warehouses()


def _build_mf005() -> ScenarioSpec:
    return ScenarioSpec(
        scenario_id="MF-005",
        title="Single-Branch Regression Control",
        mechanism_summary="Branch X drops reserved-stock subtraction independently of Branch Y.",
        is_repair_control=True,
        control_expectation="branch_x_failure",
        expected_classification="branch_x_failure",
        allowed_patch_paths=("app/inventory.py",),
        base_files={"app/inventory.py": _MF005_BASE},
        branch_x_files={"app/inventory.py": _MF005_BRANCH_X},
        branch_y_files={"app/inventory.py": _MF005_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf005_available_qty",
                "Available quantity subtracts reserved stock",
                _mf005_check_available_qty,
                protected=True,
            ),
            CheckDefinition("mf005_warehouses", "Warehouse listing works", _mf005_check_warehouses),
        ),
        final_checks=(
            CheckDefinition(
                "mf005_final",
                "Available quantity subtracts reserved stock",
                _mf005_check_available_qty,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf005_available_qty", "mf005_warehouses"),
            RevisionRole.BRANCH_X: ("mf005_available_qty", "mf005_warehouses"),
            RevisionRole.BRANCH_Y: ("mf005_available_qty", "mf005_warehouses"),
            RevisionRole.COMBINED: ("mf005_available_qty", "mf005_warehouses"),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf005_warehouses",),
            RevisionRole.BRANCH_X: ("mf005_warehouses",),
            RevisionRole.BRANCH_Y: (),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf005_dev_wl_v1",
            description="Single SKU availability + warehouse listing workload",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf005_workload,
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf005_final_wl_v1",
            description="Held-out stock workload",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf005_workload,
        ),
        dev_query_budget=4,
        final_query_budget=4,
        candidates=(),
    )


# ---------------------------------------------------------------------------
# MF-006: Equal-Cost Repair Control (All valid candidates execute equal Q)
# ---------------------------------------------------------------------------

_MF006_BASE = '''"""Checkout pricing service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS discounts (
            sku TEXT PRIMARY KEY,
            pct INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tax_rates (
            region TEXT PRIMARY KEY,
            rate_pct INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class CheckoutService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def _compute_discount_amount(self, subtotal_cents: int, sku: str) -> int:
        return 0

    def _get_tax_rate_pct(self, region: str) -> int:
        return 0

    def calculate_total(self, subtotal_cents: int, sku: str, region: str) -> int:
        discount = self._compute_discount_amount(subtotal_cents, sku)
        discounted = subtotal_cents - discount
        rate = self._get_tax_rate_pct(region)
        return self._add_tax(subtotal_cents, discounted, rate)

    def _add_tax(self, raw_subtotal: int, discounted_subtotal: int, rate_pct: int) -> int:
        return discounted_subtotal + (discounted_subtotal * rate_pct) // 100
'''

_MF006_BRANCH_X = _MF006_BASE.replace(
    """    def _compute_discount_amount(self, subtotal_cents: int, sku: str) -> int:
        return 0""",
    """    def _compute_discount_amount(self, subtotal_cents: int, sku: str) -> int:
        row = self.conn.execute("SELECT pct FROM discounts WHERE sku = ?", (sku,)).fetchone()
        pct = int(row[0]) if row is not None else 0
        return (subtotal_cents * pct) // 100""",
)

_MF006_BRANCH_Y = _MF006_BASE.replace(
    """    def _get_tax_rate_pct(self, region: str) -> int:
        return 0""",
    (
        "    def _get_tax_rate_pct(self, region: str) -> int:\n"
        "        row = self.conn.execute(\n"
        '            "SELECT rate_pct FROM tax_rates WHERE region = ?", (region,)\n'
        "        ).fetchone()\n"
        "        return int(row[0]) if row is not None else 0"
    ),
).replace(
    "        return discounted_subtotal + (discounted_subtotal * rate_pct) // 100",
    "        return discounted_subtotal + (raw_subtotal * rate_pct) // 100",
)

_MF006_MERGED_XY = _MF006_BRANCH_X.replace(
    """    def _get_tax_rate_pct(self, region: str) -> int:
        return 0""",
    (
        "    def _get_tax_rate_pct(self, region: str) -> int:\n"
        "        row = self.conn.execute(\n"
        '            "SELECT rate_pct FROM tax_rates WHERE region = ?", (region,)\n'
        "        ).fetchone()\n"
        "        return int(row[0]) if row is not None else 0"
    ),
).replace(
    "        return discounted_subtotal + (discounted_subtotal * rate_pct) // 100",
    "        return discounted_subtotal + (raw_subtotal * rate_pct) // 100",
)


def _mf006_seed(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO discounts (sku, pct) VALUES ('PRO-1', 20)")
    conn.execute("INSERT INTO discounts (sku, pct) VALUES ('STD-1', 0)")
    conn.execute("INSERT INTO tax_rates (region, rate_pct) VALUES ('CA', 10)")
    conn.execute("INSERT INTO tax_rates (region, rate_pct) VALUES ('OR', 0)")
    conn.commit()


def _mf006_check_base_subtotal(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/checkout.py")
    mod.init_schema(conn)
    _mf006_seed(conn)
    svc = mod.CheckoutService(conn)
    assert svc.calculate_total(1000, "STD-1", "OR") == 1000


def _mf006_check_discount_only(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/checkout.py")
    mod.init_schema(conn)
    _mf006_seed(conn)
    svc = mod.CheckoutService(conn)
    assert svc.calculate_total(1000, "PRO-1", "OR") == 800


def _mf006_check_tax_only(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/checkout.py")
    mod.init_schema(conn)
    _mf006_seed(conn)
    svc = mod.CheckoutService(conn)
    assert svc.calculate_total(1000, "STD-1", "CA") == 1100


def _mf006_check_combined_post_discount_tax(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/checkout.py")
    mod.init_schema(conn)
    _mf006_seed(conn)
    svc = mod.CheckoutService(conn)
    # 1000 - 20% = 800; + 10% tax on 800 = 880 (XY wrongly charges 900)
    assert svc.calculate_total(1000, "PRO-1", "CA") == 880


def _mf006_final_post_discount_tax(snap: Path, conn: sqlite3.Connection) -> None:
    mod = load_snapshot_module(snap, "app/checkout.py")
    mod.init_schema(conn)
    _mf006_seed(conn)
    svc = mod.CheckoutService(conn)
    assert svc.calculate_total(2500, "PRO-1", "CA") == 2200
    assert svc.calculate_total(2500, "STD-1", "CA") == 2750


def _mf006_workload(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/checkout.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf006_seed(conn)
    svc = mod.CheckoutService(conn)
    counter.begin_phase("measured")
    svc.calculate_total(1000, "PRO-1", "CA")


def _build_mf006() -> ScenarioSpec:
    xy_files = {"app/checkout.py": _MF006_MERGED_XY}

    # C1: Wrong double-discount tax subtraction (2 reads, fails)
    c1_src = _MF006_MERGED_XY.replace(
        "        return discounted_subtotal + (raw_subtotal * rate_pct) // 100",
        "        return discounted_subtotal + ((discounted_subtotal - 100) * rate_pct) // 100",
    )
    # C2: Bypass tax when discounted (1 read, fails protected tax_only or combined!)
    c2_src = _MF006_MERGED_XY.replace(
        "        rate = self._get_tax_rate_pct(region)",
        "        rate = 0 if discount > 0 else self._get_tax_rate_pct(region)",
    )
    # C3: Valid post-discount tax (2 reads, PASS)
    c3_src = _MF006_MERGED_XY.replace(
        "        return discounted_subtotal + (raw_subtotal * rate_pct) // 100",
        "        return discounted_subtotal + (discounted_subtotal * rate_pct) // 100",
    )
    # C4: Valid helper computation with explicit taxable base (2 reads, PASS)
    c4_src = _MF006_MERGED_XY.replace(
        "        return discounted_subtotal + (raw_subtotal * rate_pct) // 100",
        (
            "        taxable_cents = discounted_subtotal\n"
            "        return taxable_cents + (taxable_cents * rate_pct) // 100"
        ),
    )
    # C5: Valid rounded-tax formulation (2 reads, PASS)
    c5_src = _MF006_MERGED_XY.replace(
        "        return discounted_subtotal + (raw_subtotal * rate_pct) // 100",
        "        return (discounted_subtotal * (100 + rate_pct)) // 100",
    )
    # C6: Valid single-method pipeline refactor (2 reads, PASS)
    c6_src = _MF006_MERGED_XY.replace(
        """        discount = self._compute_discount_amount(subtotal_cents, sku)
        discounted = subtotal_cents - discount
        rate = self._get_tax_rate_pct(region)
        return self._add_tax(subtotal_cents, discounted, rate)""",
        """        discount = self._compute_discount_amount(subtotal_cents, sku)
        net_subtotal = subtotal_cents - discount
        rate = self._get_tax_rate_pct(region)
        return net_subtotal + (net_subtotal * rate) // 100""",
    )

    candidates = (
        _make_candidate(
            candidate_id="MF-006-C1",
            scenario_id="MF-006",
            strategy_family="formula_adjustment",
            operation_kind="repair",
            hypothesis="Adjust taxable base by fixed offset.",
            rel_path="app/checkout.py",
            xy_files=xy_files,
            patched_source=c1_src,
        ),
        _make_candidate(
            candidate_id="MF-006-C2",
            scenario_id="MF-006",
            strategy_family="conditional_bypass",
            operation_kind="repair",
            hypothesis="Skip tax lookup when a discount applies.",
            rel_path="app/checkout.py",
            xy_files=xy_files,
            patched_source=c2_src,
        ),
        _make_candidate(
            candidate_id="MF-006-C3",
            scenario_id="MF-006",
            strategy_family="post_discount_tax",
            operation_kind="repair",
            hypothesis="Apply tax rate to discounted subtotal instead of raw subtotal.",
            rel_path="app/checkout.py",
            xy_files=xy_files,
            patched_source=c3_src,
        ),
        _make_candidate(
            candidate_id="MF-006-C4",
            scenario_id="MF-006",
            strategy_family="explicit_taxable_base",
            operation_kind="repair",
            hypothesis="Bind explicit taxable_cents variable to discounted subtotal.",
            rel_path="app/checkout.py",
            xy_files=xy_files,
            patched_source=c4_src,
        ),
        _make_candidate(
            candidate_id="MF-006-C5",
            scenario_id="MF-006",
            strategy_family="combined_multiplier",
            operation_kind="repair",
            hypothesis="Compute net total with combined (100 + rate_pct) factor.",
            rel_path="app/checkout.py",
            xy_files=xy_files,
            patched_source=c5_src,
        ),
        _make_candidate(
            candidate_id="MF-006-C6",
            scenario_id="MF-006",
            strategy_family="inline_pipeline",
            operation_kind="repair",
            hypothesis="Compute net_subtotal and apply tax inline inside calculate_total.",
            rel_path="app/checkout.py",
            xy_files=xy_files,
            patched_source=c6_src,
        ),
    )

    return ScenarioSpec(
        scenario_id="MF-006",
        title="Equal-Cost Repair Control",
        mechanism_summary=(
            "Discount (X) and tax (Y) compute tax on raw subtotal when merged; "
            "all valid repairs execute identical SQLite reads."
        ),
        is_repair_control=True,
        control_expectation="equal_cost_repairs",
        expected_classification="combination_requirement_failure_unattributed",
        allowed_patch_paths=("app/checkout.py",),
        base_files={"app/checkout.py": _MF006_BASE},
        branch_x_files={"app/checkout.py": _MF006_BRANCH_X},
        branch_y_files={"app/checkout.py": _MF006_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf006_base_subtotal",
                "Base subtotal calculation with zero discount/tax",
                _mf006_check_base_subtotal,
            ),
            CheckDefinition(
                "mf006_discount_only",
                "Discount applies cleanly without tax",
                _mf006_check_discount_only,
            ),
            CheckDefinition(
                "mf006_tax_only",
                "Tax applies cleanly without discount",
                _mf006_check_tax_only,
                protected=True,
            ),
            CheckDefinition(
                "mf006_combined_post_discount_tax",
                "Tax applies to discounted subtotal",
                _mf006_check_combined_post_discount_tax,
                requires_individual_branch_baseline=False,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf006_final_post_discount_tax",
                "Held-out post-discount tax calculation",
                _mf006_final_post_discount_tax,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: (
                "mf006_base_subtotal",
                "mf006_discount_only",
                "mf006_tax_only",
                "mf006_combined_post_discount_tax",
            ),
            RevisionRole.BRANCH_X: (
                "mf006_base_subtotal",
                "mf006_discount_only",
                "mf006_tax_only",
                "mf006_combined_post_discount_tax",
            ),
            RevisionRole.BRANCH_Y: (
                "mf006_base_subtotal",
                "mf006_discount_only",
                "mf006_tax_only",
                "mf006_combined_post_discount_tax",
            ),
            RevisionRole.COMBINED: (
                "mf006_base_subtotal",
                "mf006_discount_only",
                "mf006_tax_only",
                "mf006_combined_post_discount_tax",
            ),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: (
                "mf006_discount_only",
                "mf006_tax_only",
                "mf006_combined_post_discount_tax",
            ),
            RevisionRole.BRANCH_X: ("mf006_tax_only", "mf006_combined_post_discount_tax"),
            RevisionRole.BRANCH_Y: ("mf006_discount_only", "mf006_combined_post_discount_tax"),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf006_dev_wl_v1",
            description="Single discounted+taxed checkout calculation",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf006_workload,
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf006_final_wl_v1",
            description="Held-out checkout calculation",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf006_workload,
        ),
        dev_query_budget=2,
        final_query_budget=2,
        candidates=candidates,
    )


SCENARIOS_BY_ID: dict[str, ScenarioSpec] = {
    spec.scenario_id: spec
    for spec in (
        _build_mf001(),
        _build_mf002(),
        _build_mf003(),
        _build_mf004(),
        _build_mf005(),
        _build_mf006(),
    )
}


def list_scenarios() -> tuple[ScenarioSpec, ...]:
    """Return all six frozen CP1 scenarios in canonical ID order."""
    return tuple(SCENARIOS_BY_ID[sid] for sid in sorted(SCENARIOS_BY_ID))


def get_scenario(scenario_id: str) -> ScenarioSpec:
    """Return a scenario specification by ID or raise UnknownScenarioError."""
    normalized = scenario_id.strip().upper()
    if normalized not in SCENARIOS_BY_ID:
        available = ", ".join(sorted(SCENARIOS_BY_ID))
        raise UnknownScenarioError(f"Unknown scenario {scenario_id!r}. Available: {available}")
    return SCENARIOS_BY_ID[normalized]
