"""Deterministic canonical verification receipts and independent receipt verification (§49-52)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mergeflow.execution.models import ExecutionStatus
from mergeflow.models import (
    CorrectnessObservation,
    MetricType,
    QueryMeasurement,
    WorkloadObservation,
    serialize_value,
)
from mergeflow.verification.acceptance import evaluate_structured_acceptance
from mergeflow.verification.models import (
    PerformanceGatePolicy,
    ReceiptVerificationResult,
    ReceiptVerificationStatus,
    StructuredAcceptanceResult,
    VerificationReceipt,
)

RECEIPT_SCHEMA_VERSION = "cp4-verification-receipt-v1"


def _reject_nan(tok: str) -> Any:
    raise ValueError(f"Non-finite JSON constant in receipt: {tok!r}")


def canonical_receipt_digest(receipt_dict: dict[str, Any]) -> str:
    """Compute canonical SHA-256 over serialized receipt omitting ``receipt_digest``."""
    cleaned = {k: v for k, v in serialize_value(receipt_dict).items() if k != "receipt_digest"}
    canonical = json.dumps(
        cleaned,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def hash_relative_artifacts(
    base_dir: Path, rel_paths: tuple[str, ...] | list[str]
) -> dict[str, str]:
    """Hash referenced evidence artifacts using safe repository/bundle-relative keys."""
    hashes: dict[str, str] = {}
    for rel in sorted(dict.fromkeys(rel_paths)):
        p = Path(rel)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"Artifact path must be safe and relative: {rel!r}")
        full = base_dir / p
        if full.is_file():
            hashes[p.as_posix()] = hashlib.sha256(full.read_bytes()).hexdigest()
    return hashes


def build_verification_receipt(
    *,
    receipt_id: str,
    run_id: str,
    scenario_id: str,
    strategy_name: str,
    provider_name: str,
    model_id: str,
    model_artifact_identity: dict[str, Any],
    immutable_revision_identities: dict[str, str | None],
    selected_candidate_id: str,
    selected_patch_hash: str,
    candidate_content_hash: str,
    source_manifest_identity: str,
    experiment_protocol_hash: str,
    dev_spec_identity: str,
    final_spec_identity: str,
    workload_identities: dict[str, str],
    execution_environment_identity: dict[str, Any],
    resource_measurement_convention: str,
    correctness: CorrectnessObservation | None,
    workload: WorkloadObservation | None,
    acceptance: StructuredAcceptanceResult,
    execution_status: ExecutionStatus,
    canary_verified: bool,
    candidate_identity_valid: bool,
    execution_policy_valid: bool,
    statistical_performance_evidence: dict[str, Any] | None = None,
    artifact_hashes: dict[str, str] | None = None,
    verification_limitations: tuple[str, ...] = (),
    generated_utc: str | None = None,
) -> VerificationReceipt:
    """Create a canonical digested VerificationReceipt binding observations and verdict."""
    corr_dict = serialize_value(correctness) if correctness is not None else None
    wl_dict = serialize_value(workload) if workload is not None else None
    raw_res = {
        "execution_status": execution_status.value,
        "canary_verified": bool(canary_verified),
        "candidate_identity_valid": bool(candidate_identity_valid),
        "execution_policy_valid": bool(execution_policy_valid),
        "frozen_query_budget": int(acceptance.frozen_query_budget),
        "measured_query_cost": acceptance.measured_query_cost,
        "workload": wl_dict,
    }
    ts = generated_utc or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    default_lims = (
        "Bounded synthetic integration scenario contract only; not proof of universal safety.",
        "Unkeyed SHA-256 digest detects modification against a known digest without signing keys.",
    )
    lims = verification_limitations or default_lims

    # Validate relative keys in artifact_hashes
    rel_hashes: dict[str, str] = {}
    for rel_k, hex_v in sorted((artifact_hashes or {}).items()):
        p = Path(rel_k)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError(f"Receipt artifact path must be relative: {rel_k!r}")
        rel_hashes[p.as_posix()] = str(hex_v)

    draft = VerificationReceipt(
        receipt_schema_version=RECEIPT_SCHEMA_VERSION,
        receipt_id=receipt_id,
        run_id=run_id,
        scenario_id=scenario_id,
        strategy_name=strategy_name,
        provider_name=provider_name,
        model_id=model_id,
        model_artifact_identity=dict(model_artifact_identity),
        immutable_revision_identities=dict(immutable_revision_identities),
        selected_candidate_id=selected_candidate_id,
        selected_patch_hash=selected_patch_hash,
        candidate_content_hash=candidate_content_hash,
        source_manifest_identity=source_manifest_identity,
        experiment_protocol_hash=experiment_protocol_hash,
        dev_spec_identity=dev_spec_identity,
        final_spec_identity=final_spec_identity,
        workload_identities=dict(workload_identities),
        execution_environment_identity=dict(execution_environment_identity),
        resource_measurement_convention=resource_measurement_convention,
        correctness_observations={"correctness": corr_dict},
        resource_measurements=raw_res,
        statistical_performance_evidence=(
            serialize_value(statistical_performance_evidence)
            if statistical_performance_evidence is not None
            else None
        ),
        acceptance_policy=acceptance.performance_policy.value,
        acceptance_conditions=serialize_value(acceptance.conditions),
        final_verdict=acceptance.verdict_label,
        verified_for_scope=acceptance.verified_for_scope,
        rejection_reasons=tuple(r.value for r in acceptance.rejection_reasons),
        artifact_hashes=rel_hashes,
        verification_limitations=tuple(lims),
        human_review_required=True,
        generated_utc=ts,
        receipt_digest="",
    )
    digest = canonical_receipt_digest(serialize_value(draft))
    return VerificationReceipt(
        receipt_schema_version=draft.receipt_schema_version,
        receipt_id=draft.receipt_id,
        run_id=draft.run_id,
        scenario_id=draft.scenario_id,
        strategy_name=draft.strategy_name,
        provider_name=draft.provider_name,
        model_id=draft.model_id,
        model_artifact_identity=draft.model_artifact_identity,
        immutable_revision_identities=draft.immutable_revision_identities,
        selected_candidate_id=draft.selected_candidate_id,
        selected_patch_hash=draft.selected_patch_hash,
        candidate_content_hash=draft.candidate_content_hash,
        source_manifest_identity=draft.source_manifest_identity,
        experiment_protocol_hash=draft.experiment_protocol_hash,
        dev_spec_identity=draft.dev_spec_identity,
        final_spec_identity=draft.final_spec_identity,
        workload_identities=draft.workload_identities,
        execution_environment_identity=draft.execution_environment_identity,
        resource_measurement_convention=draft.resource_measurement_convention,
        correctness_observations=draft.correctness_observations,
        resource_measurements=draft.resource_measurements,
        statistical_performance_evidence=draft.statistical_performance_evidence,
        acceptance_policy=draft.acceptance_policy,
        acceptance_conditions=draft.acceptance_conditions,
        final_verdict=draft.final_verdict,
        verified_for_scope=draft.verified_for_scope,
        rejection_reasons=draft.rejection_reasons,
        artifact_hashes=draft.artifact_hashes,
        verification_limitations=draft.verification_limitations,
        human_review_required=draft.human_review_required,
        generated_utc=draft.generated_utc,
        signature_disclaimer=draft.signature_disclaimer,
        receipt_digest=digest,
    )


def write_verification_receipt(receipt: VerificationReceipt, out_path: Path) -> Path:
    """Persist ``receipt`` deterministically as UTF-8 JSON."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(
            serialize_value(receipt),
            indent=2,
            sort_keys=True,
            ensure_ascii=True,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return out_path


