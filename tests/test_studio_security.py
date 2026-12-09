"""Security boundary tests: Host, Origin, CSRF, traversal, symlinks, and runtime gates."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mergeflow.studio.app import create_studio_app
from mergeflow.studio.config import StudioConfig


def _csrf_headers(client: TestClient) -> dict[str, str]:
    r = client.get("/api/v1/session")
    assert r.status_code == 200
    return {"X-MergeFlow-Token": r.json()["csrf_token"]}


def test_host_origin_csrf_and_path_traversal_protections(tmp_path: Path) -> None:
    allowed_root = tmp_path / "allowed"
    allowed_root.mkdir()
    outside_repo = tmp_path / "outside_secret_repo"
    outside_repo.mkdir()
    subprocess.run(["git", "init", str(outside_repo)], check=True, capture_output=True)

    # Create symlink inside allowed_root pointing outside!
    symlink_escape = allowed_root / "escape_link"
    symlink_escape.symlink_to(outside_repo)

    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allowed_repository_roots=(allowed_root,),
        allow_test_client_host=True,
        enable_startup_ingestion=True,
    )
    with TestClient(create_studio_app(cfg)) as client:
        # 1. Invalid Host header blocked
        bad_host = client.get("/api/v1/health", headers={"Host": "evil.example.com"})
        assert bad_host.status_code == 403
        assert bad_host.json()["error"]["code"] == "INVALID_HOST_HEADER"

        # 2. Mutating POST without session/CSRF token blocked
        no_csrf = client.patch("/api/v1/settings", json={"theme": "light"})
        assert no_csrf.status_code == 403

        # 3. Cross-site Origin blocked on state-changing request
        hdrs = _csrf_headers(client)
        bad_origin = client.patch(
            "/api/v1/settings",
            json={"theme": "light"},
            headers={**hdrs, "Origin": "https://attacker.example"},
        )
        assert bad_origin.status_code == 403
        assert bad_origin.json()["error"]["code"] == "INVALID_ORIGIN"

        # 4. Path outside allowed root rejected
        out_res = client.post(
            "/api/v1/repositories",
            json={"name": "Outside", "local_path": str(outside_repo)},
            headers=hdrs,
        )
        assert out_res.status_code == 403

        # 5. Traversal ('..') and symlink escape rejected
        trav = client.post(
            "/api/v1/repositories",
            json={
                "name": "Traversal",
                "local_path": str(allowed_root / ".." / "outside_secret_repo"),
            },
            headers=hdrs,
        )
        assert trav.status_code == 400

        sym = client.post(
            "/api/v1/repositories",
            json={"name": "SymlinkEscape", "local_path": str(symlink_escape)},
            headers=hdrs,
        )
        assert sym.status_code == 403

        # 6. Source path traversal / secret read rejected
        sec_src = client.get("/api/v1/analyses/cp2-MF-001/source?path=../.env")
        assert sec_src.status_code == 400

        # 7. Protected spec exposure rejected in artifacts and task inspection
        task10 = client.get("/api/v1/benchmarks/tasks/MF-010").json()
        assert "protected_final_assertions" not in task10["task"]
        assert "reference_candidates" not in task10["task"]

        # 8. MF-018 unsupported textual conflict refuses agent launch
        mf18 = client.post(
            "/api/v1/agent-runs",
            json={
                "task_id": "MF-018",
                "provider_name": "mock",
                "model_id": "mock-v1",
                "strategy_name": "graph-joint",
            },
            headers=hdrs,
        )
        assert mf18.status_code == 400
        assert mf18.json()["error"]["code"] == "UNSUPPORTED_SCENARIO"


def test_local_repo_live_repair_and_simulated_unavailable_blocked(tmp_path: Path) -> None:
    allowed_root = tmp_path / "allowed"
    repo_dir = allowed_root / "local_proj"
    repo_dir.mkdir(parents=True)
    subprocess.run(["git", "init", str(repo_dir)], check=True, capture_output=True)

    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allowed_repository_roots=(allowed_root,),
        allow_test_client_host=True,
        enable_startup_ingestion=True,
        simulate_unavailable_runtime=True,
    )
    with TestClient(create_studio_app(cfg)) as client:
        hdrs = _csrf_headers(client)
        readiness = client.get("/api/v1/readiness").json()
        assert readiness["ready_for_live_execution"] is False
        assert readiness["docker_ready"] is False
        assert readiness["ollama_ready"] is False

        # Live Ollama run blocked with 503 EXECUTION_UNAVAILABLE
        live_blocked = client.post(
            "/api/v1/agent-runs",
            json={
                "task_id": "MF-001",
                "provider_name": "ollama",
                "model_id": "qwen2.5-coder:7b",
                "strategy_name": "graph-joint",
            },
            headers=hdrs,
        )
        assert live_blocked.status_code == 503
        assert live_blocked.json()["error"]["code"] == "EXECUTION_UNAVAILABLE"

        # Arbitrary local repo blocked from launching agent repairs
        reg = client.post(
            "/api/v1/repositories",
            json={"name": "LocalOnly", "local_path": str(repo_dir)},
            headers=hdrs,
        ).json()
        local_blocked = client.post(
            "/api/v1/agent-runs",
            json={
                "task_id": "MF-001",
                "repository_id": reg["repository_id"],
                "provider_name": "mock",
                "model_id": "mock-v1",
                "strategy_name": "graph-joint",
            },
            headers=hdrs,
        )
        assert local_blocked.status_code == 400
        assert local_blocked.json()["error"]["code"] == "UNSUPPORTED_REPOSITORY_MODE"


def test_session_ttl_configuration_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    """StudioConfig validates positive TTL and reads MERGEFLOW_STUDIO_SESSION_TTL_SECONDS."""
    default_cfg = StudioConfig(workspace_root=Path(".").resolve())
    assert default_cfg.session_ttl_seconds == 28800.0

    monkeypatch.setenv("MERGEFLOW_STUDIO_SESSION_TTL_SECONDS", "120")
    env_cfg = StudioConfig.from_env(workspace_root=Path(".").resolve())
    assert env_cfg.session_ttl_seconds == 120.0

    bad_cfg = StudioConfig(workspace_root=Path(".").resolve(), session_ttl_seconds=0.0)
    with pytest.raises(ValueError, match="session_ttl_seconds must be positive"):
        bad_cfg.validate()


def test_session_expiration_renewal_sse_reconnect_and_job_preservation(tmp_path: Path) -> None:
    """Expired sessions are pruned and rejected on mutations and SSE while jobs survive renewal."""
    clock_now = [100.0]

    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allow_test_client_host=True,
        enable_startup_ingestion=False,
        session_ttl_seconds=60.0,
    )
    with TestClient(create_studio_app(cfg)) as client:
        studio = client.app.state.studio  # type: ignore[attr-defined]
        studio.sessions.clock = lambda: clock_now[0]

        # 1. Initial handshake sets bounded Max-Age=60 cookie and stores session
        sess1 = client.get("/api/v1/session")
        assert sess1.status_code == 200
        csrf1 = sess1.json()["csrf_token"]
        sid1 = client.cookies.get("mf_studio_session")
        assert sid1 in studio.sessions.sessions
        cookie_hdrs = [
            hdr for hdr in sess1.headers.get_list("set-cookie") if "mf_studio_session=" in hdr
        ]
        assert cookie_hdrs and "Max-Age=60" in cookie_hdrs[0]

        # 2. Seed run events and launch a controlled background job before expiry
        studio.persistence.upsert_agent_run(
            {
                "run_id": "MF-001_ttl_sse",
                "scenario_id": "MF-001",
                "strategy_name": "graph-joint",
                "provider_name": "mock",
                "model_id": "mock-v1",
                "provenance": "MOCK_TEST_RUN",
                "checkpoint": "FINAL-CORRECTIONS",
                "final_state": "BUDGET_EXHAUSTED",
                "outcome": "BUDGET_EXHAUSTED",
                "run_dir": "tmp/ttl_sse",
                "summary": {},
            }
        )
        for seq in (1, 2):
            studio.event_bus.publish(
                {
                    "run_id": "MF-001_ttl_sse",
                    "event_id": f"TTL-EVT-{seq}",
                    "sequence_number": seq,
                    "event_type": "DIAGNOSTIC_EXECUTED" if seq == 1 else "RUN_COMPLETED",
                    "state": "INVESTIGATING" if seq == 1 else "BUDGET_EXHAUSTED",
                    "timestamp_utc": "2026-12-08T12:00:00Z",
                    "artifact_refs": [],
                    "payload": {"seq": seq},
                }
            )

        job_resp = client.post(
            "/api/v1/jobs/controlled-test",
            json={"duration_seconds": 0.5, "label": "session-expiry-check"},
            headers={"X-MergeFlow-Token": csrf1},
        )
        assert job_resp.status_code == 202
        job_id = job_resp.json()["job_id"]

        # Reusing session before expiry preserves sid1/csrf1
        clock_now[0] = 130.0
        sess_reuse = client.get("/api/v1/session")
        assert sess_reuse.status_code == 200
        assert sess_reuse.json()["csrf_token"] == csrf1

        # 3. Advance clock past TTL -> mutations and SSE streams reject stale session and prune it
        clock_now[0] = 161.0
        expired_patch = client.patch(
            "/api/v1/settings",
            json={"theme": "light"},
            headers={"X-MergeFlow-Token": csrf1},
        )
        assert expired_patch.status_code == 403
        assert sid1 not in studio.sessions.sessions

        with client.stream("GET", "/api/v1/agent-runs/MF-001_ttl_sse/events") as expired_sse:
            assert expired_sse.status_code == 403

        # 4. Calling GET /api/v1/session mints a fresh rotated session for mutations & SSE
        sess2 = client.get("/api/v1/session")
        assert sess2.status_code == 200
        csrf2 = sess2.json()["csrf_token"]
        sid2 = client.cookies.get("mf_studio_session")
        assert sid2 != sid1
        assert csrf2 != csrf1

        renewed_patch = client.patch(
            "/api/v1/settings",
            json={"theme": "light"},
            headers={"X-MergeFlow-Token": csrf2},
        )
        assert renewed_patch.status_code == 200

        with client.stream(
            "GET",
            "/api/v1/agent-runs/MF-001_ttl_sse/events",
            headers={"Last-Event-ID": "1"},
        ) as renewed_sse:
            assert renewed_sse.status_code == 200
            stream_body = "".join(renewed_sse.iter_text())
        assert "id: 2" in stream_body

        # 5. Active background job was never cancelled or lost by session expiration/renewal
        job_state = client.get(f"/api/v1/jobs/{job_id}")
        assert job_state.status_code == 200
        assert job_state.json()["status"] not in {"CANCELLED", "INTERRUPTED"}
