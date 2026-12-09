"""Restricted Docker container backend for untrusted/generated candidate execution."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from mergeflow.errors import ExecutionUnavailableError
from mergeflow.execution.models import (
    ExecutionBackendKind,
    ExecutionPolicy,
    ExecutionStatus,
    IsolationCapabilities,
)
from mergeflow.execution.phase_specs import render_phase_spec_source
from mergeflow.execution.policy import validate_execution_policy
from mergeflow.execution.workspace import make_mount_tree_readable


def _bounded_text(raw: str | bytes | None, max_bytes: int) -> str:
    if raw is None:
        return ""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= max_bytes:
        return text
    return encoded[:max_bytes].decode("utf-8", errors="ignore") + "\n... [output truncated]"


def inspect_execution_capabilities(
    policy: ExecutionPolicy | None = None,
) -> IsolationCapabilities:
    """Safely probe Docker availability, daemon state, and configured runtime image.

    Never starts Docker, never downloads/pulls images, and never modifies OS settings.
    """
    eff = policy or ExecutionPolicy()
    try:
        validate_execution_policy(eff)
        policy_ok = True
        policy_err: str | None = None
    except ExecutionUnavailableError as exc:
        policy_ok = False
        policy_err = str(exc)

    docker_exe = shutil.which("docker")
    app_bundle = Path("/Applications/Docker.app").exists()
    residual = (
        "Evaluates candidate modules inside a restricted container with guarded SQLite "
        "connection proxy + trace canary; valid only within constrained pilot threat model.",
        "Host kernel and Docker VM remain shared container runtime boundaries.",
    )

    if docker_exe is None:
        return IsolationCapabilities(
            backend_kind=ExecutionBackendKind.RESTRICTED_CONTAINER,
            executable_path=None,
            docker_version=None,
            daemon_running=False,
            server_version=None,
            configured_image=eff.container_image,
            image_available=False,
            image_id=None,
            app_bundle_present=app_bundle,
            policy_valid=policy_ok,
            ready_for_live_execution=False,
            blocker_reason=policy_err
            or "docker executable was not found on PATH; unrestricted fallback prohibited.",
            manual_setup_commands=(
                "Install or start Docker Desktop manually before live CP3 runs.",
            ),
            residual_limitations=residual,
        )

    docker_ver: str | None = None
    try:
        v_proc = subprocess.run(
            [docker_exe, "--version"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if v_proc.returncode == 0:
            docker_ver = (v_proc.stdout or "").strip() or None
    except (OSError, subprocess.SubprocessError):
        docker_ver = None

    daemon_running = False
    server_version: str | None = None
    daemon_err: str | None = None
    try:
        info_proc = subprocess.run(
            [docker_exe, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if info_proc.returncode == 0:
            daemon_running = True
            server_version = (info_proc.stdout or "").strip().strip('"') or None
        else:
            daemon_err = (info_proc.stderr or info_proc.stdout).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        daemon_err = str(exc)

    image_available = False
    image_id: str | None = None
    if daemon_running:
        try:
            img_proc = subprocess.run(
                [docker_exe, "image", "inspect", eff.container_image, "--format", "{{.Id}}"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if img_proc.returncode == 0:
                image_available = True
                image_id = (img_proc.stdout or "").strip() or None
            else:
                ls_proc = subprocess.run(
                    [
                        docker_exe,
                        "image",
                        "ls",
                        "--digests",
                        "--no-trunc",
                        "--format",
                        "{{.Repository}}:{{.Tag}}|{{.Repository}}@{{.Digest}}|{{.ID}}",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if ls_proc.returncode == 0:
                    want = eff.container_image.removeprefix("docker.io/library/")
                    for line in ls_proc.stdout.splitlines():
                        parts = line.strip().split("|")
                        if len(parts) == 3 and want in {
                            parts[0],
                            parts[1],
                            parts[2],
                        }:
                            image_available = True
                            image_id = parts[2] or None
                            break
        except (OSError, subprocess.SubprocessError):
            image_available = False

    home_str = str(Path.home())
    if daemon_err and home_str in daemon_err:
        daemon_err = daemon_err.replace(home_str, "~")

    blocker = policy_err
    manual_cmds: list[str] = []
    if not daemon_running:
        blocker = (
            "Docker daemon is not running"
            + (f" ({daemon_err})" if daemon_err else "")
            + "; unrestricted host execution fallback is prohibited."
        )
        manual_cmds.append("open -a Docker  # Wait until Docker Desktop daemon is healthy")
        manual_cmds.append(f"docker pull {eff.container_image}")
    elif not image_available:
        blocker = (
            f"Required container image {eff.container_image!r} is not present locally; "
            "auto-pull is prohibited during CP3."
        )
        manual_cmds.append(f"docker pull {eff.container_image}")

    ready = policy_ok and daemon_running and image_available and blocker is None
    return IsolationCapabilities(
        backend_kind=ExecutionBackendKind.RESTRICTED_CONTAINER,
        executable_path=docker_exe,
        docker_version=docker_ver,
        daemon_running=daemon_running,
        server_version=server_version,
        configured_image=eff.container_image,
        image_available=image_available,
        image_id=image_id,
        app_bundle_present=app_bundle,
        policy_valid=policy_ok,
        ready_for_live_execution=ready,
        blocker_reason=blocker,
        manual_setup_commands=tuple(manual_cmds),
        residual_limitations=residual,
    )


def build_docker_run_command(
    policy: ExecutionPolicy,
    *,
    workspace_dir: Path,
    harness_dir: Path,
    container_name: str | None = None,
) -> list[str]:
    """Construct an isolated ``docker run`` invocation enforcing all policy flags."""
    validate_execution_policy(policy)
    ws_resolved = workspace_dir.resolve()
    hs_resolved = harness_dir.resolve()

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
        f"{hs_resolved}:/eval_harness:ro",
    ]
    if container_name:
        cmd.extend(["--name", container_name])

    safe_env = {
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONHASHSEED": "0",
    }
    for key in policy.allowed_env_vars:
        if key in safe_env:
            cmd.extend(["-e", f"{key}={safe_env[key]}"])

    cmd.extend(
        [
            policy.container_image,
            "python3",
            "/eval_harness/worker.py",
            "/eval_harness/task.json",
        ]
    )
    return cmd


class ContainerExecutionRunner:
    """Executes single-phase evaluation inside an isolated ephemeral container."""

    def __init__(self, policy: ExecutionPolicy | None = None) -> None:
        self._policy = policy or ExecutionPolicy()
        validate_execution_policy(self._policy)

    @property
    def policy(self) -> ExecutionPolicy:
        return self._policy

    def inspect_capabilities(self) -> IsolationCapabilities:
        return inspect_execution_capabilities(self._policy)

    def run_phase(
        self,
        *,
        workspace_dir: Path,
        phase: str,
        scenario_id: str,
        probe_id: str | None = None,
    ) -> tuple[ExecutionStatus, dict[str, Any] | None, str, str, float, str]:
        """Run one isolated container phase, refusing cleanly when runtime is unavailable."""
        caps = self.inspect_capabilities()
        if not caps.ready_for_live_execution:
            raise ExecutionUnavailableError(
                caps.blocker_reason or "Restricted container execution backend unavailable."
            )

        harness_dir = Path(tempfile.mkdtemp(prefix="mergeflow_harness_"))
        worker_src = Path(__file__).with_name("worker.py").read_text(encoding="utf-8")
        container_name = f"mergeflow_cp3_{os.getpid()}_{int(time.time() * 1000)}"
        t0 = time.perf_counter()

        try:
            (harness_dir / "worker.py").write_text(worker_src, encoding="utf-8")
            (harness_dir / "phase_spec.py").write_text(
                render_phase_spec_source(phase),
                encoding="utf-8",
            )
            task_payload: dict[str, Any] = {
                "phase": phase,
                "scenario_id": scenario_id,
                "workspace_dir": "/workspace",
                "harness_dir": "/eval_harness",
                "expect_stdin_nonce": True,
            }
            if probe_id is not None:
                task_payload["probe_id"] = probe_id
            (harness_dir / "task.json").write_text(
                json.dumps(task_payload, ensure_ascii=True),
                encoding="utf-8",
            )
            make_mount_tree_readable(harness_dir)

            result_nonce = secrets.token_hex(16)
            stdin_payload = (
                json.dumps({"result_nonce": result_nonce}, ensure_ascii=True) + "\n"
            ).encode("utf-8")

            cmd = build_docker_run_command(
                self._policy,
                workspace_dir=workspace_dir,
                harness_dir=harness_dir,
                container_name=container_name,
            )
            try:
                proc = subprocess.run(
                    cmd,
                    input=stdin_payload,
                    capture_output=True,
                    timeout=self._policy.timeout_seconds,
                    check=False,
                    env={"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")},
                )
            except subprocess.TimeoutExpired as exc:
                subprocess.run(
                    ["docker", "rm", "-f", container_name],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
                elapsed = round(time.perf_counter() - t0, 4)
                return (
                    ExecutionStatus.TIMEOUT,
                    None,
                    _bounded_text(exc.stdout, self._policy.max_output_bytes),
                    _bounded_text(exc.stderr, self._policy.max_output_bytes),
                    elapsed,
                    f"Container timed out after {self._policy.timeout_seconds}s",
                )

            elapsed = round(time.perf_counter() - t0, 4)
            out_txt = _bounded_text(proc.stdout, self._policy.max_output_bytes).replace(
                result_nonce, "<nonce_redacted>"
            )
            err_txt = _bounded_text(proc.stderr, self._policy.max_output_bytes).replace(
                result_nonce, "<nonce_redacted>"
            )
            if proc.returncode != 0:
                return (
                    ExecutionStatus.INFRASTRUCTURE_ERROR,
                    None,
                    out_txt,
                    err_txt,
                    elapsed,
                    f"Container exited with code {proc.returncode}",
                )

            try:
                raw_out = _bounded_text(proc.stdout, self._policy.max_output_bytes)
                envelope = json.loads(raw_out.strip().splitlines()[-1])
            except (IndexError, json.JSONDecodeError) as exc:
                return (
                    ExecutionStatus.INVALID_EVIDENCE,
                    None,
                    out_txt,
                    err_txt,
                    elapsed,
                    f"Malformed worker JSON output: {exc}",
                )

            env_nonce = envelope.get("result_nonce") if isinstance(envelope, dict) else None
            payload = envelope.get("payload") if isinstance(envelope, dict) else None
            if (
                not isinstance(env_nonce, str)
                or not hmac.compare_digest(env_nonce, result_nonce)
                or not isinstance(payload, dict)
            ):
                return (
                    ExecutionStatus.INVALID_EVIDENCE,
                    None,
                    out_txt,
                    err_txt,
                    elapsed,
                    "Missing or invalid worker result nonce "
                    "(possible stdout forgery or premature exit).",
                )

            return ExecutionStatus.COMPLETED, payload, out_txt, err_txt, elapsed, ""
        finally:
            shutil.rmtree(harness_dir, ignore_errors=True)
