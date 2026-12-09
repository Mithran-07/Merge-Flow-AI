"""Historical provenance separation and sanitized artifact read/download tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from mergeflow.studio.app import create_studio_app
from mergeflow.studio.config import StudioConfig


def test_historical_provenance_distinction_and_sanitized_download(tmp_path: Path) -> None:
    cfg = StudioConfig(
        workspace_root=Path(".").resolve(),
        data_dir=tmp_path / "studio_data",
        allow_test_client_host=True,
        enable_startup_ingestion=True,
    )
    with TestClient(create_studio_app(cfg)) as client:
        # 1. Held-out runs vs Dev verified runs strictly distinguished
        runs = client.get("/api/v1/agent-runs?limit=200").json()
        held_out = [r for r in runs if r["dataset_split"] == "held_out"]
        assert len(held_out) >= 24
        assert all(not r["verified_for_scope"] for r in held_out)

        dev_verified = [
            r for r in runs if r["dataset_split"] == "development" and r["verified_for_scope"]
        ]
        assert len(dev_verified) == 2
        assert all(r["scenario_id"] == "MF-001" for r in dev_verified)

        # 2. Controlled benchmark runs carry CONTROLLED_REFERENCE_RUN provenance
        perf = client.get("/api/v1/performance/comparisons").json()
        assert all(p["provenance"] == "CONTROLLED_REFERENCE_RUN" for p in perf)
        mf1 = next(p for p in perf if p["scenario_id"] == "MF-001")
        assert mf1["reference_query_cost"] == 12
        assert mf1["candidate_query_cost"] == 5

        # 3. Allowlisted artifact inspection & download redacts /Users/ paths cleanly
        ev = client.get("/api/v1/evidence?limit=50").json()
        assert ev["total"] > 0
        art_id = ev["items"][0]["artifact_id"]
        art_detail = client.get(f"/api/v1/evidence/artifacts/{art_id}").json()
        assert "/Users/" not in art_detail["text_preview"]

        dl = client.get(f"/api/v1/evidence/artifacts/{art_id}/download")
        assert dl.status_code == 200
        assert "attachment;" in dl.headers["content-disposition"]
        assert b"/Users/" not in dl.content
