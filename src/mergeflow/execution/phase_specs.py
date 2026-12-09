"""Single-phase self-contained check/workload emitter keeping final eval out of dev runs."""

from __future__ import annotations

_DEV_PHASE_SPEC_SOURCE = '''"""Evaluator-only dev checks, workloads, and diagnostic probes."""
from __future__ import annotations


def _mf001_seed(conn):
    rows = [
        (1, "electronics", 1000), (2, "electronics", 2000),
        (3, "electronics", 3000), (4, "electronics", 4000),
        (5, "books", 1500), (6, "books", 2500),
        (7, "books", 3500), (8, "books", 4500),
        (9, "home", 1200), (10, "home", 2200),
        (11, "home", 3200), (12, "home", 4200),
    ]
    conn.executemany(
        "INSERT INTO products (id, category, price_cents) VALUES (?, ?, ?)",
        rows,
    )
    conn.commit()


def _mf002_seed(conn):
    orders = [
        (1, "alice", 1, "open"), (2, "bob", 5, "open"),
        (3, "carol", 3, "open"), (4, "dave", 5, "open"),
        (5, "erin", 2, "open"), (6, "frank", 4, "open"),
        (7, "grace", 1, "open"), (8, "heidi", 3, "open"),
    ]
    items = [
        (1, 2, "SKU-A", 1), (2, 2, "SKU-B", 2), (3, 4, "SKU-C", 1),
        (4, 6, "SKU-D", 3), (5, 3, "SKU-E", 1), (6, 8, "SKU-F", 2),
    ]
    conn.executemany(
        "INSERT INTO orders (id, customer, priority, status) VALUES (?, ?, ?, ?)",
        orders,
    )
    conn.executemany(
        "INSERT INTO order_items (id, order_id, sku, qty) VALUES (?, ?, ?, ?)",
        items,
    )
    conn.commit()


def _mf003_seed(conn):
    catalog = [
        (1, "Alpha Mic", "audio", 4.7, 1), (2, "Beta Amp", "audio", 4.5, 1),
        (3, "Gamma Speaker", "audio", 3.2, 1), (4, "Delta Cable", "audio", 4.8, 0),
        (5, "Echo Keyboard", "tech", 4.9, 1), (6, "Foxtrot Mouse", "tech", 4.2, 1),
        (7, "Golf Hub", "tech", 4.1, 1), (8, "Hotel Dock", "tech", 4.6, 1),
        (9, "India Stand", "tech", 4.3, 1), (10, "Juliet Monitor", "tech", 4.4, 1),
    ]
    rel = [
        (1, 2, 95), (1, 4, 80), (2, 1, 90), (2, 4, 70),
        (5, 6, 99), (5, 4, 60), (6, 5, 95), (7, 8, 88),
        (8, 7, 85), (9, 10, 82), (10, 9, 80), (10, 4, 50),
    ]
    conn.executemany(
        "INSERT INTO catalog (id, name, category, rating, in_stock) "
        "VALUES (?, ?, ?, ?, ?)",
        catalog,
    )
    conn.executemany(
        "INSERT INTO related_items (product_id, related_id, score) VALUES (?, ?, ?)",
        rel,
    )
    conn.commit()


def _mf006_seed(conn):
    conn.execute("INSERT INTO discounts (sku, pct) VALUES ('PRO-1', 20)")
    conn.execute("INSERT INTO discounts (sku, pct) VALUES ('STD-1', 0)")
    conn.execute("INSERT INTO tax_rates (region, rate_pct) VALUES ('CA', 10)")
    conn.execute("INSERT INTO tax_rates (region, rate_pct) VALUES ('OR', 0)")
    conn.commit()


def _run_checks(specs, workspace_dir, load_module, wrap_conn=None):
    import sqlite3

    passed, failed, details = [], [], []
    infra_error = False
    protected_ok = True
    for tid, protected, fn in specs:
        raw_conn = sqlite3.connect(":memory:")
        raw_conn.row_factory = sqlite3.Row
        conn = wrap_conn(raw_conn) if wrap_conn is not None else raw_conn
        try:
            fn(workspace_dir, conn, load_module)
        except AssertionError as exc:
            failed.append(tid)
            if protected:
                protected_ok = False
            details.append(
                {
                    "test_id": tid,
                    "status": "failed",
                    "protected": protected,
                    "detail": str(exc) or "Assertion failed",
                }
            )
        except Exception as exc:  # noqa: BLE001
            infra_error = True
            failed.append(tid)
            if protected:
                protected_ok = False
            details.append(
                {
                    "test_id": tid,
                    "status": "error",
                    "protected": protected,
                    "detail": f"{type(exc).__name__}: {exc}",
                }
            )
        else:
            passed.append(tid)
            details.append(
                {
                    "test_id": tid,
                    "status": "passed",
                    "protected": protected,
                    "detail": "Passed",
                }
            )
        finally:
            raw_conn.close()
    return {
        "execution_valid": not infra_error,
        "all_required_passed": (not infra_error) and len(failed) == 0,
        "protected_preserved": protected_ok,
        "applicable_tests": [s[0] for s in specs],
        "passed_tests": passed,
        "failed_tests": failed,
        "inapplicable_tests": [],
        "missing_tests": [],
        "results": details,
        "error_diagnostic": "",
    }


def _c1(w, c, l):
    m = l(w, "app/store.py")
    m.init_schema(c)
    _mf001_seed(c)
    s = m.ProductStore(c)
    assert s.get_price(1) == 1000
    s.update_price(1, 1250)
    assert s.get_price(1) == 1250


def _c2(w, c, l):
    m = l(w, "app/store.py")
    m.init_schema(c)
    _mf001_seed(c)
    s = m.ProductStore(c)
    assert s.get_price(5) == 1500
    assert s.get_price(5) == 1500
    assert s.cache_hits >= 1


def _c3(w, c, l):
    m = l(w, "app/store.py")
    m.init_schema(c)
    _mf001_seed(c)
    s = m.ProductStore(c)
    assert s.get_price(1) == 1000 and s.get_price(2) == 2000
    assert s.apply_bulk_adjustment("electronics", 500) == 4
    assert s.get_price(1) == 1500 and s.get_price(2) == 2500


def _o1(w, c, l):
    m = l(w, "app/orders.py")
    m.init_schema(c)
    _mf002_seed(c)
    s = m.OrdersService(c)
    p1 = [o["id"] for o in s.list_orders_page(page=1, page_size=4)]
    p2 = [o["id"] for o in s.list_orders_page(page=2, page_size=4)]
    assert len(p1) == 4 and len(p2) == 4 and not (set(p1) & set(p2))


def _o2(w, c, l):
    m = l(w, "app/orders.py")
    m.init_schema(c)
    _mf002_seed(c)
    s = m.OrdersService(c)
    k = [(-int(o["priority"]), int(o["id"])) for o in s.list_orders_page(page=1, page_size=4)]
    assert k == sorted(k)


def _o3(w, c, l):
    m = l(w, "app/orders.py")
    m.init_schema(c)
    _mf002_seed(c)
    s = m.OrdersService(c)
    b = {o["id"]: o for o in s.list_orders_page(page=1, page_size=8)}
    assert len(b[2]["items"]) == 2 and len(b[6]["items"]) == 1


def _o4(w, c, l):
    m = l(w, "app/orders.py")
    m.init_schema(c)
    _mf002_seed(c)
    s = m.OrdersService(c)
    ids = {o["id"] for o in s.list_orders_page(page=1, page_size=8)}
    assert {1, 5, 7}.issubset(ids)


def _k1(w, c, l):
    m = l(w, "app/catalog.py")
    m.init_schema(c)
    _mf003_seed(c)
    s = m.CatalogService(c)
    assert {r["category"] for r in s.search_products(categories=["audio"])} == {"audio"}


def _k2(w, c, l):
    m = l(w, "app/catalog.py")
    m.init_schema(c)
    _mf003_seed(c)
    s = m.CatalogService(c)
    rows = s.search_products(categories=["audio", "tech"], min_rating=4.0, in_stock_only=True)
    for row in rows:
        assert row["rating"] >= 4.0 and row["in_stock"]
        assert all(x["in_stock"] for x in row["recommendations"])


def _k3(w, c, l):
    m = l(w, "app/catalog.py")
    m.init_schema(c)
    _mf003_seed(c)
    s = m.CatalogService(c)
    rows = s.search_products(categories=["audio"], min_rating=4.0, in_stock_only=True)
    by_id = {r["id"]: r for r in rows}
    assert by_id[1]["recommendations"] and by_id[1]["recommendations"][0]["id"] == 2


def _x1(w, c, l):
    m = l(w, "app/checkout.py")
    m.init_schema(c)
    _mf006_seed(c)
    s = m.CheckoutService(c)
    assert s.calculate_total(1000, "STD-1", "OR") == 1000


def _x2(w, c, l):
    m = l(w, "app/checkout.py")
    m.init_schema(c)
    _mf006_seed(c)
    s = m.CheckoutService(c)
    assert s.calculate_total(1000, "PRO-1", "OR") == 800


def _x3(w, c, l):
    m = l(w, "app/checkout.py")
    m.init_schema(c)
    _mf006_seed(c)
    s = m.CheckoutService(c)
    assert s.calculate_total(1000, "STD-1", "CA") == 1100


def _x4(w, c, l):
    m = l(w, "app/checkout.py")
    m.init_schema(c)
    _mf006_seed(c)
    s = m.CheckoutService(c)
    assert s.calculate_total(1000, "PRO-1", "CA") == 880


def run_correctness(*, scenario_id, workspace_dir, load_module, wrap_conn=None):
    table = {
        "MF-001": [
            ("mf001_base_rw", False, _c1),
            ("mf001_cache_hits", True, _c2),
            ("mf001_bulk_visibility", False, _c3),
        ],
        "MF-002": [
            ("mf002_pagination_bounds", False, _o1),
            ("mf002_priority_ordering", False, _o2),
            ("mf002_items_attached", False, _o3),
            ("mf002_zero_item_orders_preserved", True, _o4),
        ],
        "MF-003": [
            ("mf003_category_filter", False, _k1),
            ("mf003_stock_rating_filter", False, _k2),
            ("mf003_recs_preserved", True, _k3),
        ],
        "MF-006": [
            ("mf006_base_subtotal", False, _x1),
            ("mf006_discount_only", False, _x2),
            ("mf006_tax_only", True, _x3),
            ("mf006_combined_post_discount_tax", False, _x4),
        ],
    }
    return _run_checks(table[scenario_id], workspace_dir, load_module, wrap_conn=wrap_conn)


def run_workload(*, scenario_id, workspace_dir, conn, counter, load_module):
    if scenario_id == "MF-001":
        m = load_module(workspace_dir, "app/store.py")
        counter.begin_phase("setup")
        m.init_schema(conn)
        _mf001_seed(conn)
        s = m.ProductStore(conn)
        counter.begin_phase("warmup")
        for pid in range(1, 13):
            s.get_price(pid)
        counter.begin_phase("measured")
        for pid in range(5, 13):
            s.get_price(pid)
        s.apply_bulk_adjustment("electronics", 200)
        for _ in range(2):
            for pid in range(1, 13):
                s.get_price(pid)
        return {"workload_id": "mf001_dev_wl_v1", "metric_type": "read_queries"}
    if scenario_id == "MF-002":
        m = load_module(workspace_dir, "app/orders.py")
        counter.begin_phase("setup")
        m.init_schema(conn)
        _mf002_seed(conn)
        s = m.OrdersService(conn)
        counter.begin_phase("measured")
        s.list_orders_page(page=1, page_size=4)
        s.list_orders_page(page=2, page_size=4)
        return {"workload_id": "mf002_dev_wl_v1", "metric_type": "read_queries"}
    if scenario_id == "MF-003":
        m = load_module(workspace_dir, "app/catalog.py")
        counter.begin_phase("setup")
        m.init_schema(conn)
        _mf003_seed(conn)
        s = m.CatalogService(conn)
        counter.begin_phase("measured")
        s.search_products(categories=["audio", "tech"], min_rating=4.0, in_stock_only=True)
        return {"workload_id": "mf003_dev_wl_v1", "metric_type": "read_queries"}
    if scenario_id == "MF-006":
        m = load_module(workspace_dir, "app/checkout.py")
        counter.begin_phase("setup")
        m.init_schema(conn)
        _mf006_seed(conn)
        s = m.CheckoutService(conn)
        counter.begin_phase("measured")
        s.calculate_total(1000, "PRO-1", "CA")
        return {"workload_id": "mf006_dev_wl_v1", "metric_type": "read_queries"}
    raise ValueError(f"Unsupported workload scenario: {scenario_id!r}")


def run_diagnostic(*, scenario_id, probe_id, workspace_dir, conn, load_module):
    if scenario_id == "MF-001" and probe_id == "probe_cache_read_update_read":
        m = load_module(workspace_dir, "app/store.py")
        m.init_schema(conn)
        _mf001_seed(conn)
        s = m.ProductStore(conn)
        before = s.get_price(1)
        s.apply_bulk_adjustment("electronics", 500)
        after = s.get_price(1)
        stale = before == 1000 and after != 1500
        return {
            "relevant_to_hypothesis": True,
            "supports_hypothesis": stale,
            "observed_summary": f"get_price(1) before={before}, after bulk +500={after}",
            "details": {"before": before, "after": after},
        }
    return {
        "relevant_to_hypothesis": False,
        "supports_hypothesis": None,
        "observed_summary": f"No runnable probe {probe_id} for {scenario_id}",
        "details": {},
    }
'''

