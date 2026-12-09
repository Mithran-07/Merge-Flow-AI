"""MergeFlow-Bench explorer, strategy matrix, statistics, and dry-run planning endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from mergeflow.studio.dependencies import CsrfStudioDep, StudioDep
from mergeflow.studio.schemas import CreateCampaignPlanRequest

router = APIRouter(prefix="/benchmarks", tags=["benchmarks"])


@router.get("/dataset")
def get_benchmark_dataset(studio: StudioDep) -> dict[str, Any]:
    return studio.benchmark_service.get_dataset_overview()


@router.get("/tasks")
def list_benchmark_tasks(
    studio: StudioDep,
    split: Annotated[str | None, Query()] = None,
    family: Annotated[str | None, Query()] = None,
    validation_status: Annotated[str | None, Query()] = None,
    classification: Annotated[str | None, Query()] = None,
) -> list[dict[str, Any]]:
    return studio.benchmark_service.list_tasks(
        split=split,
        family=family,
        validation_status=validation_status,
        classification=classification,
    )


@router.get("/tasks/{task_id}")
def get_benchmark_task_detail(task_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.benchmark_service.get_task_detail(task_id)


@router.get("/campaigns")
def list_benchmark_campaigns(studio: StudioDep) -> list[dict[str, Any]]:
    return studio.benchmark_service.list_campaigns()


@router.get("/campaigns/{campaign_id}")
def get_benchmark_campaign(campaign_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.benchmark_service.get_campaign_detail(campaign_id)


@router.get("/campaigns/{campaign_id}/results")
def get_benchmark_campaign_results(campaign_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.benchmark_service.get_campaign_results(campaign_id)


@router.get("/campaigns/{campaign_id}/statistics")
def get_benchmark_campaign_statistics(campaign_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.benchmark_service.get_campaign_statistics(campaign_id)


@router.post("/plans")
def plan_benchmark_campaign(
    req: CreateCampaignPlanRequest,
    studio: CsrfStudioDep,
) -> dict[str, Any]:
    return studio.benchmark_service.plan_campaign(req)


@router.post("/campaigns")
def start_benchmark_campaign(
    req: CreateCampaignPlanRequest,
    studio: CsrfStudioDep,
) -> dict[str, Any]:
    return studio.benchmark_service.request_campaign_execution(req)
