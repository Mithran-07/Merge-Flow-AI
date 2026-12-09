"""Historical evidence ingestion, allowlisted artifact inspection, and sanitized exports."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from mergeflow.bench.registry import inspect_public_task, list_benchmark_tasks
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import ProvenanceCategory, RepositoryMode
from mergeflow.studio.security import sanitize_payload, sanitize_text_for_client

ALLOWED_ARTIFACT_SUFFIXES: frozenset[str] = frozenset({".json", ".jsonl", ".md", ".csv", ".txt"})

SENSITIVE_FILENAME_PARTS: tuple[str, ...] = (
    "protected",
    "reference",
    "secret",
    "credential",
    ".env",
    ".pem",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _load_json_safe(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8", errors="replace"))


class HistoricalEvidenceIngestor:
    """Idempotent read-only indexer importing CP1-CP6 artifacts into Studio SQLite."""

    def __init__(self, *, workspace_root: Path, persistence: StudioPersistence) -> None:
        self._root = workspace_root.resolve()
        self._db = persistence

    def ingest_all(self) -> dict[str, Any]:
        t0 = time.monotonic()
        counts = {
            "repositories": 0,
            "analyses": 0,
            "agent_runs": 0,
            "run_events": 0,
            "campaigns": 0,
            "receipts": 0,
            "artifacts": 0,
        }
        counts["repositories"] = self._ingest_benchmark_repositories()
        counts["analyses"] = self._ingest_cp2_analyses()
        counts["campaigns"] = self._ingest_campaigns()
        runs_n, ev_n, rcpt_n = self._ingest_agent_runs_and_receipts()
        counts["agent_runs"] = runs_n
        counts["run_events"] = ev_n
        counts["receipts"] = rcpt_n
        counts["artifacts"] = self._ingest_summary_artifacts()
        duration_ms = round((time.monotonic() - t0) * 1000.0, 2)
        return {
            "duration_ms": duration_ms,
            "counts": counts,
            "consistency": self._db.check_filesystem_consistency(self._root),
        }

    def _register_artifact(
        self,
        *,
        artifact_id: str,
        artifact_type: str,
        title: str,
        checkpoint: str,
        provenance: ProvenanceCategory,
        path: Path,
        related_run_id: str | None = None,
        related_campaign_id: str | None = None,
        sanitized_required: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        if not path.exists() or not path.is_file():
            return 0
        low_name = path.name.lower()
        if any(part in low_name for part in SENSITIVE_FILENAME_PARTS):
            return 0
        rel_path = path.resolve().relative_to(self._root).as_posix()
        stat = path.stat()
        self._db.upsert_artifact(
            {
                "artifact_id": artifact_id,
                "artifact_type": artifact_type,
                "title": title,
                "checkpoint": checkpoint,
                "provenance": provenance.value,
                "rel_path": rel_path,
                "sha256": _sha256_file(path),
                "size_bytes": stat.st_size,
                "related_run_id": related_run_id,
                "related_campaign_id": related_campaign_id,
                "sanitized_required": sanitized_required,
                "metadata": metadata or {},
            }
        )
        return 1

    def _ingest_benchmark_repositories(self) -> int:
        count = 0
        for spec in list_benchmark_tasks():
            pub = inspect_public_task(spec.task_id)
            revs = pub.get("revisions", {})
            unsupported_reason = ""
            live_ok = bool(spec.is_repair_eligible or spec.is_negative_control)
            if spec.execution_adapter == "unsupported_textual_conflict":
                unsupported_reason = (
                    "genuine_git_textual_merge_conflict (MF-018 excluded from clean-merge repair)"
                )
                live_ok = False
            self._db.upsert_repository(
                {
                    "repository_id": f"bench:{spec.task_id}",
                    "name": f"{spec.task_id} — {spec.title}",
                    "mode": RepositoryMode.CONTROLLED_BENCHMARK.value,
                    "task_id": spec.task_id,
                    "canonical_path": f"benchmark://{spec.task_id}",
                    "display_path": f"benchmarks/mergeflow_bench/task_specs/{spec.task_id}.json",
                    "default_base_ref": revs.get("base"),
                    "default_branch_x_ref": revs.get("branch_x"),
                    "default_branch_y_ref": revs.get("branch_y"),
                    "analysis_supported": True,
                    "live_repair_supported": live_ok,
                    "unsupported_reason": unsupported_reason,
                    "metadata": {
                        "task_family": spec.task_family,
                        "dataset_split": spec.dataset_split.value,
                        "classification": spec.scenario_classification.value,
                        "is_negative_control": spec.is_negative_control,
                        "is_repair_eligible": spec.is_repair_eligible,
                        "authorized_production_paths": list(spec.authorized_production_paths),
                        "dev_query_budget": spec.development_resource_budget,
                        "revisions": revs,
                    },
                }
            )
            count += 1
        return count

    def _ingest_cp2_analyses(self) -> int:
        graphs_dir = self._root / "checkpoints" / "CP2" / "graphs"
        contexts_dir = self._root / "checkpoints" / "CP2" / "contexts"
        count = 0
        if graphs_dir.exists():
            for gf in sorted(graphs_dir.glob("*.json")):
                scenario_id = gf.stem
                analysis_id = f"cp2-{scenario_id}"
                data = _load_json_safe(gf)
                ctx_file = contexts_dir / f"{scenario_id}.json"
                ctx_data = _load_json_safe(ctx_file) if ctx_file.exists() else {}
                revs = ctx_data.get("revisions", {})
                rel_gf = gf.relative_to(self._root).as_posix()
                art_id = f"art-cp2-graph-{scenario_id}"
                self._register_artifact(
                    artifact_id=art_id,
                    artifact_type="graph",
                    title=f"CP2 Change-Impact Graph ({scenario_id})",
                    checkpoint="CP2",
                    provenance=ProvenanceCategory.STATIC_ANALYSIS_RESULT,
                    path=gf,
                )
                if ctx_file.exists():
                    self._register_artifact(
                        artifact_id=f"art-cp2-context-{scenario_id}",
                        artifact_type="investigation_context",
                        title=f"CP2 Investigation Context ({scenario_id})",
                        checkpoint="CP2",
                        provenance=ProvenanceCategory.STATIC_ANALYSIS_RESULT,
                        path=ctx_file,
                    )
                self._db.upsert_analysis(
                    {
                        "analysis_id": analysis_id,
                        "repository_id": f"bench:{scenario_id}",
                        "scenario_id": scenario_id,
                        "provenance": ProvenanceCategory.STATIC_ANALYSIS_RESULT.value,
                        "checkpoint": "CP2",
                        "status": "COMPLETED",
                        "created_utc": "2026-12-02T07:50:00Z",
                        "revisions": revs,
                        "summary": {
                            "nodes_count": len(data.get("nodes", [])),
                            "edges_count": len(data.get("edges", [])),
                            "interactions_count": len(ctx_data.get("interactions", [])),
                            "changed_files_count": len(ctx_data.get("changed_files", [])),
                        },
                        "payload_path": rel_gf,
                        "artifact_id": art_id,
                    }
                )
                count += 1
        return count

    def _ingest_campaigns(self) -> int:
        count = 0
        cs_path = self._root / "checkpoints" / "CP5" / "results" / "campaign_status.json"
        if cs_path.exists():
            cs = _load_json_safe(cs_path)
            stats_path = (
                self._root / "checkpoints" / "CP5" / "results" / "statistical_analysis.json"
            )
            stats = _load_json_safe(stats_path) if stats_path.exists() else {}
            strat_path = self._root / "checkpoints" / "CP5" / "results" / "strategy_results.json"
            strat = _load_json_safe(strat_path) if strat_path.exists() else {}
            self._db.upsert_campaign(
                {
                    "campaign_id": cs.get("campaign_id", "cp5-held-out-v1"),
                    "protocol_id": cs.get("protocol_id", "cp5-held-out-v1.0.0"),
                    "protocol_sha256": cs.get("protocol_sha256", ""),
                    "dataset_sha256": cs.get("dataset_sha256", ""),
                    "split": "held_out",
                    "provenance": ProvenanceCategory.HISTORICAL_BENCHMARK_RESULT.value,
                    "checkpoint": "CP5",
                    "status": "COMPLETED",
                    "created_utc": "2026-12-03T03:40:56Z",
                    "campaign_dir": "checkpoints/CP5/runs/held_out_campaign",
                    "summary": {
                        "scheduled_total": cs.get("scheduled_total"),
                        "completed_valid_total": cs.get("completed_valid_total"),
                        "cumulative_wall_clock_seconds": cs.get("cumulative_wall_clock_seconds"),
                        "cumulative_charged_units": cs.get("cumulative_charged_units"),
                        "strategy_results": strat.get("strategies", {}),
                        "statistical_analysis": stats,
                        "control_accuracy": strat.get("control_accuracy"),
                        "verified_repairs_total": 0,
                    },
                }
            )
            count += 1
        return count

    def _ingest_agent_runs_and_receipts(self) -> tuple[int, int, int]:
        runs_count = 0
        events_count = 0
        receipts_count = 0

        # Authoritative held-out campaign mapping (handles __retry1 recovery cleanly)
        held_out_map: dict[str, dict[str, Any]] = {}
        cs_path = self._root / "checkpoints" / "CP5" / "results" / "campaign_status.json"
        if cs_path.exists():
            cs = _load_json_safe(cs_path)
            for item in cs.get("runs", []):
                art_loc = str(item.get("artifact_location", ""))
                if art_loc:
                    held_out_map[art_loc] = item

        # Collect known run roots cleanly
        run_entries: list[tuple[Path, str, str, str | None, dict[str, Any] | None]] = []

        # 1. CP5 held-out authoritative completed runs
        ho_base = self._root / "checkpoints" / "CP5" / "runs" / "held_out_campaign"
        for art_loc, row in sorted(held_out_map.items()):
            rdir = ho_base / art_loc
            if (rdir / "manifest.json").exists():
                run_entries.append((rdir, "CP5", "cp5-held-out-v1.0.0", "held_out", row))

        # 2. CP5 calibration runs
        cal_dir = self._root / "checkpoints" / "CP5" / "runs" / "calibration"
        if cal_dir.exists():
            for mfile in sorted(cal_dir.glob("*/manifest.json")):
                run_entries.append(
                    (mfile.parent, "CP5", "cp5-calibration-v1.0.0", "calibration", None)
                )

        # 3. CP5 dev runs (preserved v1.0.0, v1.1.0, and structured)
        for sub, pver in (
            ("dev_phase_b_v1", "cp5-prompts-v1.0.0"),
            ("dev_phase_b", "cp5-prompts-v1.1.0"),
            ("dev_phase_b_structured", "cp3-prompts-v2.0.0"),
        ):
            dpath = self._root / "checkpoints" / "CP5" / "runs" / sub
            if dpath.exists():
                for mfile in sorted(dpath.glob("*/manifest.json")):
                    run_entries.append((mfile.parent, "CP5", pver, "development", None))

        # 4. CP4 & CP3 runs
        for rroot, cp_label, pver in (
            (self._root / "checkpoints" / "CP4" / "runs", "CP4", "cp4-v1.0.0"),
            (self._root / "checkpoints" / "CP3" / "repair_interface" / "runs", "CP3", "cp3-v2"),
            (self._root / "checkpoints" / "CP3" / "live_activation" / "runs", "CP3", "cp3-v1"),
        ):
            if rroot.exists():
                for mfile in sorted(rroot.glob("*/manifest.json")):
                    run_entries.append((mfile.parent, cp_label, pver, "development", None))

        # 5. Studio-originated runs persisted under .mergeflow_studio/runs/
        studio_runs_root = self._db.db_path.parent / "runs"
        if studio_runs_root.exists():
            for mfile in sorted(studio_runs_root.glob("*/manifest.json")):
                run_entries.append((mfile.parent, "CP6", "cp6-studio-demo-v1", "development", None))

        split_by_task = {t.task_id: t.dataset_split.value for t in list_benchmark_tasks()}
        ctrl_tasks = {t.task_id for t in list_benchmark_tasks() if t.is_negative_control}

        for rdir, checkpoint, pver, default_split, ho_meta in run_entries:
            manifest = _load_json_safe(rdir / "manifest.json")
            run_id = str(manifest.get("run_id") or rdir.name)
            cfg = manifest.get("config", {})
            scenario_id = str(cfg.get("scenario_id") or (ho_meta or {}).get("task_id") or "MF-001")
            strategy_name = str(
                cfg.get("strategy_name") or (ho_meta or {}).get("strategy_name") or "graph-joint"
            )
            provider_name = str(cfg.get("provider_name") or "ollama")
            model_id = str(cfg.get("model_id") or "qwen2.5-coder:7b")
            is_mock = bool(manifest.get("is_mock_run", False) or provider_name == "mock")
            provenance = (
                ProvenanceCategory.MOCK_TEST_RUN
                if is_mock
                else (
                    ProvenanceCategory.NEW_LIVE_MODEL_RUN
                    if checkpoint == "CP6"
                    else ProvenanceCategory.HISTORICAL_LIVE_MODEL_RUN
                )
            )
            final_eval_path = rdir / "final_evaluation.json"
            final_eval_doc = _load_json_safe(final_eval_path) if final_eval_path.exists() else {}
            rec = final_eval_doc.get("recommendation", {}) or {}
            outcome = str(
                (ho_meta or {}).get("run_outcome")
                or rec.get("outcome")
                or manifest.get("final_state")
                or "UNKNOWN"
            )
            verified = bool(
                (ho_meta or {}).get("verified_for_scope") or outcome == "VERIFIED_FOR_SCOPE"
            )
            cands = (
                _load_json_safe(rdir / "candidates.json")
                if (rdir / "candidates.json").exists()
                else []
            )
            exps = (
                _load_json_safe(rdir / "experiments.json")
                if (rdir / "experiments.json").exists()
                else []
            )
            budget_used = manifest.get("budget_consumption", {}) or {}
            events_path = rdir / "events.jsonl"
            first_ts = "2026-12-03T00:00:00Z"
            parsed_events: list[dict[str, Any]] = []
            if events_path.exists():
                for line in events_path.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    parsed_events.append(ev)
                if parsed_events:
                    first_ts = str(parsed_events[0].get("timestamp_utc") or first_ts)

            receipt_file = rdir / "receipt.json"
            receipt_id: str | None = (ho_meta or {}).get("receipt_id")
            if receipt_file.exists():
                rcpt = _load_json_safe(receipt_file)
                receipt_id = str(rcpt.get("receipt_id") or receipt_id or run_id)
                rel_r = self._safe_rel(receipt_file)
                self._db.upsert_receipt(
                    {
                        "receipt_id": receipt_id,
                        "run_id": run_id,
                        "scenario_id": scenario_id,
                        "strategy_name": strategy_name,
                        "provenance": provenance.value,
                        "checkpoint": checkpoint,
                        "verified_for_scope": bool(rcpt.get("verified_for_scope", False)),
                        "final_verdict": str(rcpt.get("final_verdict", outcome)),
                        "receipt_digest": str(rcpt.get("receipt_digest", "")),
                        "rel_path": rel_r,
                        "summary": sanitize_payload(rcpt, workspace_root=self._root),
                    }
                )
                self._register_artifact(
                    artifact_id=f"art-rcpt-{receipt_id}",
                    artifact_type="verification_receipt",
                    title=f"Verification Receipt ({receipt_id})",
                    checkpoint=checkpoint,
                    provenance=provenance,
                    path=receipt_file,
                    related_run_id=run_id,
                )
                receipts_count += 1

            rel_rdir = self._safe_rel(rdir)
            split_val = default_split or split_by_task.get(scenario_id)
            self._db.upsert_agent_run(
                {
                    "run_id": run_id,
                    "scenario_id": scenario_id,
                    "strategy_name": strategy_name,
                    "provider_name": provider_name,
                    "model_id": model_id,
                    "provenance": provenance.value,
                    "checkpoint": checkpoint,
                    "protocol_version": str(
                        manifest.get("prompt_version") or (ho_meta or {}).get("protocol_id") or pver
                    ),
                    "dataset_split": split_val,
                    "repair_representation": str(
                        cfg.get("repair_representation") or "ast-guided-v1"
                    ),
                    "final_state": str(manifest.get("final_state", "")),
                    "outcome": outcome,
                    "termination_reason": str(manifest.get("termination_reason", "")),
                    "verified_for_scope": verified,
                    "is_mock_run": is_mock,
                    "is_control": scenario_id in ctrl_tasks,
                    "created_utc": (ho_meta or {}).get("start_timestamp") or first_ts,
                    "run_dir": rel_rdir,
                    "summary": sanitize_payload(
                        {
                            "model_calls": budget_used.get(
                                "model_calls", (ho_meta or {}).get("model_calls", 0)
                            ),
                            "tool_calls": budget_used.get("tool_calls", 0),
                            "candidate_attempts": len(cands),
                            "applicable_proposals": sum(
                                1 for c in cands if c.get("validation_passed")
                            ),
                            "dev_correctness_passed": any(
                                bool((e.get("correctness") or {}).get("all_required_passed"))
                                for e in exps
                            )
                            or bool((ho_meta or {}).get("dev_correctness_passed", False)),
                            "charged_units": budget_used.get(
                                "total_units_charged", (ho_meta or {}).get("charged_units", 0)
                            ),
                            "wall_clock_seconds": (ho_meta or {}).get("wall_clock_seconds"),
                            "measured_dev_cost": rec.get("measured_dev_cost"),
                            "measured_final_cost": rec.get("measured_final_cost"),
                            "receipt_id": receipt_id,
                            "budget": cfg.get("budget", {}),
                            "failure_categories": (ho_meta or {}).get("failure_categories", []),
                        },
                        workspace_root=self._root,
                    ),
                }
            )
            runs_count += 1
            for ev in parsed_events:
                ev_clean = sanitize_payload(ev, workspace_root=self._root)
                ev_clean["run_id"] = run_id
                if self._db.append_run_event(ev_clean):
                    events_count += 1

            self._register_artifact(
                artifact_id=f"art-run-{run_id}",
                artifact_type="agent_run",
                title=f"Agent Run Manifest ({run_id})",
                checkpoint=checkpoint,
                provenance=provenance,
                path=rdir / "manifest.json",
                related_run_id=run_id,
            )

        # Also ingest CP4 controlled reference receipts under checkpoints/CP4/receipts/controlled
        ctrl_rcpt_dir = self._root / "checkpoints" / "CP4" / "receipts" / "controlled"
        if ctrl_rcpt_dir.exists():
            for rfile in sorted(ctrl_rcpt_dir.glob("*.json")):
                rcpt = _load_json_safe(rfile)
                rid = str(rcpt.get("receipt_id") or rfile.stem)
                self._db.upsert_receipt(
                    {
                        "receipt_id": rid,
                        "run_id": str(rcpt.get("run_id") or rfile.stem),
                        "scenario_id": str(rcpt.get("scenario_id") or "MF-001"),
                        "strategy_name": str(rcpt.get("strategy_name") or "controlled_reference"),
                        "provenance": ProvenanceCategory.CONTROLLED_REFERENCE_RUN.value,
                        "checkpoint": "CP4",
                        "verified_for_scope": bool(rcpt.get("verified_for_scope", False)),
                        "final_verdict": str(rcpt.get("final_verdict", "VERIFIED_FOR_SCOPE")),
                        "receipt_digest": str(rcpt.get("receipt_digest", "")),
                        "rel_path": self._safe_rel(rfile),
                        "summary": sanitize_payload(rcpt, workspace_root=self._root),
                    }
                )
                self._register_artifact(
                    artifact_id=f"art-rcpt-{rid}",
                    artifact_type="verification_receipt",
                    title=f"Controlled Reference Receipt ({rid})",
                    checkpoint="CP4",
                    provenance=ProvenanceCategory.CONTROLLED_REFERENCE_RUN,
                    path=rfile,
                )
                receipts_count += 1

        return runs_count, events_count, receipts_count

    def _ingest_summary_artifacts(self) -> int:
        count = 0
        for cp in ("CP1", "CP2", "CP3", "CP4", "CP5", "CP6"):
            cp_dir = self._root / "checkpoints" / cp
            if not cp_dir.exists():
                continue
            for name, atype, title in (
                ("REPORT.md", "benchmark_report", f"{cp} Report"),
                ("verification.json", "verification_report", f"{cp} Verification Gates"),
                ("source_manifest.json", "source_manifest", f"{cp} Source Manifest"),
                ("DATASET_CARD.md", "benchmark_report", f"{cp} Dataset Card"),
                ("RESEARCH_LIMITATIONS.md", "benchmark_report", f"{cp} Research Limitations"),
            ):
                p = cp_dir / name
                if p.exists():
                    count += self._register_artifact(
                        artifact_id=f"art-{cp.lower()}-{name.replace('.', '-')}",
                        artifact_type=atype,
                        title=title,
                        checkpoint=cp,
                        provenance=ProvenanceCategory.HISTORICAL_BENCHMARK_RESULT,
                        path=p,
                    )
            for fname in cp_dir.glob("*protocol*.json"):
                count += self._register_artifact(
                    artifact_id=f"art-{cp.lower()}-{fname.stem}",
                    artifact_type="experiment_protocol",
                    title=f"{cp} Protocol ({fname.name})",
                    checkpoint=cp,
                    provenance=ProvenanceCategory.HISTORICAL_BENCHMARK_RESULT,
                    path=fname,
                )
            res_dir = cp_dir / "results"
            if res_dir.exists():
                for rf in sorted(res_dir.iterdir()):
                    if rf.is_file() and rf.suffix in ALLOWED_ARTIFACT_SUFFIXES:
                        atype = "statistical_analysis" if "stat" in rf.name else "experiment_record"
                        if rf.suffix == ".csv":
                            atype = "benchmark_summary_csv"
                        count += self._register_artifact(
                            artifact_id=f"art-{cp.lower()}-res-{rf.stem}",
                            artifact_type=atype,
                            title=f"{cp} Result ({rf.name})",
                            checkpoint=cp,
                            provenance=ProvenanceCategory.HISTORICAL_BENCHMARK_RESULT,
                            path=rf,
                        )
        return count

    def _safe_rel(self, path: Path) -> str:
        resolved = path.resolve()
        if resolved.is_relative_to(self._root):
            return resolved.relative_to(self._root).as_posix()
        return sanitize_text_for_client(str(resolved), workspace_root=self._root)
