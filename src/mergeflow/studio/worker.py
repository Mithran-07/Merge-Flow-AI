"""Managed subprocess worker executing MergeFlow-Core operations for Studio jobs."""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mergeflow.agents.models import AgentBudget, AgentEvent, StrategyName
from mergeflow.agents.reporting import write_run_artifacts
from mergeflow.agents.strategies import run_agent_scenario
from mergeflow.execution.models import ExecutionPolicy, RepairRepresentation
from mergeflow.intelligence.engine import ChangeIntelligenceEngine
from mergeflow.studio.database import StudioDatabase
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import JobState, ProvenanceCategory, RepositoryMode
from mergeflow.studio.security import sanitize_payload


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_intelligence_job(
    spec: dict[str, Any], db: StudioPersistence, cancel_path: Path
) -> dict[str, Any]:
    workspace_root = Path(spec["workspace_root"]).resolve()
    analysis_id = str(spec["analysis_id"])
    repository_id = str(spec["repository_id"])
    mode = str(spec["mode"])
    scenario_id = spec.get("task_id")
    out_dir = Path(spec["output_dir"]).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    run_key = analysis_id

    def emit_step(seq: int, etype: str, state: str, payload: dict[str, Any]) -> None:
        db.append_run_event(
            {
                "run_id": run_key,
                "event_id": f"EVT-{seq:04d}",
                "sequence_number": seq,
                "event_type": etype,
                "state": state,
                "timestamp_utc": _utc_now(),
                "artifact_refs": [repository_id],
                "payload": payload,
            }
        )

    emit_step(1, "RUN_STARTED", "ANALYZING", {"repository_id": repository_id, "mode": mode})
    if cancel_path.exists():
        emit_step(2, "RUN_CANCELLED", "CANCELLED", {"reason": "cancelled_before_analysis"})
        return {"status": JobState.CANCELLED.value, "result_ref": analysis_id}

    engine = ChangeIntelligenceEngine()
    ablation = str(spec.get("ablation_level", "full_graph"))
    from mergeflow.intelligence.models import AblationLevel

    ab_enum = AblationLevel(ablation)
    max_hops = int(spec.get("max_hops", 4))
    max_cands = int(spec.get("max_candidates", 24))

    if mode == RepositoryMode.CONTROLLED_BENCHMARK.value and scenario_id:
        res = engine.analyze_scenario(
            str(scenario_id),
            include_cp1_runtime=False,
            ablation_level=ab_enum,
            max_hops=max_hops,
            max_candidates=max_cands,
        )
    else:
        repo_path = Path(spec["canonical_path"]).resolve()
        res = engine.analyze_repository(
            repo_dir=repo_path,
            base_ref=str(spec["base_ref"]),
            branch_x_ref=str(spec["branch_x_ref"]),
            branch_y_ref=str(spec["branch_y_ref"]),
            combined_ref=spec.get("combined_ref"),
            ablation_level=ab_enum,
            max_hops=max_hops,
            max_candidates=max_cands,
        )

    graph_dict = sanitize_payload(res.graph.to_dict(), workspace_root=workspace_root)
    report_dict = sanitize_payload(dataclasses.asdict(res.report), workspace_root=workspace_root)
    ctx_dict = sanitize_payload(
        dataclasses.asdict(res.report.investigation_context), workspace_root=workspace_root
    )

    (out_dir / "graph.json").write_text(json.dumps(graph_dict, indent=2) + "\n", encoding="utf-8")
    (out_dir / "report.json").write_text(json.dumps(report_dict, indent=2) + "\n", encoding="utf-8")
    (out_dir / "context.json").write_text(json.dumps(ctx_dict, indent=2) + "\n", encoding="utf-8")

    # Preserve scenario-relative sources safely inside analysis bundle (non-sensitive code only)
    rel_out = (
        out_dir.relative_to(workspace_root).as_posix()
        if out_dir.is_relative_to(workspace_root)
        else str(out_dir)
    )
    art_id = f"art-{analysis_id}"
    graph_file = out_dir / "graph.json"
    if graph_file.is_relative_to(workspace_root):
        db.upsert_artifact(
            {
                "artifact_id": art_id,
                "artifact_type": "graph",
                "title": f"Studio Analysis Graph ({analysis_id})",
                "checkpoint": "CP6",
                "provenance": ProvenanceCategory.STATIC_ANALYSIS_RESULT.value,
                "rel_path": graph_file.relative_to(workspace_root).as_posix(),
                "sha256": _sha256_file(graph_file),
                "size_bytes": graph_file.stat().st_size,
                "sanitized_required": True,
                "metadata": {"analysis_id": analysis_id, "repository_id": repository_id},
            }
        )

    db.upsert_analysis(
        {
            "analysis_id": analysis_id,
            "repository_id": repository_id,
            "scenario_id": scenario_id,
            "provenance": ProvenanceCategory.STATIC_ANALYSIS_RESULT.value,
            "checkpoint": "CP6",
            "status": "COMPLETED",
            "created_utc": _utc_now(),
            "revisions": report_dict.get("revisions", {}),
            "summary": {
                "nodes_count": len(graph_dict.get("nodes", [])),
                "edges_count": len(graph_dict.get("edges", [])),
                "interactions_count": len(report_dict.get("interactions", [])),
                "changed_files_count": len(ctx_dict.get("changed_files", [])),
                "bundle_dir": rel_out,
            },
            "payload_path": (
                graph_file.relative_to(workspace_root).as_posix()
                if graph_file.is_relative_to(workspace_root)
                else str(graph_file)
            ),
            "artifact_id": art_id,
            "job_id": spec["job_id"],
        }
    )
    emit_step(
        2,
        "RUN_COMPLETED",
        "COMPLETED",
        {
            "analysis_id": analysis_id,
            "nodes_count": len(graph_dict.get("nodes", [])),
            "interactions_count": len(report_dict.get("interactions", [])),
        },
    )
    return {"status": JobState.COMPLETED.value, "result_ref": analysis_id}


