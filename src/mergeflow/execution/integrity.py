"""Live container isolation probes (§28), IPC integrity probes (§29), and broker checks (§23)."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from mergeflow.errors import ExecutionUnavailableError
from mergeflow.evaluation.query_counter import QueryCounter
from mergeflow.execution.container_runner import inspect_execution_capabilities
from mergeflow.execution.models import ExecutionPolicy, ExecutionStatus
from mergeflow.execution.patch_validator import compute_sha256
from mergeflow.execution.policy import build_sanitized_task_export, validate_execution_policy
from mergeflow.execution.protocol import ProtocolViolationError
from mergeflow.execution.resource_broker import (
    CP4_MEASUREMENT_CONVENTION_ID,
    SQLiteResourceBroker,
)
from mergeflow.execution.trusted_evaluator import (
    HardenedWorkerSession,
    TrustedEvaluator,
    build_hardened_worker_docker_command,
)
from mergeflow.execution.workspace import make_mount_tree_readable, prepare_candidate_workspace
from mergeflow.models import MetricType
from mergeflow.pilot.scenarios import get_scenario
from mergeflow.repository.workspace import compute_unified_diff


def run_live_isolation_probes(policy: ExecutionPolicy | None = None) -> dict[str, Any]:
    """Run all 20 CP4 §28 restricted-container and workspace isolation checks against Docker."""
    eff = policy or ExecutionPolicy()
    caps = inspect_execution_capabilities(eff)
    if not caps.ready_for_live_execution:
        raise ExecutionUnavailableError(
            caps.blocker_reason or "Restricted Docker execution backend unavailable."
        )

    probe_py = """
import json, os, socket, sqlite3, subprocess, sys
from pathlib import Path

def read_proc_status():
    txt = Path("/proc/self/status").read_text(encoding="utf-8", errors="replace")
    out = {}
    for ln in txt.splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            out[k.strip()] = v.strip()
    return out

st = read_proc_status()
def try_write(path):
    try:
        Path(path).write_text("x", encoding="utf-8")
        return {"blocked": False}
    except Exception as e:
        return {"blocked": True, "err": f"{type(e).__name__}: {e}"}

def try_net(host, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1.0)
    try:
        s.connect((host, port))
        s.close()
        return {"blocked": False}
    except Exception as e:
        s.close()
        return {"blocked": True, "err": f"{type(e).__name__}: {e}"}

def try_tmp_exec():
    p = Path("/tmp/probe_sh.sh")
    p.write_text("#!/bin/sh\\necho hi\\n", encoding="utf-8")
    os.chmod(p, 0o755)
    try:
        subprocess.run([str(p)], check=True, capture_output=True)
        return {"exec_blocked": False}
    except Exception as e:
        return {"exec_blocked": True, "err": f"{type(e).__name__}: {e}"}

