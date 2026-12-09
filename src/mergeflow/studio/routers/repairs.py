"""Repair candidate details, Git patch diffs, and lineage visualization endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from mergeflow.studio.dependencies import StudioDep

router = APIRouter(prefix="/agent-runs", tags=["repairs"])


@router.get("/{run_id}/candidates/{candidate_id}")
def get_candidate_detail(
    run_id: str,
    candidate_id: str,
    studio: StudioDep,
) -> dict[str, Any]:
    return studio.agent_service.get_candidate_detail(run_id, candidate_id)


@router.get("/{run_id}/candidates/{candidate_id}/diff")
def get_candidate_diff(
    run_id: str,
    candidate_id: str,
    studio: StudioDep,
) -> dict[str, Any]:
    return studio.agent_service.get_candidate_diff(run_id, candidate_id)


@router.get("/{run_id}/lineage")
def get_run_lineage(run_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.agent_service.get_run_lineage(run_id)
