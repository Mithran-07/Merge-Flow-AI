"""Tests for SQLite query instrumentation, phases, resets, and error semantics."""

from __future__ import annotations

import contextlib
import sqlite3

from mergeflow.evaluation.query_counter import (
    INSTRUMENTATION_CONVENTION,
    create_instrumented_connection,
)
from mergeflow.models import MetricType


def _init_table(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
    conn.commit()


def test_zero_and_single_query_workloads() -> None:
    """Verify zero-query and single-SELECT measurements."""
    conn, counter = create_instrumented_connection(initial_phase="setup")
    _init_table(conn)

    counter.begin_phase("measured")
    snap_zero = counter.snapshot(MetricType.READ_QUERIES)
    assert snap_zero.primary_cost == 0
    assert snap_zero.reads == 0
    assert snap_zero.setup_statements >= 1

    conn.execute("SELECT COUNT(*) FROM items").fetchone()
    snap_one = counter.snapshot(MetricType.READ_QUERIES)
    assert snap_one.primary_cost == 1
    assert snap_one.reads == 1
    assert snap_one.writes == 0
    conn.close()


def test_multiple_selects_writes_and_dml_metric() -> None:
    """Verify multiple SELECTs, INSERT/UPDATE/DELETE, and transaction exclusion."""
    conn, counter = create_instrumented_connection(initial_phase="setup")
    _init_table(conn)

    counter.begin_phase("measured")
    conn.executemany(
        "INSERT INTO items (id, name) VALUES (?, ?)",
        [(1, "alpha"), (2, "beta")],
    )
    conn.execute("UPDATE items SET name = 'alpha2' WHERE id = 1")
    conn.execute("DELETE FROM items WHERE id = 2")
    conn.commit()
    conn.execute("SELECT name FROM items").fetchall()
    conn.execute("WITH cte AS (SELECT id FROM items) SELECT * FROM cte").fetchall()

    read_snap = counter.snapshot(MetricType.READ_QUERIES)
    assert read_snap.reads == 2
    assert read_snap.primary_cost == 2
    assert read_snap.inserts == 2
    assert read_snap.updates == 1
    assert read_snap.deletes == 1
    assert read_snap.writes == 4

    dml_snap = counter.snapshot(MetricType.DML_QUERIES)
    assert dml_snap.primary_cost == 6
    conn.close()


def test_counter_reset_and_phase_isolation() -> None:
    """Verify setup/warmup exclusion, multi-phase isolation, and counter reset."""
    conn, counter = create_instrumented_connection(initial_phase="setup")
    _init_table(conn)
    conn.execute("INSERT INTO items (id, name) VALUES (1, 'seed')")
    conn.commit()

    with counter.measure_phase("warmup"):
        conn.execute("SELECT * FROM items").fetchall()
        conn.execute("SELECT * FROM items").fetchall()

    with counter.measure_phase("measured"):
        conn.execute("SELECT * FROM items WHERE id = 1").fetchone()

    snap = counter.snapshot(MetricType.READ_QUERIES, phase="measured")
    assert snap.primary_cost == 1
    assert snap.warmup_statements == 2
    assert snap.setup_statements >= 2

    counter.reset("measured")
    assert counter.snapshot(MetricType.READ_QUERIES, phase="measured").primary_cost == 0
    assert counter.snapshot(MetricType.READ_QUERIES, phase="warmup").reads == 2

    counter.reset()
    assert counter.snapshot(MetricType.READ_QUERIES, phase="warmup").reads == 0
    conn.close()


def test_independent_connections_and_repeated_determinism() -> None:
    """Verify separate connections do not leak counts and repeat deterministically."""
    costs: list[int] = []
    for _ in range(3):
        c1, k1 = create_instrumented_connection(initial_phase="setup")
        c2, k2 = create_instrumented_connection(initial_phase="setup")
        _init_table(c1)
        _init_table(c2)
        k1.begin_phase("measured")
        k2.begin_phase("measured")
        c1.execute("INSERT INTO items (id, name) VALUES (1, 'x')")
        c1.execute("SELECT * FROM items").fetchall()
        c2.execute("SELECT * FROM items").fetchall()
        c2.execute("SELECT * FROM items").fetchall()
        assert k1.snapshot(MetricType.READ_QUERIES).reads == 1
        assert k2.snapshot(MetricType.READ_QUERIES).reads == 2
        costs.append(k1.snapshot(MetricType.DML_QUERIES).primary_cost)
        c1.close()
        c2.close()
    assert costs == [2, 2, 2]


def test_failed_sql_execution_convention() -> None:
    """Runtime IntegrityError is traced; prepare-time syntax OperationalError is not."""
    conn, counter = create_instrumented_connection(initial_phase="setup")
    _init_table(conn)
    conn.execute("INSERT INTO items (id, name) VALUES (1, 'ok')")
    conn.commit()

    counter.begin_phase("measured")
    with contextlib.suppress(sqlite3.IntegrityError):
        conn.execute("INSERT INTO items (id, name) VALUES (1, 'dup')")
    assert counter.snapshot(MetricType.DML_QUERIES).inserts == 1

    with contextlib.suppress(sqlite3.OperationalError):
        conn.execute("SELEC SYNTAX ERROR")
    assert counter.snapshot(MetricType.DML_QUERIES).primary_cost == 1
    assert "convention_id" in INSTRUMENTATION_CONVENTION
    conn.close()
