"""Change Intelligence endpoints serving CP2/CP6 graphs, interactions, diffs, and source."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from mergeflow.studio.dependencies import StudioDep

router = APIRouter(prefix="/analyses", tags=["intelligence"])


@router.get("")
def list_analyses(
    studio: StudioDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[dict[str, Any]]:
    return studio.intelligence_service.list_analyses(limit=limit, offset=offset)


@router.get("/{analysis_id}")
def get_analysis(analysis_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.intelligence_service.get_analysis(analysis_id)


@router.get("/{analysis_id}/graph")
def get_analysis_graph(analysis_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.intelligence_service.get_graph(analysis_id)


@router.get("/{analysis_id}/interactions")
def get_analysis_interactions(analysis_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.intelligence_service.get_interactions(analysis_id)


@router.get("/{analysis_id}/changes")
def get_analysis_changes(analysis_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.intelligence_service.get_changes(analysis_id)


@router.get("/{analysis_id}/source")
def get_analysis_source(
    analysis_id: str,
    studio: StudioDep,
    path: Annotated[str | None, Query()] = None,
    revision: Annotated[str, Query()] = "XY",
) -> dict[str, Any]:
    return studio.intelligence_service.get_source(analysis_id, rel_path=path, revision=revision)
