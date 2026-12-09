"""Verification Center endpoints exposing 9-condition acceptance gates and local review markers."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from mergeflow.studio.dependencies import CsrfStudioDep, StudioDep
from mergeflow.studio.schemas import ReceiptReviewRequest

router = APIRouter(prefix="/verification", tags=["verification"])


@router.get("/results")
def list_verification_results(studio: StudioDep) -> list[dict[str, Any]]:
    return studio.verification_service.list_verification_results()


@router.get("/results/{verification_id}")
def get_verification_result(verification_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.verification_service.get_verification_result(verification_id)


@router.post("/results/{verification_id}/review")
def set_human_review_marker(
    verification_id: str,
    req: ReceiptReviewRequest,
    studio: CsrfStudioDep,
) -> dict[str, Any]:
    return studio.verification_service.set_human_review(verification_id, req)