def _reconstruct_correctness(raw_corr: Any) -> CorrectnessObservation | None:
    if not isinstance(raw_corr, dict):
        return None
    return CorrectnessObservation(
        target_id=str(raw_corr.get("target_id", "")),
        execution_valid=bool(raw_corr["execution_valid"]),
        all_required_passed=bool(raw_corr["all_required_passed"]),
        protected_preserved=bool(raw_corr["protected_preserved"]),
        applicable_tests=tuple(str(x) for x in raw_corr.get("applicable_tests", [])),
        passed_tests=tuple(str(x) for x in raw_corr.get("passed_tests", [])),
        failed_tests=tuple(str(x) for x in raw_corr.get("failed_tests", [])),
        inapplicable_tests=tuple(str(x) for x in raw_corr.get("inapplicable_tests", [])),
        missing_tests=tuple(str(x) for x in raw_corr.get("missing_tests", [])),
        results=(),
        error_diagnostic=str(raw_corr.get("error_diagnostic", "")),
    )


def _reconstruct_workload(raw_wl: Any) -> WorkloadObservation | None:
    if not isinstance(raw_wl, dict):
        return None
    raw_m = raw_wl.get("measurement")
    meas: QueryMeasurement | None = None
    if isinstance(raw_m, dict):
        meas = QueryMeasurement(
            metric_type=MetricType(str(raw_m["metric_type"])),
            primary_cost=int(raw_m["primary_cost"]),
            reads=int(raw_m["reads"]),
            inserts=int(raw_m["inserts"]),
            updates=int(raw_m["updates"]),
            deletes=int(raw_m["deletes"]),
            writes=int(raw_m["writes"]),
            transactions=int(raw_m["transactions"]),
            ddl_or_pragma=int(raw_m["ddl_or_pragma"]),
            other=int(raw_m["other"]),
            total_measured_statements=int(raw_m["total_measured_statements"]),
            setup_statements=int(raw_m.get("setup_statements", 0)),
            warmup_statements=int(raw_m.get("warmup_statements", 0)),
            convention_id=str(raw_m["convention_id"]),
            phase_breakdown=(),
        )
    return WorkloadObservation(
        target_id=str(raw_wl.get("target_id", "")),
        workload_id=str(raw_wl.get("workload_id", "")),
        valid=bool(raw_wl["valid"]),
        measurement=meas,
        error_diagnostic=str(raw_wl.get("error_diagnostic", "")),
    )


