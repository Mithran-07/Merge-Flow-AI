"""SSE live event streaming, Last-Event-ID replay, and deduplication tests."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from mergeflow.studio.app import create_studio_app
from mergeflow.studio.config import StudioConfig


def test_sse_stream_replay_and_last_event_id_dedup(tmp_path: Path) -> None:
    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allow_test_client_host=True,
        enable_startup_ingestion=False,
    )
    with TestClient(create_studio_app(cfg)) as client:
        sess = client.get("/api/v1/session")
        assert sess.status_code == 200
        studio = client.app.state.studio  # type: ignore[attr-defined]

        # Seed a completed agent run with 3 ordered events
        studio.persistence.upsert_agent_run(
            {
                "run_id": "MF-001_sse_test",
                "scenario_id": "MF-001",
                "strategy_name": "graph-joint",
                "provider_name": "mock",
                "model_id": "mock-v1",
                "provenance": "MOCK_TEST_RUN",
                "checkpoint": "CP6",
                "final_state": "BUDGET_EXHAUSTED",
                "outcome": "BUDGET_EXHAUSTED",
                "run_dir": "tmp/sse_test",
                "summary": {},
            }
        )
        for seq in (1, 2, 3):
            studio.event_bus.publish(
                {
                    "run_id": "MF-001_sse_test",
                    "event_id": f"EVT-{seq:04d}",
                    "sequence_number": seq,
                    "event_type": "DIAGNOSTIC_EXECUTED" if seq < 3 else "RUN_COMPLETED",
                    "state": "INVESTIGATING" if seq < 3 else "BUDGET_EXHAUSTED",
                    "timestamp_utc": "2026-12-03T12:00:00Z",
                    "artifact_refs": [],
                    "payload": {"seq": seq},
                }
            )
        # Duplicate sequence number 2 must be suppressed idempotently
        inserted_dup = studio.persistence.append_run_event(
            {
                "run_id": "MF-001_sse_test",
                "event_id": "EVT-0002-DUP",
                "sequence_number": 2,
                "event_type": "DIAGNOSTIC_EXECUTED",
                "state": "INVESTIGATING",
                "timestamp_utc": "2026-12-03T12:00:00Z",
                "artifact_refs": [],
                "payload": {"seq": 999},
            }
        )
        assert inserted_dup is False

        # Full replay from sequence 0
        with client.stream("GET", "/api/v1/agent-runs/MF-001_sse_test/events") as resp:
            assert resp.status_code == 200
            assert "text/event-stream" in resp.headers["content-type"]
            body = "".join(resp.iter_text())
        ids = [line for line in body.splitlines() if line.startswith("id: ")]
        assert ids == ["id: 1", "id: 2", "id: 3"]

        # Reconnection with Last-Event-ID: 1 resumes strictly at event 2 & 3
        with client.stream(
            "GET",
            "/api/v1/agent-runs/MF-001_sse_test/events",
            headers={"Last-Event-ID": "1"},
        ) as resp2:
            assert resp2.status_code == 200
            body2 = "".join(resp2.iter_text())
        ids2 = [line for line in body2.splitlines() if line.startswith("id: ")]
        assert ids2 == ["id: 2", "id: 3"]
        data_lines = [line[6:] for line in body2.splitlines() if line.startswith("data: ")]
        assert json.loads(data_lines[0])["payload"]["seq"] == 2
