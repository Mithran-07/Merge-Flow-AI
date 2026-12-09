"""Tests for CP4 host-owned SQLiteResourceBroker security, phases, and query counting."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from mergeflow.evaluation.query_counter import CONVENTION_ID as CP1_CONVENTION_ID
from mergeflow.evaluation.query_counter import QueryCounter
from mergeflow.execution.models import ExecutionPolicy
from mergeflow.execution.resource_broker import (
    CP4_MEASUREMENT_CONVENTION_ID,
    BrokerLimits,
    SQLiteResourceBroker,
)
from mergeflow.execution.trusted_evaluator import (
    CandidateApplicationError,
    HardenedWorkerSession,
)
from mergeflow.models import MetricType


def test_broker_phase_separation_and_cp1_compatibility() -> None:
    """Verify broker separates setup/warmup/measured and matches CP1 QueryCounter counts."""
    broker = SQLiteResourceBroker()
    cp1_raw = sqlite3.connect(":memory:")
    cp1_cnt = QueryCounter(initial_phase="setup")
    cp1_raw.set_trace_callback(cp1_cnt.callback)
    try:
        ddl = "CREATE TABLE items (id INTEGER PRIMARY KEY, category TEXT, price INTEGER)"
        seed = "INSERT INTO items (id, category, price) VALUES (?, ?, ?)"
        broker.begin_phase("setup")
        broker.host_execute(ddl)
        broker.host_executemany(seed, [(1, "books", 100), (2, "books", 200), (3, "tech", 300)])
        broker.host_commit()

        cp1_raw.execute(ddl)
        cp1_raw.executemany(seed, [(1, "books", 100), (2, "books", 200), (3, "tech", 300)])
        cp1_raw.commit()

        broker.begin_phase("warmup")
        cp1_cnt.begin_phase("warmup")
        r_warm = broker.handle_candidate_request(
            {"op": "execute", "sql": "SELECT price FROM items WHERE id = ?", "params": [1]}
        )
        assert r_warm["ok"] is True
        cp1_raw.execute("SELECT price FROM items WHERE id = ?", (1,)).fetchall()

        broker.begin_phase("measured")
        cp1_cnt.begin_phase("measured")
        for pid in (2, 3):
            res = broker.handle_candidate_request(
                {"op": "execute", "sql": "SELECT price FROM items WHERE id = ?", "params": [pid]}
            )
            assert res["ok"] is True
            cp1_raw.execute("SELECT price FROM items WHERE id = ?", (pid,)).fetchall()
        upd = broker.handle_candidate_request(
            {
                "op": "execute",
                "sql": "UPDATE items SET price = ? WHERE category = ?",
                "params": [150, "books"],
            }
        )
        assert upd["ok"] is True
        cp1_raw.execute("UPDATE items SET price = ? WHERE category = ?", (150, "books"))

        b_snap = broker.snapshot(MetricType.DML_QUERIES, phase="measured")
        c_snap = cp1_cnt.snapshot(MetricType.DML_QUERIES, phase="measured")
        assert b_snap.convention_id == CP4_MEASUREMENT_CONVENTION_ID
        assert c_snap.convention_id == CP1_CONVENTION_ID
        assert b_snap.reads == c_snap.reads == 2
        assert b_snap.updates == c_snap.updates == 1
        assert b_snap.primary_cost == c_snap.primary_cost == 3
        assert b_snap.setup_statements == c_snap.setup_statements
        assert b_snap.warmup_statements == c_snap.warmup_statements
        qm = b_snap.to_query_measurement()
        assert qm.convention_id == CP4_MEASUREMENT_CONVENTION_ID
        assert qm.primary_cost == 3
    finally:
        broker.close()
        cp1_raw.close()


def test_broker_blocks_forbidden_sql_operations_and_counter_reset_attempts() -> None:
    """Candidate requests cannot reset counters, change phases, or run PRAGMA/ATTACH/DDL."""
    broker = SQLiteResourceBroker()
    try:
        broker.begin_phase("setup")
        broker.host_execute("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
        broker.begin_phase("measured")

        for bad_req in (
            {"op": "reset_counters"},
            {"op": "begin_phase", "phase": "setup"},
            {"op": "execute", "sql": "PRAGMA user_version = 42"},
            {"op": "execute", "sql": "ATTACH DATABASE ':memory:' AS extra"},
            {"op": "execute", "sql": "ALTER TABLE t ADD COLUMN extra TEXT"},
            {"op": "execute", "sql": "DROP TABLE t"},
            {"op": "execute", "sql": "CREATE TABLE sneaky (x INT)"},
            {"op": "execute", "sql": "CREATE TRIGGER tr AFTER INSERT ON t BEGIN SELECT 1; END"},
        ):
            res = broker.handle_candidate_request(bad_req)
            assert res["ok"] is False
            assert res["rejected"] is True
        snap = broker.snapshot()
        assert snap.rejected_requests == 8
    finally:
        broker.close()


def test_broker_enforces_request_byte_param_and_row_limits() -> None:
    """Verify BrokerLimits halt oversized queries, excessive rows, and request flooding."""
    lim = BrokerLimits(
        max_sql_bytes=80,
        max_params=2,
        max_result_rows=3,
        max_resource_requests=4,
    )
    broker = SQLiteResourceBroker(limits=lim)
    try:
        broker.begin_phase("setup")
        broker.host_execute("CREATE TABLE n (id INTEGER PRIMARY KEY)")
        broker.host_executemany("INSERT INTO n VALUES (?)", [(i,) for i in range(10)])
        broker.begin_phase("measured")

        # SQL length check (counts against request cap)
        long_res = broker.handle_candidate_request(
            {"op": "execute", "sql": "SELECT " + ("1," * 50)}
        )
        assert long_res["ok"] is False and long_res["rejected"] is True

        # Param cap
        param_res = broker.handle_candidate_request(
            {"op": "execute", "sql": "SELECT ?", "params": [1, 2, 3]}
        )
        assert param_res["ok"] is False and param_res["rejected"] is True

        # Row cap
        row_res = broker.handle_candidate_request({"op": "execute", "sql": "SELECT id FROM n"})
        assert row_res["ok"] is False and row_res["rejected"] is True

        # 4th allowed request works, 5th hits max_resource_requests
        ok_res = broker.handle_candidate_request({"op": "execute", "sql": "SELECT 1"})
        assert ok_res["ok"] is True
        flood_res = broker.handle_candidate_request({"op": "execute", "sql": "SELECT 1"})
        assert flood_res["ok"] is False and flood_res["rejected"] is True
    finally:
        broker.close()


def test_broker_proxy_context_manager_commit_and_rollback(tmp_path: Path) -> None:
    """Verify BrokerProxyConnection supports `with self.conn:` commit and rollback via IPC."""
    ws = tmp_path / "ws"
    (ws / "app").mkdir(parents=True)
    (ws / "app" / "ctx_svc.py").write_text(
        """
