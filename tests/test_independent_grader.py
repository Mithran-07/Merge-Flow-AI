"""Tests for CP4 IndependentFinalGrader reconstruction, identity checks, and receipts."""

from __future__ import annotations

from mergeflow.execution.patch_validator import compute_sha256
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.trusted_evaluator import TrustedEvaluator
from mergeflow.execution.workspace import prepare_candidate_workspace
from mergeflow.models import RunOutcome
from mergeflow.pilot.scenarios import get_scenario
from mergeflow.repository.workspace import compute_unified_diff
from mergeflow.verification.independent_grader import IndependentFinalGrader
from mergeflow.verification.models import VerificationRejectionReason


def test_independent_grader_accepts_mf001_c5_and_rejects_dev_trap_c7() -> None:
    """C5 passes held-out independent final grading & earns valid receipt; C7 is rejected."""
    sc = get_scenario("MF-001")
    task, final_spec = build_sanitized_task_export("MF-001")
    grader = IndependentFinalGrader(TrustedEvaluator(use_subprocess_transport=True))

    c5 = next(c for c in sc.candidates if c.metadata.candidate_id == "MF-001-C5")
    with prepare_candidate_workspace(
        candidate_id="c5_hash",
        parent_ref=final_spec.combined_sha,
        parent_files=final_spec.combined_files,
        patch_diff=c5.patch_diff,
        patch_hash=c5.metadata.patch_hash,
        allowed_paths=final_spec.allowed_patch_paths,
    ) as (_d5, sp5):
        fin5, acc5, rcpt5 = grader.grade(
            final_spec=final_spec,
            candidate_id="MF-001-C5",
            parent_ref=final_spec.combined_sha,
            patch_diff=c5.patch_diff,
            patch_hash=c5.metadata.patch_hash,
            expected_content_hash=sp5.content_hash,
            run_id="test-c5",
            experiment_protocol_hash="proto-abc",
        )
    assert fin5.outcome == RunOutcome.VERIFIED_FOR_SCOPE
    assert acc5.verified_for_scope is True
    assert acc5.verdict_label == "VERIFIED_FOR_SCOPE"
    assert acc5.rejection_reasons == ()
    assert rcpt5.verified_for_scope is True
    assert rcpt5.candidate_content_hash == sp5.content_hash
    assert len(rcpt5.receipt_digest) == 64

    c7 = next(c for c in sc.candidates if c.metadata.candidate_id == "MF-001-C7")
    with prepare_candidate_workspace(
        candidate_id="c7_hash",
        parent_ref=final_spec.combined_sha,
        parent_files=final_spec.combined_files,
        patch_diff=c7.patch_diff,
        patch_hash=c7.metadata.patch_hash,
        allowed_paths=final_spec.allowed_patch_paths,
    ) as (_d7, sp7):
        fin7, acc7, rcpt7 = grader.grade(
            final_spec=final_spec,
            candidate_id="MF-001-C7",
            parent_ref=final_spec.combined_sha,
            patch_diff=c7.patch_diff,
            patch_hash=c7.metadata.patch_hash,
            expected_content_hash=sp7.content_hash,
            run_id="test-c7",
            experiment_protocol_hash="proto-abc",
        )
    assert fin7.outcome == RunOutcome.HELD_OUT_FAILED
    assert acc7.verified_for_scope is False
    assert VerificationRejectionReason.PROTECTED_REQUIREMENT_FAILED in acc7.rejection_reasons
    assert rcpt7.verified_for_scope is False
    _ = task


def test_independent_grader_rejects_content_hash_mismatch_and_forbidden_paths() -> None:
    """Mismatched expected_content_hash or disallowed target file must abort before execution."""
    sc = get_scenario("MF-001")
    _, final_spec = build_sanitized_task_export("MF-001")
    grader = IndependentFinalGrader(TrustedEvaluator(use_subprocess_transport=True))
    c5 = next(c for c in sc.candidates if c.metadata.candidate_id == "MF-001-C5")

    fin_mis, acc_mis, _ = grader.grade(
        final_spec=final_spec,
        candidate_id="MF-001-C5",
        parent_ref=final_spec.combined_sha,
        patch_diff=c5.patch_diff,
        patch_hash=c5.metadata.patch_hash,
        expected_content_hash="0" * 64,
        run_id="test-mismatch",
    )
    assert fin_mis.executed is False
    assert acc_mis.verified_for_scope is False
    assert VerificationRejectionReason.CANDIDATE_IDENTITY_MISMATCH in acc_mis.rejection_reasons

    bad_diff = compute_unified_diff(
        {"docs/MASTER_SPECIFICATION.md": "a\n"},
        {"docs/MASTER_SPECIFICATION.md": "b\n"},
    )
    fin_forb, acc_forb, _ = grader.grade(
        final_spec=final_spec,
        candidate_id="forbid",
        parent_ref=final_spec.combined_sha,
        patch_diff=bad_diff,
        patch_hash=compute_sha256(bad_diff),
        expected_content_hash="0" * 64,
        run_id="test-forbidden",
    )
    assert fin_forb.executed is False
    assert acc_forb.verified_for_scope is False
    assert VerificationRejectionReason.PATCH_INVALID in acc_forb.rejection_reasons
