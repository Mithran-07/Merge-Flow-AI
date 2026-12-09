"""Isolated CP4 candidate-side worker running inside restricted Docker containers.

CRITICAL BOUNDARY INVARIANTS:
- Standalone Python 3.11 stdlib script ONLY (zero imports from ``mergeflow``).
- Contains ZERO test checks, ZERO assertions, ZERO expected outputs, ZERO budgets.
- Holds ZERO real sqlite3 connections; all database operations traverse JSON-line
  ``RESOURCE_REQUEST`` messages over a duplicated fd-1 protocol channel while
  redirecting candidate ``sys.stdout`` (and fd 1) to ``stderr``.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "cp4-exec-proto-v1"
MAX_MESSAGE_BYTES = 65536


class BrokerRow:
    """Minimal sqlite3.Row-compatible sequence + column mapping wrapper."""

    def __init__(self, columns: tuple[str, ...], values: tuple[Any, ...]) -> None:
        self._columns = columns
        self._values = values
        self._col_map = {col: idx for idx, col in enumerate(columns)}

    def __getitem__(self, key: int | slice | str) -> Any:
        if isinstance(key, str):
            idx = self._col_map.get(key)
            if idx is None:
                raise IndexError(f"No item with that key: {key!r}")
            return self._values[idx]
        return self._values[key]

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self):
        return iter(self._values)

    def keys(self) -> tuple[str, ...]:
        return self._columns

    def __repr__(self) -> str:
        return f"BrokerRow({self._values!r})"


_ERROR_TYPE_MAP: dict[str, type[Exception]] = {
    "PermissionError": PermissionError,
    "ValueError": ValueError,
    "RuntimeError": RuntimeError,
    "KeyError": KeyError,
    "TypeError": TypeError,
    "OperationalError": sqlite3.OperationalError,
    "IntegrityError": sqlite3.IntegrityError,
    "ProgrammingError": sqlite3.ProgrammingError,
    "DatabaseError": sqlite3.DatabaseError,
}


class BrokerProxyCursor:
    """Minimal sqlite3.Cursor-compatible wrapper backed by host RESOURCE_RESPONSE rows."""

    def __init__(
        self,
        *,
        columns: list[str],
        rows: list[list[Any]],
        rowcount: int,
        lastrowid: int | None,
    ) -> None:
        self._cols = tuple(str(c) for c in columns)
        self._rows = [BrokerRow(self._cols, tuple(r)) for r in rows]
        self._idx = 0
        self.rowcount = int(rowcount)
        self.lastrowid = lastrowid
        self.description = (
            tuple((c, None, None, None, None, None, None) for c in self._cols)
            if self._cols
            else None
        )

    def fetchone(self) -> BrokerRow | None:
        if self._idx >= len(self._rows):
            return None
        row = self._rows[self._idx]
        self._idx += 1
        return row

    def fetchmany(self, size: int = 1) -> list[BrokerRow]:
        if size <= 0:
            return []
        end = min(len(self._rows), self._idx + int(size))
        out = self._rows[self._idx : end]
        self._idx = end
        return out

    def fetchall(self) -> list[BrokerRow]:
        out = self._rows[self._idx :]
        self._idx = len(self._rows)
        return out

    def __iter__(self):
        return self

    def __next__(self) -> BrokerRow:
        nxt = self.fetchone()
        if nxt is None:
            raise StopIteration
        return nxt

    def close(self) -> None:
        return None


class _ProtocolChannel:
    """Private fd-based JSON-line channel isolated from candidate print()/stdout."""

    def __init__(self, proto_in: Any, proto_out: Any) -> None:
        self._in = proto_in
        self._out = proto_out
        self._seq = 0
        self.run_id = ""
        self.active_request_id = ""

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def observe_incoming_seq(self, incoming_seq: int) -> None:
        expected = self._seq + 1
        if type(incoming_seq) is not int or incoming_seq != expected:
            raise RuntimeError(
                f"Protocol sequence mismatch: expected {expected}, got {incoming_seq}"
            )
        self._seq = incoming_seq

    def read_envelope(self) -> dict[str, Any] | None:
        line = self._in.readline(MAX_MESSAGE_BYTES + 2)
        if not line:
            return None
        raw_bytes = line.encode("utf-8") if isinstance(line, str) else line
        if len(raw_bytes) > MAX_MESSAGE_BYTES:
            raise ValueError(f"Incoming frame exceeds {MAX_MESSAGE_BYTES} bytes")
        obj = json.loads(line.strip())
        if not isinstance(obj, dict):
            raise ValueError("Protocol frame must be JSON object")
        if obj.get("protocol_version") != PROTOCOL_VERSION:
            raise ValueError("Protocol version mismatch")
        self.observe_incoming_seq(int(obj["seq"]))
        return obj

    def send_envelope(
        self,
        *,
        run_id: str,
        request_id: str,
        msg_type: str,
        payload: dict[str, Any],
    ) -> None:
        env = {
            "protocol_version": PROTOCOL_VERSION,
            "run_id": run_id,
            "request_id": request_id,
            "seq": self.next_seq(),
            "msg_type": msg_type,
            "payload": payload,
        }
        line = json.dumps(env, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n"
        self._out.write(line)
        self._out.flush()

    def resource_call(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.send_envelope(
            run_id=self.run_id,
            request_id=self.active_request_id,
            msg_type="RESOURCE_REQUEST",
            payload=payload,
        )
        reply = self.read_envelope()
        if reply is None:
            raise RuntimeError("EOF while waiting for RESOURCE_RESPONSE")
        if reply.get("msg_type") != "RESOURCE_RESPONSE":
            raise RuntimeError(f"Unexpected message during resource_call: {reply.get('msg_type')}")
        if reply.get("request_id") != self.active_request_id:
            raise RuntimeError("Mismatched request_id in RESOURCE_RESPONSE")
        rpay = reply.get("payload", {})
        if not isinstance(rpay, dict):
            raise RuntimeError("Malformed RESOURCE_RESPONSE payload")
        if not rpay.get("ok"):
            err_cls = _ERROR_TYPE_MAP.get(str(rpay.get("error_type", "")), sqlite3.DatabaseError)
            raise err_cls(str(rpay.get("error", "Broker operation failed")))
        return rpay


class BrokerProxyConnection:
    """Narrow DB-API-like proxy forwarding permitted SQL operations to host broker."""

    def __init__(self, channel: _ProtocolChannel) -> None:
        self._channel = channel

    def execute(self, sql: str, parameters: Any = ()) -> BrokerProxyCursor:
        params_list = list(parameters) if parameters is not None else []
        res = self._channel.resource_call({"op": "execute", "sql": str(sql), "params": params_list})
        return BrokerProxyCursor(
            columns=list(res.get("columns", [])),
            rows=list(res.get("rows", [])),
            rowcount=int(res.get("rowcount", -1)),
            lastrowid=res.get("lastrowid"),
        )

    def executemany(self, sql: str, seq_of_parameters: Any) -> BrokerProxyCursor:
        rows_list = [list(row) for row in seq_of_parameters]
        res = self._channel.resource_call(
            {"op": "executemany", "sql": str(sql), "params_seq": rows_list}
        )
        return BrokerProxyCursor(
            columns=[],
            rows=[],
            rowcount=int(res.get("rowcount", -1)),
            lastrowid=res.get("lastrowid"),
        )

    def commit(self) -> None:
        self._channel.resource_call({"op": "commit"})

    def rollback(self) -> None:
        self._channel.resource_call({"op": "rollback"})

    def __enter__(self) -> BrokerProxyConnection:
        return self

    def __exit__(self, exc_type: Any, _exc_val: Any, _exc_tb: Any) -> bool:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        return False

    def set_trace_callback(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("SQLite trace callback is owned externally by host broker.")

    def enable_load_extension(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("Loading SQLite extensions is disabled in restricted worker.")

    def executescript(self, *_args: Any, **_kwargs: Any) -> None:
        raise PermissionError("executescript() is not permitted on broker proxy connection.")


def _load_candidate_module(workspace_dir: Path, rel_path: str) -> Any:
    target = (workspace_dir / rel_path).resolve()
    ws_resolved = workspace_dir.resolve()
    if ws_resolved not in target.parents and target != ws_resolved:
        raise PermissionError(f"Attempted import outside workspace: {rel_path!r}")
    if not target.is_file():
        raise FileNotFoundError(f"Candidate module missing: {rel_path!r}")
    mod_name = f"mergeflow_cp4_cand_{abs(hash((str(ws_resolved), rel_path)))}"
    spec = importlib.util.spec_from_file_location(mod_name, str(target))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load candidate module: {rel_path!r}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return repr(value)


def _read_attrs(obj: Any, attr_names: list[str]) -> dict[str, Any]:
    if obj is None or not attr_names:
        return {}
    out: dict[str, Any] = {}
    for name in attr_names:
        if hasattr(obj, str(name)):
            out[str(name)] = _json_safe(getattr(obj, str(name)))
    return out


def main(argv: list[str] | None = None) -> int:
    _ = argv
    # Save original fd 1 exclusively for IPC protocol writes; redirect candidate stdout -> stderr.
    proto_fd = os.dup(1)
    os.dup2(2, 1)
    proto_out = os.fdopen(proto_fd, "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr
    channel = _ProtocolChannel(sys.stdin, proto_out)

    workspace_dir = Path("/workspace")
    module_obj: Any = None
    app_instance: Any = None
    proxy_conn = BrokerProxyConnection(channel)

    while True:
        frame = channel.read_envelope()
        if frame is None:
            break
        run_id = str(frame["run_id"])
        req_id = str(frame["request_id"])
        msg_type = str(frame["msg_type"])
        payload = frame.get("payload", {})
        if not channel.run_id:
            channel.run_id = run_id
        channel.active_request_id = req_id

        if msg_type == "SHUTDOWN":
            channel.send_envelope(
                run_id=run_id,
                request_id=req_id,
                msg_type="SHUTDOWN_ACK",
                payload={"clean": True},
            )
            break

        if msg_type == "INITIALIZE_APPLICATION":
            try:
                ws_override = payload.get("workspace_dir")
                if isinstance(ws_override, str) and ws_override.strip():
                    workspace_dir = Path(ws_override)
                module_path = str(payload["module_path"])
                class_name = str(payload["class_name"])
                init_schema_fn = payload.get("init_schema_fn", "init_schema")
                run_init_schema = bool(payload.get("run_init_schema", True))
                inspect_attrs = [str(a) for a in payload.get("inspect_attrs", [])]

                module_obj = _load_candidate_module(workspace_dir, module_path)
                if run_init_schema and init_schema_fn:
                    fn = getattr(module_obj, str(init_schema_fn))
                    fn(proxy_conn)
                cls = getattr(module_obj, class_name)
                app_instance = cls(proxy_conn)
                channel.send_envelope(
                    run_id=run_id,
                    request_id=req_id,
                    msg_type="APPLICATION_INITIALIZED",
                    payload={
                        "initialized": True,
                        "attrs": _read_attrs(app_instance, inspect_attrs),
                    },
                )
            except Exception as exc:  # noqa: BLE001
                channel.send_envelope(
                    run_id=run_id,
                    request_id=req_id,
                    msg_type="APPLICATION_ERROR",
                    payload={"error_type": type(exc).__name__, "error": str(exc)},
                )
            continue

        if msg_type == "INVOKE_APPLICATION_METHOD":
            try:
                if app_instance is None:
                    raise RuntimeError("Application has not been initialized")
                method_name = str(payload["method"])
                if method_name.startswith("__"):
                    raise PermissionError(f"Disallowed private/dunder method: {method_name!r}")
                args = list(payload.get("args", []))
                kwargs = dict(payload.get("kwargs", {}))
                inspect_attrs = [str(a) for a in payload.get("inspect_attrs", [])]
                method = getattr(app_instance, method_name)
                ret = method(*args, **kwargs)
                channel.send_envelope(
                    run_id=run_id,
                    request_id=req_id,
                    msg_type="APPLICATION_RESULT",
                    payload={
                        "return_value": _json_safe(ret),
                        "attrs": _read_attrs(app_instance, inspect_attrs),
                    },
                )
            except Exception as exc:  # noqa: BLE001
                channel.send_envelope(
                    run_id=run_id,
                    request_id=req_id,
                    msg_type="APPLICATION_ERROR",
                    payload={"error_type": type(exc).__name__, "error": str(exc)},
                )
            continue

        if msg_type == "INSPECT_APPLICATION_STATE":
            try:
                inspect_attrs = [str(a) for a in payload.get("inspect_attrs", [])]
                channel.send_envelope(
                    run_id=run_id,
                    request_id=req_id,
                    msg_type="APPLICATION_RESULT",
                    payload={
                        "return_value": None,
                        "attrs": _read_attrs(app_instance, inspect_attrs),
                    },
                )
            except Exception as exc:  # noqa: BLE001
                channel.send_envelope(
                    run_id=run_id,
                    request_id=req_id,
                    msg_type="APPLICATION_ERROR",
                    payload={"error_type": type(exc).__name__, "error": str(exc)},
                )
            continue

        channel.send_envelope(
            run_id=run_id,
            request_id=req_id,
            msg_type="APPLICATION_ERROR",
            payload={
                "error_type": "ValueError",
                "error": f"Unknown message type: {msg_type!r}",
            },
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