class CtxService:
    def __init__(self, conn):
        self.conn = conn

    def commit_ok(self) -> None:
        with self.conn:
            self.conn.execute("INSERT INTO log (msg) VALUES (?)", ("ok",))

    def fail_midway(self) -> None:
        with self.conn:
            self.conn.execute("INSERT INTO log (msg) VALUES (?)", ("rolled_back",))
            raise ValueError("abort_tx")
""",
        encoding="utf-8",
    )

    broker = SQLiteResourceBroker()
    try:
        broker.begin_phase("setup")
        broker.host_execute("CREATE TABLE log (id INTEGER PRIMARY KEY AUTOINCREMENT, msg TEXT)")
        broker.host_commit()
        broker.begin_phase("measured")

        with HardenedWorkerSession(
            policy=ExecutionPolicy(),
            workspace_dir=ws,
            broker=broker,
            use_subprocess_transport=True,
        ) as sess:
            sess.initialize_application(
                module_path="app/ctx_svc.py",
                class_name="CtxService",
                run_init_schema=False,
            )
            sess.invoke_method("commit_ok")
            with pytest.raises(CandidateApplicationError) as exc_info:
                sess.invoke_method("fail_midway")
            assert exc_info.value.error_type == "ValueError"
            sess.shutdown()

        snap = broker.snapshot(MetricType.DML_QUERIES, phase="measured")
        assert snap.inserts == 2
        assert snap.transactions == 4  # 2 implicit BEGIN + 1 COMMIT + 1 ROLLBACK
        assert snap.measured_resource_requests == 4  # 2 INSERT + commit + rollback
        rows = broker.host_execute("SELECT msg FROM log ORDER BY id", phase="setup")
        assert [r[0] for r in rows] == ["ok"]
    finally:
        broker.close()
