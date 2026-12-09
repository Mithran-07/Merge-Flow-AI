"""Bounded local job controller with subprocess isolation, cancellation, timeouts, and recovery."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from typing import Any

from mergeflow.studio.config import StudioConfig
from mergeflow.studio.errors import StudioError
from mergeflow.studio.persistence import (
    ACTIVE_JOB_STATES,
    TERMINAL_JOB_STATES,
    StudioPersistence,
    utc_now_iso,
)
from mergeflow.studio.schemas import JobState


class StudioJobManager:
    """Manages local Studio worker subprocesses with strict concurrency caps and clean teardown."""

    def __init__(self, *, config: StudioConfig, persistence: StudioPersistence) -> None:
        self._cfg = config
        self._db = persistence
        self._lock = threading.Lock()
        self._procs: dict[str, subprocess.Popen[str]] = {}
        self._accepting = True
        self._stop_watchdog = threading.Event()
        self._watchdog_thread: threading.Thread | None = None

    def start(self) -> None:
        self.recover_interrupted_jobs()
        self._accepting = True
        self._stop_watchdog.clear()
        if self._watchdog_thread is None or not self._watchdog_thread.is_alive():
            self._watchdog_thread = threading.Thread(
                target=self._watchdog_loop,
                name="mergeflow-studio-job-watchdog",
                daemon=True,
            )
            self._watchdog_thread.start()

    def shutdown(self) -> None:
        self._accepting = False
        self._stop_watchdog.set()
        for job in self._db.list_active_jobs():
            self.cancel_job(job["job_id"], reason="Server shutdown")
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            with self._lock:
                alive = [p for p in self._procs.values() if p.poll() is None]
            if not alive:
                break
            time.sleep(0.1)
        with self._lock:
            for jid, proc in list(self._procs.items()):
                if proc.poll() is None:
                    self._terminate_process_group(proc.pid, force=True)
                    self._cleanup_owned_containers(jid)
                    self._db.update_job_state(
                        jid,
                        status=JobState.INTERRUPTED,
                        finished_utc=utc_now_iso(),
                        error_code="SERVER_SHUTDOWN",
                        error_message="Job interrupted during Studio server shutdown.",
                    )
            self._procs.clear()

    def recover_interrupted_jobs(self) -> list[str]:
        recovered: list[str] = []
        for job in self._db.list_active_jobs():
            jid = job["job_id"]
            pid = job.get("worker_pid")
            if isinstance(pid, int) and pid > 0 and self._pid_alive(pid):
                self._terminate_process_group(pid, force=False)
                time.sleep(0.2)
                if self._pid_alive(pid):
                    self._terminate_process_group(pid, force=True)
            self._cleanup_owned_containers(jid)
            self._db.update_job_state(
                jid,
                status=JobState.INTERRUPTED,
                finished_utc=utc_now_iso(),
                error_code="SERVER_RESTART_RECOVERY",
                error_message=(
                    "Active job detected after Studio restart and marked INTERRUPTED "
                    "(never auto-restarted)."
                ),
            )
            run_rec = self._db.get_agent_run(str(job.get("target_id", "")))
            if run_rec is not None and run_rec["outcome"] == "IN_PROGRESS":
                self._db.upsert_agent_run(
                    {
                        **run_rec,
                        "final_state": "ESCALATED",
                        "outcome": "INCONCLUSIVE",
                        "termination_reason": "interrupted_by_restart",
                    }
                )
            recovered.append(jid)
        return recovered

    def submit_job(
        self,
        *,
        job_type: str,
        target_id: str,
        provenance: str,
        spec: dict[str, Any],
        timeout_seconds: float | None = None,
    ) -> dict[str, Any]:
        if not self._accepting:
            raise StudioError(
                code="SHUTTING_DOWN",
                message="MergeFlow Studio is shutting down and not accepting new jobs.",
                status_code=503,
            )
        if job_type in {"agent_run", "benchmark_campaign"}:
            active_heavy = self._db.count_active_heavy_jobs()
            if active_heavy >= self._cfg.max_concurrent_heavy_jobs:
                raise StudioError(
                    code="JOB_CAPACITY_EXCEEDED",
                    message=(
                        f"Concurrency cap reached "
                        f"({active_heavy}/{self._cfg.max_concurrent_heavy_jobs} heavy job active). "
                        "Wait for completion or cancel the active job."
                    ),
                    status_code=409,
                )

        job_id = f"job-{uuid.uuid4().hex[:10]}"
        jobs_dir = self._cfg.resolved_data_dir() / "jobs" / job_id
        jobs_dir.mkdir(parents=True, exist_ok=True)
        cancel_sentinel = jobs_dir / "cancel.sentinel"
        spec_file = jobs_dir / "spec.json"
        stdout_log = jobs_dir / "worker.stdout.log"
        stderr_log = jobs_dir / "worker.stderr.log"
        eff_timeout = float(
            timeout_seconds
            if timeout_seconds is not None
            else self._cfg.default_job_timeout_seconds
        )

        full_spec = {
            **spec,
            "job_id": job_id,
            "job_type": job_type,
            "target_id": target_id,
            "workspace_root": str(self._cfg.resolved_workspace_root()),
            "db_path": str(self._cfg.resolved_db_path()),
            "cancel_sentinel": str(cancel_sentinel),
        }
        spec_file.write_text(json.dumps(full_spec, indent=2) + "\n", encoding="utf-8")

        self._db.create_job(
            {
                "job_id": job_id,
                "job_type": job_type,
                "target_id": target_id,
                "status": JobState.STARTING.value,
                "provenance": provenance,
                "config": spec,
                "timeout_seconds": eff_timeout,
            }
        )

        env = dict(os.environ)
        env["MERGEFLOW_STUDIO_JOB_ID"] = job_id
        env["PYTHONUNBUFFERED"] = "1"
        cmd = [sys.executable, "-m", "mergeflow.studio.worker", "--spec", str(spec_file)]

        out_fh = stdout_log.open("w", encoding="utf-8")
        err_fh = stderr_log.open("w", encoding="utf-8")
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self._cfg.resolved_workspace_root()),
                env=env,
                stdout=out_fh,
                stderr=err_fh,
                text=True,
                shell=False,
                start_new_session=True,
            )
        finally:
            out_fh.close()
            err_fh.close()

        with self._lock:
            self._procs[job_id] = proc
        self._db.update_job_state(job_id, status=JobState.STARTING, worker_pid=proc.pid)
        return self._db.get_job(job_id) or {"job_id": job_id, "status": JobState.STARTING.value}

    def cancel_job(self, job_id: str, *, reason: str = "Cancelled by user") -> dict[str, Any]:
        job = self._db.get_job(job_id)
        if job is None:
            raise StudioError(
                code="JOB_NOT_FOUND", message=f"Unknown job: {job_id}", status_code=404
            )
        if job["status"] in TERMINAL_JOB_STATES:
            return job

        self._db.update_job_state(
            job_id,
            status=JobState.CANCELLING,
            cancel_requested=True,
            error_message=reason,
        )
        cancel_sentinel = self._cfg.resolved_data_dir() / "jobs" / job_id / "cancel.sentinel"
        cancel_sentinel.parent.mkdir(parents=True, exist_ok=True)
        cancel_sentinel.write_text("cancel\n", encoding="utf-8")

        def _stop_worker() -> None:
            pid = job.get("worker_pid")
            with self._lock:
                proc = self._procs.get(job_id)
            if proc is not None and pid is None:
                pid = proc.pid

            # Give cooperative cancellation up to 1.5s to emit RUN_CANCELLED and exit cleanly
            deadline = time.monotonic() + 1.5
            while time.monotonic() < deadline:
                if proc is not None and proc.poll() is not None:
                    break
                cur = self._db.get_job(job_id)
                if cur and cur["status"] in TERMINAL_JOB_STATES and proc is None:
                    self._cleanup_owned_containers(job_id)
                    return
                time.sleep(0.03)

            if proc is not None:
                if (
                    proc.poll() is None
                    and isinstance(pid, int)
                    and pid > 0
                    and self._pid_alive(pid)
                ):
                    self._terminate_process_group(pid, force=False)
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        proc.wait(timeout=0.5)
                if (
                    proc.poll() is None
                    and isinstance(pid, int)
                    and pid > 0
                    and self._pid_alive(pid)
                ):
                    self._terminate_process_group(pid, force=True)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=1.5)
                with self._lock:
                    self._procs.pop(job_id, None)
            elif isinstance(pid, int) and pid > 0 and self._pid_alive(pid):
                self._terminate_process_group(pid, force=False)
                time.sleep(0.3)
                if self._pid_alive(pid):
                    self._terminate_process_group(pid, force=True)

            self._cleanup_owned_containers(job_id)
            cur = self._db.get_job(job_id)
            if cur and cur["status"] not in TERMINAL_JOB_STATES:
                self._db.update_job_state(
                    job_id,
                    status=JobState.CANCELLED,
                    finished_utc=utc_now_iso(),
                    error_code="CANCELLED_BY_USER",
                    error_message=reason,
                )
            run_id = str(job.get("config", {}).get("run_id") or job.get("target_id", ""))
            run_rec = self._db.get_agent_run(run_id)
            if run_rec is not None and run_rec["outcome"] == "IN_PROGRESS":
                self._db.upsert_agent_run(
                    {
                        **run_rec,
                        "final_state": "ESCALATED",
                        "outcome": "CANCELLED",
                        "termination_reason": "cancelled_by_user",
                        "verified_for_scope": False,
                    }
                )

        threading.Thread(
            target=_stop_worker,
            name=f"cancel-{job_id}",
            daemon=True,
        ).start()
        return self._db.get_job(job_id) or job

    def _watchdog_loop(self) -> None:
        while not self._stop_watchdog.is_set():
            try:
                now = time.monotonic()
                with self._lock:
                    tracked = list(self._procs.items())
                for jid, proc in tracked:
                    rc = proc.poll()
                    job = self._db.get_job(jid)
                    if rc is not None:
                        with contextlib.suppress(subprocess.SubprocessError, OSError):
                            proc.wait(timeout=0.5)
                        with self._lock:
                            self._procs.pop(jid, None)
                        self._cleanup_owned_containers(jid)
                        if job and job["status"] not in TERMINAL_JOB_STATES:
                            status = (
                                JobState.CANCELLED
                                if job.get("cancel_requested")
                                else (JobState.COMPLETED if rc == 0 else JobState.FAILED)
                            )
                            self._db.update_job_state(
                                jid,
                                status=status,
                                finished_utc=utc_now_iso(),
                                error_code=None if status == JobState.COMPLETED else f"EXIT_{rc}",
                            )
                        continue

                    if job and job["status"] in ACTIVE_JOB_STATES:
                        # Timeout check from created/started age
                        started_str = job.get("started_utc") or job["created_utc"]
                        age = self._seconds_since_iso(started_str)
                        if age > float(job.get("timeout_seconds", 450.0)) + 2.0:
                            self._terminate_process_group(proc.pid, force=True)
                            self._cleanup_owned_containers(jid)
                            self._db.update_job_state(
                                jid,
                                status=JobState.TIMED_OUT,
                                finished_utc=utc_now_iso(),
                                error_code="JOB_TIMEOUT",
                                error_message="Job exceeded wall-clock timeout deadline.",
                            )
                            with self._lock:
                                self._procs.pop(jid, None)
                _ = now
            except Exception:
                pass
            self._stop_watchdog.wait(0.4)

    @staticmethod
    def _seconds_since_iso(ts_str: str) -> float:
        from datetime import UTC, datetime

        try:
            dt = datetime.strptime(ts_str, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
            return max(0.0, (datetime.now(UTC) - dt).total_seconds())
        except ValueError:
            return 0.0

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    @staticmethod
    def _terminate_process_group(pid: int, *, force: bool) -> None:
        sig = signal.SIGKILL if force else signal.SIGTERM
        try:
            pgid = os.getpgid(pid)
            os.killpg(pgid, sig)
        except OSError:
            with contextlib.suppress(OSError):
                os.kill(pid, sig)

    @staticmethod
    def _cleanup_owned_containers(job_id: str) -> None:
        """Remove ONLY Docker containers carrying ``mergeflow_studio_job_id=<job_id>``."""
        try:
            listed = subprocess.run(
                [
                    "docker",
                    "ps",
                    "-aq",
                    "--filter",
                    f"label=mergeflow_studio_job_id={job_id}",
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            ids = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
            if ids:
                subprocess.run(
                    ["docker", "rm", "-f", *ids],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
        except (OSError, subprocess.SubprocessError):
            pass
