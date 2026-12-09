"""SQLite persistence, schema versioning, idempotency, and consistency checks."""

from __future__ import annotations

from pathlib import Path

from mergeflow.studio.artifacts import HistoricalEvidenceIngestor
from mergeflow.studio.database import STUDIO_SCHEMA_VERSION, StudioDatabase
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import JobState


def test_schema_version_idempotent_ingestion_and_atomic_transitions(tmp_path: Path) -> None:
    db = StudioDatabase(tmp_path / "studio.db")
    p = StudioPersistence(db)
    p.initialize()
    assert p.get_schema_version() == STUDIO_SCHEMA_VERSION

    ing = HistoricalEvidenceIngestor(workspace_root=Path(".").resolve(), persistence=p)
    s1 = ing.ingest_all()
    s2 = ing.ingest_all()
    assert s1["counts"]["repositories"] == 18
    assert s2["counts"]["repositories"] == 18
    assert s2["counts"]["run_events"] == 0  # idempotent event dedup
    assert s2["consistency"]["consistent"] is True

    # Terminal job states never regress back to RUNNING
    p.create_job(
        {
            "job_id": "job-term-1",
            "job_type": "controlled_test_job",
            "target_id": "t1",
            "status": JobState.COMPLETED.value,
            "provenance": "MOCK_TEST_RUN",
            "config": {},
        }
    )
    unchanged = p.update_job_state("job-term-1", status=JobState.RUNNING)
    assert unchanged is not None
    assert unchanged["status"] == JobState.COMPLETED.value

    # Preferences & review markers persist cleanly
    p.update_preferences({"theme": "light", "compact_tables": True})
    prefs = p.get_preferences({"theme": "dark", "compact_tables": False})
    assert prefs["theme"] == "light"
    assert prefs["compact_tables"] is True

    marker = p.set_review_marker("ver-run-MF-001", reviewed=True, reviewer_note="Reviewed diff")
    assert marker["reviewed"] is True
    assert p.get_review_marker("ver-run-MF-001")["reviewer_note"] == "Reviewed diff"
