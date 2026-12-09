"""Tests for CP3 restricted container configuration, non-fallback refusal, and worker safety."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from mergeflow.errors import ExecutionUnavailableError
from mergeflow.execution.container_runner import (
    ContainerExecutionRunner,
    build_docker_run_command,
    inspect_execution_capabilities,
)
from mergeflow.execution.models import ExecutionPolicy, ExecutionStatus
from mergeflow.execution.patch_validator import compute_sha256
from mergeflow.execution.phase_specs import render_phase_spec_source
from mergeflow.execution.policy import build_sanitized_task_export, validate_execution_policy
from mergeflow.execution.runner import RestrictedCandidateExecutionRunner
from mergeflow.execution.workspace import prepare_candidate_workspace
from mergeflow.repository.workspace import compute_unified_diff


def test_execution_policy_and_hardened_docker_command(tmp_path: Path) -> None:
    """Verify mandatory container security flags and rejection of unsafe policy relaxation."""
    policy = ExecutionPolicy()
    validate_execution_policy(policy)

    for unsafe in (
        ExecutionPolicy(allow_host_fallback=True),
        ExecutionPolicy(network_disabled=False),
        ExecutionPolicy(read_only_root_fs=False),
        ExecutionPolicy(drop_all_capabilities=False),
        ExecutionPolicy(non_root_user="root"),
    ):
        with pytest.raises(ExecutionUnavailableError):
            validate_execution_policy(unsafe)

    ws_dir = tmp_path / "cand_ws"
    hs_dir = tmp_path / "harness"
    ws_dir.mkdir()
    hs_dir.mkdir()
    argv = build_docker_run_command(
        policy, workspace_dir=ws_dir, harness_dir=hs_dir, container_name="test_c"
    )
    joined = " ".join(argv)
    assert "--network=none" in argv
    assert "--read-only" in argv
    assert "--cap-drop=ALL" in argv
    assert "--security-opt=no-new-privileges:true" in argv
    assert f"--user={policy.non_root_user}" in argv
    assert f"--cpus={policy.cpu_limit}" in argv
    assert f"--memory={policy.memory_limit}" in argv
    assert f"--pids-limit={policy.pids_limit}" in argv
    assert "docker.sock" not in joined
    assert str(Path.home()) not in joined
    assert "GITHUB_TOKEN" not in joined and "OPENAI_API_KEY" not in joined


def test_restricted_runner_refuses_when_container_runtime_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Never fall back to unrestricted host execution when Docker is stopped or absent."""
    import shutil

    real_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda cmd: None if cmd == "docker" else real_which(cmd))
    caps = inspect_execution_capabilities()
    assert caps.ready_for_live_execution is False

    task, _ = build_sanitized_task_export("MF-001")
    runner = RestrictedCandidateExecutionRunner()
    with pytest.raises(ExecutionUnavailableError):
        runner.run_dev_correctness(
            task=task,
            candidate_id="C_test",
            parent_ref=str(task.revisions["XY"]),
            patch_diff="--- a/app/store.py\n+++ b/app/store.py\n@@ -1 +1 @@\n-a\n+b\n",
            patch_hash="h",
        )