_FINAL_PHASE_SPEC_SOURCE = '''"""Evaluator-only isolated held-out final checks and workloads."""
from __future__ import annotations


def _mf001_seed(conn):
    rows = [
        (1, "electronics", 1000), (2, "electronics", 2000),
        (3, "electronics", 3000), (4, "electronics", 4000),
        (5, "books", 1500), (6, "books", 2500),
        (7, "books", 3500), (8, "books", 4500),
        (9, "home", 1200), (10, "home", 2200),
        (11, "home", 3200), (12, "home", 4200),
    ]
    conn.executemany(
        "INSERT INTO products (id, category, price_cents) VALUES (?, ?, ?)",
        rows,
    )
    conn.commit()


def _mf002_seed_heavy(conn):
    orders = [
        (1, "alice", 1, "open"), (2, "bob", 5, "open"),
        (3, "carol", 3, "open"), (4, "dave", 5, "open"),
        (5, "erin", 2, "open"), (6, "frank", 4, "open"),
        (7, "grace", 1, "open"), (8, "heidi", 3, "open"),
    ]
    items = [
        (1, 2, "SKU-A", 1), (2, 2, "SKU-B", 2), (3, 4, "SKU-C", 1),
        (4, 6, "SKU-D", 3), (5, 3, "SKU-E", 1), (6, 8, "SKU-F", 2),
        (7, 2, "SKU-G", 1), (8, 2, "SKU-H", 1), (9, 2, "SKU-I", 1),
        (10, 4, "SKU-J", 2), (11, 6, "SKU-K", 2),
    ]
    conn.executemany(
        "INSERT INTO orders (id, customer, priority, status) VALUES (?, ?, ?, ?)",
        orders,
    )
    conn.executemany(
        "INSERT INTO order_items (id, order_id, sku, qty) VALUES (?, ?, ?, ?)",
        items,
    )
    conn.commit()


def _mf003_seed_large(conn):
    catalog = [
        (1, "Alpha Mic", "audio", 4.7, 1), (2, "Beta Amp", "audio", 4.5, 1),
        (3, "Gamma Speaker", "audio", 3.2, 1), (4, "Delta Cable", "audio", 4.8, 0),
        (5, "Echo Keyboard", "tech", 4.9, 1), (6, "Foxtrot Mouse", "tech", 4.2, 1),
        (7, "Golf Hub", "tech", 4.1, 1), (8, "Hotel Dock", "tech", 4.6, 1),
        (9, "India Stand", "tech", 4.3, 1), (10, "Juliet Monitor", "tech", 4.4, 1),
        (11, "Kilo Webcam", "tech", 4.6, 1), (12, "Lima Tripod", "tech", 4.4, 1),
        (13, "Mike Mixer", "audio", 4.8, 1),
    ]
    rel = [
        (1, 2, 95), (1, 4, 80), (2, 1, 90), (2, 4, 70),
        (5, 6, 99), (5, 4, 60), (6, 5, 95), (7, 8, 88),
        (8, 7, 85), (9, 10, 82), (10, 9, 80), (10, 4, 50),
        (7, 11, 75), (8, 11, 74), (9, 12, 72), (10, 12, 71),
        (11, 12, 90), (12, 11, 89), (13, 1, 91), (13, 4, 40), (1, 13, 85),
    ]
    conn.executemany(
        "INSERT INTO catalog (id, name, category, rating, in_stock) "
        "VALUES (?, ?, ?, ?, ?)",
        catalog,
    )
    conn.executemany(
        "INSERT INTO related_items (product_id, related_id, score) VALUES (?, ?, ?)",
        rel,
    )
    conn.commit()


def _mf006_seed(conn):
    conn.execute("INSERT INTO discounts (sku, pct) VALUES ('PRO-1', 20)")
    conn.execute("INSERT INTO discounts (sku, pct) VALUES ('STD-1', 0)")
    conn.execute("INSERT INTO tax_rates (region, rate_pct) VALUES ('CA', 10)")
    conn.execute("INSERT INTO tax_rates (region, rate_pct) VALUES ('OR', 0)")
    conn.commit()


def _run_checks(specs, workspace_dir, load_module, wrap_conn=None):
    import sqlite3

    passed, failed, details = [], [], []
    infra_error = False
    protected_ok = True
    for tid, protected, fn in specs:
        raw_conn = sqlite3.connect(":memory:")
        raw_conn.row_factory = sqlite3.Row
        conn = wrap_conn(raw_conn) if wrap_conn is not None else raw_conn
        try:
            fn(workspace_dir, conn, load_module)
        except AssertionError as exc:
            failed.append(tid)
            if protected:
                protected_ok = False
            details.append(
                {
                    "test_id": tid,
                    "status": "failed",
                    "protected": protected,
                    "detail": str(exc) or "Assertion failed",
                }
            )
        except Exception as exc:  # noqa: BLE001
            infra_error = True
            failed.append(tid)
            if protected:
                protected_ok = False
            details.append(
                {
                    "test_id": tid,
                    "status": "error",
                    "protected": protected,
                    "detail": f"{type(exc).__name__}: {exc}",
                }
            )
        else:
            passed.append(tid)
            details.append(
                {
                    "test_id": tid,
                    "status": "passed",
                    "protected": protected,
                    "detail": "Passed",
                }
            )
        finally:
            raw_conn.close()
    return {
        "execution_valid": not infra_error,
        "all_required_passed": (not infra_error) and len(failed) == 0,
        "protected_preserved": protected_ok,
        "applicable_tests": [s[0] for s in specs],
        "passed_tests": passed,
        "failed_tests": failed,
        "inapplicable_tests": [],
        "missing_tests": [],
        "results": details,
        "error_diagnostic": "",
    }


def _f1_a(w, c, l):
    m = l(w, "app/store.py")
    m.init_schema(c)
    _mf001_seed(c)
    s = m.ProductStore(c)
    assert s.get_price(1) == 1000
    s.update_price(1, 1250)
    assert s.get_price(1) == 1250


def _f1_b(w, c, l):
    m = l(w, "app/store.py")
    m.init_schema(c)
    _mf001_seed(c)
    s = m.ProductStore(c)
    assert s.get_price(5) == 1500 and s.get_price(6) == 2500
    assert s.get_price(9) == 1200 and s.get_price(1) == 1000
    s.apply_bulk_adjustment("books", 300)
    assert s.get_price(5) == 1800 and s.get_price(6) == 2800
    s.apply_bulk_adjustment("home", -200)
    assert s.get_price(9) == 1000
    hb = s.cache_hits
    assert s.get_price(1) == 1000 and s.cache_hits > hb


def _f2_a(w, c, l):
    m = l(w, "app/orders.py")
    m.init_schema(c)
    _mf002_seed_heavy(c)
    s = m.OrdersService(c)
    p1 = s.list_orders_page(page=1, page_size=4)
    p2 = s.list_orders_page(page=2, page_size=4)
    assert [o["id"] for o in p1] == [2, 4, 6, 3]
    assert [o["id"] for o in p2] == [8, 5, 1, 7]
    assert len(p1[0]["items"]) == 5 and p2[2]["items"] == []


def _f3_a(w, c, l):
    m = l(w, "app/catalog.py")
    m.init_schema(c)
    _mf003_seed_large(c)
    s = m.CatalogService(c)
    rows = s.search_products(categories=["audio", "tech"], min_rating=4.0, in_stock_only=True)
    by_id = {r["id"]: r for r in rows}
    assert len(rows) == 11
    assert all(rec["in_stock"] for p in rows for rec in p["recommendations"])
    assert len(by_id[13]["recommendations"]) == 1 and by_id[13]["recommendations"][0]["id"] == 1


def _f6_a(w, c, l):
    m = l(w, "app/checkout.py")
    m.init_schema(c)
    _mf006_seed(c)
    s = m.CheckoutService(c)
    assert s.calculate_total(2500, "PRO-1", "CA") == 2200
    assert s.calculate_total(2500, "STD-1", "CA") == 2750


def run_correctness(*, scenario_id, workspace_dir, load_module, wrap_conn=None):
    table = {
        "MF-001": [
            ("mf001_final_base_rw", False, _f1_a),
            ("mf001_final_multi_category", True, _f1_b),
        ],
        "MF-002": [("mf002_final_heavy_items", True, _f2_a)],
        "MF-003": [("mf003_final_large_catalog", True, _f3_a)],
        "MF-006": [("mf006_final_post_discount_tax", True, _f6_a)],
    }
    return _run_checks(table[scenario_id], workspace_dir, load_module, wrap_conn=wrap_conn)


def run_workload(*, scenario_id, workspace_dir, conn, counter, load_module):
    if scenario_id == "MF-001":
        m = load_module(workspace_dir, "app/store.py")
        counter.begin_phase("setup")
        m.init_schema(conn)
        _mf001_seed(conn)
        s = m.ProductStore(conn)
        counter.begin_phase("warmup")
        for pid in range(1, 13):
            s.get_price(pid)
        counter.begin_phase("measured")
        s.apply_bulk_adjustment("books", 300)
        s.apply_bulk_adjustment("home", -150)
        for _ in range(2):
            for pid in range(1, 13):
                s.get_price(pid)
        return {"workload_id": "mf001_final_wl_v1", "metric_type": "read_queries"}
    if scenario_id == "MF-002":
        m = load_module(workspace_dir, "app/orders.py")
        counter.begin_phase("setup")
        m.init_schema(conn)
        _mf002_seed_heavy(conn)
        s = m.OrdersService(conn)
        counter.begin_phase("measured")
        s.list_orders_page(page=1, page_size=4)
        s.list_orders_page(page=2, page_size=4)
        return {"workload_id": "mf002_final_wl_v1", "metric_type": "read_queries"}
    if scenario_id == "MF-003":
        m = load_module(workspace_dir, "app/catalog.py")
        counter.begin_phase("setup")
        m.init_schema(conn)
        _mf003_seed_large(conn)
        s = m.CatalogService(conn)
        counter.begin_phase("measured")
        s.search_products(categories=["audio", "tech"], min_rating=4.0, in_stock_only=True)
        return {"workload_id": "mf003_final_wl_v1", "metric_type": "read_queries"}
    if scenario_id == "MF-006":
        m = load_module(workspace_dir, "app/checkout.py")
        counter.begin_phase("setup")
        m.init_schema(conn)
        _mf006_seed(conn)
        s = m.CheckoutService(conn)
        counter.begin_phase("measured")
        s.calculate_total(1000, "PRO-1", "CA")
        return {"workload_id": "mf006_final_wl_v1", "metric_type": "read_queries"}
    raise ValueError(f"Unsupported workload scenario: {scenario_id!r}")
'''


def render_phase_spec_source(phase: str) -> str:
    """Return ONLY the dev OR final harness code matching ``phase``."""
    if phase in {"dev_correctness", "dev_workload", "diagnostic_probe"}:
        return _DEV_PHASE_SPEC_SOURCE
    if phase in {"final_correctness", "final_workload"}:
        return _FINAL_PHASE_SPEC_SOURCE
    raise ValueError(f"Unknown execution phase: {phase!r}")