_REQUIRED_RECEIPT_FIELDS = frozenset(
    {
        "receipt_schema_version",
        "receipt_id",
        "run_id",
        "scenario_id",
        "selected_candidate_id",
        "selected_patch_hash",
        "candidate_content_hash",
        "experiment_protocol_hash",
        "acceptance_policy",
        "acceptance_conditions",
        "correctness_observations",
        "resource_measurements",
        "final_verdict",
        "verified_for_scope",
        "artifact_hashes",
        "receipt_digest",
    }
)


def verify_receipt(
    receipt_path: Path,
    *,
    base_dir: Path | None = None,
    expected_candidate_content_hash: str | None = None,
    expected_protocol_hash: str | None = None,
) -> ReceiptVerificationResult:
    """Independently verify schema, SHA-256 digests, artifacts, and recomputed verdict (§51)."""
    if not receipt_path.is_file():
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.ARTIFACT_MISSING,
            valid=False,
            receipt_id=None,
            expected_digest=None,
            computed_digest=None,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=None,
            failures=(f"Receipt file missing: {receipt_path.name}",),
        )

    try:
        raw_obj = json.loads(receipt_path.read_text(encoding="utf-8"), parse_constant=_reject_nan)
    except Exception as exc:  # noqa: BLE001
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.RECEIPT_INVALID,
            valid=False,
            receipt_id=None,
            expected_digest=None,
            computed_digest=None,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=None,
            failures=(f"Malformed receipt JSON: {exc}",),
        )

    if not isinstance(raw_obj, dict):
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.RECEIPT_INVALID,
            valid=False,
            receipt_id=None,
            expected_digest=None,
            computed_digest=None,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=None,
            failures=("Receipt root must be a JSON object",),
        )

    schema_ver = raw_obj.get("receipt_schema_version")
    if schema_ver != RECEIPT_SCHEMA_VERSION:
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.UNSUPPORTED_SCHEMA,
            valid=False,
            receipt_id=str(raw_obj.get("receipt_id")) if raw_obj.get("receipt_id") else None,
            expected_digest=raw_obj.get("receipt_digest"),
            computed_digest=None,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=raw_obj.get("verified_for_scope"),
            failures=(f"Unsupported receipt schema version: {schema_ver!r}",),
        )

    missing_fields = sorted(_REQUIRED_RECEIPT_FIELDS - set(raw_obj.keys()))
    if missing_fields:
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.RECEIPT_INVALID,
            valid=False,
            receipt_id=str(raw_obj.get("receipt_id", "")),
            expected_digest=raw_obj.get("receipt_digest"),
            computed_digest=None,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=raw_obj.get("verified_for_scope"),
            failures=(f"Missing required receipt fields: {missing_fields}",),
        )

    receipt_id = str(raw_obj["receipt_id"])
    stored_digest = str(raw_obj["receipt_digest"])
    computed_digest = canonical_receipt_digest(raw_obj)
    stored_verified = bool(raw_obj["verified_for_scope"])
    if stored_digest != computed_digest:
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.HASH_MISMATCH,
            valid=False,
            receipt_id=receipt_id,
            expected_digest=stored_digest,
            computed_digest=computed_digest,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=stored_verified,
            failures=("Receipt digest mismatch against canonical contents",),
        )

    if expected_candidate_content_hash is not None and (
        raw_obj.get("candidate_content_hash") != expected_candidate_content_hash
    ):
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.HASH_MISMATCH,
            valid=False,
            receipt_id=receipt_id,
            expected_digest=stored_digest,
            computed_digest=computed_digest,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=stored_verified,
            failures=("Candidate content hash does not match expected identity",),
        )

    if expected_protocol_hash is not None and (
        raw_obj.get("experiment_protocol_hash") != expected_protocol_hash
    ):
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.HASH_MISMATCH,
            valid=False,
            receipt_id=receipt_id,
            expected_digest=stored_digest,
            computed_digest=computed_digest,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=stored_verified,
            failures=("Experiment protocol hash does not match expected protocol",),
        )

    # Check referenced artifacts on disk
    art_root = base_dir if base_dir is not None else Path(".")
    art_hashes = raw_obj.get("artifact_hashes", {})
    if not isinstance(art_hashes, dict):
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.RECEIPT_INVALID,
            valid=False,
            receipt_id=receipt_id,
            expected_digest=stored_digest,
            computed_digest=computed_digest,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=stored_verified,
            failures=("artifact_hashes must be an object",),
        )

    checked_arts: dict[str, str] = {}
    for rel_str, expected_art_sha in art_hashes.items():
        rel_p = Path(str(rel_str))
        if rel_p.is_absolute() or ".." in rel_p.parts or str(rel_str).startswith("/Users/"):
            return ReceiptVerificationResult(
                status=ReceiptVerificationStatus.RECEIPT_INVALID,
                valid=False,
                receipt_id=receipt_id,
                expected_digest=stored_digest,
                computed_digest=computed_digest,
                recomputed_verified_for_scope=None,
                stored_verified_for_scope=stored_verified,
                failures=(f"Non-relative or private artifact path in receipt: {rel_str!r}",),
            )
        target = art_root / rel_p
        if not target.is_file():
            return ReceiptVerificationResult(
                status=ReceiptVerificationStatus.ARTIFACT_MISSING,
                valid=False,
                receipt_id=receipt_id,
                expected_digest=stored_digest,
                computed_digest=computed_digest,
                recomputed_verified_for_scope=None,
                stored_verified_for_scope=stored_verified,
                failures=(f"Referenced artifact missing: {rel_p.as_posix()}",),
                checked_artifacts=checked_arts,
            )
        actual_sha = hashlib.sha256(target.read_bytes()).hexdigest()
        checked_arts[rel_p.as_posix()] = actual_sha
        if actual_sha != str(expected_art_sha):
            return ReceiptVerificationResult(
                status=ReceiptVerificationStatus.HASH_MISMATCH,
                valid=False,
                receipt_id=receipt_id,
                expected_digest=stored_digest,
                computed_digest=computed_digest,
                recomputed_verified_for_scope=None,
                stored_verified_for_scope=stored_verified,
                failures=(f"Artifact hash mismatch for {rel_p.as_posix()}",),
                checked_artifacts=checked_arts,
            )

    # Recompute acceptance decision independently from recorded raw evidence!
    try:
        corr = _reconstruct_correctness(raw_obj["correctness_observations"].get("correctness"))
        res_m = raw_obj["resource_measurements"]
        wl = _reconstruct_workload(res_m.get("workload"))
        policy = PerformanceGatePolicy(str(raw_obj["acceptance_policy"]))
        exec_status = ExecutionStatus(str(res_m["execution_status"]))
        stat_ev = raw_obj.get("statistical_performance_evidence")
        lat_dec = (
            str(stat_ev.get("latency_decision"))
            if isinstance(stat_ev, dict) and stat_ev.get("latency_decision")
            else None
        )
        recomputed = evaluate_structured_acceptance(
            candidate_identity_valid=bool(res_m["candidate_identity_valid"]),
            execution_policy_valid=bool(res_m["execution_policy_valid"]),
            execution_status=exec_status,
            canary_verified=bool(res_m["canary_verified"]),
            correctness=corr,
            workload=wl,
            frozen_query_budget=int(res_m["frozen_query_budget"]),
            performance_policy=policy,
            latency_decision=lat_dec,
        )
    except Exception as exc:  # noqa: BLE001
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.RECEIPT_INVALID,
            valid=False,
            receipt_id=receipt_id,
            expected_digest=stored_digest,
            computed_digest=computed_digest,
            recomputed_verified_for_scope=None,
            stored_verified_for_scope=stored_verified,
            failures=(f"Could not recompute acceptance from raw receipt evidence: {exc}",),
            checked_artifacts=checked_arts,
        )

    stored_conds = raw_obj.get("acceptance_conditions", {})
    recomp_conds = serialize_value(recomputed.conditions)
    if (
        recomputed.verified_for_scope != stored_verified
        or recomputed.verdict_label != str(raw_obj["final_verdict"])
        or stored_conds != recomp_conds
    ):
        return ReceiptVerificationResult(
            status=ReceiptVerificationStatus.VERDICT_INCONSISTENT,
            valid=False,
            receipt_id=receipt_id,
            expected_digest=stored_digest,
            computed_digest=computed_digest,
            recomputed_verified_for_scope=recomputed.verified_for_scope,
            stored_verified_for_scope=stored_verified,
            failures=(
                f"Stored verdict ({raw_obj['final_verdict']}, verified={stored_verified}) "
                f"disagrees with recomputed verdict ({recomputed.verdict_label}, "
                f"verified={recomputed.verified_for_scope})"
            ),
            checked_artifacts=checked_arts,
        )

    return ReceiptVerificationResult(
        status=ReceiptVerificationStatus.RECEIPT_VALID,
        valid=True,
        receipt_id=receipt_id,
        expected_digest=stored_digest,
        computed_digest=computed_digest,
        recomputed_verified_for_scope=recomputed.verified_for_scope,
        stored_verified_for_scope=stored_verified,
        failures=(),
        checked_artifacts=checked_arts,
    )
