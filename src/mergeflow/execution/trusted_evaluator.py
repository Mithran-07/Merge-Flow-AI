"""Host-side CP4 TrustedEvaluator driving restricted workers via typed IPC + SQLite broker."""

from __future__ import annotations

import contextlib
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from mergeflow.errors import ExecutionUnavailableError
from mergeflow.execution.container_runner import inspect_execution_capabilities
from mergeflow.execution.models import (
    ExecutionPolicy,
    ExecutionStatus,
    IsolationCapabilities,
)
from mergeflow.execution.policy import validate_execution_policy
from mergeflow.execution.protocol import (
    ALLOWED_WORKER_MESSAGE_TYPES,
    PROTOCOL_VERSION,
    MessageType,
    ProtocolEnvelope,
    ProtocolLimits,
    ProtocolViolationError,
    decode_envelope,
    encode_envelope,
)
from mergeflow.execution.resource_broker import (
    BrokerLimits,
    BrokerMeasurementSnapshot,
    ResourceAttributionReport,
    SQLiteResourceBroker,
)
from mergeflow.execution.workspace import make_mount_tree_readable
from mergeflow.models import (
    CorrectnessObservation,
    MetricType,
    TestApplicability,
    TestCaseResult,
    TestOutcomeStatus,
    WorkloadObservation,
)


class CheckOutcomeCategory(StrEnum):
    """Explicit external check/evaluator outcome categories."""

    CHECK_PASSED = "CHECK_PASSED"
    CHECK_FAILED = "CHECK_FAILED"
    APPLICATION_ERROR = "APPLICATION_ERROR"
    PROTOCOL_ERROR = "PROTOCOL_ERROR"
    INVALID_EVIDENCE = "INVALID_EVIDENCE"
    INFRASTRUCTURE_ERROR = "INFRASTRUCTURE_ERROR"


@dataclass(frozen=True)
class TrustedPhaseTimingNs:
    """Host monotonic nanosecond breakdown recorded exclusively by TrustedEvaluator."""

    startup_ns: int = 0
    init_ns: int = 0
    warmup_ns: int = 0
    measured_ns: int = 0
    cleanup_ns: int = 0


@dataclass(frozen=True)
class TrustedCheckRunResult:
    """Result of executing dev or final correctness checks outside candidate process."""

    execution_status: ExecutionStatus
    correctness: CorrectnessObservation | None
    timing_ns: TrustedPhaseTimingNs = field(default_factory=TrustedPhaseTimingNs)
    stderr_excerpt: str = ""
    error_diagnostic: str = ""
    category_counts: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class TrustedWorkloadRunResult:
    """Result of executing dev or final workload outside candidate process."""

    execution_status: ExecutionStatus
    workload: WorkloadObservation | None
    broker_snapshot: BrokerMeasurementSnapshot | None = None
    canary_verified: bool = True
    timing_ns: TrustedPhaseTimingNs = field(default_factory=TrustedPhaseTimingNs)
    stderr_excerpt: str = ""
    error_diagnostic: str = ""
    resource_attribution: ResourceAttributionReport | None = None


@dataclass(frozen=True)
class TrustedDiagnosticRunResult:
    """Result of executing a permitted development diagnostic probe."""

    execution_status: ExecutionStatus
    executed: bool
    relevant_to_hypothesis: bool
    supports_hypothesis: bool | None
    observed_summary: str
    details: dict[str, Any] = field(default_factory=dict)
    stderr_excerpt: str = ""
    error_diagnostic: str = ""


class CandidateApplicationError(Exception):
    """Raised cleanly when candidate application code threw an application-level exception."""

    def __init__(self, error_type: str, message: str) -> None:
        self.error_type = error_type
        self.message = message
        super().__init__(f"{error_type}: {message}")


def build_hardened_worker_docker_command(
    policy: ExecutionPolicy,
    *,
    workspace_dir: Path,
    worker_runtime_dir: Path,
    container_name: str,
) -> list[str]:
    """Construct hardened ``docker run -i`` argv mounting ONLY workspace + worker runtime."""
    validate_execution_policy(policy)
    ws_resolved = workspace_dir.resolve()
    rt_resolved = worker_runtime_dir.resolve()
    cmd = [
        "docker",
        "run",
        "--rm",
        "--init",
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        f"--user={policy.non_root_user}",
        f"--cpus={policy.cpu_limit}",
        f"--memory={policy.memory_limit}",
        f"--pids-limit={policy.pids_limit}",
        f"--tmpfs=/tmp:rw,noexec,nosuid,size={policy.tmpfs_size}",
        "--workdir=/workspace",
        "-v",
        f"{ws_resolved}:/workspace:ro",
        "-v",
        f"{rt_resolved}:/worker_runtime:ro",
        "--name",
        container_name,
    ]
    studio_job_id = os.environ.get("MERGEFLOW_STUDIO_JOB_ID", "").strip()
    if studio_job_id and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", studio_job_id):
        cmd.extend(["--label", f"mergeflow_studio_job_id={studio_job_id}"])
    safe_env = {
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
    }
    for key in policy.allowed_env_vars:
        if key in safe_env:
            cmd.extend(["-e", f"{key}={safe_env[key]}"])
    cmd.extend([policy.container_image, "python3", "/worker_runtime/candidate_worker.py"])
    return cmd


