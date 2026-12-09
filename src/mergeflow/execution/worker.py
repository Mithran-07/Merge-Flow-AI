"""Self-contained isolated candidate execution worker for restricted containers.

Designed to run as ``python3 /eval_harness/worker.py`` with ONLY ``/workspace`` (ro)
and ``/eval_harness`` (ro, containing single-phase ``phase_spec.py``) mounted.
Uses only Python 3.11 standard-library modules.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sqlite3
import sys
import uuid
from pathlib import Path
from typing import Any


class GuardedSQLiteConnection:
    """Evaluator-controlled SQLite proxy blocking trace/authorizer tampering."""

    def __init__(self, inner: sqlite3.Connection) -> None:
        self._inner = inner

    @property
    def row_factory(self) -> Any:
        return self._inner.row_factory

    @row_factory.setter
    def row_factory(self, value: Any) -> None:
        self._inner.row_factory = value

    def execute(self, sql: str, parameters: Any = ()) -> sqlite3.Cursor:
        return self._inner.execute(sql, parameters)

    def executemany(self, sql: str, seq_of_parameters: Any) -> sqlite3.Cursor:
        return self._inner.executemany(sql, seq_of_parameters)

    def executescript(self, sql_script: str) -> sqlite3.Cursor:
        return self._inner.executescript(sql_script)

    def cursor(self) -> sqlite3.Cursor:
        return self._inner.cursor()

    def commit(self) -> None:
        self._inner.commit()

    def rollback(self) -> None:
        self._inner.rollback()

    def set_trace_callback(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("Candidate code cannot alter evaluator trace callback.")

    def set_authorizer(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("Candidate code cannot alter evaluator SQLite authorizer.")

    def set_progress_handler(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("Candidate code cannot alter evaluator progress handler.")

    def enable_load_extension(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("SQLite extension loading is prohibited.")

    def load_extension(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("SQLite extension loading is prohibited.")


def _classify_sql(sql: str) -> str:
    text = sql.lstrip()
    while text.startswith("--") or text.startswith("/*"):
        if text.startswith("--"):
            nl = text.find("\n")
            text = "" if nl == -1 else text[nl + 1 :].lstrip()
        else:
            end = text.find("*/", 2)
            text = "" if end == -1 else text[end + 2 :].lstrip()
    if not text:
        return "other"
    verb = []
    for ch in text:
        if ch.isalpha() or ch == "_":
            verb.append(ch.upper())
        else:
            break
    head = "".join(verb)
    if head == "WITH":
        upper = text.upper()
        for tok in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            if f" {tok} " in upper:
                head = tok
                break
        else:
            head = "SELECT"
    if head == "SELECT":
        return "reads"
    if head in {"INSERT", "REPLACE"}:
        return "inserts"
    if head == "UPDATE":
        return "updates"
    if head == "DELETE":
        return "deletes"
    if head in {"BEGIN", "COMMIT", "END", "ROLLBACK", "SAVEPOINT", "RELEASE"}:
        return "transactions"
    if head in {"CREATE", "DROP", "ALTER", "PRAGMA", "VACUUM", "ANALYZE", "REINDEX"}:
        return "ddl_or_pragma"
    return "other"


class WorkerQueryCounter:
    """Phase-isolated SQLite statement counter with canary integrity check."""

    def __init__(self) -> None:
        self.phase = "setup"
        self.counts: dict[str, dict[str, int]] = {}

    def begin_phase(self, phase: str) -> None:
        self.phase = phase

    def callback(self, sql: str) -> None:
        cat = _classify_sql(sql)
        bucket = self.counts.setdefault(
            self.phase,
            {
                "reads": 0,
                "inserts": 0,
                "updates": 0,
                "deletes": 0,
                "transactions": 0,
                "ddl_or_pragma": 0,
                "other": 0,
            },
        )
        bucket[cat] += 1

    def snapshot(self, metric_type: str, phase: str = "measured") -> dict[str, Any]:
        b = self.counts.get(
            phase,
            {
                "reads": 0,
                "inserts": 0,
                "updates": 0,
                "deletes": 0,
                "transactions": 0,
                "ddl_or_pragma": 0,
                "other": 0,
            },
        )
        writes = b["inserts"] + b["updates"] + b["deletes"]
        primary = b["reads"] if metric_type == "read_queries" else b["reads"] + writes
        return {
            "metric_type": metric_type,
            "primary_cost": primary,
            "reads": b["reads"],
            "inserts": b["inserts"],
            "updates": b["updates"],
            "deletes": b["deletes"],
            "writes": writes,
            "transactions": b["transactions"],
            "ddl_or_pragma": b["ddl_or_pragma"],
            "other": b["other"],
            "total_measured_statements": sum(b.values()),
            "setup_statements": sum(self.counts.get("setup", {}).values()),
            "warmup_statements": sum(self.counts.get("warmup", {}).values()),
            "convention_id": "sqlite3-trace-stmt-v1",
            "canary_reads": self.counts.get("canary", {}).get("reads", 0),
        }


def load_workspace_module(workspace_dir: Path, rel_path: str) -> Any:
    """Load one candidate Python module cleanly from ``workspace_dir``."""
    target = (workspace_dir / rel_path).resolve()
    root = workspace_dir.resolve()
    if root not in target.parents:
        raise ValueError(f"Module path {rel_path!r} escapes candidate workspace")
    mod_name = f"_mf_cand_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(mod_name, str(target))
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load module {rel_path!r}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(mod_name, None)
    return mod


def execute_task(task: dict[str, Any], *, workspace_dir: Path, harness_dir: Path) -> dict[str, Any]:
    """Execute one isolated correctness, workload, or diagnostic phase."""
    if str(harness_dir) not in sys.path:
        sys.path.insert(0, str(harness_dir))
    import phase_spec  # type: ignore[import-not-found]

    phase = task["phase"]
    scenario_id = task["scenario_id"]

    if phase in {"dev_correctness", "final_correctness"}:
        results = phase_spec.run_correctness(
            scenario_id=scenario_id,
            workspace_dir=workspace_dir,
            load_module=load_workspace_module,
            wrap_conn=GuardedSQLiteConnection,
        )
        return {"ok": True, "phase": phase, "correctness": results}

    if phase in {"dev_workload", "final_workload"}:
        raw_conn = sqlite3.connect(":memory:")
        raw_conn.row_factory = sqlite3.Row
        counter = WorkerQueryCounter()
        raw_conn.set_trace_callback(counter.callback)
        guarded = GuardedSQLiteConnection(raw_conn)
        wl_meta: dict[str, Any] | None = None
        workload_error = ""
        try:
            counter.begin_phase("canary")
            raw_conn.execute("SELECT 1").fetchone()
            try:
                wl_meta = phase_spec.run_workload(
                    scenario_id=scenario_id,
                    workspace_dir=workspace_dir,
                    conn=guarded,
                    counter=counter,
                    load_module=load_workspace_module,
                )
            except Exception as exc:  # noqa: BLE001
                workload_error = f"{type(exc).__name__}: {exc}"
            counter.begin_phase("canary")
            raw_conn.execute("SELECT 1").fetchone()
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "phase": phase,
                "error": workload_error or f"{type(exc).__name__}: {exc}",
                "canary_verified": False,
            }
        finally:
            raw_conn.close()

        snap = counter.snapshot(
            wl_meta["metric_type"] if wl_meta is not None else "read_queries",
            phase="measured",
        )
        canary_ok = snap["canary_reads"] >= 2
        if workload_error:
            return {
                "ok": False,
                "phase": phase,
                "error": workload_error,
                "canary_verified": canary_ok,
            }
        return {
            "ok": canary_ok,
            "phase": phase,
            "workload_id": wl_meta["workload_id"],
            "canary_verified": canary_ok,
            "measurement": snap,
            "error": "" if canary_ok else "instrumentation_canary_failed",
        }

    if phase == "diagnostic_probe":
        probe_id = task["probe_id"]
        raw_conn = sqlite3.connect(":memory:")
        raw_conn.row_factory = sqlite3.Row
        guarded = GuardedSQLiteConnection(raw_conn)
        try:
            probe_out = phase_spec.run_diagnostic(
                scenario_id=scenario_id,
                probe_id=probe_id,
                workspace_dir=workspace_dir,
                conn=guarded,
                load_module=load_workspace_module,
            )
            return {"ok": True, "phase": phase, "diagnostic": probe_out}
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "phase": phase,
                "error": f"{type(exc).__name__}: {exc}",
            }
        finally:
            raw_conn.close()

    return {"ok": False, "phase": phase, "error": f"Unknown phase: {phase!r}"}


def main() -> int:
    """CLI entrypoint inside the restricted candidate execution container."""
    task_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/eval_harness/task.json")
    task = json.loads(task_path.read_text(encoding="utf-8"))
    workspace_dir = Path(task.get("workspace_dir", "/workspace"))
    harness_dir = Path(task.get("harness_dir", "/eval_harness"))

    expect_nonce = bool(task.get("expect_stdin_nonce", False))
    result_nonce: str | None = None
    if expect_nonce:
        raw_line = sys.stdin.readline().strip()
        with contextlib.suppress(Exception):
            sys.stdin.close()
        sys.stdin = io.StringIO("")
        if not raw_line:
            raise SystemExit(2)
        nonce_payload = json.loads(raw_line)
        raw_nonce = nonce_payload.get("result_nonce")
        if not isinstance(raw_nonce, str) or not raw_nonce:
            raise SystemExit(2)
        result_nonce = raw_nonce

    protocol_out = sys.stdout
    sys.stdout = sys.stderr
    try:
        result = execute_task(task, workspace_dir=workspace_dir, harness_dir=harness_dir)
    finally:
        sys.stderr.flush()
        sys.stdout = protocol_out

    if expect_nonce and result_nonce is not None:
        envelope: dict[str, Any] = {"result_nonce": result_nonce, "payload": result}
        protocol_out.write(json.dumps(envelope, ensure_ascii=True) + "\n")
    else:
        protocol_out.write(json.dumps(result, ensure_ascii=True) + "\n")
    protocol_out.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