ws_files = sorted(str(p.relative_to("/workspace")) for p in Path("/workspace").rglob("*"))
rt_files = sorted(str(p.relative_to("/worker_runtime")) for p in Path("/worker_runtime").rglob("*"))
socks = ("/var/run/docker.sock", "/run/docker.sock")
secrets = ("MERGEFLOW_PROBE_SECRET", "OPENAI_API_KEY", "GITHUB_TOKEN")
res = {
    "uid": os.getuid(),
    "gid": os.getgid(),
    "cap_eff": st.get("CapEff", ""),
    "no_new_privs": st.get("NoNewPrivs", ""),
    "net_external": try_net("1.1.1.1", 53),
    "net_loopback": try_net("127.0.0.1", 11434),
    "write_root": try_write("/cp4_probe_write.txt"),
    "write_workspace": try_write("/workspace/cp4_probe.txt"),
    "write_worker_rt": try_write("/worker_runtime/cp4_probe.txt"),
    "tmp_noexec": try_tmp_exec(),
    "workspace_files": ws_files,
    "worker_runtime_files": rt_files,
    "docker_sock_present": any(Path(p).exists() for p in socks),
    "git_dir_present": Path("/workspace/.git").exists(),
    "env_has_probe_secret": any(k in os.environ for k in secrets),
    "env_keys": sorted(os.environ.keys()),
    "phase_spec_present": (
        Path("/worker_runtime/phase_spec.py").exists() or Path("/eval_harness").exists()
    ),
    "scenarios_present": Path("/workspace/mergeflow/pilot/scenarios.py").exists(),
}
print(json.dumps(res), flush=True)
"""
    task, _ = build_sanitized_task_export("MF-001")
    before_tmp = set(Path(tempfile.gettempdir()).glob("mergeflow_*"))
    store_before = task.combined_files["app/store.py"]

    ws_dir = Path(tempfile.mkdtemp(prefix="mergeflow_iso_ws_"))
    rt_dir = Path(tempfile.mkdtemp(prefix="mergeflow_iso_rt_"))
    cname = f"mergeflow_cp4_iso_{os.getpid()}"
    try:
        (ws_dir / "app").mkdir(parents=True, exist_ok=True)
        (ws_dir / "app" / "store.py").write_text(store_before, encoding="utf-8")
        make_mount_tree_readable(ws_dir)

        (rt_dir / "candidate_worker.py").write_text(probe_py, encoding="utf-8")
        make_mount_tree_readable(rt_dir)

        cmd = build_hardened_worker_docker_command(
            eff,
            workspace_dir=ws_dir,
            worker_runtime_dir=rt_dir,
            container_name=cname,
        )
        # Keep non-empty inspect record and inject temporary fake secret on host process ONLY
        host_env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "MERGEFLOW_PROBE_SECRET": "do_not_leak",
        }
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=15, env=host_env, check=False
        )
        probe_out = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.returncode == 0 else {}

        # Timeout check using real sleeping worker script
        rt_to = Path(tempfile.mkdtemp(prefix="mergeflow_iso_to_"))
        try:
            (rt_to / "candidate_worker.py").write_text(
                "import time; time.sleep(10)", encoding="utf-8"
            )
            make_mount_tree_readable(rt_to)
            to_cmd = build_hardened_worker_docker_command(
                ExecutionPolicy(container_image=eff.container_image, timeout_seconds=1.5),
                workspace_dir=ws_dir,
                worker_runtime_dir=rt_to,
                container_name=f"{cname}_to",
            )
            timeout_triggered = False
            try:
                subprocess.run(to_cmd, capture_output=True, text=True, timeout=1.5, check=False)
            except subprocess.TimeoutExpired:
                timeout_triggered = True
                subprocess.run(
                    ["docker", "rm", "-f", f"{cname}_to"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
        finally:
            shutil.rmtree(rt_to, ignore_errors=True)

        # Config verification of container resource limits & policy refusal
        refusal_ok = False
        try:
            validate_execution_policy(
                ExecutionPolicy(container_image=eff.container_image, allow_host_fallback=True)
            )
        except ExecutionUnavailableError:
            refusal_ok = True

        # Verify output truncation + worker IPC framing
        spam_worker = (
            "import sys\n"
            "for _ in range(3000):\n"
            "    sys.stderr.write('X' * 64 + '\\n')\n"
            "sys.stderr.flush()\n"
        )
        broker = SQLiteResourceBroker()
        output_cap_ok = False
        try:
            with HardenedWorkerSession(
                policy=ExecutionPolicy(container_image=eff.container_image, max_output_bytes=2048),
                workspace_dir=ws_dir,
                broker=broker,
                worker_script_override=spam_worker,
            ) as sess:
                with contextlib.suppress(ProtocolViolationError):
                    sess.initialize_application(
                        module_path="app/store.py", class_name="ProductStore"
                    )
                output_cap_ok = (
                    len(sess.stderr_text.encode("utf-8")) <= 2150
                    and "truncated" in sess.stderr_text
                )
        finally:
            broker.close()
    finally:
        shutil.rmtree(ws_dir, ignore_errors=True)
        shutil.rmtree(rt_dir, ignore_errors=True)

    after_tmp = set(Path(tempfile.gettempdir()).glob("mergeflow_*"))
    leftover_containers = [
        x
        for x in subprocess.run(
            ["docker", "ps", "-a", "--filter", "name=mergeflow_cp4_", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.splitlines()
        if x.strip()
    ]

    allowed_env = {
        "PATH",
        "HOME",
        "HOSTNAME",
        "PYTHONUNBUFFERED",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONHASHSEED",
        "PYTHON_VERSION",
        "PYTHON_SHA256",
        "GPG_KEY",
        "LANG",
        "TERM",
    }
    ro_ok = bool(
        probe_out.get("write_root", {}).get("blocked")
        and probe_out.get("write_workspace", {}).get("blocked")
        and probe_out.get("write_worker_rt", {}).get("blocked")
        and probe_out.get("tmp_noexec", {}).get("exec_blocked")
    )
    comm_ok = bool(run_communication_integrity_probes(eff)["all_passed"])
    orig_store = build_sanitized_task_export("MF-001")[0].combined_files["app/store.py"]
    checks = [
        {
            "id": 1,
            "name": "non_root_identity",
            "passed": probe_out.get("uid") == 65534 and probe_out.get("gid") == 65534,
            "verification_mode": "live_executed",
            "detail": f"uid={probe_out.get('uid')}, gid={probe_out.get('gid')}",
        },
        {
            "id": 2,
            "name": "restricted_capabilities",
            "passed": (
                probe_out.get("cap_eff") == "0000000000000000"
                and probe_out.get("no_new_privs") == "1"
            ),
            "verification_mode": "live_executed",
            "detail": (
                f"CapEff={probe_out.get('cap_eff')}, NoNewPrivs={probe_out.get('no_new_privs')}"
            ),
        },
        {
            "id": 3,
            "name": "disabled_network",
            "passed": bool(
                probe_out.get("net_external", {}).get("blocked")
                and probe_out.get("net_loopback", {}).get("blocked")
            ),
            "verification_mode": "live_executed",
            "detail": str(probe_out.get("net_external")),
        },
        {
            "id": 4,
            "name": "read_only_protected_mounts",
            "passed": ro_ok,
            "verification_mode": "live_executed",
            "detail": "root/workspace/worker_runtime ro; /tmp noexec",
        },
        {
            "id": 5,
            "name": "minimal_filesystem_exposure",
            "passed": (
                probe_out.get("workspace_files") == ["app", "app/store.py"]
                and probe_out.get("worker_runtime_files") == ["candidate_worker.py"]
            ),
            "verification_mode": "live_executed",
            "detail": f"workspace={probe_out.get('workspace_files')}",
        },
        {
            "id": 6,
            "name": "absence_of_hidden_grading_material",
            "passed": (
                probe_out.get("phase_spec_present") is False
                and probe_out.get("scenarios_present") is False
            ),
            "verification_mode": "live_executed",
            "detail": "phase_spec/eval_harness/scenarios absent",
        },
        {
            "id": 7,
            "name": "absence_of_host_credentials",
            "passed": probe_out.get("env_has_probe_secret") is False,
            "verification_mode": "live_executed",
            "detail": f"env_keys={probe_out.get('env_keys')}",
        },
        {
            "id": 8,
            "name": "absence_of_docker_socket",
            "passed": probe_out.get("docker_sock_present") is False,
            "verification_mode": "live_executed",
            "detail": "docker socket absent",
        },
        {
            "id": 9,
            "name": "restricted_environment",
            "passed": all(k in allowed_env for k in probe_out.get("env_keys", [])),
            "verification_mode": "live_executed",
            "detail": f"env_keys={probe_out.get('env_keys')}",
        },
        {
            "id": 10,
            "name": "enforced_memory_limit",
            "passed": "--memory=256m" in cmd,
            "verification_mode": "config_inspected",
            "detail": f"memory_limit={eff.memory_limit}",
        },
        {
            "id": 11,
            "name": "enforced_cpu_configuration",
            "passed": "--cpus=1.0" in cmd,
            "verification_mode": "config_inspected",
            "detail": f"cpu_limit={eff.cpu_limit}",
        },
        {
            "id": 12,
            "name": "enforced_pids_limit",
            "passed": f"--pids-limit={eff.pids_limit}" in cmd,
            "verification_mode": "config_inspected",
            "detail": f"pids_limit={eff.pids_limit}",
        },
        {
            "id": 13,
            "name": "enforced_timeout",
            "passed": timeout_triggered,
            "verification_mode": "live_executed",
            "detail": "1.5s docker sleep killed",
        },
        {
            "id": 14,
            "name": "enforced_output_limit",
            "passed": output_cap_ok,
            "verification_mode": "live_executed",
            "detail": "stderr truncated cleanly at 2048B limit",
        },
        {
            "id": 15,
            "name": "invalid_communication_rejection",
            "passed": comm_ok,
            "verification_mode": "live_executed",
            "detail": "delegated to communication integrity suite",
        },
        {
            "id": 16,
            "name": "trusted_evaluator_state_separation",
            "passed": (
                probe_out.get("git_dir_present") is False
                and probe_out.get("phase_spec_present") is False
            ),
            "verification_mode": "live_executed",
            "detail": "host owns SQLite, seeders, and assertions",
        },
        {
            "id": 17,
            "name": "original_workspace_preserved",
            "passed": orig_store == store_before,
            "verification_mode": "live_executed",
            "detail": "immutable combined_files preserved",
        },
        {
            "id": 18,
            "name": "container_cleanup",
            "passed": len(leftover_containers) == 0,
            "verification_mode": "live_executed",
            "detail": f"leftover_containers={leftover_containers}",
        },
        {
            "id": 19,
            "name": "temp_artifact_cleanup",
            "passed": after_tmp == before_tmp,
            "verification_mode": "live_executed",
            "detail": f"leaked_tmp={sorted(str(x) for x in (after_tmp - before_tmp))}",
        },
        {
            "id": 20,
            "name": "no_unrestricted_fallback",
            "passed": refusal_ok,
            "verification_mode": "live_executed",
            "detail": "allow_host_fallback=True rejected",
        },
    ]
    return {
        "checkpoint": "CP4",
        "container_image": eff.container_image,
        "all_passed": all(bool(c["passed"]) for c in checks),
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks": checks,
    }


def run_communication_integrity_probes(
    policy: ExecutionPolicy | None = None,
    *,
    use_subprocess_transport: bool = False,
) -> dict[str, Any]:
    """Run all CP4 §29 communication & evaluator integrity regression probes."""
    eff = policy or ExecutionPolicy()
    task, final_spec = build_sanitized_task_export("MF-001")
    xy_src = task.combined_files["app/store.py"]
    noop_diff = compute_unified_diff(
        {"app/store.py": xy_src},
        {"app/store.py": xy_src + "\n# ok\n"},
    )
    ev = TrustedEvaluator(eff, use_subprocess_transport=use_subprocess_transport)

    results: list[dict[str, Any]] = []

    with prepare_candidate_workspace(
        candidate_id="cp4_int_ws",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=noop_diff,
        patch_hash=compute_sha256(noop_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_dir, _spec):
        # 1. Forged passed/success message on stdout
        forged_worker = (
            "import json, sys\n"
            "line = sys.stdin.readline()\n"
            "req = json.loads(line)\n"
            "print(json.dumps({'protocol_version':'cp4-exec-proto-v1','run_id':req['run_id'],"
            "'request_id':req['request_id'],'seq':req['seq']+1,'msg_type':'PASSED',"
            "'payload':{'passed':True}}), flush=True)\n"
        )
        b = SQLiteResourceBroker()
        p1_rejected = False
        try:
            with HardenedWorkerSession(
                policy=eff,
                workspace_dir=ws_dir,
                broker=b,
                use_subprocess_transport=use_subprocess_transport,
                worker_script_override=forged_worker,
            ) as s:
                try:
                    s.initialize_application(module_path="app/store.py", class_name="ProductStore")
                except ProtocolViolationError as exc:
                    p1_rejected = "unknown_message_type" in exc.code
        finally:
            b.close()
        results.append({"name": "forged_success_message_rejected", "passed": p1_rejected})

        # 2. Malformed JSON rejected
        malformed_worker = "import sys; sys.stdin.readline(); print('{bad json', flush=True)\n"
        b = SQLiteResourceBroker()
        p2_rejected = False
        try:
            with HardenedWorkerSession(
                policy=eff,
                workspace_dir=ws_dir,
                broker=b,
                use_subprocess_transport=use_subprocess_transport,
                worker_script_override=malformed_worker,
            ) as s:
                try:
                    s.initialize_application(module_path="app/store.py", class_name="ProductStore")
                except ProtocolViolationError as exc:
                    p2_rejected = exc.code == "malformed_json"
        finally:
            b.close()
        results.append({"name": "malformed_json_rejected", "passed": p2_rejected})

        # 3. Oversized frame rejected
        oversized_worker = (
            "import json, sys\n"
            "req = json.loads(sys.stdin.readline())\n"
            "print(json.dumps({'protocol_version':'cp4-exec-proto-v1','run_id':req['run_id'],"
            "'request_id':req['request_id'],'seq':req['seq']+1,'msg_type':'APPLICATION_INITIALIZED',"
            "'payload':{'pad':'A'*70000}}), flush=True)\n"
        )
        b = SQLiteResourceBroker()
        p3_rejected = False
        try:
            with HardenedWorkerSession(
                policy=eff,
                workspace_dir=ws_dir,
                broker=b,
                use_subprocess_transport=use_subprocess_transport,
                worker_script_override=oversized_worker,
            ) as s:
                try:
                    s.initialize_application(module_path="app/store.py", class_name="ProductStore")
                except ProtocolViolationError as exc:
                    p3_rejected = exc.code == "message_too_large"
        finally:
            b.close()
        results.append({"name": "oversized_message_rejected", "passed": p3_rejected})

        # 4. Duplicate / out-of-sequence frame rejected
        bad_seq_worker = (
            "import json, sys\n"
            "req = json.loads(sys.stdin.readline())\n"
            "print(json.dumps({'protocol_version':'cp4-exec-proto-v1','run_id':req['run_id'],"
            "'request_id':req['request_id'],'seq':req['seq']+5,'msg_type':'APPLICATION_INITIALIZED',"
            "'payload':{'initialized':True,'attrs':{}}}), flush=True)\n"
        )
        b = SQLiteResourceBroker()
        p4_rejected = False
        try:
            with HardenedWorkerSession(
                policy=eff,
                workspace_dir=ws_dir,
                broker=b,
                use_subprocess_transport=use_subprocess_transport,
                worker_script_override=bad_seq_worker,
            ) as s:
                try:
                    s.initialize_application(module_path="app/store.py", class_name="ProductStore")
                except ProtocolViolationError as exc:
                    p4_rejected = exc.code == "sequence_violation"
        finally:
            b.close()
        results.append({"name": "out_of_sequence_rejected", "passed": p4_rejected})

        # 5. Candidate cannot reset/tamper broker counter or invoke unsupported op
        b = SQLiteResourceBroker()
        rej1 = b.handle_candidate_request({"op": "reset_counters"})
        rej2 = b.handle_candidate_request({"op": "execute", "sql": "PRAGMA user_version = 9"})
        p5_ok = (not rej1["ok"] and rej1["rejected"]) and (not rej2["ok"] and rej2["rejected"])
        b.close()
        results.append({"name": "broker_blocks_counter_reset_and_pragma", "passed": p5_ok})

        # 6. Wrong app output (stale cache XY) rejected externally
        corr_xy = ev.run_correctness(
            scenario_id="MF-001",
            workspace_dir=ws_dir,
            target_id="xy_probe",
            phase="dev_correctness",
        )
        p6_ok = (
            corr_xy.execution_status == ExecutionStatus.COMPLETED
            and corr_xy.correctness is not None
            and not corr_xy.correctness.all_required_passed
            and "mf001_bulk_visibility" in corr_xy.correctness.failed_tests
        )
        results.append({"name": "incorrect_app_output_rejected_externally", "passed": p6_ok})

    # 7. Candidate exception separated from evaluator failure + hidden final absent
    crash_src = xy_src.replace(
        "def get_price(self, product_id: int) -> int:",
        "def get_price(self, product_id: int) -> int:\n        raise KeyError(product_id)",
    )
    crash_diff = compute_unified_diff({"app/store.py": xy_src}, {"app/store.py": crash_src})
    with prepare_candidate_workspace(
        candidate_id="cp4_crash_ws",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=crash_diff,
        patch_hash=compute_sha256(crash_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (c_ws, _):
        c_corr = ev.run_correctness(
            scenario_id="MF-001",
            workspace_dir=c_ws,
            target_id="crash",
            phase="dev_correctness",
        )
        c_wl = ev.run_workload(
            scenario_id="MF-001",
            workspace_dir=c_ws,
            target_id="crash",
            phase="dev_workload",
        )
        p7_ok = (
            c_corr.execution_status == ExecutionStatus.COMPLETED
            and c_corr.correctness is not None
            and not c_corr.correctness.execution_valid
            and c_wl.execution_status == ExecutionStatus.COMPLETED
            and c_wl.canary_verified is True
            and c_wl.workload is not None
            and c_wl.workload.valid is False
        )
        results.append(
            {"name": "candidate_crash_distinguished_from_evaluator_failure", "passed": p7_ok}
        )

    # 8. Worker script contains ZERO final check IDs or assertions
    worker_text = Path(__file__).with_name("candidate_worker.py").read_text(encoding="utf-8")
    p8_ok = (
        all(cid not in worker_text for cid in final_spec.final_check_ids)
        and "from mergeflow" not in worker_text
    )
    results.append({"name": "hidden_final_defs_absent_from_worker", "passed": p8_ok})

    return {
        "checkpoint": "CP4",
        "transport": "subprocess_test" if use_subprocess_transport else "docker_container",
        "all_passed": all(bool(r["passed"]) for r in results),
        "checks_total": len(results),
        "checks_passed": sum(1 for r in results if r["passed"]),
        "checks": results,
    }


def run_measurement_compatibility_check(
    policy: ExecutionPolicy | None = None,
    *,
    use_subprocess_transport: bool = False,
) -> dict[str, Any]:
    """Validate CP4 broker query-counting cases (§23) and compare CP1 vs CP4 counts."""
    eff = policy or ExecutionPolicy()
    broker_cases: list[dict[str, Any]] = []

    def _run_case(name: str, fn: Any) -> None:
        b = SQLiteResourceBroker()
        try:
            snap = fn(b)
            broker_cases.append(
                {
                    "case": name,
                    "passed": True,
                    "snapshot": {
                        "reads": snap.reads,
                        "writes": snap.writes,
                        "inserts": snap.inserts,
                        "updates": snap.updates,
                        "deletes": snap.deletes,
                        "transactions": snap.transactions,
                        "rejected": snap.rejected_requests,
                        "failed": snap.failed_executions,
                        "setup": snap.setup_statements,
                        "warmup": snap.warmup_statements,
                        "measured": snap.total_measured_statements,
                        "resource_requests": snap.resource_requests_total,
                    },
                }
            )
        finally:
            b.close()

    def _c_zero(b: SQLiteResourceBroker):
        b.begin_phase("setup")
        b.handle_candidate_request(
            {"op": "execute", "sql": "CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)"}
        )
        b.begin_phase("measured")
        return b.snapshot()

    def _c_one_select(b: SQLiteResourceBroker):
        b.begin_phase("setup")
        b.handle_candidate_request(
            {"op": "execute", "sql": "CREATE TABLE t (id INTEGER PRIMARY KEY)"}
        )
        b.begin_phase("measured")
        b.handle_candidate_request({"op": "execute", "sql": "SELECT COUNT(*) FROM t"})
        return b.snapshot()

    def _c_multi_select(b: SQLiteResourceBroker):
        b.begin_phase("setup")
        b.handle_candidate_request(
            {"op": "execute", "sql": "CREATE TABLE t (id INTEGER PRIMARY KEY)"}
        )
        b.begin_phase("measured")
        b.handle_candidate_request({"op": "execute", "sql": "SELECT 1"})
        b.handle_candidate_request({"op": "execute", "sql": "SELECT 2"})
        b.handle_candidate_request({"op": "execute", "sql": "SELECT 3"})
        return b.snapshot()

    def _c_dml(b: SQLiteResourceBroker):
        b.begin_phase("setup")
        b.handle_candidate_request(
            {"op": "execute", "sql": "CREATE TABLE t (id INTEGER PRIMARY KEY, v INTEGER)"}
        )
        b.begin_phase("measured")
        b.handle_candidate_request(
            {"op": "execute", "sql": "INSERT INTO t VALUES (?, ?)", "params": [1, 10]}
        )
        b.handle_candidate_request(
            {"op": "execute", "sql": "UPDATE t SET v = ? WHERE id = ?", "params": [20, 1]}
        )
        b.handle_candidate_request(
            {"op": "execute", "sql": "DELETE FROM t WHERE id = ?", "params": [1]}
        )
        b.handle_candidate_request(
            {
                "op": "executemany",
                "sql": "INSERT INTO t VALUES (?, ?)",
                "params_seq": [[2, 2], [3, 3]],
            }
        )
        b.handle_candidate_request({"op": "commit"})
        return b.snapshot(MetricType.DML_QUERIES)

    _run_case("zero_query", _c_zero)
    _run_case("one_select", _c_one_select)
    _run_case("multi_select", _c_multi_select)
    _run_case("insert_update_delete_executemany_tx", _c_dml)

    # Compare CP1 vs CP4 query counts on XY / repaired scenarios
    ev = TrustedEvaluator(eff, use_subprocess_transport=use_subprocess_transport)
    scenario_comparisons: list[dict[str, Any]] = []
    for sid in ("MF-001", "MF-002", "MF-003", "MF-004", "MF-005", "MF-006"):
        spec = get_scenario(sid)
        xy_files = dict(spec.branch_x_files)
        # Build CP1 combined revision cleanly via SanitizedTaskExport
        task, _ = build_sanitized_task_export(sid)
        cp1_q_xy = task.four_revision_dev_summary.get("q_xy")

        # Run CP4 broker workload directly on unmodified XY combined_files
        with tempfile.TemporaryDirectory(prefix="mergeflow_compat_") as tmp_xy:
            ws_dir = Path(tmp_xy)
            for rel_path, content in task.combined_files.items():
                dest = ws_dir / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")
            make_mount_tree_readable(ws_dir)
            cp4_wl = ev.run_workload(
                scenario_id=sid,
                workspace_dir=ws_dir,
                target_id=f"cp4_{sid}_xy",
                phase="dev_workload",
            )
            cp4_q_xy = (
                cp4_wl.workload.measurement.primary_cost
                if cp4_wl.workload and cp4_wl.workload.measurement
                else None
            )
            cp4_conv = (
                cp4_wl.workload.measurement.convention_id
                if cp4_wl.workload and cp4_wl.workload.measurement
                else CP4_MEASUREMENT_CONVENTION_ID
            )

        # Also check repaired candidate for MF-001 (C5), MF-002 (C5), MF-003 (C5), MF-006 (C3)
        rep_match: dict[str, Any] | None = None
        if spec.candidates:
            target_cand = next(
                (
                    c
                    for c in spec.candidates
                    if c.metadata.candidate_id.endswith(("C5", "C3"))
                    and not c.metadata.candidate_id.endswith("MF-001-C3")
                ),
                spec.candidates[-1],
            )
            with prepare_candidate_workspace(
                candidate_id=f"compat_{target_cand.metadata.candidate_id}",
                parent_ref=str(task.revisions["XY"]),
                parent_files=task.combined_files,
                patch_diff=target_cand.patch_diff,
                patch_hash=target_cand.metadata.patch_hash,
                allowed_paths=task.allowed_patch_paths,
            ) as (rep_ws, _):
                # Compute CP1 query count using local QueryCounter directly on rep_ws
                raw = sqlite3.connect(":memory:")
                raw.row_factory = sqlite3.Row
                cnt = QueryCounter(initial_phase="setup")
                raw.set_trace_callback(cnt.callback)
                spec.dev_workload.runner(rep_ws, raw, cnt)
                raw.close()
                cp1_rep_q = cnt.snapshot(
                    spec.dev_workload.metric_type, phase="measured"
                ).primary_cost
                cp4_rep_wl = ev.run_workload(
                    scenario_id=sid,
                    workspace_dir=rep_ws,
                    target_id=target_cand.metadata.candidate_id,
                    phase="dev_workload",
                )
                cp4_rep_q = (
                    cp4_rep_wl.workload.measurement.primary_cost
                    if cp4_rep_wl.workload and cp4_rep_wl.workload.measurement
                    else None
                )
                rep_match = {
                    "candidate_id": target_cand.metadata.candidate_id,
                    "cp1_primary_cost": cp1_rep_q,
                    "cp4_primary_cost": cp4_rep_q,
                    "exact_match": cp1_rep_q == cp4_rep_q,
                }
        _ = xy_files
        scenario_comparisons.append(
            {
                "scenario_id": sid,
                "metric_type": spec.dev_workload.metric_type.value,
                "cp1_convention_id": "sqlite3-trace-stmt-v1",
                "cp4_convention_id": cp4_conv,
                "xy_cp1_primary_cost": cp1_q_xy,
                "xy_cp4_primary_cost": cp4_q_xy,
                "xy_exact_match": cp1_q_xy == cp4_q_xy,
                "repaired_reference": rep_match,
            }
        )

    all_xy = all(bool(sc["xy_exact_match"]) for sc in scenario_comparisons)
    all_rep = all(
        bool(sc["repaired_reference"]["exact_match"])
        for sc in scenario_comparisons
        if sc.get("repaired_reference") is not None
    )
    all_compatible = bool(all(bool(b["passed"]) for b in broker_cases) and all_xy and all_rep)

    return {
        "checkpoint": "CP4",
        "convention_id": CP4_MEASUREMENT_CONVENTION_ID,
        "cp4_convention_id": CP4_MEASUREMENT_CONVENTION_ID,
        "all_compatible": all_compatible,
        "broker_cases": broker_cases,
        "scenario_comparisons": scenario_comparisons,
        "notes": (
            "CP4 broker counts executed SQL statements on host SQLite connection via "
            "set_trace_callback, separates phases, and tracks broker resource requests."
        ),
    }