class HardenedWorkerSession:
    """Manages an isolated candidate worker process + typed JSON-line protocol channel."""

    def __init__(
        self,
        *,
        policy: ExecutionPolicy,
        workspace_dir: Path,
        broker: SQLiteResourceBroker,
        limits: ProtocolLimits | None = None,
        run_id: str | None = None,
        use_subprocess_transport: bool = False,
        worker_script_override: str | None = None,
    ) -> None:
        self._policy = policy
        self._workspace_dir = workspace_dir
        self._broker = broker
        self._limits = limits or ProtocolLimits(
            per_operation_timeout_seconds=min(policy.timeout_seconds, 10.0),
            overall_deadline_seconds=max(policy.timeout_seconds * 2.0, 20.0),
            max_stderr_bytes=policy.max_output_bytes,
            max_resource_requests=broker._limits.max_resource_requests,
        )
        self._run_id = run_id or f"cp4-{secrets.token_hex(6)}"
        self._use_subprocess = use_subprocess_transport
        self._worker_override = worker_script_override

        self._runtime_dir: Path | None = None
        self._container_name = f"mergeflow_cp4_{os.getpid()}_{secrets.token_hex(4)}"
        self._proc: subprocess.Popen[bytes] | None = None
        self._stdout_queue: queue.Queue[tuple[str, bytes | None]] = queue.Queue()
        self._stderr_chunks: list[bytes] = []
        self._stderr_bytes = 0
        self._stderr_truncated = False
        self._stdout_thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None

        self._seq = 0
        self._req_counter = 0
        self._total_bytes_rx = 0
        self._total_bytes_tx = 0
        self._seen_inbound_seqs: set[int] = set()
        self._session_deadline = 0.0
        self._startup_ns = 0
        self._cleanup_ns = 0

    @property
    def run_id(self) -> str:
        return self._run_id

    @property
    def startup_ns(self) -> int:
        return self._startup_ns

    @property
    def cleanup_ns(self) -> int:
        return self._cleanup_ns

    @property
    def stderr_text(self) -> str:
        raw = b"".join(self._stderr_chunks).decode("utf-8", errors="replace")
        if self._stderr_truncated:
            return raw + "\n... [stderr truncated]"
        return raw

    def __enter__(self) -> HardenedWorkerSession:
        self.start()
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def start(self) -> None:
        t0 = time.perf_counter_ns()
        if not self._use_subprocess:
            caps = inspect_execution_capabilities(self._policy)
            if not caps.ready_for_live_execution:
                raise ExecutionUnavailableError(
                    caps.blocker_reason or "Restricted Docker execution backend unavailable."
                )

        rt_dir = Path(tempfile.mkdtemp(prefix="mergeflow_worker_rt_"))
        self._runtime_dir = rt_dir
        worker_code = (
            self._worker_override
            if self._worker_override is not None
            else Path(__file__).with_name("candidate_worker.py").read_text(encoding="utf-8")
        )
        (rt_dir / "candidate_worker.py").write_text(worker_code, encoding="utf-8")
        make_mount_tree_readable(rt_dir)

        if self._use_subprocess:
            cmd = [sys.executable, str(rt_dir / "candidate_worker.py")]
            proc_env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")}
        else:
            cmd = build_hardened_worker_docker_command(
                self._policy,
                workspace_dir=self._workspace_dir,
                worker_runtime_dir=rt_dir,
                container_name=self._container_name,
            )
            proc_env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")}

        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=proc_env,
        )
        self._session_deadline = time.monotonic() + self._limits.overall_deadline_seconds
        self._stdout_thread = threading.Thread(target=self._drain_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()
        self._startup_ns = time.perf_counter_ns() - t0

    def _drain_stdout(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        try:
            while True:
                line = self._proc.stdout.readline(self._limits.max_message_bytes + 8)
                if not line:
                    self._stdout_queue.put(("eof", None))
                    break
                if len(line) > self._limits.max_message_bytes:
                    self._stdout_queue.put(("line", line))
                    break
                self._stdout_queue.put(("line", line))
        except Exception:  # noqa: BLE001
            self._stdout_queue.put(("eof", None))

    def _drain_stderr(self) -> None:
        assert self._proc is not None and self._proc.stderr is not None
        cap = self._limits.max_stderr_bytes
        try:
            while True:
                chunk = self._proc.stderr.read(4096)
                if not chunk:
                    break
                rem = cap - self._stderr_bytes
                if rem > 0:
                    take = chunk[:rem]
                    self._stderr_chunks.append(take)
                    self._stderr_bytes += len(take)
                if len(chunk) > max(0, rem):
                    self._stderr_truncated = True
        except Exception:  # noqa: BLE001
            pass

    def _send(self, *, request_id: str, msg_type: MessageType, payload: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise ProtocolViolationError("process_closed", "Worker process is not running")
        self._seq += 1
        env = ProtocolEnvelope(
            protocol_version=PROTOCOL_VERSION,
            run_id=self._run_id,
            request_id=request_id,
            seq=self._seq,
            msg_type=msg_type,
            payload=payload,
        )
        raw = encode_envelope(env, limits=self._limits)
        if self._total_bytes_tx + len(raw) > self._limits.max_total_bytes:
            raise ProtocolViolationError("total_tx_limit_exceeded", "Max TX byte limit exceeded")
        self._total_bytes_tx += len(raw)
        try:
            self._proc.stdin.write(raw)
            self._proc.stdin.flush()
        except OSError as exc:
            raise ProtocolViolationError(
                "worker_stdin_broken", f"Worker write failed: {exc}"
            ) from exc

    def _read_next(self, *, expected_req_id: str) -> ProtocolEnvelope:
        rem_overall = self._session_deadline - time.monotonic()
        timeout = min(self._limits.per_operation_timeout_seconds, max(0.01, rem_overall))
        if rem_overall <= 0:
            raise TimeoutError("Overall session deadline exceeded")
        try:
            kind, data = self._stdout_queue.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError(
                f"Worker timed out waiting for response after {timeout:.2f}s"
            ) from exc

        if kind == "eof" or data is None:
            rc = self._proc.poll() if self._proc else None
            raise ProtocolViolationError(
                "unexpected_worker_eof", f"Worker exited unexpectedly (rc={rc})"
            )

        if self._total_bytes_rx + len(data) > self._limits.max_total_bytes:
            raise ProtocolViolationError("total_rx_limit_exceeded", "Max RX byte limit exceeded")
        self._total_bytes_rx += len(data)

        env = decode_envelope(
            data,
            limits=self._limits,
            expected_run_id=self._run_id,
            allowed_types=ALLOWED_WORKER_MESSAGE_TYPES,
        )
        if env.seq in self._seen_inbound_seqs or env.seq != self._seq + 1:
            dup = env.seq in self._seen_inbound_seqs
            raise ProtocolViolationError(
                "sequence_violation",
                f"Expected seq={self._seq + 1}, got seq={env.seq} (duplicate={dup})",
            )
        if env.request_id != expected_req_id:
            raise ProtocolViolationError(
                "request_id_mismatch",
                f"Expected request_id={expected_req_id!r}, got {env.request_id!r}",
            )
        self._seen_inbound_seqs.add(env.seq)
        self._seq = env.seq
        return env

    def request_operation(
        self,
        msg_type: MessageType,
        payload: dict[str, Any],
        *,
        expected_reply: MessageType,
    ) -> dict[str, Any]:
        """Send one typed operation and handle interleaved broker RESOURCE_REQUESTs."""
        self._req_counter += 1
        if self._req_counter > self._limits.max_requests:
            raise ProtocolViolationError(
                "max_requests_exceeded",
                f"Maximum protocol operations ({self._limits.max_requests}) exceeded",
            )
        req_id = f"op-{self._req_counter:04d}"
        self._send(request_id=req_id, msg_type=msg_type, payload=payload)

        while True:
            reply = self._read_next(expected_req_id=req_id)
            if reply.msg_type == MessageType.RESOURCE_REQUEST:
                broker_res = self._broker.handle_candidate_request(reply.payload)
                self._send(
                    request_id=req_id,
                    msg_type=MessageType.RESOURCE_RESPONSE,
                    payload=broker_res,
                )
                continue
            if reply.msg_type == MessageType.APPLICATION_ERROR:
                err_t = str(reply.payload.get("error_type", "ApplicationError"))
                err_m = str(reply.payload.get("error", ""))
                raise CandidateApplicationError(err_t, err_m)
            if reply.msg_type != expected_reply:
                raise ProtocolViolationError(
                    "unexpected_reply_type",
                    f"Expected {expected_reply.value!r}, got {reply.msg_type.value!r}",
                )
            return dict(reply.payload)

    def initialize_application(
        self,
        *,
        module_path: str,
        class_name: str,
        run_init_schema: bool = True,
        inspect_attrs: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "module_path": module_path,
            "class_name": class_name,
            "run_init_schema": run_init_schema,
            "inspect_attrs": list(inspect_attrs),
        }
        if self._use_subprocess:
            payload["workspace_dir"] = str(self._workspace_dir)
        return self.request_operation(
            MessageType.INITIALIZE_APPLICATION,
            payload,
            expected_reply=MessageType.APPLICATION_INITIALIZED,
        )

    def invoke_method(
        self,
        method: str,
        *args: Any,
        kwargs: dict[str, Any] | None = None,
        inspect_attrs: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        return self.request_operation(
            MessageType.INVOKE_APPLICATION_METHOD,
            {
                "method": method,
                "args": list(args),
                "kwargs": dict(kwargs or {}),
                "inspect_attrs": list(inspect_attrs),
            },
            expected_reply=MessageType.APPLICATION_RESULT,
        )

    def shutdown(self) -> None:
        if self._proc is None or self._proc.poll() is not None:
            return
        try:
            self.request_operation(
                MessageType.SHUTDOWN,
                {},
                expected_reply=MessageType.SHUTDOWN_ACK,
            )
            if self._proc.stdin:
                self._proc.stdin.close()
            self._proc.wait(timeout=2.0)
        except Exception:  # noqa: BLE001
            pass

    def close(self) -> None:
        t0 = time.perf_counter_ns()
        try:
            self.shutdown()
            if self._proc is not None:
                if self._proc.poll() is None:
                    self._proc.kill()
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        self._proc.wait(timeout=2.0)
                if not self._use_subprocess:
                    subprocess.run(
                        ["docker", "rm", "-f", self._container_name],
                        capture_output=True,
                        timeout=5,
                        check=False,
                    )
                for stream in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
                    if stream is not None:
                        with contextlib.suppress(OSError):
                            stream.close()
            for th in (self._stdout_thread, self._stderr_thread):
                if th is not None and th.is_alive():
                    th.join(timeout=1.0)
        finally:
            if self._runtime_dir is not None:
                shutil.rmtree(self._runtime_dir, ignore_errors=True)
                self._runtime_dir = None
            self._cleanup_ns = time.perf_counter_ns() - t0


# ---------------------------------------------------------------------------
# Host-side Scenario Definitions (Seeders, Assertions, Workloads, Diagnostics)
# ---------------------------------------------------------------------------


def _seed_mf001(broker: SQLiteResourceBroker) -> None:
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
    broker.host_executemany(
        "INSERT INTO products (id, category, price_cents) VALUES (?, ?, ?)",
        rows,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _seed_mf002(broker: SQLiteResourceBroker, *, extra_items: bool = False) -> None:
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
    broker.host_executemany(
        "INSERT INTO orders (id, customer, priority, status) VALUES (?, ?, ?, ?)",
        orders,
        phase="setup",
    )
    broker.host_executemany(
        "INSERT INTO order_items (id, order_id, sku, qty) VALUES (?, ?, ?, ?)",
        items,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _seed_mf003(broker: SQLiteResourceBroker, *, large: bool = False) -> None:
    catalog = [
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
    rel = [
        (1, 2, 95),
        (1, 4, 80),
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
        catalog.extend(
            [
                (11, "Kilo Webcam", "tech", 4.6, 1),
                (12, "Lima Tripod", "tech", 4.4, 1),
                (13, "Mike Mixer", "audio", 4.8, 1),
            ]
        )
        rel.extend(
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
    broker.host_executemany(
        "INSERT INTO catalog (id, name, category, rating, in_stock) VALUES (?, ?, ?, ?, ?)",
        catalog,
        phase="setup",
    )
    broker.host_executemany(
        "INSERT INTO related_items (product_id, related_id, score) VALUES (?, ?, ?)",
        rel,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _seed_mf004(broker: SQLiteResourceBroker) -> None:
    broker.host_executemany(
        "INSERT INTO users (id, username, active) VALUES (?, ?, ?)",
        [(1, "ada", 1), (2, "grace", 1), (3, "linus", 0)],
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _seed_mf005(broker: SQLiteResourceBroker) -> None:
    broker.host_executemany(
        "INSERT INTO stock (sku, warehouse, qty, reserved) VALUES (?, ?, ?, ?)",
        [("SKU-1", "east", 20, 5), ("SKU-2", "west", 10, 2)],
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _seed_mf006(broker: SQLiteResourceBroker) -> None:
    broker.host_execute("INSERT INTO discounts (sku, pct) VALUES ('PRO-1', 20)", phase="setup")
    broker.host_execute("INSERT INTO discounts (sku, pct) VALUES ('STD-1', 0)", phase="setup")
    broker.host_execute("INSERT INTO tax_rates (region, rate_pct) VALUES ('CA', 10)", phase="setup")
    broker.host_execute("INSERT INTO tax_rates (region, rate_pct) VALUES ('OR', 0)", phase="setup")
    broker.host_commit(phase="setup")


_SCENARIO_RUNTIME_META: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "MF-001": ("app/store.py", "ProductStore", ("cache_hits", "cache_misses")),
    "MF-002": ("app/orders.py", "OrdersService", ()),
    "MF-003": ("app/catalog.py", "CatalogService", ()),
    "MF-004": ("app/accounts.py", "AccountService", ()),
    "MF-005": ("app/inventory.py", "InventoryService", ()),
    "MF-006": ("app/checkout.py", "CheckoutService", ()),
}


def _mf001_c1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    assert sess.invoke_method("get_price", 1)["return_value"] == 1000
    sess.invoke_method("update_price", 1, 1250)
    assert sess.invoke_method("get_price", 1)["return_value"] == 1250
    rows = broker.host_execute("SELECT price_cents FROM products WHERE id = 1", phase="verify")
    assert rows and int(rows[0][0]) == 1250


def _mf001_c2(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    assert sess.invoke_method("get_price", 5)["return_value"] == 1500
    reads_before = broker.snapshot(MetricType.READ_QUERIES).reads
    r2 = sess.invoke_method("get_price", 5, inspect_attrs=("cache_hits",))
    assert r2["return_value"] == 1500
    assert int(r2["attrs"].get("cache_hits", 0)) >= 1
    assert broker.snapshot(MetricType.READ_QUERIES).reads == reads_before, (
        "Expected repeated read to hit cache without SQLite query"
    )


def _mf001_c3(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    assert sess.invoke_method("get_price", 1)["return_value"] == 1000
    assert sess.invoke_method("get_price", 2)["return_value"] == 2000
    upd = sess.invoke_method("apply_bulk_adjustment", "electronics", 500)
    assert int(upd["return_value"]) == 4
    assert sess.invoke_method("get_price", 1)["return_value"] == 1500
    assert sess.invoke_method("get_price", 2)["return_value"] == 2500
    rows = broker.host_execute("SELECT price_cents FROM products WHERE id = 1", phase="verify")
    assert rows and int(rows[0][0]) == 1500


def _mf001_f2(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    assert sess.invoke_method("get_price", 5)["return_value"] == 1500
    assert sess.invoke_method("get_price", 6)["return_value"] == 2500
    assert sess.invoke_method("get_price", 9)["return_value"] == 1200
    assert sess.invoke_method("get_price", 1)["return_value"] == 1000
    sess.invoke_method("apply_bulk_adjustment", "books", 300)
    assert sess.invoke_method("get_price", 5)["return_value"] == 1800
    assert sess.invoke_method("get_price", 6)["return_value"] == 2800
    sess.invoke_method("apply_bulk_adjustment", "home", -200)
    assert sess.invoke_method("get_price", 9)["return_value"] == 1000
    r_before = sess.invoke_method("get_price", 9, inspect_attrs=("cache_hits",))
    hits_before = int(r_before["attrs"].get("cache_hits", 0))
    reads_before = broker.snapshot(MetricType.READ_QUERIES).reads
    r_unrel = sess.invoke_method("get_price", 1, inspect_attrs=("cache_hits",))
    assert r_unrel["return_value"] == 1000
    assert int(r_unrel["attrs"].get("cache_hits", 0)) > hits_before
    assert broker.snapshot(MetricType.READ_QUERIES).reads == reads_before


def _mf002_o1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    r1 = sess.invoke_method("list_orders_page", kwargs={"page": 1, "page_size": 4})
    r2 = sess.invoke_method("list_orders_page", kwargs={"page": 2, "page_size": 4})
    p1 = [int(o["id"]) for o in r1["return_value"]]
    p2 = [int(o["id"]) for o in r2["return_value"]]
    assert len(p1) == 4 and len(p2) == 4 and not (set(p1) & set(p2))


def _mf002_o2(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    p1 = sess.invoke_method("list_orders_page", kwargs={"page": 1, "page_size": 4})["return_value"]
    keys = [(-int(o["priority"]), int(o["id"])) for o in p1]
    assert keys == sorted(keys)


def _mf002_o3(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    all_orders = sess.invoke_method("list_orders_page", kwargs={"page": 1, "page_size": 8})[
        "return_value"
    ]
    by_id = {int(o["id"]): o for o in all_orders}
    assert len(by_id[2]["items"]) == 2 and len(by_id[6]["items"]) == 1


def _mf002_o4(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    all_orders = sess.invoke_method("list_orders_page", kwargs={"page": 1, "page_size": 8})[
        "return_value"
    ]
    ids = {int(o["id"]) for o in all_orders}
    assert {1, 5, 7}.issubset(ids)


def _mf002_f1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    p1 = sess.invoke_method("list_orders_page", kwargs={"page": 1, "page_size": 4})["return_value"]
    p2 = sess.invoke_method("list_orders_page", kwargs={"page": 2, "page_size": 4})["return_value"]
    assert [int(o["id"]) for o in p1] == [2, 4, 6, 3]
    assert [int(o["id"]) for o in p2] == [8, 5, 1, 7]
    assert len(p1[0]["items"]) == 5 and p2[2]["items"] == []


def _mf003_k1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    rows = sess.invoke_method("search_products", kwargs={"categories": ["audio"]})["return_value"]
    assert {r["category"] for r in rows} == {"audio"}


def _mf003_k2(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    rows = sess.invoke_method(
        "search_products",
        kwargs={"categories": ["audio", "tech"], "min_rating": 4.0, "in_stock_only": True},
    )["return_value"]
    for row in rows:
        assert row["rating"] >= 4.0 and row["in_stock"]
        assert all(rec["in_stock"] for rec in row["recommendations"])


def _mf003_k3(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    rows = sess.invoke_method(
        "search_products",
        kwargs={"categories": ["audio"], "min_rating": 4.0, "in_stock_only": True},
    )["return_value"]
    by_id = {int(r["id"]): r for r in rows}
    assert by_id[1]["recommendations"] and int(by_id[1]["recommendations"][0]["id"]) == 2


def _mf003_f1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    rows = sess.invoke_method(
        "search_products",
        kwargs={"categories": ["audio", "tech"], "min_rating": 4.0, "in_stock_only": True},
    )["return_value"]
    by_id = {int(r["id"]): r for r in rows}
    assert len(rows) == 11
    assert all(rec["in_stock"] for p in rows for rec in p["recommendations"])
    assert (
        len(by_id[13]["recommendations"]) == 1 and int(by_id[13]["recommendations"][0]["id"]) == 1
    )


def _mf004_u1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    u = sess.invoke_method("get_user", 1)["return_value"]
    assert u["username"] == "ada"
    assert int(sess.invoke_method("count_users")["return_value"]) == 3


def _mf004_u2(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    active = sess.invoke_method("list_active_users")["return_value"]
    assert [int(u["id"]) for u in active] == [1, 2]


def _mf004_u3(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("record_audit", 1, "login")
    sess.invoke_method("record_audit", 1, "export")
    assert int(sess.invoke_method("count_audits", 1)["return_value"]) == 2


def _mf005_v1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert int(sess.invoke_method("available_qty", "SKU-1")["return_value"]) == 15


def _mf005_v2(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert sess.invoke_method("list_warehouses")["return_value"] == ["east", "west"]


def _mf006_x1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert int(sess.invoke_method("calculate_total", 1000, "STD-1", "OR")["return_value"]) == 1000


def _mf006_x2(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert int(sess.invoke_method("calculate_total", 1000, "PRO-1", "OR")["return_value"]) == 800


def _mf006_x3(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert int(sess.invoke_method("calculate_total", 1000, "STD-1", "CA")["return_value"]) == 1100


def _mf006_x4(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert int(sess.invoke_method("calculate_total", 1000, "PRO-1", "CA")["return_value"]) == 880


def _mf006_f1(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert int(sess.invoke_method("calculate_total", 2500, "PRO-1", "CA")["return_value"]) == 2200
    assert int(sess.invoke_method("calculate_total", 2500, "STD-1", "CA")["return_value"]) == 2750


_CheckFn = Callable[[HardenedWorkerSession, SQLiteResourceBroker], None]
_SeedFn = Callable[[SQLiteResourceBroker], None]

_DEV_CHECK_SPECS: dict[str, tuple[tuple[str, bool, _SeedFn, _CheckFn], ...]] = {
    "MF-001": (
        ("mf001_base_rw", False, _seed_mf001, _mf001_c1),
        ("mf001_cache_hits", True, _seed_mf001, _mf001_c2),
        ("mf001_bulk_visibility", False, _seed_mf001, _mf001_c3),
    ),
    "MF-002": (
        ("mf002_pagination_bounds", False, lambda b: _seed_mf002(b), _mf002_o1),
        ("mf002_priority_ordering", False, lambda b: _seed_mf02_wrap(b), _mf002_o2),
        ("mf002_items_attached", False, lambda b: _seed_mf002(b), _mf002_o3),
        ("mf002_zero_item_orders_preserved", True, lambda b: _seed_mf002(b), _mf002_o4),
    ),
    "MF-003": (
        ("mf003_category_filter", False, lambda b: _seed_mf003(b), _mf003_k1),
        ("mf003_stock_rating_filter", False, lambda b: _seed_mf003(b), _mf003_k2),
        ("mf003_recs_preserved", True, lambda b: _seed_mf003(b), _mf003_k3),
    ),
    "MF-004": (
        ("mf004_get_user", True, _seed_mf004, _mf004_u1),
        ("mf004_active_users", False, _seed_mf004, _mf004_u2),
        ("mf004_audit_log", False, _seed_mf004, _mf004_u3),
    ),
    "MF-005": (
        ("mf005_available_qty", True, _seed_mf005, _mf005_v1),
        ("mf005_warehouses", False, _seed_mf005, _mf005_v2),
    ),
    "MF-006": (
        ("mf006_base_subtotal", False, _seed_mf006, _mf006_x1),
        ("mf006_discount_only", False, _seed_mf006, _mf006_x2),
        ("mf006_tax_only", True, _seed_mf006, _mf006_x3),
        ("mf006_combined_post_discount_tax", False, _seed_mf006, _mf006_x4),
    ),
}


def _seed_mf02_wrap(b: SQLiteResourceBroker) -> None:
    _seed_mf002(b, extra_items=False)


# Strictly separated held-out final check specifications.
_FINAL_CHECK_SPECS: dict[str, tuple[tuple[str, bool, _SeedFn, _CheckFn], ...]] = {
    "MF-001": (
        ("mf001_final_base_rw", False, _seed_mf001, _mf001_c1),
        ("mf001_final_multi_category", True, _seed_mf001, _mf001_f2),
    ),
    "MF-002": (
        ("mf002_final_heavy_items", True, lambda b: _seed_mf002(b, extra_items=True), _mf002_f1),
    ),
    "MF-003": (
        ("mf003_final_large_catalog", True, lambda b: _seed_mf003(b, large=True), _mf003_f1),
    ),
    "MF-004": (("mf004_final_all", False, _seed_mf004, _mf004_u2),),
    "MF-005": (("mf005_final", True, _seed_mf005, _mf005_v1),),
    "MF-006": (("mf006_final_post_discount_tax", True, _seed_mf006, _mf006_f1),),
}

_WorkloadFn = Callable[[HardenedWorkerSession, SQLiteResourceBroker, bool], None]
_WorkloadSeedFn = Callable[[SQLiteResourceBroker, bool], None]
_DiagFn = Callable[[HardenedWorkerSession, SQLiteResourceBroker, str], TrustedDiagnosticRunResult]


@dataclass(frozen=True)
class ScenarioExecutionAdapter:
    """Extensible host-side adapter binding benchmark scenario checks and workloads."""

    scenario_id: str
    module_path: str
    class_name: str
    inspect_attrs: tuple[str, ...]
    dev_check_specs: tuple[tuple[str, bool, _SeedFn, _CheckFn], ...]
    final_check_specs: tuple[tuple[str, bool, _SeedFn, _CheckFn], ...]
    dev_workload_id: str
    dev_workload_metric: MetricType
    final_workload_id: str
    final_workload_metric: MetricType
    workload_seeder: _WorkloadSeedFn
    workload_runner: _WorkloadFn
    diagnostic_runner: _DiagFn | None = None
    warmup_runner: Callable[[HardenedWorkerSession, SQLiteResourceBroker], None] | None = None


_SCENARIO_ADAPTERS: dict[str, ScenarioExecutionAdapter] = {}


def register_scenario_adapter(adapter: ScenarioExecutionAdapter) -> None:
    """Register an external host-owned scenario execution adapter (never exposed to containers)."""
    _SCENARIO_ADAPTERS[adapter.scenario_id.strip().upper()] = adapter


def _resolve_scenario_adapter(scenario_id: str) -> ScenarioExecutionAdapter | None:
    key = scenario_id.strip().upper()
    if key in _SCENARIO_RUNTIME_META:
        return None
    if key not in _SCENARIO_ADAPTERS:
        with contextlib.suppress(ImportError):
            from mergeflow.bench.protected_specs import ensure_bench_adapters_registered

            ensure_bench_adapters_registered()
    return _SCENARIO_ADAPTERS.get(key)


class TrustedEvaluator:
    """Host-side evaluator executing candidate correctness, workloads, and diagnostics safely."""

    def __init__(
        self,
        policy: ExecutionPolicy | None = None,
        *,
        protocol_limits: ProtocolLimits | None = None,
        broker_limits: BrokerLimits | None = None,
        use_subprocess_transport: bool = False,
    ) -> None:
        self._policy = policy or ExecutionPolicy()
        validate_execution_policy(self._policy)
        self._protocol_limits = protocol_limits
        self._broker_limits = broker_limits
        self._use_subprocess = use_subprocess_transport

    @property
    def policy(self) -> ExecutionPolicy:
        return self._policy

    def inspect_capabilities(self) -> IsolationCapabilities:
        return inspect_execution_capabilities(self._policy)

    def _new_broker_and_session(
        self,
        *,
        workspace_dir: Path,
        run_id: str | None = None,
    ) -> tuple[SQLiteResourceBroker, HardenedWorkerSession]:
        broker = SQLiteResourceBroker(limits=self._broker_limits)
        session = HardenedWorkerSession(
            policy=self._policy,
            workspace_dir=workspace_dir,
            broker=broker,
            limits=self._protocol_limits,
            run_id=run_id,
            use_subprocess_transport=self._use_subprocess,
        )
        return broker, session

    def run_correctness(
        self,
        *,
        scenario_id: str,
        workspace_dir: Path,
        target_id: str,
        phase: str = "dev_correctness",
    ) -> TrustedCheckRunResult:
        """Run dev or final correctness checks with fresh worker + host DB per check."""
        adapter = _resolve_scenario_adapter(scenario_id)
        if phase == "dev_correctness":
            specs = (
                adapter.dev_check_specs if adapter is not None else _DEV_CHECK_SPECS[scenario_id]
            )
        elif phase == "final_correctness":
            specs = (
                adapter.final_check_specs
                if adapter is not None
                else _FINAL_CHECK_SPECS[scenario_id]
            )
        else:
            raise ValueError(f"Unsupported correctness phase: {phase!r}")

        if adapter is not None:
            mod_path = adapter.module_path
            cls_name = adapter.class_name
            attrs = adapter.inspect_attrs
        else:
            mod_path, cls_name, attrs = _SCENARIO_RUNTIME_META[scenario_id]
        passed: list[str] = []
        failed: list[str] = []
        details: list[TestCaseResult] = []
        cat_counts: dict[str, int] = {}
        protected_ok = True
        infra_err = False
        invalid_ev = False
        timed_out = False
        stderr_all: list[str] = []
        startup_total = 0
        init_total = 0
        measured_total = 0
        cleanup_total = 0
        first_diag = ""

        for test_id, is_protected, seeder, check_fn in specs:
            broker, sess = self._new_broker_and_session(workspace_dir=workspace_dir)
            try:
                sess.start()
                startup_total += sess.startup_ns
                t_init0 = time.perf_counter_ns()
                broker.begin_phase("setup")
                sess.initialize_application(
                    module_path=mod_path,
                    class_name=cls_name,
                    run_init_schema=True,
                    inspect_attrs=attrs,
                )
                seeder(broker)
                init_total += time.perf_counter_ns() - t_init0

                broker.begin_phase("measured")
                t_m0 = time.perf_counter_ns()
                check_fn(sess, broker)
                measured_total += time.perf_counter_ns() - t_m0

                cat = CheckOutcomeCategory.CHECK_PASSED
                passed.append(test_id)
                details.append(
                    TestCaseResult(
                        test_id=test_id,
                        applicability=TestApplicability.APPLICABLE,
                        status=TestOutcomeStatus.PASSED,
                        protected=is_protected,
                        detail="Passed",
                    )
                )
            except AssertionError as exc:
                cat = CheckOutcomeCategory.CHECK_FAILED
                failed.append(test_id)
                if is_protected:
                    protected_ok = False
                msg = str(exc) or "Assertion failed"
                first_diag = first_diag or msg
                details.append(
                    TestCaseResult(
                        test_id=test_id,
                        applicability=TestApplicability.APPLICABLE,
                        status=TestOutcomeStatus.FAILED,
                        protected=is_protected,
                        detail=msg,
                    )
                )
            except CandidateApplicationError as exc:
                cat = CheckOutcomeCategory.APPLICATION_ERROR
                failed.append(test_id)
                if is_protected:
                    protected_ok = False
                first_diag = first_diag or str(exc)
                details.append(
                    TestCaseResult(
                        test_id=test_id,
                        applicability=TestApplicability.APPLICABLE,
                        status=TestOutcomeStatus.ERROR,
                        protected=is_protected,
                        detail=str(exc),
                    )
                )
            except ProtocolViolationError as exc:
                cat = CheckOutcomeCategory.PROTOCOL_ERROR
                invalid_ev = True
                failed.append(test_id)
                if is_protected:
                    protected_ok = False
                first_diag = first_diag or str(exc)
                details.append(
                    TestCaseResult(
                        test_id=test_id,
                        applicability=TestApplicability.APPLICABLE,
                        status=TestOutcomeStatus.ERROR,
                        protected=is_protected,
                        detail=str(exc),
                    )
                )
            except TimeoutError as exc:
                cat = CheckOutcomeCategory.INFRASTRUCTURE_ERROR
                timed_out = True
                failed.append(test_id)
                if is_protected:
                    protected_ok = False
                first_diag = first_diag or str(exc)
                details.append(
                    TestCaseResult(
                        test_id=test_id,
                        applicability=TestApplicability.APPLICABLE,
                        status=TestOutcomeStatus.ERROR,
                        protected=is_protected,
                        detail=str(exc),
                    )
                )
            except ExecutionUnavailableError:
                sess.close()
                broker.close()
                raise
            except Exception as exc:  # noqa: BLE001
                cat = CheckOutcomeCategory.INFRASTRUCTURE_ERROR
                infra_err = True
                failed.append(test_id)
                if is_protected:
                    protected_ok = False
                first_diag = first_diag or f"{type(exc).__name__}: {exc}"
                details.append(
                    TestCaseResult(
                        test_id=test_id,
                        applicability=TestApplicability.APPLICABLE,
                        status=TestOutcomeStatus.ERROR,
                        protected=is_protected,
                        detail=f"{type(exc).__name__}: {exc}",
                    )
                )
            finally:
                sess.close()
                cleanup_total += sess.cleanup_ns
                if sess.stderr_text:
                    stderr_all.append(sess.stderr_text)
                broker.close()

            cat_counts[cat.value] = cat_counts.get(cat.value, 0) + 1

        if invalid_ev:
            exec_status = ExecutionStatus.INVALID_EVIDENCE
        elif timed_out:
            exec_status = ExecutionStatus.TIMEOUT
        elif infra_err:
            exec_status = ExecutionStatus.INFRASTRUCTURE_ERROR
        else:
            exec_status = ExecutionStatus.COMPLETED

        # If any application error occurred during checks, execution_valid stays False for checks
        app_err_occurred = cat_counts.get(CheckOutcomeCategory.APPLICATION_ERROR.value, 0) > 0
        corr_valid = not (invalid_ev or timed_out or infra_err or app_err_occurred)
        corr = CorrectnessObservation(
            target_id=target_id,
            execution_valid=corr_valid,
            all_required_passed=corr_valid and len(failed) == 0,
            protected_preserved=protected_ok and not (invalid_ev or timed_out or infra_err),
            applicable_tests=tuple(s[0] for s in specs),
            passed_tests=tuple(passed),
            failed_tests=tuple(failed),
            inapplicable_tests=(),
            missing_tests=(),
            results=tuple(details),
            error_diagnostic=first_diag,
        )
        return TrustedCheckRunResult(
            execution_status=exec_status,
            correctness=corr,
            timing_ns=TrustedPhaseTimingNs(
                startup_ns=startup_total,
                init_ns=init_total,
                warmup_ns=0,
                measured_ns=measured_total,
                cleanup_ns=cleanup_total,
            ),
            stderr_excerpt="\n".join(stderr_all)[: self._policy.max_output_bytes],
            error_diagnostic=first_diag,
            category_counts=cat_counts,
        )

    def run_workload(
        self,
        *,
        scenario_id: str,
        workspace_dir: Path,
        target_id: str,
        phase: str = "dev_workload",
    ) -> TrustedWorkloadRunResult:
        """Execute dev or final workload on external host SQLite broker and measure timings."""
        is_final = phase == "final_workload"
        if phase not in {"dev_workload", "final_workload"}:
            raise ValueError(f"Unsupported workload phase: {phase!r}")

        adapter = _resolve_scenario_adapter(scenario_id)
        if adapter is not None:
            mod_path = adapter.module_path
            cls_name = adapter.class_name
            attrs = adapter.inspect_attrs
            wl_id = adapter.final_workload_id if is_final else adapter.dev_workload_id
            metric = adapter.final_workload_metric if is_final else adapter.dev_workload_metric
        else:
            mod_path, cls_name, attrs = _SCENARIO_RUNTIME_META[scenario_id]
            workload_id_map = {
                ("MF-001", False): ("mf001_dev_wl_v1", MetricType.READ_QUERIES),
                ("MF-001", True): ("mf001_final_wl_v1", MetricType.READ_QUERIES),
                ("MF-002", False): ("mf002_dev_wl_v1", MetricType.READ_QUERIES),
                ("MF-002", True): ("mf002_final_wl_v1", MetricType.READ_QUERIES),
                ("MF-003", False): ("mf003_dev_wl_v1", MetricType.READ_QUERIES),
                ("MF-003", True): ("mf003_final_wl_v1", MetricType.READ_QUERIES),
                ("MF-004", False): ("mf004_dev_wl_v1", MetricType.DML_QUERIES),
                ("MF-004", True): ("mf004_final_wl_v1", MetricType.DML_QUERIES),
                ("MF-005", False): ("mf005_dev_wl_v1", MetricType.READ_QUERIES),
                ("MF-005", True): ("mf005_final_wl_v1", MetricType.READ_QUERIES),
                ("MF-006", False): ("mf006_dev_wl_v1", MetricType.READ_QUERIES),
                ("MF-006", True): ("mf006_final_wl_v1", MetricType.READ_QUERIES),
            }
            wl_id, metric = workload_id_map[(scenario_id, is_final)]

        broker, sess = self._new_broker_and_session(workspace_dir=workspace_dir)
        startup_ns = 0
        init_ns = 0
        warmup_ns = 0
        measured_ns = 0
        cleanup_ns = 0
        err_diag = ""
        exec_status = ExecutionStatus.COMPLETED
        valid = True
        snap: BrokerMeasurementSnapshot | None = None
        attr_report: ResourceAttributionReport | None = None

        try:
            sess.start()
            startup_ns = sess.startup_ns

            # 1. Trusted Setup Phase
            t_init0 = time.perf_counter_ns()
            broker.begin_phase("setup")
            sess.initialize_application(
                module_path=mod_path,
                class_name=cls_name,
                run_init_schema=True,
                inspect_attrs=attrs,
            )
            if adapter is not None:
                adapter.workload_seeder(broker, is_final)
            elif scenario_id == "MF-001":
                _seed_mf001(broker)
            elif scenario_id == "MF-002":
                _seed_mf002(broker, extra_items=is_final)
            elif scenario_id == "MF-003":
                _seed_mf003(broker, large=is_final)
            elif scenario_id == "MF-004":
                _seed_mf004(broker)
            elif scenario_id == "MF-005":
                _seed_mf005(broker)
            elif scenario_id == "MF-006":
                _seed_mf006(broker)
            init_ns = time.perf_counter_ns() - t_init0

            # 2. Optional Warmup Phase
            if adapter is not None and adapter.warmup_runner is not None:
                t_w0 = time.perf_counter_ns()
                broker.begin_phase("warmup")
                adapter.warmup_runner(sess, broker)
                warmup_ns = time.perf_counter_ns() - t_w0
            elif scenario_id == "MF-001":
                t_w0 = time.perf_counter_ns()
                broker.begin_phase("warmup")
                for pid in range(1, 13):
                    sess.invoke_method("get_price", pid)
                warmup_ns = time.perf_counter_ns() - t_w0

            # 3. Measured Phase with Host Step Attribution
            broker.begin_phase("measured")
            t_m0 = time.perf_counter_ns()
            if adapter is not None:
                adapter.workload_runner(sess, broker, is_final)
            elif scenario_id == "MF-001":
                if not is_final:
                    broker.begin_workload_step("step_1_pre_reads")
                    for pid in range(5, 13):
                        broker.record_step_invocation()
                        sess.invoke_method("get_price", pid)
                    broker.end_workload_step()

                    broker.begin_workload_step("step_2_bulk_adjustment")
                    broker.record_step_invocation()
                    sess.invoke_method("apply_bulk_adjustment", "electronics", 200)
                    broker.end_workload_step()
                else:
                    broker.begin_workload_step("step_1_bulk_adjustments")
                    broker.record_step_invocation()
                    sess.invoke_method("apply_bulk_adjustment", "books", 300)
                    broker.record_step_invocation()
                    sess.invoke_method("apply_bulk_adjustment", "home", -150)
                    broker.end_workload_step()

                broker.begin_workload_step("step_post_reads")
                for _ in range(2):
                    for pid in range(1, 13):
                        broker.record_step_invocation()
                        sess.invoke_method("get_price", pid)
                broker.end_workload_step()
            elif scenario_id == "MF-002":
                broker.begin_workload_step("step_1_page_1")
                broker.record_step_invocation()
                sess.invoke_method("list_orders_page", kwargs={"page": 1, "page_size": 4})
                broker.end_workload_step()

                broker.begin_workload_step("step_2_page_2")
                broker.record_step_invocation()
                sess.invoke_method("list_orders_page", kwargs={"page": 2, "page_size": 4})
                broker.end_workload_step()
            elif scenario_id == "MF-003":
                broker.begin_workload_step("step_1_search_products")
                broker.record_step_invocation()
                sess.invoke_method(
                    "search_products",
                    kwargs={
                        "categories": ["audio", "tech"],
                        "min_rating": 4.0,
                        "in_stock_only": True,
                    },
                )
                broker.end_workload_step()
            elif scenario_id == "MF-004":
                broker.begin_workload_step("step_1_get_user")
                broker.record_step_invocation()
                sess.invoke_method("get_user", 1)
                broker.end_workload_step()

                broker.begin_workload_step("step_2_active_and_audit")
                for meth, args in (
                    ("list_active_users", ()),
                    ("record_audit", (1, "view")),
                    ("count_audits", (1,)),
                ):
                    try:
                        broker.record_step_invocation()
                        sess.invoke_method(meth, *args)
                    except CandidateApplicationError as exc:
                        if exc.error_type != "NotImplementedError":
                            raise
                broker.end_workload_step()
            elif scenario_id == "MF-005":
                broker.begin_workload_step("step_1_available_qty")
                broker.record_step_invocation()
                sess.invoke_method("available_qty", "SKU-1")
                broker.end_workload_step()

                broker.begin_workload_step("step_2_list_warehouses")
                try:
                    broker.record_step_invocation()
                    sess.invoke_method("list_warehouses")
                except CandidateApplicationError as exc:
                    if exc.error_type != "NotImplementedError":
                        raise
                broker.end_workload_step()
            elif scenario_id == "MF-006":
                broker.begin_workload_step("step_1_calculate_total")
                broker.record_step_invocation()
                sess.invoke_method("calculate_total", 1000, "PRO-1", "CA")
                broker.end_workload_step()
            measured_ns = time.perf_counter_ns() - t_m0

            snap = broker.snapshot(metric, phase="measured")
            attr_report = broker.attribution_report(metric)
        except CandidateApplicationError as exc:
            # Candidate runtime failure while external broker remained intact
            valid = False
            exec_status = ExecutionStatus.COMPLETED
            err_diag = str(exc)
            snap = broker.snapshot(metric, phase="measured")
            attr_report = broker.attribution_report(metric)
        except ProtocolViolationError as exc:
            valid = False
            exec_status = ExecutionStatus.INVALID_EVIDENCE
            err_diag = str(exc)
        except TimeoutError as exc:
            valid = False
            exec_status = ExecutionStatus.TIMEOUT
            err_diag = str(exc)
        except ExecutionUnavailableError:
            sess.close()
            broker.close()
            raise
        except Exception as exc:  # noqa: BLE001
            valid = False
            exec_status = ExecutionStatus.INFRASTRUCTURE_ERROR
            err_diag = f"{type(exc).__name__}: {exc}"
        finally:
            broker.end_workload_step()
            sess.close()
            cleanup_ns = sess.cleanup_ns
            stderr_txt = sess.stderr_text
            broker.close()

        # Verify broker measurement availability if execution succeeded cleanly
        if valid and (snap is None or snap.rejected_requests > 0):
            valid = False
            exec_status = ExecutionStatus.INVALID_EVIDENCE
            err_diag = err_diag or (
                f"Candidate submitted {snap.rejected_requests} rejected broker requests"
                if snap
                else "Missing broker measurement snapshot"
            )

        wl_obs = WorkloadObservation(
            target_id=target_id,
            workload_id=wl_id,
            valid=valid and snap is not None,
            measurement=snap.to_query_measurement() if (valid and snap is not None) else None,
            error_diagnostic=err_diag,
        )
        return TrustedWorkloadRunResult(
            execution_status=exec_status,
            workload=wl_obs,
            broker_snapshot=snap,
            canary_verified=(exec_status != ExecutionStatus.INVALID_EVIDENCE),
            timing_ns=TrustedPhaseTimingNs(
                startup_ns=startup_ns,
                init_ns=init_ns,
                warmup_ns=warmup_ns,
                measured_ns=measured_ns,
                cleanup_ns=cleanup_ns,
            ),
            stderr_excerpt=stderr_txt,
            error_diagnostic=err_diag,
            resource_attribution=attr_report,
        )

    def run_diagnostic_probe(
        self,
        *,
        scenario_id: str,
        probe_id: str,
        workspace_dir: Path,
    ) -> TrustedDiagnosticRunResult:
        """Execute a supported development diagnostic probe via host broker."""
        adapter = _resolve_scenario_adapter(scenario_id)
        if adapter is not None:
            mod_path = adapter.module_path
            cls_name = adapter.class_name
            attrs = adapter.inspect_attrs
        else:
            mod_path, cls_name, attrs = _SCENARIO_RUNTIME_META[scenario_id]
        broker, sess = self._new_broker_and_session(workspace_dir=workspace_dir)
        try:
            sess.start()
            broker.begin_phase("setup")
            sess.initialize_application(
                module_path=mod_path,
                class_name=cls_name,
                run_init_schema=True,
                inspect_attrs=attrs,
            )
            if adapter is not None:
                adapter.workload_seeder(broker, False)
                if adapter.diagnostic_runner is not None:
                    return adapter.diagnostic_runner(sess, broker, probe_id)
                return TrustedDiagnosticRunResult(
                    execution_status=ExecutionStatus.COMPLETED,
                    executed=True,
                    relevant_to_hypothesis=False,
                    supports_hypothesis=None,
                    observed_summary=f"No runnable probe {probe_id} for {scenario_id}",
                    details={},
                )
            if scenario_id == "MF-001":
                _seed_mf001(broker)
                broker.begin_phase("measured")
                if probe_id == "probe_cache_read_update_read":
                    before = int(sess.invoke_method("get_price", 1)["return_value"])
                    sess.invoke_method("apply_bulk_adjustment", "electronics", 500)
                    after = int(sess.invoke_method("get_price", 1)["return_value"])
                    stale = before == 1000 and after != 1500
                    return TrustedDiagnosticRunResult(
                        execution_status=ExecutionStatus.COMPLETED,
                        executed=True,
                        relevant_to_hypothesis=True,
                        supports_hypothesis=stale,
                        observed_summary=f"get_price(1) before={before}, after bulk +500={after}",
                        details={"before": before, "after": after},
                    )
                if probe_id == "probe_unrelated_cache_retention":
                    sess.invoke_method("get_price", 5)
                    r1 = sess.invoke_method("get_price", 5, inspect_attrs=("cache_hits",))
                    hits_before = int(r1["attrs"].get("cache_hits", 0))
                    sess.invoke_method("apply_bulk_adjustment", "electronics", 250)
                    r2 = sess.invoke_method("get_price", 5, inspect_attrs=("cache_hits",))
                    hits_after = int(r2["attrs"].get("cache_hits", 0))
                    preserved = hits_after > hits_before
                    return TrustedDiagnosticRunResult(
                        execution_status=ExecutionStatus.COMPLETED,
                        executed=True,
                        relevant_to_hypothesis=True,
                        supports_hypothesis=preserved,
                        observed_summary=(
                            f"unrelated get_price(5) cache_hits before={hits_before}, "
                            f"after={hits_after}"
                        ),
                        details={"hits_before": hits_before, "hits_after": hits_after},
                    )

            if scenario_id == "MF-002" and probe_id == "probe_page_order_and_zero_items":
                _seed_mf002(broker)
                broker.begin_phase("measured")
                p1 = sess.invoke_method("list_orders_page", kwargs={"page": 1, "page_size": 4})[
                    "return_value"
                ]
                ids1 = [int(o["id"]) for o in p1]
                has_prio_order = ids1 == [2, 4, 6, 3]
                return TrustedDiagnosticRunResult(
                    execution_status=ExecutionStatus.COMPLETED,
                    executed=True,
                    relevant_to_hypothesis=True,
                    supports_hypothesis=not has_prio_order,
                    observed_summary=f"page1 order_ids={ids1} (expected=[2, 4, 6, 3])",
                    details={"page1_ids": ids1},
                )

            if scenario_id == "MF-003" and probe_id == "probe_rec_stock_filter_and_queries":
                _seed_mf003(broker)
                broker.begin_phase("measured")
                rows = sess.invoke_method(
                    "search_products",
                    kwargs={
                        "categories": ["audio", "tech"],
                        "min_rating": 4.0,
                        "in_stock_only": True,
                    },
                )["return_value"]
                leaked_oos = any(
                    not rec["in_stock"] for row in rows for rec in row.get("recommendations", [])
                )
                reads = broker.snapshot(MetricType.READ_QUERIES).reads
                return TrustedDiagnosticRunResult(
                    execution_status=ExecutionStatus.COMPLETED,
                    executed=True,
                    relevant_to_hypothesis=True,
                    supports_hypothesis=leaked_oos or reads > 3,
                    observed_summary=(
                        f"search_products reads={reads}, out_of_stock_recs_leaked={leaked_oos}"
                    ),
                    details={"reads": reads, "leaked_out_of_stock_recs": leaked_oos},
                )

            if scenario_id == "MF-006" and probe_id == "probe_discount_tax_order":
                _seed_mf006(broker)
                broker.begin_phase("measured")
                res = sess.invoke_method("calculate_total", 1000, "PRO-1", "CA")
                total = int(res["return_value"])
                return TrustedDiagnosticRunResult(
                    execution_status=ExecutionStatus.COMPLETED,
                    executed=True,
                    relevant_to_hypothesis=True,
                    supports_hypothesis=total != 880,
                    observed_summary=f"calculate_total(1000, 'PRO-1', 'CA')={total} (expected=880)",
                    details={"observed_total": total, "expected_total": 880},
                )

            return TrustedDiagnosticRunResult(
                execution_status=ExecutionStatus.COMPLETED,
                executed=True,
                relevant_to_hypothesis=False,
                supports_hypothesis=None,
                observed_summary=f"No runnable probe {probe_id} for {scenario_id}",
                details={},
            )
        except (CandidateApplicationError, ProtocolViolationError, TimeoutError) as exc:
            return TrustedDiagnosticRunResult(
                execution_status=(
                    ExecutionStatus.INVALID_EVIDENCE
                    if isinstance(exc, ProtocolViolationError)
                    else ExecutionStatus.TIMEOUT
                    if isinstance(exc, TimeoutError)
                    else ExecutionStatus.COMPLETED
                ),
                executed=False,
                relevant_to_hypothesis=False,
                supports_hypothesis=None,
                observed_summary=f"Diagnostic probe did not complete: {exc}",
                stderr_excerpt=sess.stderr_text,
                error_diagnostic=str(exc),
            )
        finally:
            sess.close()
            broker.close()
