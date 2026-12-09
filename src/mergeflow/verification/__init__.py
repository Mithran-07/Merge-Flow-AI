"""Deterministic verification gates, independent final grading, and receipts."""

from __future__ import annotations

from typing import Any

from mergeflow.verification.gate import (
    CandidateEvaluator,
    compute_patch_hash,
    evaluate_eligibility,
    run_independent_final_evaluation,
)
from mergeflow.verification.models import (
    AcceptanceConditions,
    PerformanceGatePolicy,
    ReceiptVerificationResult,
    ReceiptVerificationStatus,
    StructuredAcceptanceResult,
    VerificationReceipt,
    VerificationRejectionReason,
)

_LAZY_ACCEPTANCE = {"evaluate_structured_acceptance"}
_LAZY_GRADER = {"IndependentFinalGrader"}
_LAZY_RECEIPTS = {
    "RECEIPT_SCHEMA_VERSION",
    "build_verification_receipt",
    "canonical_receipt_digest",
    "hash_relative_artifacts",
    "verify_receipt",
    "write_verification_receipt",
}


def __getattr__(name: str) -> Any:
    """Lazily expose CP4 acceptance, grader, and receipt helpers to avoid import cycles."""
    if name in _LAZY_ACCEPTANCE:
        from mergeflow.verification import acceptance

        return getattr(acceptance, name)
    if name in _LAZY_GRADER:
        from mergeflow.verification import independent_grader

        return getattr(independent_grader, name)
    if name in _LAZY_RECEIPTS:
        from mergeflow.verification import receipts

        return getattr(receipts, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "AcceptanceConditions",
    "CandidateEvaluator",
    "IndependentFinalGrader",
    "PerformanceGatePolicy",
    "RECEIPT_SCHEMA_VERSION",
    "ReceiptVerificationResult",
    "ReceiptVerificationStatus",
    "StructuredAcceptanceResult",
    "VerificationReceipt",
    "VerificationRejectionReason",
    "build_verification_receipt",
    "canonical_receipt_digest",
    "compute_patch_hash",
    "evaluate_eligibility",
    "evaluate_structured_acceptance",
    "hash_relative_artifacts",
    "run_independent_final_evaluation",
    "verify_receipt",
    "write_verification_receipt",
]
