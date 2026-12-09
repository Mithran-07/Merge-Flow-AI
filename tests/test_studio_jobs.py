"""Job manager lifecycle tests: concurrency cap, cancellation, timeouts, and restart recovery."""

from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi.testclient import TestClient

from mergeflow.studio.app import create_studio_app
from mergeflow.studio.config import StudioConfig
from mergeflow.studio.database import StudioDatabase
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import JobState


def _csrf_headers(client: TestClient) -> dict[str, str]:
    r = client.get("/api/v1/session")
    assert r.status_code == 200
    return {"X-MergeFlow-Token": r.json()["csrf_token"]}


def test_controlled_job_cancellation_and_partial_events(tmp_path: Path) -> None:
    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allow_test_client_host=True,
        enable_startup_ingestion=False,
    )
    with TestClient(create_studio_app(cfg)) as client:
        hdrs = _csrf_headers(client)
        res = client.post(
            "/api/v1/jobs/controlled-test",
            json={"duration_seconds": 20.0, "label": "cancel-probe"},
            headers=hdrs,
        )
        assert res.status_code == 202
        job = res.json()
        job_id = job["job_id"]

        # Wait until worker reports RUNNING and emits at least 1 event
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            cur = client.get(f"/api/v1/jobs/{job_id}").json()
            if cur["status"] == "RUNNING":
                break
            time.sleep(0.1)
        assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "RUNNING"
        pid = client.get(f"/api/v1/jobs/{job_id}").json()["worker_pid"]

        cancel_res = client.post(f"/api/v1/jobs/{job_id}/cancel", headers=hdrs)
        assert cancel_res.status_code == 200

        deadline = time.monotonic() + 8.0
        final_status = ""
        while time.monotonic() < deadline:
            cur = client.get(f"/api/v1/jobs/{job_id}").json()
            final_status = cur["status"]
            if final_status in {"CANCELLED", "COMPLETED", "FAILED"}:
                break
            time.sleep(0.1)
        assert final_status == "CANCELLED"

        # Worker process must be dead and partial events preserved
        if pid:
            alive = True
            try:
                os.kill(pid, 0)
            except OSError:
                alive = False
            assert not alive

        hist = client.get(f"/api/v1/jobs/{job_id}/events/history").json()
        assert any(e["event_type"] == "RUN_CANCELLED" for e in hist["events"])


def test_job_concurrency_cap_and_startup_recovery(tmp_path: Path) -> None:
    data_dir = tmp_path / "studio_data"
    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=data_dir,
        max_concurrent_heavy_jobs=1,
        allow_test_client_host=True,
        enable_startup_ingestion=False,
    )
    # Seed an orphaned active job prior to startup
    db = StudioPersistence(StudioDatabase(data_dir / "studio.db"))
    db.initialize()
    db.create_job(
        {
            "job_id": "job-orphan-001",
            "job_type": "agent_run",
            "target_id": "MF-001_orphan",
            "status": JobState.RUNNING.value,
            "provenance": "MOCK_TEST_RUN",
            "config": {"run_id": "MF-001_orphan"},
            "timeout_seconds": 60.0,
        }
    )

    with TestClient(create_studio_app(cfg)) as client:
        orphan = client.get("/api/v1/jobs/job-orphan-001").json()
        assert orphan["status"] == "INTERRUPTED"

        # Seed active heavy job while running to verify 409 capacity enforcement
        hdrs = _csrf_headers(client)
        app = client.app  # type: ignore[attr-defined]
        studio = app.state.studio
        studio.persistence.create_job(
            {
                "job_id": "job-busy-001",
                "job_type": "agent_run",
                "target_id": "MF-001_busy",
                "status": JobState.RUNNING.value,
                "provenance": "MOCK_TEST_RUN",
                "config": {},
                "timeout_seconds": 60.0,
            }
        )
        blocked = client.post(
            "/api/v1/agent-runs",
            json={
                "task_id": "MF-001",
                "provider_name": "mock",
                "model_id": "mock-deterministic-v1",
                "strategy_name": "graph-joint",
            },
            headers=hdrs,
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "JOB_CAPACITY_EXCEEDED"

        # Clean up busy stub before shutdown
        studio.persistence.update_job_state("job-busy-001", status=JobState.COMPLETED)


def test_job_watchdog_timeout_enforcement(tmp_path: Path) -> None:
    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        default_job_timeout_seconds=1.5,
        allow_test_client_host=True,
        enable_startup_ingestion=False,
    )
    with TestClient(create_studio_app(cfg)) as client:
        hdrs = _csrf_headers(client)
        app = client.app  # type: ignore[attr-defined]
        job = app.state.studio.job_manager.submit_job(
            job_type="controlled_test_job",
            target_id="timeout-probe",
            provenance="MOCK_TEST_RUN",
            timeout_seconds=1.0,
            spec={"duration_seconds": 30.0, "label": "timeout-probe"},
        )
        jid = job["job_id"]
        deadline = time.monotonic() + 8.0
        final_status = ""
        while time.monotonic() < deadline:
            cur = client.get(f"/api/v1/jobs/{jid}").json()
            final_status = cur["status"]
            if final_status in {"TIMED_OUT", "COMPLETED", "FAILED"}:
                break
            time.sleep(0.2)
        assert final_status == "TIMED_OUT"
        _ = hdrs
