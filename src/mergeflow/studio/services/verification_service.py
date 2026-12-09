"""Verification center, CP4 performance benchmarks, 9-condition gating, and receipt verification."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mergeflow.studio.config import StudioConfig
from mergeflow.studio.errors import StudioError
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import ProvenanceCategory, ReceiptReviewRequest
from mergeflow.studio.security import sanitize_payload
from mergeflow.verification.receipts import verify_receipt


class VerificationService:
    """Connects Verification Center, Performance Lab, and Evidence Receipts to real artifacts."""

    def __init__(self, *, config: StudioConfig, persistence: StudioPersistence) -> None:
        self._cfg = config
        self._db = persistence

    def _root(self) -> Path:
        return self._cfg.resolved_workspace_root()

    @staticmethod
    def _load_json(path: Path, default: Any = None) -> Any:
        if not path.exists():
            return {} if default is None else default
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))

    # --- Performance Lab (CP4 paired statistical + broker measurements) ---
    def list_performance_comparisons(self) -> list[dict[str, Any]]:
        root = self._root()
        stats = self._load_json(
            root / "checkpoints" / "CP4" / "results" / "statistical_analysis.json", {}
        )
        meas = self._load_json(
            root / "checkpoints" / "CP4" / "results" / "benchmark_measurements.json", {}
        )

        meas_by_sid = {
            str(s.get("scenario_id")): s for s in meas.get("scenarios", []) if isinstance(s, dict)
        }
        items: list[dict[str, Any]] = []
        for s in stats.get("scenario_summaries", []):
            sid = str(s.get("scenario_id"))
            ref_id = str(s.get("reference_id", ""))
            cand_id = str(s.get("candidate_id", ""))
            m_info = meas_by_sid.get(sid, {})
            raw_obs = m_info.get("raw_observations", [])
            first_valid = next(
                (o for o in raw_obs if o.get("reference_valid") and o.get("candidate_valid")),
                raw_obs[0] if raw_obs else {},
            )
            ref_q = first_valid.get("reference_query_cost")
            cand_q = first_valid.get("candidate_query_cost")
            comp = s.get("comparison", {})
            items.append(
                {
                    "comparison_id": f"cp4-{sid}",
                    "scenario_id": sid,
                    "reference_id": ref_id,
                    "candidate_id": cand_id,
                    "provenance": ProvenanceCategory.CONTROLLED_REFERENCE_RUN.value,
                    "checkpoint": "CP4",
                    "label": "Controlled human-authored reference comparison (Ollama idle)",
                    "protocol_version": stats.get(
                        "benchmark_protocol_version", "cp4-bench-proto-v1"
                    ),
                    "measurement_convention": "cp4-broker-query-count-v1",
                    "comparable_correctness_verified": bool(
                        s.get("comparable_correctness_verified")
                    ),
                    "statistical_verdict": s.get("statistical_verdict"),
                    "reference_query_cost": ref_q,
                    "candidate_query_cost": cand_q,
                    "median_paired_relative_change": comp.get("median_paired_relative_change"),
                    "ratio_of_aggregate_medians": comp.get("ratio_of_aggregate_medians"),
                    "rel_change_bootstrap_ci": comp.get("rel_change_bootstrap_ci"),
                    "diff_bootstrap_ci": comp.get("diff_bootstrap_ci"),
                    "reference_stats": s.get("reference_stats"),
                    "candidate_stats": s.get("candidate_stats"),
                    "valid_pairs": comp.get("valid_pairs"),
                    "total_pairs": comp.get("total_pairs"),
                    "sample_count": len(raw_obs),
                }
            )
        return sanitize_payload(items, workspace_root=root)

    def get_performance_comparison(self, comparison_id: str) -> dict[str, Any]:
        for item in self.list_performance_comparisons():
            if item["comparison_id"] == comparison_id:
                return item
        raise StudioError(
            code="COMPARISON_NOT_FOUND",
            message=f"Unknown performance comparison: {comparison_id}",
            status_code=404,
        )

    def get_performance_samples(self, comparison_id: str) -> dict[str, Any]:
        comp = self.get_performance_comparison(comparison_id)
        sid = comp["scenario_id"]
        root = self._root()
        meas = self._load_json(
            root / "checkpoints" / "CP4" / "results" / "benchmark_measurements.json", {}
        )
        match = next(
            (s for s in meas.get("scenarios", []) if str(s.get("scenario_id")) == sid),
            None,
        )
        samples = match.get("raw_observations", []) if match else []
        return sanitize_payload(
            {
                "comparison_id": comparison_id,
                "scenario_id": sid,
                "provenance": ProvenanceCategory.CONTROLLED_REFERENCE_RUN.value,
                "spec": match.get("spec", {}) if match else {},
                "samples": samples,
            },
            workspace_root=root,
        )

    # --- Verification Center (9-condition acceptance & local review markers) ---
    def list_verification_results(self) -> list[dict[str, Any]]:
        root = self._root()
        results: list[dict[str, Any]] = []

        # 1. Final evaluations from agent runs (CP5/CP6/CP4)
        for run in self._db.list_agent_runs(limit=150):
            rpath = Path(run["run_dir"])
            if not rpath.is_absolute():
                rpath = root / rpath
            fpath = rpath / "final_evaluation.json"
            if not fpath.exists():
                continue
            fe = self._load_json(fpath, {})
            acc = fe.get("structured_acceptance")
            fin_eval = fe.get("final_evaluation")
            rec = fe.get("recommendation") or {}
            # Only surface runs that evaluated a candidate or finished verification cleanly
            if acc is None and fin_eval is None and not rec:
                continue
            vid = f"ver-run-{run['run_id']}"
            marker = self._db.get_review_marker(vid)
            results.append(
                {
                    "verification_id": vid,
                    "run_id": run["run_id"],
                    "scenario_id": run["scenario_id"],
                    "candidate_id": rec.get("selected_candidate_id")
                    or (fin_eval or {}).get("candidate_id"),
                    "provenance": run["provenance"],
                    "checkpoint": run["checkpoint"],
                    "dataset_split": run.get("dataset_split"),
                    "verified_for_scope": bool(run["verified_for_scope"]),
                    "final_outcome": (fin_eval or {}).get("outcome") or run["outcome"],
                    "measured_dev_cost": rec.get("measured_dev_cost"),
                    "measured_final_cost": rec.get("measured_final_cost"),
                    "receipt_id": (run.get("summary") or {}).get("receipt_id"),
                    "structured_acceptance": acc,
                    "human_review": marker,
                }
            )

        # 2. Controlled reference independent grading (CP4)
        ig = self._load_json(
            root / "checkpoints" / "CP4" / "results" / "independent_grading.json", {}
        )
        for idx, item in enumerate(ig.get("graded_cases", [])):
            fe = item.get("final_evaluation") or {}
            acc = item.get("structured_acceptance")
            vid = f"ver-cp4-ctrl-{idx + 1}"
            marker = self._db.get_review_marker(vid)
            results.append(
                {
                    "verification_id": vid,
                    "run_id": None,
                    "scenario_id": fe.get("scenario_id", ""),
                    "candidate_id": fe.get("candidate_id", ""),
                    "provenance": ProvenanceCategory.CONTROLLED_REFERENCE_RUN.value,
                    "checkpoint": "CP4",
                    "dataset_split": "development",
                    "verified_for_scope": bool((acc or {}).get("accepted", False)),
                    "final_outcome": fe.get("outcome", "UNKNOWN"),
                    "measured_dev_cost": None,
                    "measured_final_cost": (
                        (fe.get("workload") or {}).get("measurement") or {}
                    ).get("primary_cost"),
                    "receipt_id": None,
                    "structured_acceptance": acc,
                    "human_review": marker,
                }
            )
        return sanitize_payload(results, workspace_root=root)

    def get_verification_result(self, verification_id: str) -> dict[str, Any]:
        for item in self.list_verification_results():
            if item["verification_id"] == verification_id:
                return item
        raise StudioError(
            code="VERIFICATION_NOT_FOUND",
            message=f"Unknown verification record: {verification_id}",
            status_code=404,
        )

    def set_human_review(self, verification_id: str, req: ReceiptReviewRequest) -> dict[str, Any]:
        self.get_verification_result(verification_id)
        marker = self._db.set_review_marker(
            verification_id, reviewed=req.reviewed, reviewer_note=req.reviewer_note
        )
        return {
            **marker,
            "local_review_only": True,
            "note": (
                "Local human review marker saved in Studio SQLite; no Git merge or push performed."
            ),
        }

    # --- Receipts ---
    def list_receipts(self) -> list[dict[str, Any]]:
        return self._db.list_receipts()

    def get_receipt(self, receipt_id: str) -> dict[str, Any]:
        rec = self._db.get_receipt(receipt_id)
        if rec is None:
            raise StudioError(
                code="RECEIPT_NOT_FOUND",
                message=f"Unknown receipt: {receipt_id}",
                status_code=404,
            )
        return rec

    def verify_receipt_live(self, receipt_id: str) -> dict[str, Any]:
        rec = self.get_receipt(receipt_id)
        root = self._root()
        rcpt_path = (root / rec["rel_path"]).resolve()
        if not rcpt_path.exists():
            raise StudioError(
                code="RECEIPT_FILE_MISSING",
                message=f"Receipt artifact missing at {rec['rel_path']}.",
                status_code=404,
            )
        res = verify_receipt(rcpt_path, base_dir=rcpt_path.parent)
        self._db.update_receipt_verification(receipt_id, res.status.value)
        return sanitize_payload(
            {
                "receipt_id": receipt_id,
                "status": res.status.value,
                "valid": res.valid,
                "schema_version": rec.get("summary", {}).get(
                    "receipt_schema_version", "cp4-verification-receipt-v1"
                ),
                "expected_digest": res.expected_digest,
                "computed_digest": res.computed_digest,
                "recomputed_verified_for_scope": res.recomputed_verified_for_scope,
                "stored_verified_for_scope": res.stored_verified_for_scope,
                "failures": list(res.failures),
                "verified_at_utc": self._db.get_receipt(receipt_id)["last_verified_utc"],
                "signature_disclaimer": (
                    "Canonical SHA-256 integrity receipt establishes internal consistency only; "
                    "not a PKI/HSM cryptographic signature."
                ),
            },
            workspace_root=root,
        )
