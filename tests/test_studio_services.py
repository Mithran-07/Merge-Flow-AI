"""Integration tests verifying Studio application services reuse MergeFlow-Core directly."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from fastapi.testclient import TestClient

from mergeflow.studio.app import create_studio_app
from mergeflow.studio.config import StudioConfig


def _csrf_headers(client: TestClient) -> dict[str, str]:
    r = client.get("/api/v1/session")
    assert r.status_code == 200
    return {"X-MergeFlow-Token": r.json()["csrf_token"]}


def test_real_cp2_analysis_graph_interactions_and_source(tmp_path: Path) -> None:
    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allow_test_client_host=True,
        enable_startup_ingestion=True,
    )
    with TestClient(create_studio_app(cfg)) as client:
        hdrs = _csrf_headers(client)
        refs = client.get("/api/v1/repositories/bench:MF-001/refs").json()
        assert refs["merge_clean"] is True
        assert "XY" in refs["revisions"]

        launch = client.post(
            "/api/v1/repositories/bench:MF-001/analyses",
            json={"base_ref": "base", "branch_x_ref": "branch_x", "branch_y_ref": "branch_y"},
            headers=hdrs,
        )
        assert launch.status_code == 202
        data = launch.json()
        analysis_id = data["analysis_id"]
        job_id = data["job_id"]

        # Wait for real ChangeIntelligenceEngine worker subprocess to finish
        deadline = time.monotonic() + 20.0
        status = ""
        while time.monotonic() < deadline:
            j = client.get(f"/api/v1/jobs/{job_id}").json()
            status = j["status"]
            if status in {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}:
                break
            time.sleep(0.15)
        assert status == "COMPLETED"

        graph = client.get(f"/api/v1/analyses/{analysis_id}/graph").json()
        assert len(graph["nodes"]) >= 10
        assert any(n["node_type"] == "CACHE_RESOURCE" for n in graph["nodes"])

        interactions = client.get(f"/api/v1/analyses/{analysis_id}/interactions").json()
        assert "heuristic" in interactions["priority_label"]
        assert len(interactions["interactions"]) >= 1

        src = client.get(f"/api/v1/analyses/{analysis_id}/source?revision=XY").json()
        assert src["path"] == "app/store.py"
        assert "class ProductStore" in src["content"]
        assert len(src["anchors"]) >= 1


def test_local_git_repository_readonly_analysis_and_mock_agent_run(tmp_path: Path) -> None:
    allowed_root = tmp_path / "allowed"
    repo_dir = allowed_root / "sample_repo"
    repo_dir.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main", str(repo_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test"], check=True)
    subprocess.run(
        ["git", "-C", str(repo_dir), "config", "user.email", "t@example.com"], check=True
    )
    (repo_dir / "svc.py").write_text("def calc(x: int) -> int:\n    return x + 1\n")
    subprocess.run(["git", "-C", str(repo_dir), "add", "svc.py"], check=True)
    subprocess.run(
        ["git", "-C", str(repo_dir), "commit", "-m", "base"], check=True, capture_output=True
    )
    subprocess.run(
        ["git", "-C", str(repo_dir), "checkout", "-b", "branch_x"], check=True, capture_output=True
    )
    (repo_dir / "svc.py").write_text("def calc(x: int) -> int:\n    return x + 2\n")
    subprocess.run(
        ["git", "-C", str(repo_dir), "commit", "-am", "x"], check=True, capture_output=True
    )
    subprocess.run(
        ["git", "-C", str(repo_dir), "checkout", "main"], check=True, capture_output=True
    )
    subprocess.run(
        ["git", "-C", str(repo_dir), "checkout", "-b", "branch_y"], check=True, capture_output=True
    )
    (repo_dir / "helper.py").write_text("def twice(v: int) -> int:\n    return v * 2\n")
    subprocess.run(["git", "-C", str(repo_dir), "add", "helper.py"], check=True)
    subprocess.run(
        ["git", "-C", str(repo_dir), "commit", "-m", "y"], check=True, capture_output=True
    )

    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allowed_repository_roots=(allowed_root,),
        allow_test_client_host=True,
        enable_startup_ingestion=True,
    )
    with TestClient(create_studio_app(cfg)) as client:
        hdrs = _csrf_headers(client)
        reg = client.post(
            "/api/v1/repositories",
            json={"name": "Sample Local", "local_path": str(repo_dir)},
            headers=hdrs,
        )
        assert reg.status_code == 201
        repo_data = reg.json()
        assert repo_data["mode"] == "AUTHORIZED_LOCAL_REPO"
        assert repo_data["live_repair_supported"] is False

        anl = client.post(
            f"/api/v1/repositories/{repo_data['repository_id']}/analyses",
            json={"base_ref": "main", "branch_x_ref": "branch_x", "branch_y_ref": "branch_y"},
            headers=hdrs,
        )
        assert anl.status_code == 202
        job_id = anl.json()["job_id"]
        anl_id = anl.json()["analysis_id"]
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            st = client.get(f"/api/v1/jobs/{job_id}").json()["status"]
            if st in {"COMPLETED", "FAILED"}:
                break
            time.sleep(0.15)
        assert client.get(f"/api/v1/jobs/{job_id}").json()["status"] == "COMPLETED"
        src = client.get(f"/api/v1/analyses/{anl_id}/source?revision=X&path=svc.py").json()
        assert "return x + 2" in src["content"]

        # Launch mock agent run through core BoundedAgentController
        mock_run = client.post(
            "/api/v1/agent-runs",
            json={
                "task_id": "MF-001",
                "provider_name": "mock",
                "model_id": "mock-deterministic-v1",
                "strategy_name": "graph-joint",
                "repair_representation": "unified_diff",
                "max_candidates": 2,
                "max_model_calls": 6,
            },
            headers=hdrs,
        )
        assert mock_run.status_code == 202
        run_id = mock_run.json()["run_id"]
        m_job = mock_run.json()["job_id"]
        deadline = time.monotonic() + 25.0
        while time.monotonic() < deadline:
            if client.get(f"/api/v1/jobs/{m_job}").json()["status"] == "COMPLETED":
                break
            time.sleep(0.2)
        assert client.get(f"/api/v1/jobs/{m_job}").json()["status"] == "COMPLETED"
        detail = client.get(f"/api/v1/agent-runs/{run_id}").json()
        assert detail["run"]["provenance"] == "MOCK_TEST_RUN"
        cands = client.get(f"/api/v1/agent-runs/{run_id}/candidates").json()
        assert len(cands["candidates"]) >= 1
        lin = client.get(f"/api/v1/agent-runs/{run_id}/lineage").json()
        assert len(lin["nodes"]) >= 2

        # Real receipt verification via backend
        rcpts = client.get("/api/v1/evidence/receipts").json()
        dev_rcpt = next(
            r for r in rcpts if r["receipt_id"] == "rcpt-MF-001_graph-joint_231914a4-XY_try1"
        )
        ver = client.post(
            f"/api/v1/evidence/receipts/{dev_rcpt['receipt_id']}/verify",
            headers=hdrs,
        )
        assert ver.status_code == 200
        assert ver.json()["status"] == "RECEIPT_VALID"
