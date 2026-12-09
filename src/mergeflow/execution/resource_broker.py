"""Evaluator-owned SQLite resource broker enforcing CP4 isolation and measurement."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass
from typing import Any

from mergeflow.evaluation.query_counter import QueryCounter
from mergeflow.models import MetricType, QueryMeasurement

CP4_MEASUREMENT_CONVENTION_ID = "cp4-broker-query-count-v1"
ALLOWED_BROKER_OPERATIONS = frozenset({"execute", "executemany", "commit", "rollback"})

_FORBIDDEN_AUTHORIZER_ACTIONS: frozenset[int] = frozenset(
    getattr(sqlite3, name)
    for name in (
        "SQLITE_ATTACH",
        "SQLITE_DETACH",
        "SQLITE_PRAGMA",
        "SQLITE_ALTER_TABLE",
        "SQLITE_DROP_TABLE",
        "SQLITE_DROP_INDEX",
        "SQLITE_DROP_VIEW",
        "SQLITE_DROP_TRIGGER",
        "SQLITE_CREATE_VIEW",
        "SQLITE_CREATE_TRIGGER",
        "SQLITE_CREATE_TEMP_VIEW",
        "SQLITE_CREATE_TEMP_TRIGGER",
        "SQLITE_CREATE_VTABLE",
        "SQLITE_DROP_VTABLE",
        "SQLITE_REINDEX",
        "SQLITE_ANALYZE",
    )
    if hasattr(sqlite3, name)
)
_SETUP_ONLY_DDL_ACTIONS: frozenset[int] = frozenset(
    getattr(sqlite3, name)
    for name in (
        "SQLITE_CREATE_TABLE",
        "SQLITE_CREATE_TEMP_TABLE",
        "SQLITE_CREATE_INDEX",
        "SQLITE_CREATE_TEMP_INDEX",
    )
    if hasattr(sqlite3, name)
)


@dataclass(frozen=True)
class WorkloadStepAttribution:
    """Trusted host-side per-workload-step resource accounting."""

    step_label: str
    invocations: int
    reads: int
    writes: int
    other_statements: int
    resource_requests: int
    rows_returned: int


@dataclass(frozen=True)
class ResourceAttributionReport:
    """Host-owned workload resource breakdown without source-line claims."""

    attribution_level: str
    total_measured_reads: int
    total_measured_writes: int
    total_resource_requests: int
    total_rows_returned: int
    operation_categories: dict[str, int]
    tables_accessed: tuple[str, ...]
    repeated_query_fingerprints: tuple[dict[str, Any], ...]
    step_attributions: tuple[WorkloadStepAttribution, ...]


_IN_LIST_RE = re.compile(r"\bIN\s*\(\s*(?:\?\s*,\s*)*\?\s*\)", re.IGNORECASE)
_TABLE_REF_RE = re.compile(
    r"\b(?:FROM|JOIN|INTO|UPDATE)\s+([A-Za-z_][A-Za-z0-9_]*)\b",
    re.IGNORECASE,
)


def _normalize_sql_fingerprint(sql: str) -> str:
    collapsed = " ".join(sql.strip().split())
    return _IN_LIST_RE.sub("IN (?*N)", collapsed)[:220]


def _extract_sql_tables(sql: str) -> tuple[str, ...]:
    found = [m.group(1) for m in _TABLE_REF_RE.finditer(sql)]
    return tuple(dict.fromkeys(found))


def _classify_sql_kind(sql: str) -> str:
    tokens = sql.strip().split()
    head = tokens[0].upper() if tokens else "OTHER"
    if head in {"SELECT", "WITH"}:
        return "read"
    if head in {"INSERT", "REPLACE", "UPDATE", "DELETE"}:
        return "write"
    return "other"


@dataclass(frozen=True)
class BrokerLimits:
    """Bounds enforced on untrusted candidate database resource requests."""

    max_sql_bytes: int = 8192
    max_params: int = 64
    max_executemany_rows: int = 256
    max_result_rows: int = 500
    max_result_bytes: int = 65536
    max_resource_requests: int = 256
    query_timeout_seconds: float = 5.0


@dataclass(frozen=True)
class BrokerMeasurementSnapshot:
    """Structured evaluator-controlled database accounting snapshot."""

    convention_id: str
    metric_type: MetricType
    primary_cost: int
    reads: int
    inserts: int
    updates: int
    deletes: int
    writes: int
    transactions: int
    ddl_or_pragma: int
    other: int
    total_measured_statements: int
    setup_statements: int
    warmup_statements: int
    resource_requests_total: int
    measured_resource_requests: int
    rejected_requests: int
    failed_executions: int
    rows_returned: int
    phase_breakdown: tuple[tuple[str, int], ...] = ()

    def to_query_measurement(self) -> QueryMeasurement:
        """Convert snapshot into CP1-compatible QueryMeasurement with CP4 convention_id."""
        return QueryMeasurement(
            metric_type=self.metric_type,
            primary_cost=self.primary_cost,
            reads=self.reads,
            inserts=self.inserts,
            updates=self.updates,
            deletes=self.deletes,
            writes=self.writes,
            transactions=self.transactions,
            ddl_or_pragma=self.ddl_or_pragma,
            other=self.other,
            total_measured_statements=self.total_measured_statements,
            setup_statements=self.setup_statements,
            warmup_statements=self.warmup_statements,
            convention_id=self.convention_id,
            phase_breakdown=self.phase_breakdown,
        )


def _is_valid_sql_scalar(value: Any) -> bool:
    return value is None or isinstance(value, (bool, int, float, str))


def _coerce_param_sequence(raw: Any, *, max_params: int) -> tuple[Any, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ValueError("SQL parameters must be a JSON array of positional scalar values")
    if len(raw) > max_params:
        raise ValueError(f"Parameter count {len(raw)} exceeds limit {max_params}")
    for item in raw:
        if not _is_valid_sql_scalar(item):
            raise ValueError(f"Unsupported SQL parameter type: {type(item).__name__}")
    return tuple(raw)


class SQLiteResourceBroker:
    """Host-side SQLite resource manager separating DB ownership & counting from candidate."""

    def __init__(self, *, limits: BrokerLimits | None = None) -> None:
        self._limits = limits or BrokerLimits()
        self._conn = sqlite3.connect(":memory:")
        self._conn.row_factory = sqlite3.Row
        self._counter = QueryCounter(initial_phase="measured")
        self._conn.set_trace_callback(self._counter.callback)
        self._current_phase = "measured"
        self._host_privileged = False
        self._query_deadline: float | None = None
        self._closed = False

        self._resource_requests_total = 0
        self._measured_resource_requests = 0
        self._rejected_requests = 0
        self._failed_executions = 0
        self._rows_returned = 0

        self._active_step: str | None = None
        self._step_order: list[str] = []
        self._step_stats: dict[str, dict[str, int]] = {}
        self._fingerprint_counts: dict[str, int] = {}
        self._fingerprint_tables: dict[str, set[str]] = {}
        self._tables_accessed: set[str] = set()

        self._conn.set_authorizer(self._authorizer)
        self._conn.set_progress_handler(self._progress_check, 250)

    def _authorizer(
        self,
        action_code: int,
        arg1: str | None,
        arg2: str | None,
        db_name: str | None,
        source: str | None,
    ) -> int:
        if self._host_privileged:
            return sqlite3.SQLITE_OK
        if db_name is not None and db_name not in {"main", "temp", ""}:
            return sqlite3.SQLITE_DENY
        if action_code in _FORBIDDEN_AUTHORIZER_ACTIONS:
            return sqlite3.SQLITE_DENY
        if action_code in _SETUP_ONLY_DDL_ACTIONS and self._current_phase != "setup":
            return sqlite3.SQLITE_DENY
        _ = (arg1, arg2, source)
        return sqlite3.SQLITE_OK

    def _progress_check(self) -> int:
        if self._query_deadline is not None and time.monotonic() > self._query_deadline:
            return 1
        return 0

    def begin_phase(self, phase: str) -> None:
        """Trusted host transition between setup, warmup, measured, and verify phases."""
        if phase not in {"setup", "warmup", "measured", "verify"}:
            raise ValueError(f"Invalid broker phase: {phase!r}")
        self._current_phase = phase
        self._counter.begin_phase(phase)

    def reset_counters(self) -> None:
        """Trusted host reset of all query and request accounting counters."""
        self._counter.reset()
        self._resource_requests_total = 0
        self._measured_resource_requests = 0
        self._rejected_requests = 0
        self._failed_executions = 0
        self._rows_returned = 0
        self._active_step = None
        self._step_order.clear()
        self._step_stats.clear()
        self._fingerprint_counts.clear()
        self._fingerprint_tables.clear()
        self._tables_accessed.clear()

    def _ensure_step(self, step_label: str) -> dict[str, int]:
        if step_label not in self._step_stats:
            self._step_order.append(step_label)
            self._step_stats[step_label] = {
                "invocations": 0,
                "reads": 0,
                "writes": 0,
                "other": 0,
                "requests": 0,
                "rows": 0,
            }
        return self._step_stats[step_label]

    def begin_workload_step(self, step_label: str) -> None:
        """Begin host-side step label attribution for measured workload operations."""
        label = step_label.strip() or "unnamed_step"
        self._ensure_step(label)
        self._active_step = label

    def record_step_invocation(self, step_label: str | None = None) -> None:
        """Increment host-observed application invocation counter for the active step."""
        label = (step_label or self._active_step or "unscoped_step").strip() or "unscoped_step"
        bucket = self._ensure_step(label)
        bucket["invocations"] += 1

    def end_workload_step(self) -> None:
        """Close the active workload step label."""
        self._active_step = None

    def _record_measured_sql(self, sql: str, *, kind: str, rows: int, batch_count: int = 1) -> None:
        if self._current_phase != "measured":
            return
        fp = _normalize_sql_fingerprint(sql)
        tbls = _extract_sql_tables(sql)
        self._fingerprint_counts[fp] = self._fingerprint_counts.get(fp, 0) + batch_count
        self._fingerprint_tables.setdefault(fp, set()).update(tbls)
        self._tables_accessed.update(tbls)
        if self._active_step is not None:
            bucket = self._ensure_step(self._active_step)
            bucket["requests"] += 1
            bucket["rows"] += rows
            if kind == "read":
                bucket["reads"] += batch_count
            elif kind == "write":
                bucket["writes"] += batch_count
            else:
                bucket["other"] += batch_count

    def host_execute(
        self,
        sql: str,
        params: tuple[Any, ...] = (),
        *,
        phase: str | None = None,
    ) -> list[sqlite3.Row]:
        """Execute trusted host SQL directly (never exposed to candidate IPC)."""
        prev_phase = self._current_phase
        self._host_privileged = True
        try:
            if phase is not None:
                self._current_phase = phase
                self._counter.begin_phase(phase)
            cur = self._conn.execute(sql, params)
            rows = cur.fetchall() if cur.description is not None else []
            return rows
        finally:
            self._host_privileged = False
            if phase is not None:
                self._current_phase = prev_phase
                self._counter.begin_phase(prev_phase)

    def host_executemany(
        self,
        sql: str,
        seq_of_params: list[tuple[Any, ...]],
        *,
        phase: str | None = None,
    ) -> None:
        """Execute trusted host batch SQL directly."""
        prev_phase = self._current_phase
        self._host_privileged = True
        try:
            if phase is not None:
                self._current_phase = phase
                self._counter.begin_phase(phase)
            self._conn.executemany(sql, seq_of_params)
        finally:
            self._host_privileged = False
            if phase is not None:
                self._current_phase = prev_phase
                self._counter.begin_phase(prev_phase)

    def host_commit(self, *, phase: str | None = None) -> None:
        """Commit via trusted host boundary."""
        prev_phase = self._current_phase
        self._host_privileged = True
        try:
            if phase is not None:
                self._current_phase = phase
                self._counter.begin_phase(phase)
            self._conn.commit()
        finally:
            self._host_privileged = False
            if phase is not None:
                self._current_phase = prev_phase
                self._counter.begin_phase(prev_phase)

    def _reject(self, error_type: str, message: str) -> dict[str, Any]:
        self._rejected_requests += 1
        return {
            "ok": False,
            "rejected": True,
            "error_type": error_type,
            "error": message,
            "columns": [],
            "rows": [],
            "rowcount": -1,
            "lastrowid": None,
        }

    def handle_candidate_request(self, req_payload: dict[str, Any]) -> dict[str, Any]:
        """Validate and execute one untrusted candidate SQLite resource request."""
        if self._closed:
            return self._reject("RuntimeError", "Resource broker is closed")

        self._resource_requests_total += 1
        if self._current_phase == "measured":
            self._measured_resource_requests += 1

        if self._resource_requests_total > self._limits.max_resource_requests:
            return self._reject(
                "PermissionError",
                f"Resource request limit ({self._limits.max_resource_requests}) exceeded",
            )

        op = req_payload.get("op")
        if not isinstance(op, str) or op not in ALLOWED_BROKER_OPERATIONS:
            return self._reject(
                "PermissionError",
                f"Unsupported or disallowed broker operation: {op!r}",
            )

        if op == "commit":
            self._query_deadline = time.monotonic() + self._limits.query_timeout_seconds
            try:
                self._conn.commit()
            except Exception as exc:  # noqa: BLE001
                self._failed_executions += 1
                return {
                    "ok": False,
                    "rejected": False,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "columns": [],
                    "rows": [],
                    "rowcount": -1,
                    "lastrowid": None,
                }
            finally:
                self._query_deadline = None
            return {
                "ok": True,
                "rejected": False,
                "error_type": "",
                "error": "",
                "columns": [],
                "rows": [],
                "rowcount": -1,
                "lastrowid": None,
            }

        if op == "rollback":
            self._query_deadline = time.monotonic() + self._limits.query_timeout_seconds
            try:
                self._conn.rollback()
            except Exception as exc:  # noqa: BLE001
                self._failed_executions += 1
                return {
                    "ok": False,
                    "rejected": False,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "columns": [],
                    "rows": [],
                    "rowcount": -1,
                    "lastrowid": None,
                }
            finally:
                self._query_deadline = None
            return {
                "ok": True,
                "rejected": False,
                "error_type": "",
                "error": "",
                "columns": [],
                "rows": [],
                "rowcount": -1,
                "lastrowid": None,
            }

        sql = req_payload.get("sql")
        if not isinstance(sql, str) or not sql.strip():
            return self._reject("ValueError", "SQL statement must be a non-empty string")
        if len(sql.encode("utf-8")) > self._limits.max_sql_bytes:
            return self._reject(
                "ValueError",
                f"SQL statement exceeds max_sql_bytes={self._limits.max_sql_bytes}",
            )

        self._query_deadline = time.monotonic() + self._limits.query_timeout_seconds
        try:
            if op == "execute":
                params = _coerce_param_sequence(
                    req_payload.get("params"),
                    max_params=self._limits.max_params,
                )
                cur = self._conn.execute(sql, params)
                cols = [str(d[0]) for d in cur.description] if cur.description else []
                raw_rows = cur.fetchmany(self._limits.max_result_rows + 1) if cols else []
                if len(raw_rows) > self._limits.max_result_rows:
                    return self._reject(
                        "ValueError",
                        f"Result rows exceed max_result_rows={self._limits.max_result_rows}",
                    )
                rows_list = [[item for item in tuple(r)] for r in raw_rows]
                resp: dict[str, Any] = {
                    "ok": True,
                    "rejected": False,
                    "error_type": "",
                    "error": "",
                    "columns": cols,
                    "rows": rows_list,
                    "rowcount": int(cur.rowcount),
                    "lastrowid": int(cur.lastrowid) if cur.lastrowid is not None else None,
                }
                encoded_bytes = len(
                    json.dumps(resp, ensure_ascii=True, allow_nan=False).encode("utf-8")
                )
                if encoded_bytes > self._limits.max_result_bytes:
                    return self._reject(
                        "ValueError",
                        f"Result payload ({encoded_bytes} B) > {self._limits.max_result_bytes}",
                    )
                self._rows_returned += len(rows_list)
                self._record_measured_sql(
                    sql,
                    kind=_classify_sql_kind(sql),
                    rows=len(rows_list),
                    batch_count=1,
                )
                return resp

            # op == "executemany"
            raw_seq = req_payload.get("params_seq")
            if not isinstance(raw_seq, list):
                return self._reject("ValueError", "executemany requires params_seq array")
            if len(raw_seq) > self._limits.max_executemany_rows:
                return self._reject(
                    "ValueError",
                    f"executemany batch size {len(raw_seq)} exceeds limit "
                    f"{self._limits.max_executemany_rows}",
                )
            coerced_seq = [
                _coerce_param_sequence(row, max_params=self._limits.max_params) for row in raw_seq
            ]
            cur = self._conn.executemany(sql, coerced_seq)
            self._record_measured_sql(
                sql,
                kind=_classify_sql_kind(sql),
                rows=0,
                batch_count=max(1, len(coerced_seq)),
            )
            return {
                "ok": True,
                "rejected": False,
                "error_type": "",
                "error": "",
                "columns": [],
                "rows": [],
                "rowcount": int(cur.rowcount),
                "lastrowid": int(cur.lastrowid) if cur.lastrowid is not None else None,
            }
        except ValueError as exc:
            # Parameter coercion / validation rejection vs SQLite ValueError
            if "Parameter" in str(exc) or "SQL parameter" in str(exc):
                return self._reject("ValueError", str(exc))
            self._failed_executions += 1
            return {
                "ok": False,
                "rejected": False,
                "error_type": type(exc).__name__,
                "error": str(exc),
                "columns": [],
                "rows": [],
                "rowcount": -1,
                "lastrowid": None,
            }
        except sqlite3.DatabaseError as exc:
            err_msg = str(exc)
            if "not authorized" in err_msg.lower():
                return self._reject("PermissionError", err_msg)
            self._failed_executions += 1
            return {
                "ok": False,
                "rejected": False,
                "error_type": type(exc).__name__,
                "error": err_msg,
                "columns": [],
                "rows": [],
                "rowcount": -1,
                "lastrowid": None,
            }
        except Exception as exc:  # noqa: BLE001
            self._failed_executions += 1
            return {
                "ok": False,
                "rejected": False,
                "error_type": type(exc).__name__,
                "error": str(exc),
                "columns": [],
                "rows": [],
                "rowcount": -1,
                "lastrowid": None,
            }
        finally:
            self._query_deadline = None

    def snapshot(
        self,
        metric_type: MetricType = MetricType.READ_QUERIES,
        *,
        phase: str = "measured",
    ) -> BrokerMeasurementSnapshot:
        """Return immutable evaluator-owned statement & resource-request counts."""
        base = self._counter.snapshot(metric_type, phase=phase)
        return BrokerMeasurementSnapshot(
            convention_id=CP4_MEASUREMENT_CONVENTION_ID,
            metric_type=base.metric_type,
            primary_cost=base.primary_cost,
            reads=base.reads,
            inserts=base.inserts,
            updates=base.updates,
            deletes=base.deletes,
            writes=base.writes,
            transactions=base.transactions,
            ddl_or_pragma=base.ddl_or_pragma,
            other=base.other,
            total_measured_statements=base.total_measured_statements,
            setup_statements=base.setup_statements,
            warmup_statements=base.warmup_statements,
            resource_requests_total=self._resource_requests_total,
            measured_resource_requests=self._measured_resource_requests,
            rejected_requests=self._rejected_requests,
            failed_executions=self._failed_executions,
            rows_returned=self._rows_returned,
            phase_breakdown=base.phase_breakdown,
        )

    def attribution_report(
        self, metric_type: MetricType = MetricType.READ_QUERIES
    ) -> ResourceAttributionReport:
        """Return host-observed workload-step & SQL-fingerprint attribution report."""
        snap = self.snapshot(metric_type, phase="measured")
        repeated = [
            {
                "fingerprint": fp,
                "count": cnt,
                "tables": sorted(self._fingerprint_tables.get(fp, ())),
            }
            for fp, cnt in sorted(
                self._fingerprint_counts.items(),
                key=lambda item: (-item[1], item[0]),
            )
        ][:12]
        steps = tuple(
            WorkloadStepAttribution(
                step_label=label,
                invocations=self._step_stats[label]["invocations"],
                reads=self._step_stats[label]["reads"],
                writes=self._step_stats[label]["writes"],
                other_statements=self._step_stats[label]["other"],
                resource_requests=self._step_stats[label]["requests"],
                rows_returned=self._step_stats[label]["rows"],
            )
            for label in self._step_order
        )
        return ResourceAttributionReport(
            attribution_level="host_workload_step_and_sql_fingerprint",
            total_measured_reads=snap.reads,
            total_measured_writes=snap.writes,
            total_resource_requests=snap.measured_resource_requests,
            total_rows_returned=snap.rows_returned,
            operation_categories={
                "reads": snap.reads,
                "inserts": snap.inserts,
                "updates": snap.updates,
                "deletes": snap.deletes,
                "transactions": snap.transactions,
                "ddl_or_pragma": snap.ddl_or_pragma,
                "other": snap.other,
            },
            tables_accessed=tuple(sorted(self._tables_accessed)),
            repeated_query_fingerprints=tuple(repeated),
            step_attributions=steps,
        )

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._conn.close()