def _run_agent_job(
    spec: dict[str, Any], db: StudioPersistence, cancel_path: Path
) -> dict[str, Any]:
    workspace_root = Path(spec["workspace_root"]).resolve()
    run_id = str(spec["run_id"])
    task_id = str(spec["task_id"])
    provider_name = str(spec["provider_name"])
    model_id = str(spec["model_id"])
    strategy = StrategyName(str(spec["strategy_name"]))
    rep = RepairRepresentation(str(spec["repair_representation"]))
    protocol_label = str(spec.get("protocol_label", "cp6-studio-demo-v1"))
    run_dir = Path(spec["run_dir"]).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    events_file = run_dir / "events.jsonl"

    budget = AgentBudget(
        name=protocol_label,
        max_candidates=int(spec.get("max_candidates", 2)),
        max_model_calls=int(spec.get("max_model_calls", 6)),
        max_validation_retries=int(spec.get("max_validation_retries", 2)),
        max_correctness_runs=int(spec.get("max_correctness_runs", 3)),
        max_workload_runs=int(spec.get("max_workload_runs", 3)),
        max_diagnostic_runs=int(spec.get("max_diagnostic_runs", 2)),
        max_tool_calls=int(spec.get("max_tool_calls", 16)),
        max_total_units=int(spec.get("max_total_units", 8)),
        max_duplicate_proposals=int(spec.get("max_duplicate_proposals", 2)),
        max_wall_clock_seconds=float(spec.get("wall_clock_seconds", 240.0)),
    )

    is_mock = provider_name == "mock"
    exec_backend = "mock" if is_mock else "hardened"
    exec_policy = ExecutionPolicy(allow_host_fallback=False)
    provenance = (
        ProvenanceCategory.MOCK_TEST_RUN.value
        if is_mock
        else ProvenanceCategory.NEW_LIVE_MODEL_RUN.value
    )

    # Register initial RUNNING row so /agent-runs/{run_id} is immediately queryable
    rel_run_dir = (
        run_dir.relative_to(workspace_root).as_posix()
        if run_dir.is_relative_to(workspace_root)
        else str(run_dir)
    )
    db.upsert_agent_run(
        {
            "run_id": run_id,
            "scenario_id": task_id,
            "strategy_name": strategy.value,
            "provider_name": provider_name,
            "model_id": model_id,
            "provenance": provenance,
            "checkpoint": "CP6",
            "protocol_version": protocol_label,
            "dataset_split": str(spec.get("dataset_split") or "development"),
            "repair_representation": rep.value,
            "final_state": "INITIALIZING",
            "outcome": "IN_PROGRESS",
            "termination_reason": "",
            "verified_for_scope": False,
            "is_mock_run": is_mock,
            "is_control": bool(spec.get("is_control", False)),
            "created_utc": _utc_now(),
            "run_dir": rel_run_dir,
            "summary": {"budget": dataclasses.asdict(budget)},
            "job_id": spec["job_id"],
        }
    )

    def on_event(evt: AgentEvent) -> None:
        ev_dict = {
            "event_id": evt.event_id,
            "run_id": run_id,
            "sequence_number": evt.sequence_number,
            "event_type": evt.event_type.value,
            "state": evt.state.value,
            "timestamp_utc": evt.timestamp_utc,
            "artifact_refs": list(evt.artifact_refs),
            "payload": sanitize_payload(dict(evt.payload), workspace_root=workspace_root),
        }
        with events_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev_dict) + "\n")
        db.append_run_event(ev_dict)

    run_res = run_agent_scenario(
        scenario_id=task_id,
        strategy_name=strategy,
        provider_name=provider_name,
        model_id=model_id,
        budget=budget,
        execution_policy=exec_policy,
        run_id=run_id,
        seed=int(spec.get("seed", 42)),
        request_timeout_seconds=float(spec.get("request_timeout_seconds", 120.0)),
        repair_representation=rep,
        execution_backend=exec_backend,
        max_output_tokens=int(spec.get("max_output_tokens", 1800)),
        num_ctx=int(spec.get("num_ctx", 12288)),
        keep_alive=spec.get("keep_alive", "10m"),
        on_event=on_event,
        should_cancel=cancel_path.exists,
    )

    written = write_run_artifacts(run_res, run_dir)
    rcpt_id = run_res.verification_receipt.receipt_id if run_res.verification_receipt else None
    if run_res.verification_receipt is not None and (run_dir / "receipt.json").exists():
        rpath = run_dir / "receipt.json"
        rcpt_data = json.loads(rpath.read_text(encoding="utf-8"))
        db.upsert_receipt(
            {
                "receipt_id": run_res.verification_receipt.receipt_id,
                "run_id": run_id,
                "scenario_id": task_id,
                "strategy_name": strategy.value,
                "provenance": provenance,
                "checkpoint": "CP6",
                "verified_for_scope": bool(run_res.verification_receipt.verified_for_scope),
                "final_verdict": run_res.verification_receipt.final_verdict,
                "receipt_digest": run_res.verification_receipt.receipt_digest,
                "rel_path": (
                    rpath.relative_to(workspace_root).as_posix()
                    if rpath.is_relative_to(workspace_root)
                    else str(rpath)
                ),
                "summary": sanitize_payload(rcpt_data, workspace_root=workspace_root),
            }
        )

    mpath = written.get("manifest")
    if mpath and mpath.exists() and mpath.is_relative_to(workspace_root):
        db.upsert_artifact(
            {
                "artifact_id": f"art-run-{run_id}",
                "artifact_type": "agent_run",
                "title": f"Studio Agent Run ({run_id})",
                "checkpoint": "CP6",
                "provenance": provenance,
                "rel_path": mpath.relative_to(workspace_root).as_posix(),
                "sha256": _sha256_file(mpath),
                "size_bytes": mpath.stat().st_size,
                "related_run_id": run_id,
                "sanitized_required": True,
                "metadata": {"task_id": task_id, "strategy": strategy.value},
            }
        )

    db.upsert_agent_run(
        {
            "run_id": run_id,
            "scenario_id": task_id,
            "strategy_name": strategy.value,
            "provider_name": provider_name,
            "model_id": model_id,
            "provenance": provenance,
            "checkpoint": "CP6",
            "protocol_version": protocol_label,
            "dataset_split": str(spec.get("dataset_split") or "development"),
            "repair_representation": rep.value,
            "final_state": run_res.final_state.value,
            "outcome": run_res.recommendation.outcome.value,
            "termination_reason": run_res.termination_reason.value,
            "verified_for_scope": run_res.recommendation.outcome.value == "VERIFIED_FOR_SCOPE",
            "is_mock_run": run_res.is_mock_run,
            "is_control": bool(spec.get("is_control", False)),
            "created_utc": run_res.events[0].timestamp_utc if run_res.events else _utc_now(),
            "run_dir": rel_run_dir,
            "summary": sanitize_payload(
                {
                    "model_calls": run_res.budget_consumption.model_calls,
                    "tool_calls": run_res.budget_consumption.tool_calls,
                    "candidate_attempts": len(run_res.candidates),
                    "applicable_proposals": sum(
                        1 for c in run_res.candidates if c.validation_passed
                    ),
                    "dev_correctness_passed": any(
                        bool(c.correctness and c.correctness.all_required_passed)
                        for c in run_res.candidates
                    ),
                    "charged_units": run_res.budget_consumption.total_units_charged,
                    "measured_dev_cost": run_res.recommendation.measured_dev_cost,
                    "measured_final_cost": run_res.recommendation.measured_final_cost,
                    "receipt_id": rcpt_id,
                    "wall_clock_seconds": round(
                        float(run_res.budget_consumption.elapsed_seconds or 0.0), 2
                    ),
                    "budget": dataclasses.asdict(budget),
                },
                workspace_root=workspace_root,
            ),
            "job_id": spec["job_id"],
        }
    )
    cancelled = cancel_path.exists() or run_res.termination_reason.value == "cancelled_by_user"
    return {
        "status": JobState.CANCELLED.value if cancelled else JobState.COMPLETED.value,
        "result_ref": run_id,
    }


