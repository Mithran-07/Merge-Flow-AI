"""Transactional persistence operations for MergeFlow Studio SQLite store."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mergeflow.studio.database import STUDIO_SCHEMA_VERSION, StudioDatabase
from mergeflow.studio.schemas import JobState

TERMINAL_JOB_STATES: frozenset[str] = frozenset(
    {
        JobState.COMPLETED.value,
        JobState.FAILED.value,
        JobState.TIMED_OUT.value,
        JobState.CANCELLED.value,
        JobState.INTERRUPTED.value,
    }
)

ACTIVE_JOB_STATES: frozenset[str] = frozenset(
    {
        JobState.QUEUED.value,
        JobState.STARTING.value,
        JobState.RUNNING.value,
        JobState.CANCELLING.value,
    }
)


def utc_now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class StudioPersistence:
    """High-level typed persistence facade over StudioDatabase."""

    def __init__(self, db: StudioDatabase) -> None:
        self._db = db

    @property
    def db_path(self) -> Path:
        return self._db.db_path

    def initialize(self) -> None:
        self._db.initialize(utc_now_iso())

    def get_schema_version(self) -> int:
        with self._db.connection() as conn:
            row = conn.execute("SELECT MAX(version) AS v FROM schema_versions").fetchone()
            return int(row["v"]) if row and row["v"] is not None else STUDIO_SCHEMA_VERSION

    # --- Repositories ---
    def upsert_repository(self, record: dict[str, Any]) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO repositories (
                    repository_id, name, mode, task_id, canonical_path, display_path,
                    default_base_ref, default_branch_x_ref, default_branch_y_ref,
                    analysis_supported, live_repair_supported, unsupported_reason,
                    registered_utc, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(repository_id) DO UPDATE SET
                    name = excluded.name,
                    mode = excluded.mode,
                    task_id = excluded.task_id,
                    canonical_path = excluded.canonical_path,
                    display_path = excluded.display_path,
                    default_base_ref = excluded.default_base_ref,
                    default_branch_x_ref = excluded.default_branch_x_ref,
                    default_branch_y_ref = excluded.default_branch_y_ref,
                    analysis_supported = excluded.analysis_supported,
                    live_repair_supported = excluded.live_repair_supported,
                    unsupported_reason = excluded.unsupported_reason,
                    metadata_json = excluded.metadata_json
                """,
                (
                    record["repository_id"],
                    record["name"],
                    record["mode"],
                    record.get("task_id"),
                    record["canonical_path"],
                    record["display_path"],
                    record.get("default_base_ref"),
                    record.get("default_branch_x_ref"),
                    record.get("default_branch_y_ref"),
                    1 if record.get("analysis_supported", True) else 0,
                    1 if record.get("live_repair_supported", False) else 0,
                    record.get("unsupported_reason", ""),
                    record.get("registered_utc") or utc_now_iso(),
                    json.dumps(record.get("metadata", {})),
                ),
            )

    def list_repositories(self) -> list[dict[str, Any]]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM repositories ORDER BY mode ASC, repository_id ASC"
            ).fetchall()
            return [self._row_to_repo(r) for r in rows]

    def get_repository(self, repository_id: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM repositories WHERE repository_id = ?",
                (repository_id,),
            ).fetchone()
            return self._row_to_repo(row) if row else None

    @staticmethod
    def _row_to_repo(row: Any) -> dict[str, Any]:
        return {
            "repository_id": row["repository_id"],
            "name": row["name"],
            "mode": row["mode"],
            "task_id": row["task_id"],
            "canonical_path": row["canonical_path"],
            "display_path": row["display_path"],
            "default_base_ref": row["default_base_ref"],
            "default_branch_x_ref": row["default_branch_x_ref"],
            "default_branch_y_ref": row["default_branch_y_ref"],
            "analysis_supported": bool(row["analysis_supported"]),
            "live_repair_supported": bool(row["live_repair_supported"]),
            "unsupported_reason": row["unsupported_reason"],
            "registered_utc": row["registered_utc"],
            "metadata": json.loads(row["metadata_json"]),
        }

    # --- Jobs ---
    def create_job(self, job: dict[str, Any]) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, job_type, target_id, status, worker_pid, provenance,
                    config_json, created_utc, started_utc, finished_utc,
                    timeout_seconds, cancel_requested, error_code, error_message, result_ref
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job["job_id"],
                    job["job_type"],
                    job["target_id"],
                    job["status"],
                    job.get("worker_pid"),
                    job["provenance"],
                    json.dumps(job.get("config", {})),
                    job.get("created_utc") or utc_now_iso(),
                    job.get("started_utc"),
                    job.get("finished_utc"),
                    float(job.get("timeout_seconds", 300.0)),
                    1 if job.get("cancel_requested", False) else 0,
                    job.get("error_code"),
                    job.get("error_message"),
                    job.get("result_ref"),
                ),
            )

    def update_job_state(
        self,
        job_id: str,
        *,
        status: JobState | str,
        worker_pid: int | None = None,
        started_utc: str | None = None,
        finished_utc: str | None = None,
        cancel_requested: bool | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        result_ref: str | None = None,
    ) -> dict[str, Any] | None:
        new_status = status.value if isinstance(status, JobState) else status
        with self._db.connection() as conn:
            cur = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            if cur is None:
                return None
            # Never overwrite an already-terminal job state back to non-terminal
            if cur["status"] in TERMINAL_JOB_STATES and new_status not in TERMINAL_JOB_STATES:
                return self._row_to_job(cur)
            eff_pid = cur["worker_pid"] if worker_pid is None else worker_pid
            eff_started = cur["started_utc"] if started_utc is None else started_utc
            eff_finished = cur["finished_utc"] if finished_utc is None else finished_utc
            eff_cancel = (
                cur["cancel_requested"]
                if cancel_requested is None
                else (1 if cancel_requested else 0)
            )
            eff_ec = cur["error_code"] if error_code is None else error_code
            eff_em = cur["error_message"] if error_message is None else error_message
            eff_rr = cur["result_ref"] if result_ref is None else result_ref
            conn.execute(
                """
                UPDATE jobs SET
                    status = ?, worker_pid = ?, started_utc = ?, finished_utc = ?,
                    cancel_requested = ?, error_code = ?, error_message = ?, result_ref = ?
                WHERE job_id = ?
                """,
                (
                    new_status,
                    eff_pid,
                    eff_started,
                    eff_finished,
                    eff_cancel,
                    eff_ec,
                    eff_em,
                    eff_rr,
                    job_id,
                ),
            )
            updated = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return self._row_to_job(updated) if updated else None

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return self._row_to_job(row) if row else None

    def list_jobs(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._db.connection() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE status = ? "
                    "ORDER BY created_utc DESC LIMIT ? OFFSET ?",
                    (status, limit, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM jobs ORDER BY created_utc DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
            return [self._row_to_job(r) for r in rows]

    def list_active_jobs(self) -> list[dict[str, Any]]:
        placeholders = ",".join("?" for _ in ACTIVE_JOB_STATES)
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM jobs WHERE status IN ({placeholders}) ORDER BY created_utc ASC",
                tuple(ACTIVE_JOB_STATES),
            ).fetchall()
            return [self._row_to_job(r) for r in rows]

    def count_active_heavy_jobs(self) -> int:
        placeholders = ",".join("?" for _ in ACTIVE_JOB_STATES)
        with self._db.connection() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS c FROM jobs WHERE status IN ({placeholders}) "
                "AND job_type IN ('agent_run', 'benchmark_campaign')",
                tuple(ACTIVE_JOB_STATES),
            ).fetchone()
            return int(row["c"]) if row else 0

    @staticmethod
    def _row_to_job(row: Any) -> dict[str, Any]:
        return {
            "job_id": row["job_id"],
            "job_type": row["job_type"],
            "target_id": row["target_id"],
            "status": row["status"],
            "worker_pid": row["worker_pid"],
            "provenance": row["provenance"],
            "config": json.loads(row["config_json"]),
            "created_utc": row["created_utc"],
            "started_utc": row["started_utc"],
            "finished_utc": row["finished_utc"],
            "timeout_seconds": float(row["timeout_seconds"]),
            "cancel_requested": bool(row["cancel_requested"]),
            "error_code": row["error_code"],
            "error_message": row["error_message"],
            "result_ref": row["result_ref"],
        }

    # --- Analyses ---
    def upsert_analysis(self, record: dict[str, Any]) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO analyses (
                    analysis_id, repository_id, scenario_id, provenance, checkpoint,
                    status, created_utc, revisions_json, summary_json,
                    payload_path, artifact_id, job_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(analysis_id) DO UPDATE SET
                    status = excluded.status,
                    revisions_json = excluded.revisions_json,
                    summary_json = excluded.summary_json,
                    payload_path = excluded.payload_path,
                    artifact_id = excluded.artifact_id,
                    job_id = COALESCE(excluded.job_id, analyses.job_id)
                """,
                (
                    record["analysis_id"],
                    record["repository_id"],
                    record.get("scenario_id"),
                    record["provenance"],
                    record["checkpoint"],
                    record["status"],
                    record.get("created_utc") or utc_now_iso(),
                    json.dumps(record.get("revisions", {})),
                    json.dumps(record.get("summary", {})),
                    record.get("payload_path"),
                    record.get("artifact_id"),
                    record.get("job_id"),
                ),
            )

    def list_analyses(self, *, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM analyses ORDER BY created_utc DESC, analysis_id ASC "
                "LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            return [self._row_to_analysis(r) for r in rows]

    def get_analysis(self, analysis_id: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM analyses WHERE analysis_id = ?",
                (analysis_id,),
            ).fetchone()
            return self._row_to_analysis(row) if row else None

    @staticmethod
    def _row_to_analysis(row: Any) -> dict[str, Any]:
        return {
            "analysis_id": row["analysis_id"],
            "repository_id": row["repository_id"],
            "scenario_id": row["scenario_id"],
            "provenance": row["provenance"],
            "checkpoint": row["checkpoint"],
            "status": row["status"],
            "created_utc": row["created_utc"],
            "revisions": json.loads(row["revisions_json"]),
            "summary": json.loads(row["summary_json"]),
            "payload_path": row["payload_path"],
            "artifact_id": row["artifact_id"],
            "job_id": row["job_id"],
        }

    # --- Agent Runs & Events ---
    def upsert_agent_run(self, record: dict[str, Any]) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO agent_runs (
                    run_id, scenario_id, strategy_name, provider_name, model_id,
                    provenance, checkpoint, protocol_version, dataset_split,
                    repair_representation, final_state, outcome, termination_reason,
                    verified_for_scope, is_mock_run, is_control, created_utc,
                    run_dir, summary_json, job_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    final_state = excluded.final_state,
                    outcome = excluded.outcome,
                    termination_reason = excluded.termination_reason,
                    verified_for_scope = excluded.verified_for_scope,
                    run_dir = excluded.run_dir,
                    summary_json = excluded.summary_json,
                    job_id = COALESCE(excluded.job_id, agent_runs.job_id)
                """,
                (
                    record["run_id"],
                    record["scenario_id"],
                    record["strategy_name"],
                    record["provider_name"],
                    record["model_id"],
                    record["provenance"],
                    record["checkpoint"],
                    record.get("protocol_version", ""),
                    record.get("dataset_split"),
                    record.get("repair_representation", ""),
                    record["final_state"],
                    record["outcome"],
                    record.get("termination_reason", ""),
                    1 if record.get("verified_for_scope", False) else 0,
                    1 if record.get("is_mock_run", False) else 0,
                    1 if record.get("is_control", False) else 0,
                    record.get("created_utc") or utc_now_iso(),
                    record["run_dir"],
                    json.dumps(record.get("summary", {})),
                    record.get("job_id"),
                ),
            )

    def list_agent_runs(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        scenario_id: str | None = None,
        provenance: str | None = None,
        strategy_name: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if scenario_id:
            clauses.append("scenario_id = ?")
            params.append(scenario_id)
        if provenance:
            clauses.append("provenance = ?")
            params.append(provenance)
        if strategy_name:
            clauses.append("strategy_name = ?")
            params.append(strategy_name)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.extend([limit, offset])
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM agent_runs {where_sql} "
                "ORDER BY created_utc DESC, run_id ASC LIMIT ? OFFSET ?",
                tuple(params),
            ).fetchall()
            return [self._row_to_run(r) for r in rows]

    def get_agent_run(self, run_id: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM agent_runs WHERE run_id = ?", (run_id,)).fetchone()
            return self._row_to_run(row) if row else None

    @staticmethod
    def _row_to_run(row: Any) -> dict[str, Any]:
        return {
            "run_id": row["run_id"],
            "scenario_id": row["scenario_id"],
            "strategy_name": row["strategy_name"],
            "provider_name": row["provider_name"],
            "model_id": row["model_id"],
            "provenance": row["provenance"],
            "checkpoint": row["checkpoint"],
            "protocol_version": row["protocol_version"],
            "dataset_split": row["dataset_split"],
            "repair_representation": row["repair_representation"],
            "final_state": row["final_state"],
            "outcome": row["outcome"],
            "termination_reason": row["termination_reason"],
            "verified_for_scope": bool(row["verified_for_scope"]),
            "is_mock_run": bool(row["is_mock_run"]),
            "is_control": bool(row["is_control"]),
            "created_utc": row["created_utc"],
            "run_dir": row["run_dir"],
            "summary": json.loads(row["summary_json"]),
            "job_id": row["job_id"],
        }

    def append_run_event(self, event: dict[str, Any]) -> bool:
        """Append event idempotently by (run_id, sequence_number); returns True if inserted."""
        with self._db.connection() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO run_events (
                    run_id, event_id, sequence_number, event_type, state,
                    timestamp_utc, artifact_refs_json, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event["run_id"],
                    event["event_id"],
                    int(event["sequence_number"]),
                    event["event_type"],
                    event["state"],
                    event.get("timestamp_utc") or utc_now_iso(),
                    json.dumps(list(event.get("artifact_refs", ()))),
                    json.dumps(event.get("payload", {})),
                ),
            )
            return cur.rowcount > 0

    def list_run_events(
        self,
        run_id: str,
        *,
        after_seq: int = 0,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        with self._db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM run_events
                WHERE run_id = ? AND sequence_number > ?
                ORDER BY sequence_number ASC LIMIT ?
                """,
                (run_id, after_seq, limit),
            ).fetchall()
            return [
                {
                    "run_id": r["run_id"],
                    "event_id": r["event_id"],
                    "sequence_number": int(r["sequence_number"]),
                    "event_type": r["event_type"],
                    "state": r["state"],
                    "timestamp_utc": r["timestamp_utc"],
                    "artifact_refs": json.loads(r["artifact_refs_json"]),
                    "payload": json.loads(r["payload_json"]),
                }
                for r in rows
            ]

    # --- Campaigns ---
    def upsert_campaign(self, record: dict[str, Any]) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_campaigns (
                    campaign_id, protocol_id, protocol_sha256, dataset_sha256,
                    split, provenance, checkpoint, status, created_utc, campaign_dir, summary_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(campaign_id) DO UPDATE SET
                    status = excluded.status,
                    summary_json = excluded.summary_json
                """,
                (
                    record["campaign_id"],
                    record["protocol_id"],
                    record["protocol_sha256"],
                    record["dataset_sha256"],
                    record["split"],
                    record["provenance"],
                    record["checkpoint"],
                    record["status"],
                    record.get("created_utc") or utc_now_iso(),
                    record["campaign_dir"],
                    json.dumps(record.get("summary", {})),
                ),
            )

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM benchmark_campaigns ORDER BY created_utc DESC"
            ).fetchall()
            return [
                {
                    "campaign_id": r["campaign_id"],
                    "protocol_id": r["protocol_id"],
                    "protocol_sha256": r["protocol_sha256"],
                    "dataset_sha256": r["dataset_sha256"],
                    "split": r["split"],
                    "provenance": r["provenance"],
                    "checkpoint": r["checkpoint"],
                    "status": r["status"],
                    "created_utc": r["created_utc"],
                    "campaign_dir": r["campaign_dir"],
                    "summary": json.loads(r["summary_json"]),
                }
                for r in rows
            ]

    def get_campaign(self, campaign_id: str) -> dict[str, Any] | None:
        for c in self.list_campaigns():
            if c["campaign_id"] == campaign_id:
                return c
        return None

    # --- Artifacts & Receipts ---
    def upsert_artifact(self, record: dict[str, Any]) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO artifacts (
                    artifact_id, artifact_type, title, checkpoint, provenance,
                    rel_path, sha256, size_bytes, related_run_id, related_campaign_id,
                    sanitized_required, created_utc, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    artifact_id = excluded.artifact_id,
                    artifact_type = excluded.artifact_type,
                    title = excluded.title,
                    sha256 = excluded.sha256,
                    size_bytes = excluded.size_bytes,
                    sanitized_required = excluded.sanitized_required,
                    metadata_json = excluded.metadata_json
                """,
                (
                    record["artifact_id"],
                    record["artifact_type"],
                    record["title"],
                    record["checkpoint"],
                    record["provenance"],
                    record["rel_path"],
                    record["sha256"],
                    int(record["size_bytes"]),
                    record.get("related_run_id"),
                    record.get("related_campaign_id"),
                    1 if record.get("sanitized_required", False) else 0,
                    record.get("created_utc") or utc_now_iso(),
                    json.dumps(record.get("metadata", {})),
                ),
            )

    def list_artifacts(
        self,
        *,
        limit: int = 200,
        offset: int = 0,
        artifact_type: str | None = None,
        checkpoint: str | None = None,
        query: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if artifact_type:
            clauses.append("artifact_type = ?")
            params.append(artifact_type)
        if checkpoint:
            clauses.append("checkpoint = ?")
            params.append(checkpoint)
        if query:
            clauses.append("(title LIKE ? OR artifact_id LIKE ? OR rel_path LIKE ?)")
            like = f"%{query}%"
            params.extend([like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._db.connection() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) AS c FROM artifacts {where_sql}", tuple(params)
                ).fetchone()["c"]
            )
            rows = conn.execute(
                f"SELECT * FROM artifacts {where_sql} "
                "ORDER BY checkpoint DESC, artifact_type ASC, artifact_id ASC LIMIT ? OFFSET ?",
                (*params, limit, offset),
            ).fetchall()
            return [self._row_to_artifact(r) for r in rows], total

    def get_artifact(self, artifact_id: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM artifacts WHERE artifact_id = ?", (artifact_id,)
            ).fetchone()
            return self._row_to_artifact(row) if row else None

    @staticmethod
    def _row_to_artifact(row: Any) -> dict[str, Any]:
        return {
            "artifact_id": row["artifact_id"],
            "artifact_type": row["artifact_type"],
            "title": row["title"],
            "checkpoint": row["checkpoint"],
            "provenance": row["provenance"],
            "rel_path": row["rel_path"],
            "sha256": row["sha256"],
            "size_bytes": int(row["size_bytes"]),
            "related_run_id": row["related_run_id"],
            "related_campaign_id": row["related_campaign_id"],
            "sanitized_required": bool(row["sanitized_required"]),
            "created_utc": row["created_utc"],
            "metadata": json.loads(row["metadata_json"]),
        }

    def upsert_receipt(self, record: dict[str, Any]) -> None:
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO receipts (
                    receipt_id, run_id, scenario_id, strategy_name, provenance,
                    checkpoint, verified_for_scope, final_verdict, receipt_digest,
                    rel_path, last_verified_status, last_verified_utc, summary_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(receipt_id) DO UPDATE SET
                    verified_for_scope = excluded.verified_for_scope,
                    final_verdict = excluded.final_verdict,
                    receipt_digest = excluded.receipt_digest,
                    rel_path = excluded.rel_path,
                    summary_json = excluded.summary_json
                """,
                (
                    record["receipt_id"],
                    record["run_id"],
                    record["scenario_id"],
                    record["strategy_name"],
                    record["provenance"],
                    record["checkpoint"],
                    1 if record.get("verified_for_scope", False) else 0,
                    record["final_verdict"],
                    record["receipt_digest"],
                    record["rel_path"],
                    record.get("last_verified_status"),
                    record.get("last_verified_utc"),
                    json.dumps(record.get("summary", {})),
                ),
            )

    def update_receipt_verification(self, receipt_id: str, status: str) -> None:
        with self._db.connection() as conn:
            conn.execute(
                "UPDATE receipts SET last_verified_status = ?, last_verified_utc = ? "
                "WHERE receipt_id = ?",
                (status, utc_now_iso(), receipt_id),
            )

    def list_receipts(self) -> list[dict[str, Any]]:
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM receipts ORDER BY checkpoint DESC, receipt_id ASC"
            ).fetchall()
            return [self._row_to_receipt(r) for r in rows]

    def get_receipt(self, receipt_id: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM receipts WHERE receipt_id = ?", (receipt_id,)
            ).fetchone()
            return self._row_to_receipt(row) if row else None

    @staticmethod
    def _row_to_receipt(row: Any) -> dict[str, Any]:
        return {
            "receipt_id": row["receipt_id"],
            "run_id": row["run_id"],
            "scenario_id": row["scenario_id"],
            "strategy_name": row["strategy_name"],
            "provenance": row["provenance"],
            "checkpoint": row["checkpoint"],
            "verified_for_scope": bool(row["verified_for_scope"]),
            "final_verdict": row["final_verdict"],
            "receipt_digest": row["receipt_digest"],
            "rel_path": row["rel_path"],
            "last_verified_status": row["last_verified_status"],
            "last_verified_utc": row["last_verified_utc"],
            "summary": json.loads(row["summary_json"]),
        }

    # --- Preferences & Review Markers ---
    def get_preferences(self, defaults: dict[str, Any]) -> dict[str, Any]:
        merged = dict(defaults)
        with self._db.connection() as conn:
            rows = conn.execute(
                "SELECT pref_key, pref_value_json FROM runtime_preferences"
            ).fetchall()
            for r in rows:
                merged[r["pref_key"]] = json.loads(r["pref_value_json"])
        return merged

    def update_preferences(self, updates: dict[str, Any]) -> None:
        now = utc_now_iso()
        with self._db.connection() as conn:
            for k, v in updates.items():
                conn.execute(
                    """
                    INSERT INTO runtime_preferences (pref_key, pref_value_json, updated_utc)
                    VALUES (?, ?, ?)
                    ON CONFLICT(pref_key) DO UPDATE SET
                        pref_value_json = excluded.pref_value_json,
                        updated_utc = excluded.updated_utc
                    """,
                    (k, json.dumps(v), now),
                )

    def set_review_marker(
        self, target_id: str, *, reviewed: bool, reviewer_note: str
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._db.connection() as conn:
            conn.execute(
                """
                INSERT INTO review_markers (target_id, reviewed, reviewer_note, updated_utc)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(target_id) DO UPDATE SET
                    reviewed = excluded.reviewed,
                    reviewer_note = excluded.reviewer_note,
                    updated_utc = excluded.updated_utc
                """,
                (target_id, 1 if reviewed else 0, reviewer_note, now),
            )
        return {
            "target_id": target_id,
            "reviewed": reviewed,
            "reviewer_note": reviewer_note,
            "updated_utc": now,
        }

    def get_review_marker(self, target_id: str) -> dict[str, Any] | None:
        with self._db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM review_markers WHERE target_id = ?", (target_id,)
            ).fetchone()
            if row is None:
                return None
            return {
                "target_id": row["target_id"],
                "reviewed": bool(row["reviewed"]),
                "reviewer_note": row["reviewer_note"],
                "updated_utc": row["updated_utc"],
            }

    def check_filesystem_consistency(self, workspace_root: Path) -> dict[str, Any]:
        missing_artifacts: list[str] = []
        with self._db.connection() as conn:
            rows = conn.execute("SELECT artifact_id, rel_path FROM artifacts").fetchall()
            for r in rows:
                if not (workspace_root / r["rel_path"]).exists():
                    missing_artifacts.append(r["artifact_id"])
            receipts_rows = conn.execute("SELECT receipt_id, rel_path FROM receipts").fetchall()
            missing_receipts = [
                r["receipt_id"]
                for r in receipts_rows
                if not (workspace_root / r["rel_path"]).exists()
            ]
        return {
            "checked_artifacts": len(rows),
            "missing_artifacts_count": len(missing_artifacts),
            "missing_artifacts": missing_artifacts[:20],
            "checked_receipts": len(receipts_rows),
            "missing_receipts_count": len(missing_receipts),
            "missing_receipts": missing_receipts[:20],
            "consistent": len(missing_artifacts) == 0 and len(missing_receipts) == 0,
        }
