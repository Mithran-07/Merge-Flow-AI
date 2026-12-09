"""Tests for CP4 canonical SHA-256 verification receipts and independent verification."""

from __future__ import annotations

import json
from pathlib import Path

from mergeflow.execution.models import ExecutionStatus
from mergeflow.models import (
    CorrectnessObservation,
    MetricType,
    QueryMeasurement,
    WorkloadObservation,
)
from mergeflow.verification.acceptance import evaluate_structured_acceptance
from mergeflow.verification.models import ReceiptVerificationStatus
from mergeflow.verification.receipts import (
    build_verification_receipt,
    canonical_receipt_digest,
    verify_receipt,
    write_verification_receipt,
)


def _sample_receipt(base_dir: Path) -> Path:
    art_file = base_dir / "evidence" / "notes.json"
    art_file.parent.mkdir(parents=True, exist_ok=True)
    art_file.write_text('{"ok": true}\n', encoding="utf-8")

    import hashlib

    art_sha = hashlib.sha256(art_file.read_bytes()).hexdigest()
    corr = CorrectnessObservation(
        target_id="MF-001-C5",
        execution_valid=True,
        all_required_passed=True,
        protected_preserved=True,
        applicable_tests=("mf001_final_multi_category",),
        passed_tests=("mf001_final_multi_category",),
        failed_tests=(),
        inapplicable_tests=(),
        missing_tests=(),
        results=(),
    )
    wl = WorkloadObservation(
        target_id="MF-001-C5",
        workload_id="mf001_final_wl_v1",
        valid=True,
        measurement=QueryMeasurement(
            metric_type=MetricType.READ_QUERIES,
            primary_cost=10,
            reads=10,
            inserts=0,
            updates=0,
            deletes=0,
            writes=0,
            transactions=0,
            ddl_or_pragma=0,
            other=0,
            total_measured_statements=10,
            setup_statements=13,
            warmup_statements=12,
            convention_id="cp4-broker-query-count-v1",
        ),
    )
    acc = evaluate_structured_acceptance(
        candidate_identity_valid=True,
        execution_policy_valid=True,
        execution_status=ExecutionStatus.COMPLETED,
        canary_verified=True,
        correctness=corr,
        workload=wl,
        frozen_query_budget=10,
    )
    rcpt = build_verification_receipt(
        receipt_id="rcpt-test-1",
        run_id="run-1",
        scenario_id="MF-001",
        strategy_name="graph_joint",
        provider_name="controlled",
        model_id="ref",
        model_artifact_identity={"model_id": "ref"},
        immutable_revision_identities={"XY": "abc123"},
        selected_candidate_id="MF-001-C5",
        selected_patch_hash="patch123",
        candidate_content_hash="tree123",
        source_manifest_identity="src123",
        experiment_protocol_hash="proto123",
        dev_spec_identity="dev123",
        final_spec_identity="fin123",
        workload_identities={"dev": "d", "final": "f"},
        execution_environment_identity={"backend": "hardened_trusted_evaluator"},
        resource_measurement_convention="cp4-broker-query-count-v1",
        correctness=corr,
        workload=wl,
        acceptance=acc,
        execution_status=ExecutionStatus.COMPLETED,
        canary_verified=True,
        candidate_identity_valid=True,
        execution_policy_valid=True,
        artifact_hashes={"evidence/notes.json": art_sha},
    )
    out = base_dir / "receipt.json"
    write_verification_receipt(rcpt, out)
    return out


def test_receipt_verify_valid_and_detects_all_tampering(tmp_path: Path) -> None:
    """Valid receipt verifies cleanly; any tampering, missing file, or forged verdict fails."""
    rpath = _sample_receipt(tmp_path)
    ok = verify_receipt(
        rpath,
        base_dir=tmp_path,
        expected_candidate_content_hash="tree123",
        expected_protocol_hash="proto123",
    )
    assert ok.valid is True
    assert ok.status == ReceiptVerificationStatus.RECEIPT_VALID
    assert ok.recomputed_verified_for_scope is True

    # Missing file
    missing = verify_receipt(tmp_path / "does_not_exist.json")
    assert missing.valid is False
    assert missing.status == ReceiptVerificationStatus.ARTIFACT_MISSING

    # Content hash mismatch
    ch_bad = verify_receipt(rpath, base_dir=tmp_path, expected_candidate_content_hash="wrong")
    assert ch_bad.valid is False
    assert ch_bad.status == ReceiptVerificationStatus.HASH_MISMATCH

    # Tampered receipt field without updating digest -> HASH_MISMATCH
    orig_data = json.loads(rpath.read_text(encoding="utf-8"))
    tampered = dict(orig_data)
    tampered["selected_candidate_id"] = "FORGED"
    tpath = tmp_path / "tampered.json"
    tpath.write_text(json.dumps(tampered), encoding="utf-8")
    t_res = verify_receipt(tpath, base_dir=tmp_path)
    assert t_res.valid is False
    assert t_res.status == ReceiptVerificationStatus.HASH_MISMATCH

    # Recompute digest on contradictory evidence (failing query cost + claimed VERIFIED_FOR_SCOPE)
    forged_verdict = json.loads(json.dumps(orig_data))
    forged_verdict["resource_measurements"]["workload"]["measurement"]["primary_cost"] = 999
    forged_verdict["receipt_digest"] = canonical_receipt_digest(forged_verdict)
    fpath = tmp_path / "forged_verdict.json"
    fpath.write_text(json.dumps(forged_verdict), encoding="utf-8")
    f_res = verify_receipt(fpath, base_dir=tmp_path)
    assert f_res.valid is False
    assert f_res.status == ReceiptVerificationStatus.VERDICT_INCONSISTENT

    # Referenced artifact modified on disk -> HASH_MISMATCH
    (tmp_path / "evidence" / "notes.json").write_text('{"ok": false}\n', encoding="utf-8")
    a_res = verify_receipt(rpath, base_dir=tmp_path)
    assert a_res.valid is False
    assert a_res.status == ReceiptVerificationStatus.HASH_MISMATCH

    # Referenced artifact deleted -> ARTIFACT_MISSING
    (tmp_path / "evidence" / "notes.json").unlink()
    m_res = verify_receipt(rpath, base_dir=tmp_path)
    assert m_res.valid is False
    assert m_res.status == ReceiptVerificationStatus.ARTIFACT_MISSING
