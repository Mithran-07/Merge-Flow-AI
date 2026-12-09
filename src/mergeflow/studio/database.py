"""Dedicated SQLite metadata and operational persistence schema for MergeFlow Studio."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

STUDIO_SCHEMA_VERSION = 1

_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_versions (
    version INTEGER PRIMARY KEY,
    applied_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repositories (
    repository_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    mode TEXT NOT NULL,
    task_id TEXT,
    canonical_path TEXT NOT NULL,
    display_path TEXT NOT NULL,
    default_base_ref TEXT,
    default_branch_x_ref TEXT,
    default_branch_y_ref TEXT,
    analysis_supported INTEGER NOT NULL DEFAULT 1,
    live_repair_supported INTEGER NOT NULL DEFAULT 0,
    unsupported_reason TEXT NOT NULL DEFAULT '',
    registered_utc TEXT NOT NULL,
    metadata_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    status TEXT NOT NULL,
    worker_pid INTEGER,
    provenance TEXT NOT NULL,
    config_json TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    started_utc TEXT,
    finished_utc TEXT,
    timeout_seconds REAL NOT NULL,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    error_message TEXT,
    result_ref TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_utc);

CREATE TABLE IF NOT EXISTS analyses (
    analysis_id TEXT PRIMARY KEY,
    repository_id TEXT NOT NULL,
    scenario_id TEXT,
    provenance TEXT NOT NULL,
    checkpoint TEXT NOT NULL,
    status TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    revisions_json TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    payload_path TEXT,
    artifact_id TEXT,
    job_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_analyses_repo ON analyses(repository_id, created_utc);

CREATE TABLE IF NOT EXISTS agent_runs (
    run_id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    strategy_name TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    model_id TEXT NOT NULL,
    provenance TEXT NOT NULL,
    checkpoint TEXT NOT NULL,
    protocol_version TEXT NOT NULL DEFAULT '',
    dataset_split TEXT,
    repair_representation TEXT NOT NULL DEFAULT '',
    final_state TEXT NOT NULL,
    outcome TEXT NOT NULL,
    termination_reason TEXT NOT NULL DEFAULT '',
    verified_for_scope INTEGER NOT NULL DEFAULT 0,
    is_mock_run INTEGER NOT NULL DEFAULT 0,
    is_control INTEGER NOT NULL DEFAULT 0,
    created_utc TEXT NOT NULL,
    run_dir TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    job_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_runs_scenario ON agent_runs(scenario_id, provenance);

CREATE TABLE IF NOT EXISTS run_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    sequence_number INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    state TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL,
    artifact_refs_json TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    UNIQUE(run_id, sequence_number)
);

CREATE INDEX IF NOT EXISTS idx_events_run_seq ON run_events(run_id, sequence_number);

CREATE TABLE IF NOT EXISTS benchmark_campaigns (
    campaign_id TEXT PRIMARY KEY,
    protocol_id TEXT NOT NULL,
    protocol_sha256 TEXT NOT NULL,
    dataset_sha256 TEXT NOT NULL,
    split TEXT NOT NULL,
    provenance TEXT NOT NULL,
    checkpoint TEXT NOT NULL,
    status TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    campaign_dir TEXT NOT NULL,
    summary_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id TEXT PRIMARY KEY,
    artifact_type TEXT NOT NULL,
    title TEXT NOT NULL,
    checkpoint TEXT NOT NULL,
    provenance TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    related_run_id TEXT,
    related_campaign_id TEXT,
    sanitized_required INTEGER NOT NULL DEFAULT 0,
    created_utc TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    UNIQUE(rel_path)
);

CREATE INDEX IF NOT EXISTS idx_artifacts_type ON artifacts(artifact_type, checkpoint);

CREATE TABLE IF NOT EXISTS receipts (
    receipt_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    scenario_id TEXT NOT NULL,
    strategy_name TEXT NOT NULL,
    provenance TEXT NOT NULL,
    checkpoint TEXT NOT NULL,
    verified_for_scope INTEGER NOT NULL DEFAULT 0,
    final_verdict TEXT NOT NULL,
    receipt_digest TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    last_verified_status TEXT,
    last_verified_utc TEXT,
    summary_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runtime_preferences (
    pref_key TEXT PRIMARY KEY,
    pref_value_json TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_markers (
    target_id TEXT PRIMARY KEY,
    reviewed INTEGER NOT NULL DEFAULT 0,
    reviewer_note TEXT NOT NULL DEFAULT '',
    updated_utc TEXT NOT NULL
);
"""


class StudioDatabase:
    """Thread-safe SQLite database connection helper dedicated strictly to Studio state."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.resolve()
        self._lock = threading.RLock()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def initialize(self, utc_now: str) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            init_conn = sqlite3.connect(
                str(self._db_path),
                timeout=10.0,
                isolation_level=None,
                check_same_thread=False,
            )
            try:
                init_conn.execute("PRAGMA journal_mode = WAL")
                init_conn.execute("PRAGMA foreign_keys = ON")
                init_conn.executescript(_SCHEMA_SQL)
            finally:
                init_conn.close()
        with self.connection() as conn:
            existing = conn.execute(
                "SELECT version FROM schema_versions WHERE version = ?",
                (STUDIO_SCHEMA_VERSION,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    "INSERT INTO schema_versions (version, applied_utc) VALUES (?, ?)",
                    (STUDIO_SCHEMA_VERSION, utc_now),
                )

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(
                str(self._db_path),
                timeout=10.0,
                isolation_level=None,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA journal_mode = WAL")
                conn.execute("PRAGMA foreign_keys = ON")
                conn.execute("PRAGMA busy_timeout = 5000")
                conn.execute("BEGIN")
                yield conn
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()
