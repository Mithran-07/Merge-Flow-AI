"""Evaluator-controlled SQLite query instrumentation via set_trace_callback."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from mergeflow.models import MetricType, QueryMeasurement

CONVENTION_ID = "sqlite3-trace-stmt-v1"

INSTRUMENTATION_CONVENTION: dict[str, object] = {
    "convention_id": CONVENTION_ID,
    "mechanism": "sqlite3.Connection.set_trace_callback",
    "counted_operations": {
        "read_queries": ["SELECT", "WITH (read CTE)"],
        "dml_queries": ["SELECT", "WITH", "INSERT", "UPDATE", "DELETE"],
        "excluded_from_primary_cost": [
            "BEGIN",
            "COMMIT",
            "END",
            "ROLLBACK",
            "SAVEPOINT",
            "RELEASE",
            "CREATE",
            "DROP",
            "ALTER",
            "PRAGMA",
            "VACUUM",
            "ANALYZE",
            "REINDEX",
        ],
    },
    "phase_isolation": (
        "Setup and warmup phases are recorded in separate buckets and excluded from "
        "measured phase primary_cost."
    ),
    "error_and_limitation_notes": [
        "Statements failing during execution (e.g. IntegrityError) are traced before raising.",
        "Statements failing during SQL preparation (syntax errors) are not traced by SQLite.",
        "SQLite SQLITE_TRACE_STMT traces top-level statements, not nested trigger bodies; "
        "CP1 fixtures do not use SQL triggers.",
        "Query counts are reproducible only when workload, seeded data, runtime/SQLite "
        "configuration, initialization, and instrumentation are controlled.",
    ],
}

_TRANSACTION_VERBS = frozenset({"BEGIN", "COMMIT", "END", "ROLLBACK", "SAVEPOINT", "RELEASE"})
_DDL_OR_PRAGMA_VERBS = frozenset(
    {"CREATE", "DROP", "ALTER", "PRAGMA", "VACUUM", "ANALYZE", "REINDEX", "ATTACH", "DETACH"}
)


def _strip_leading_comments_and_space(sql: str) -> str:
    idx = 0
    length = len(sql)
    while idx < length:
        while idx < length and sql[idx].isspace():
            idx += 1
        if sql.startswith("--", idx):
            newline = sql.find("\n", idx + 2)
            idx = length if newline == -1 else newline + 1
            continue
        if sql.startswith("/*", idx):
            end_block = sql.find("*/", idx + 2)
            idx = length if end_block == -1 else end_block + 2
            continue
        break
    return sql[idx:]


def _extract_cte_tail_verb(cleaned_upper: str) -> str:
    """Resolve the outer statement verb following a WITH CTE header."""
    depth = 0
    in_single = False
    in_double = False
    idx = 4  # len("WITH")
    length = len(cleaned_upper)

    while idx < length:
        ch = cleaned_upper[idx]
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif depth == 0 and ch.isalpha():
                end = idx
                while end < length and cleaned_upper[end].isalpha():
                    end += 1
                word = cleaned_upper[idx:end]
                if word in {"SELECT", "INSERT", "UPDATE", "DELETE", "REPLACE"}:
                    return word
                idx = end - 1
        idx += 1
    return "SELECT"


def classify_sql_statement(sql: str) -> str:
    """Classify a traced SQLite statement into a canonical operation bucket."""
    cleaned = _strip_leading_comments_and_space(sql)
    if not cleaned:
        return "other"
    first_word = []
    for ch in cleaned:
        if ch.isalpha() or ch == "_":
            first_word.append(ch.upper())
        else:
            break
    verb = "".join(first_word)
    if verb == "WITH":
        verb = _extract_cte_tail_verb(cleaned.upper())

    if verb == "SELECT":
        return "reads"
    if verb in {"INSERT", "REPLACE"}:
        return "inserts"
    if verb == "UPDATE":
        return "updates"
    if verb == "DELETE":
        return "deletes"
    if verb in _TRANSACTION_VERBS:
        return "transactions"
    if verb in _DDL_OR_PRAGMA_VERBS:
        return "ddl_or_pragma"
    return "other"


@dataclass
class _PhaseBuckets:
    reads: int = 0
    inserts: int = 0
    updates: int = 0
    deletes: int = 0
    transactions: int = 0
    ddl_or_pragma: int = 0
    other: int = 0

    def increment(self, category: str) -> None:
        current = getattr(self, category)
        setattr(self, category, current + 1)

    @property
    def total_statements(self) -> int:
        return (
            self.reads
            + self.inserts
            + self.updates
            + self.deletes
            + self.transactions
            + self.ddl_or_pragma
            + self.other
        )


class QueryCounter:
    """Thread-local / single-connection SQLite trace callback counter with phases."""

    def __init__(self, initial_phase: str = "measured") -> None:
        self._current_phase = initial_phase
        self._phases: dict[str, _PhaseBuckets] = defaultdict(_PhaseBuckets)

    @property
    def current_phase(self) -> str:
        """Return the currently active workload phase label."""
        return self._current_phase

    def callback(self, sql: str) -> None:
        """SQLite set_trace_callback hook classifying and recording one statement."""
        category = classify_sql_statement(sql)
        self._phases[self._current_phase].increment(category)

    def begin_phase(self, phase: str) -> None:
        """Switch active measurement phase without clearing existing buckets."""
        self._current_phase = phase

    @contextmanager
    def measure_phase(self, phase: str) -> Iterator[None]:
        """Temporarily switch active measurement phase inside a context block."""
        previous = self._current_phase
        self._current_phase = phase
        try:
            yield
        finally:
            self._current_phase = previous

    def reset(self, phase: str | None = None) -> None:
        """Zero counters for a single phase or all recorded phases."""
        if phase is None:
            self._phases.clear()
        else:
            self._phases.pop(phase, None)

    def snapshot(
        self,
        metric_type: MetricType = MetricType.READ_QUERIES,
        phase: str = "measured",
    ) -> QueryMeasurement:
        """Return an immutable query measurement snapshot for ``phase``."""
        buckets = self._phases.get(phase, _PhaseBuckets())
        writes = buckets.inserts + buckets.updates + buckets.deletes
        if metric_type == MetricType.READ_QUERIES:
            primary_cost = buckets.reads
        else:
            primary_cost = buckets.reads + writes

        setup_stmts = self._phases["setup"].total_statements if "setup" in self._phases else 0
        warmup_stmts = self._phases["warmup"].total_statements if "warmup" in self._phases else 0
        breakdown = tuple(
            (name, bucket.total_statements) for name, bucket in sorted(self._phases.items())
        )
        return QueryMeasurement(
            metric_type=metric_type,
            primary_cost=primary_cost,
            reads=buckets.reads,
            inserts=buckets.inserts,
            updates=buckets.updates,
            deletes=buckets.deletes,
            writes=writes,
            transactions=buckets.transactions,
            ddl_or_pragma=buckets.ddl_or_pragma,
            other=buckets.other,
            total_measured_statements=buckets.total_statements,
            setup_statements=setup_stmts,
            warmup_statements=warmup_stmts,
            convention_id=CONVENTION_ID,
            phase_breakdown=breakdown,
        )


def create_instrumented_connection(
    database: str = ":memory:",
    *,
    initial_phase: str = "setup",
) -> tuple[sqlite3.Connection, QueryCounter]:
    """Create a fresh SQLite connection bound to a new QueryCounter."""
    conn = sqlite3.connect(database)
    conn.row_factory = sqlite3.Row
    counter = QueryCounter(initial_phase=initial_phase)
    conn.set_trace_callback(counter.callback)
    return conn, counter
