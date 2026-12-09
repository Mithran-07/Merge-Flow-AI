"""Repository registration, reference inspection, and static analysis launch routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from mergeflow.studio.dependencies import CsrfStudioDep, StudioDep
from mergeflow.studio.schemas import (
    CreateAnalysisRequest,
    RegisterRepositoryRequest,
    RepositoryRefsResponse,
    RepositorySummary,
)

router = APIRouter(prefix="/repositories", tags=["repositories"])


@router.get("", response_model=list[RepositorySummary])
def list_repositories(studio: StudioDep) -> list[RepositorySummary]:
    return studio.repository_service.list_repositories()


@router.post("", response_model=RepositorySummary, status_code=201)
def register_repository(
    req: RegisterRepositoryRequest,
    studio: CsrfStudioDep,
) -> RepositorySummary:
    return studio.repository_service.register_local_repository(req)


@router.get("/{repository_id}", response_model=RepositorySummary)
def get_repository(
    repository_id: str,
    studio: StudioDep,
) -> RepositorySummary:
    return studio.repository_service.get_repository(repository_id)


@router.get("/{repository_id}/refs", response_model=RepositoryRefsResponse)
def get_repository_refs(
    repository_id: str,
    studio: StudioDep,
) -> RepositoryRefsResponse:
    return studio.repository_service.get_refs(repository_id)


@router.post("/{repository_id}/analyses", status_code=202)
def start_repository_analysis(
    repository_id: str,
    req: CreateAnalysisRequest,
    studio: CsrfStudioDep,
) -> dict[str, Any]:
    return studio.repository_service.start_analysis(repository_id, req)
