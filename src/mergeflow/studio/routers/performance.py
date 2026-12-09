"""Performance Lab endpoints serving CP4 controlled benchmark comparisons & samples."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from mergeflow.studio.dependencies import StudioDep

router = APIRouter(prefix="/performance", tags=["performance"])


@router.get("/comparisons")
def list_comparisons(studio: StudioDep) -> list[dict[str, Any]]:
    return studio.verification_service.list_performance_comparisons()


@router.get("/comparisons/{comparison_id}")
def get_comparison(comparison_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.verification_service.get_performance_comparison(comparison_id)


@router.get("/comparisons/{comparison_id}/samples")
def get_comparison_samples(comparison_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.verification_service.get_performance_samples(comparison_id)