def _run_controlled_test_job(
    spec: dict[str, Any], db: StudioPersistence, cancel_path: Path
) -> dict[str, Any]:
    job_id = str(spec["job_id"])
    run_id = str(spec.get("run_id") or job_id)
    duration = float(spec.get("duration_seconds", 10.0))
    fail_after = spec.get("fail_after_seconds")
    seq = 1
    db.append_run_event(
        {
            "run_id": run_id,
            "event_id": f"EVT-{seq:04d}",
            "sequence_number": seq,
            "event_type": "RUN_STARTED",
            "state": "RUNNING",
            "timestamp_utc": _utc_now(),
            "artifact_refs": [job_id],
            "payload": {"label": spec.get("label", "controlled_test_job")},
        }
    )
    t0 = time.monotonic()
    while True:
        elapsed = time.monotonic() - t0
        if cancel_path.exists():
            seq += 1
            db.append_run_event(
                {
                    "run_id": run_id,
                    "event_id": f"EVT-{seq:04d}",
                    "sequence_number": seq,
                    "event_type": "RUN_CANCELLED",
                    "state": "CANCELLED",
                    "timestamp_utc": _utc_now(),
                    "artifact_refs": [job_id],
                    "payload": {"elapsed_seconds": round(elapsed, 3)},
                }
            )
            return {"status": JobState.CANCELLED.value, "result_ref": run_id}
        if fail_after is not None and elapsed >= float(fail_after):
            raise RuntimeError("Simulated controlled test failure")
        if elapsed >= duration:
            seq += 1
            db.append_run_event(
                {
                    "run_id": run_id,
                    "event_id": f"EVT-{seq:04d}",
                    "sequence_number": seq,
                    "event_type": "RUN_COMPLETED",
                    "state": "COMPLETED",
                    "timestamp_utc": _utc_now(),
                    "artifact_refs": [job_id],
                    "payload": {"elapsed_seconds": round(elapsed, 3)},
                }
            )
            return {"status": JobState.COMPLETED.value, "result_ref": run_id}
        seq += 1
        db.append_run_event(
            {
                "run_id": run_id,
                "event_id": f"EVT-{seq:04d}",
                "sequence_number": seq,
                "event_type": "DIAGNOSTIC_EXECUTED",
                "state": "RUNNING",
                "timestamp_utc": _utc_now(),
                "artifact_refs": [job_id],
                "payload": {"tick": seq - 1, "elapsed_seconds": round(elapsed, 2)},
            }
        )
        time.sleep(0.15)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MergeFlow Studio managed job worker.")
    parser.add_argument("--spec", required=True, help="Path to validated immutable job spec JSON.")
    args = parser.parse_args(argv)

    spec_path = Path(args.spec).resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    job_id = str(spec["job_id"])
    cancel_path = Path(spec["cancel_sentinel"]).resolve()
    db_path = Path(spec["db_path"]).resolve()

    db = StudioPersistence(StudioDatabase(db_path))
    db.update_job_state(job_id, status=JobState.RUNNING, started_utc=_utc_now())
    try:
        jtype = str(spec["job_type"])
        if jtype == "intelligence_analysis":
            res = _run_intelligence_job(spec, db, cancel_path)
        elif jtype == "agent_run":
            res = _run_agent_job(spec, db, cancel_path)
        elif jtype == "controlled_test_job":
            res = _run_controlled_test_job(spec, db, cancel_path)
        else:
            raise ValueError(f"Unsupported worker job type: {jtype}")

        final_status = JobState(str(res["status"]))
        if final_status == JobState.CANCELLED:
            # Parent JobManager finalizes CANCELLED right after reaping PID & cleaning containers
            db.update_job_state(
                job_id,
                status=JobState.CANCELLING,
                result_ref=str(res.get("result_ref", "")),
            )
            return 0
        db.update_job_state(
            job_id,
            status=final_status,
            finished_utc=_utc_now(),
            result_ref=str(res.get("result_ref", "")),
        )
        return 0
    except Exception as exc:
        db.update_job_state(
            job_id,
            status=JobState.FAILED,
            finished_utc=_utc_now(),
            error_code="WORKER_EXECUTION_ERROR",
            error_message=str(exc)[:500],
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
