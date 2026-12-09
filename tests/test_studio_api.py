"""API endpoint contract, schema validation, and structured error tests for Studio v1."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from mergeflow.studio.app import create_studio_app
from mergeflow.studio.config import StudioConfig


def _make_client(tmp_path: Path, *, simulate_unavailable: bool = False) -> TestClient:
    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allow_test_client_host=True,
        enable_startup_ingestion=True,
        simulate_unavailable_runtime=simulate_unavailable,
    )
    return TestClient(create_studio_app(cfg))


def _csrf_headers(client: TestClient) -> dict[str, str]:
    r = client.get("/api/v1/session")
    assert r.status_code == 200
    token = r.json()["csrf_token"]
    return {"X-MergeFlow-Token": token}


def test_health_readiness_models_and_capabilities(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        assert h.json()["app_name"] == "MergeFlow Studio"

        r = client.get("/api/v1/readiness")
        assert r.status_code == 200
        assert r.json()["hardened_execution_mandatory"] is True
        assert r.json()["allow_host_fallback"] is False

        m = client.get("/api/v1/runtime/models")
        assert m.status_code == 200
        assert m.json()["mock_available"] is True

        c = client.get("/api/v1/runtime/capabilities")
        assert c.status_code == 200
        assert c.json()["execution_backend"] == "hardened_trusted_evaluator"
        assert c.json()["evidence_artifacts_count"] > 0


def test_overview_benchmarks_performance_and_verification_endpoints(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        ov = client.get("/api/v1/overview").json()
        assert ov["benchmark_tasks_total"] == 18
        assert ov["benchmark_tasks_validated"] == 17
        assert ov["benchmark_tasks_unsupported"] == 1
        assert ov["verified_dev_repairs_historical"] == 2
        assert ov["verified_held_out_repairs_historical"] == 0
        assert ov["held_out_repair_runs_total"] == 24
        assert ov["hypothesis_verdicts"]["HYP-A"] == "NO_DEMONSTRATED_ADVANTAGE"

        act = client.get("/api/v1/overview/activity?limit=5").json()
        assert len(act["items"]) == 5

        ds = client.get("/api/v1/benchmarks/dataset").json()
        assert ds["total_tasks"] == 18

        tasks = client.get("/api/v1/benchmarks/tasks").json()
        assert len(tasks) == 18

        mf10 = client.get("/api/v1/benchmarks/tasks/MF-010").json()
        assert mf10["task"]["task_id"] == "MF-010"

        camp_res = client.get("/api/v1/benchmarks/campaigns/cp5-held-out-v1/results").json()
        assert camp_res["completed_valid_total"] == 26
        assert len(camp_res["matrix"]) == 6

        camp_stats = client.get("/api/v1/benchmarks/campaigns/cp5-held-out-v1/statistics").json()
        assert camp_stats["hypothesis_verdicts"]["HYP-C"] == "NO_DEMONSTRATED_ADVANTAGE"

        perf = client.get("/api/v1/performance/comparisons").json()
        assert len(perf) == 3
        samples = client.get("/api/v1/performance/comparisons/cp4-MF-001/samples").json()
        assert len(samples["samples"]) == 30

        ver_list = client.get("/api/v1/verification/results").json()
        assert len(ver_list) > 0
        v0 = client.get(f"/api/v1/verification/results/{ver_list[0]['verification_id']}")
        assert v0.status_code == 200


def test_settings_patch_and_structured_errors(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        hdrs = _csrf_headers(client)
        s0 = client.get("/api/v1/settings").json()
        assert s0["theme"] == "light"

        patched = client.patch(
            "/api/v1/settings",
            json={"theme": "dark", "compact_tables": True},
            headers=hdrs,
        )
        assert patched.status_code == 200
        assert patched.json()["theme"] == "dark"
        assert patched.json()["compact_tables"] is True

        # Structured 404 & 422 errors
        missing = client.get("/api/v1/agent-runs/nonexistent_run_xyz")
        assert missing.status_code == 404
        body = missing.json()
        assert body["error"]["code"] == "RUN_NOT_FOUND"
        assert body["error"]["request_id"].startswith("req-")

        bad_val = client.post(
            "/api/v1/repositories", json={"name": "", "local_path": ""}, headers=hdrs
        )
        assert bad_val.status_code == 422
        assert bad_val.json()["error"]["code"] == "VALIDATION_ERROR"

        bad_plan = client.post(
            "/api/v1/benchmarks/plans",
            json={"task_ids": ["MF-010"], "model_id": "qwen2.5-coder:7b"},
            headers=hdrs,
        )
        assert bad_plan.status_code == 200
        assert bad_plan.json()["planning_only"] is True
        assert bad_plan.json()["executed_runs"] == 0
