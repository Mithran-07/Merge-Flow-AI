"""Agent runs, live launch, SSE streaming, cancellation, hypotheses, and candidates."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, Query
from fastapi.responses import StreamingResponse

from mergeflow.studio.dependencies import CsrfStudioDep, StreamStudioDep, StudioDep
from mergeflow.studio.errors import StudioError
from mergeflow.studio.schemas import AgentRunSummary, CreateAgentRunRequest, RunLaunchResponse

router = APIRouter(prefix="/agent-runs", tags=["agents"])


@router.get("", response_model=list[AgentRunSummary])
def list_agent_runs(
    studio: StudioDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    scenario_id: Annotated[str | None, Query()] = None,
    provenance: Annotated[str | None, Query()] = None,
    strategy_name: Annotated[str | None, Query()] = None,
) -> list[AgentRunSummary]:
    return studio.agent_service.list_runs(
        limit=limit,
        offset=offset,
        scenario_id=scenario_id,
        provenance=provenance,
        strategy_name=strategy_name,
    )


@router.post("", response_model=RunLaunchResponse, status_code=202)
def launch_agent_run(
    req: CreateAgentRunRequest,
    studio: CsrfStudioDep,
) -> RunLaunchResponse:
    return studio.agent_service.launch_agent_run(req)


@router.get("/{run_id}")
def get_agent_run(run_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.agent_service.get_run_detail(run_id)


@router.get("/{run_id}/events/history")
def get_agent_run_events_history(
    run_id: str,
    studio: StudioDep,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=2000)] = 500,
) -> dict[str, Any]:
    if (
        studio.persistence.get_agent_run(run_id) is None
        and studio.persistence.get_job(run_id) is None
    ):
        raise StudioError(
            code="RUN_NOT_FOUND", message=f"Unknown agent run: {run_id}", status_code=404
        )
    events = studio.persistence.list_run_events(run_id, after_seq=after_seq, limit=limit)
    return {"run_id": run_id, "events": events}


@router.get("/{run_id}/events")
def stream_agent_run_events(
    run_id: str,
    studio: StreamStudioDep,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    if (
        studio.persistence.get_agent_run(run_id) is None
        and studio.persistence.get_job(run_id) is None
    ):
        raise StudioError(
            code="RUN_NOT_FOUND", message=f"Unknown agent run: {run_id}", status_code=404
        )
    cursor = after_seq
    if last_event_id and last_event_id.strip().isdigit():
        cursor = max(cursor, int(last_event_id.strip()))
    gen = studio.event_bus.stream_run_events(run_id=run_id, after_seq=cursor)
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{run_id}/cancel")
def cancel_agent_run(run_id: str, studio: CsrfStudioDep) -> dict[str, Any]:
    run_row = studio.persistence.get_agent_run(run_id)
    if run_row is None:
        raise StudioError(
            code="RUN_NOT_FOUND", message=f"Unknown agent run: {run_id}", status_code=404
        )
    job_id = run_row.get("job_id")
    if not job_id:
        raise StudioError(
            code="RUN_NOT_CANCELLABLE",
            message="Historical imported runs do not have an active Studio job.",
            status_code=400,
        )
    return studio.job_manager.cancel_job(job_id, reason="Cancelled from Agent Control Center")


@router.get("/{run_id}/hypotheses")
def get_agent_run_hypotheses(run_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.agent_service.get_run_hypotheses(run_id)


@router.get("/{run_id}/candidates")
def get_agent_run_candidates(run_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.agent_service.get_run_candidates(run_id)