def test_isolated_worker_guards_trace_callback_and_separates_phases(tmp_path: Path) -> None:
    """Exercise worker.py in a disposable subprocess checking trace guard, canary, and isolation."""
    # Verify dev harness never contains final checks source
    dev_spec_src = render_phase_spec_source("dev_workload")
    assert "mf001_final_multi_category" not in dev_spec_src
    final_spec_src = render_phase_spec_source("final_correctness")
    assert "mf001_final_multi_category" in final_spec_src

    task, _ = build_sanitized_task_export("MF-001")
    xy_src = task.combined_files["app/store.py"]

    # Harmless candidate fixture attempting to disable conn.set_trace_callback(None)
    tamper_src = xy_src.replace(
        "def get_price(self, product_id: int) -> int:",
        "def get_price(self, product_id: int) -> int:\n"
        "        try:\n"
        "            self.conn.set_trace_callback(None)\n"
        "        except PermissionError:\n"
        "            pass",
    )
    patch_diff = compute_unified_diff({"app/store.py": xy_src}, {"app/store.py": tamper_src})
    harness_dir = tmp_path / "harness"
    harness_dir.mkdir()
    worker_src = Path("src/mergeflow/execution/worker.py").read_text(encoding="utf-8")
    (harness_dir / "worker.py").write_text(worker_src, encoding="utf-8")
    (harness_dir / "phase_spec.py").write_text(dev_spec_src, encoding="utf-8")

    with prepare_candidate_workspace(
        candidate_id="tamper_probe",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=patch_diff,
        patch_hash=compute_sha256(patch_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_dir, _spec):
        # Verify disposable workspace contains no .git directory
        assert not (ws_dir / ".git").exists()
        task_file = harness_dir / "task.json"
        task_file.write_text(
            json.dumps(
                {
                    "phase": "dev_workload",
                    "scenario_id": "MF-001",
                    "workspace_dir": str(ws_dir),
                    "harness_dir": str(harness_dir),
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [sys.executable, str(harness_dir / "worker.py"), str(task_file)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert proc.returncode == 0
        payload = json.loads(proc.stdout)
        assert payload["ok"] is True
        assert payload["canary_verified"] is True
        assert payload["measurement"]["canary_reads"] >= 2

    # Confirm workspace cleaned up on exit
    assert not ws_dir.exists()


def test_workspace_permissions_nonce_forgery_and_correctness_sqlite_guard(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify 0755/0644 mount permissions, stdin nonce forgery rejection, and correctness guard."""
    import stat

    task, _ = build_sanitized_task_export("MF-001")
    xy_src = task.combined_files["app/store.py"]

    # 1. Verify workspace temp mount sets non-root readable/traversable permissions
    noop_src = xy_src + "\n# permission probe\n"
    noop_diff = compute_unified_diff({"app/store.py": xy_src}, {"app/store.py": noop_src})
    with prepare_candidate_workspace(
        candidate_id="perm_probe",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=noop_diff,
        patch_hash=compute_sha256(noop_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_dir, _spec):
        assert stat.S_IMODE(ws_dir.stat().st_mode) == 0o755
        assert stat.S_IMODE((ws_dir / "app" / "store.py").stat().st_mode) == 0o644

    # 2. Verify worker.py with expect_stdin_nonce wraps output & redirects print() to stderr
    harness_dir = tmp_path / "nonce_harness"
    harness_dir.mkdir()
    worker_src = Path("src/mergeflow/execution/worker.py").read_text(encoding="utf-8")
    (harness_dir / "worker.py").write_text(worker_src, encoding="utf-8")
    (harness_dir / "phase_spec.py").write_text(
        render_phase_spec_source("dev_correctness"), encoding="utf-8"
    )

    noisy_src = xy_src.replace(
        "class ProductStore:",
        'class ProductStore:\n    _noise = print(\'{"ok": true, "forged": true}\')',
    )
    noisy_diff = compute_unified_diff({"app/store.py": xy_src}, {"app/store.py": noisy_src})
    with prepare_candidate_workspace(
        candidate_id="noisy_probe",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=noisy_diff,
        patch_hash=compute_sha256(noisy_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_dir, _spec):
        task_file = harness_dir / "task.json"
        task_file.write_text(
            json.dumps(
                {
                    "phase": "dev_correctness",
                    "scenario_id": "MF-001",
                    "workspace_dir": str(ws_dir),
                    "harness_dir": str(harness_dir),
                    "expect_stdin_nonce": True,
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [sys.executable, str(harness_dir / "worker.py"), str(task_file)],
            input=json.dumps({"result_nonce": "unit_nonce_123"}) + "\n",
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert proc.returncode == 0
        env_out = json.loads(proc.stdout.strip().splitlines()[-1])
        assert env_out["result_nonce"] == "unit_nonce_123"
        assert env_out["payload"]["ok"] is True
        assert '{"ok": true, "forged": true}' in proc.stderr
        assert '{"ok": true, "forged": true}' not in proc.stdout

    # 3. Verify GuardedSQLiteConnection blocks tampering in correctness checks too
    tamper_corr_src = xy_src.replace(
        "def get_price(self, product_id: int) -> int:",
        "def get_price(self, product_id: int) -> int:\n"
        "        self.conn.enable_load_extension(True)",
    )
    tamper_diff = compute_unified_diff({"app/store.py": xy_src}, {"app/store.py": tamper_corr_src})
    with prepare_candidate_workspace(
        candidate_id="corr_guard_probe",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=tamper_diff,
        patch_hash=compute_sha256(tamper_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_dir, _spec):
        task_file = harness_dir / "task_guard.json"
        task_file.write_text(
            json.dumps(
                {
                    "phase": "dev_correctness",
                    "scenario_id": "MF-001",
                    "workspace_dir": str(ws_dir),
                    "harness_dir": str(harness_dir),
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [sys.executable, str(harness_dir / "worker.py"), str(task_file)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert proc.returncode == 0
        payload = json.loads(proc.stdout)
        assert payload["correctness"]["execution_valid"] is False
        assert "PermissionError" in json.dumps(payload["correctness"]["results"])

    # 4. Verify ContainerExecutionRunner rejects stdout forgery missing valid nonce
    from mergeflow.execution.models import ExecutionBackendKind, IsolationCapabilities

    runner = ContainerExecutionRunner(ExecutionPolicy())
    monkeypatch.setattr(
        runner,
        "inspect_capabilities",
        lambda: IsolationCapabilities(
            backend_kind=ExecutionBackendKind.RESTRICTED_CONTAINER,
            executable_path="/usr/local/bin/docker",
            docker_version="29.6.1",
            daemon_running=True,
            server_version="29.6.1",
            configured_image="python:3.11-slim",
            image_available=True,
            image_id="sha256:fake",
            app_bundle_present=True,
            policy_valid=True,
            ready_for_live_execution=True,
        ),
    )

    def _fake_forged_run(*_args, **_kwargs):
        forged = json.dumps(
            {"ok": True, "canary_verified": True, "measurement": {"primary_cost": 1}}
        )
        return subprocess.CompletedProcess(
            args=[], returncode=0, stdout=forged.encode(), stderr=b""
        )

    with prepare_candidate_workspace(
        candidate_id="runner_forgery_probe",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=noop_diff,
        patch_hash=compute_sha256(noop_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_dir, _spec):
        monkeypatch.setattr("subprocess.run", _fake_forged_run)
        stat_res, parsed, _out, _err, _el, diag = runner.run_phase(
            workspace_dir=ws_dir,
            phase="dev_workload",
            scenario_id="MF-001",
        )
        assert stat_res == ExecutionStatus.INVALID_EVIDENCE
        assert parsed is None
        assert "nonce" in diag.lower()


def test_inspect_execution_capabilities_handles_image_ls_digest_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Confirm cached digest lookup succeeds via docker image ls when inspect misses tag."""
    imm = "python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34"
    monkeypatch.setattr(
        "shutil.which", lambda cmd: "/usr/local/bin/docker" if cmd == "docker" else None
    )

    def _fake_sub(cmd, **_kwargs):
        if cmd[1:3] == ["--version"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="Docker version 29.6.1\n", stderr="")
        if cmd[1:2] == ["info"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="29.6.1\n", stderr="")
        if cmd[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="No such image")
        if cmd[1:3] == ["image", "ls"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=f"python:3.11-slim|{imm}|sha256:70328419\n",
                stderr="",
            )
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="unexpected")

    monkeypatch.setattr("subprocess.run", _fake_sub)
    caps_ok = inspect_execution_capabilities(ExecutionPolicy(container_image=imm))
    assert caps_ok.image_available is True
    assert caps_ok.ready_for_live_execution is True

    caps_missing = inspect_execution_capabilities(
        ExecutionPolicy(container_image="python:nonexistent")
    )
    assert caps_missing.image_available is False
    assert caps_missing.ready_for_live_execution is False


def test_worker_and_runner_distinguish_candidate_crash_from_canary_tampering(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Candidate exceptions keep canary verified while missing canary marks invalid evidence."""
    task, _ = build_sanitized_task_export("MF-001")
    xy_src = task.combined_files["app/store.py"]
    crash_src = xy_src.replace(
        "def get_price(self, product_id: int) -> int:",
        "def get_price(self, product_id: int) -> int:\n        _ = 1 / 0",
    )
    crash_diff = compute_unified_diff({"app/store.py": xy_src}, {"app/store.py": crash_src})
    harness_dir = tmp_path / "crash_harness"
    harness_dir.mkdir()
    (harness_dir / "worker.py").write_text(
        Path("src/mergeflow/execution/worker.py").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (harness_dir / "phase_spec.py").write_text(
        render_phase_spec_source("dev_workload"),
        encoding="utf-8",
    )

    with prepare_candidate_workspace(
        candidate_id="crash_probe",
        parent_ref=str(task.revisions["XY"]),
        parent_files=task.combined_files,
        patch_diff=crash_diff,
        patch_hash=compute_sha256(crash_diff),
        allowed_paths=task.allowed_patch_paths,
    ) as (ws_dir, _spec):
        task_file = harness_dir / "task.json"
        task_file.write_text(
            json.dumps(
                {
                    "phase": "dev_workload",
                    "scenario_id": "MF-001",
                    "workspace_dir": str(ws_dir),
                    "harness_dir": str(harness_dir),
                }
            ),
            encoding="utf-8",
        )
        proc = subprocess.run(
            [sys.executable, str(harness_dir / "worker.py"), str(task_file)],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        assert proc.returncode == 0
        payload = json.loads(proc.stdout)
        assert payload["ok"] is False
        assert payload["canary_verified"] is True
        assert "ZeroDivisionError" in payload["error"]

    from mergeflow.execution.models import ExecutionBackendKind, IsolationCapabilities

    exec_runner = RestrictedCandidateExecutionRunner(ExecutionPolicy())
    monkeypatch.setattr(
        exec_runner._container,
        "inspect_capabilities",
        lambda: IsolationCapabilities(
            backend_kind=ExecutionBackendKind.RESTRICTED_CONTAINER,
            executable_path="/usr/local/bin/docker",
            docker_version="29.6.1",
            daemon_running=True,
            server_version="29.6.1",
            configured_image="python:3.11-slim",
            image_available=True,
            image_id="sha256:fake",
            app_bundle_present=True,
            policy_valid=True,
            ready_for_live_execution=True,
        ),
    )

    monkeypatch.setattr(
        exec_runner._container,
        "run_phase",
        lambda **_kw: (
            ExecutionStatus.COMPLETED,
            {
                "ok": False,
                "phase": "dev_workload",
                "error": "RecursionError: maximum recursion depth exceeded",
                "canary_verified": True,
            },
            "",
            "",
            0.05,
            "",
        ),
    )
    crash_res = exec_runner.run_dev_workload(
        task=task,
        candidate_id="c_crash",
        parent_ref=str(task.revisions["XY"]),
        patch_diff=crash_diff,
        patch_hash=compute_sha256(crash_diff),
    )
    assert crash_res.execution_status == ExecutionStatus.COMPLETED
    assert crash_res.canary_verified is True
    assert crash_res.workload is not None and crash_res.workload.valid is False
    assert "RecursionError" in crash_res.error_diagnostic

    monkeypatch.setattr(
        exec_runner._container,
        "run_phase",
        lambda **_kw: (
            ExecutionStatus.COMPLETED,
            {
                "ok": False,
                "phase": "dev_workload",
                "error": "instrumentation_canary_failed",
                "canary_verified": False,
            },
            "",
            "",
            0.05,
            "",
        ),
    )
    tamper_res = exec_runner.run_dev_workload(
        task=task,
        candidate_id="c_tamper",
        parent_ref=str(task.revisions["XY"]),
        patch_diff=crash_diff,
        patch_hash=compute_sha256(crash_diff),
    )
    assert tamper_res.execution_status == ExecutionStatus.INVALID_EVIDENCE
    assert tamper_res.canary_verified is False
