"""Background job monitoring, controlled test jobs, SSE job streams, and cancellation."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, Query
from fastapi.responses import StreamingResponse

from mergeflow.studio.dependencies import CsrfStudioDep, StreamStudioDep, StudioDep
from mergeflow.studio.errors import StudioError
from mergeflow.studio.schemas import CreateTestJobRequest, ProvenanceCategory

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("")
def list_jobs(
    studio: StudioDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: Annotated[str | None, Query()] = None,
) -> list[dict[str, Any]]:
    return studio.persistence.list_jobs(limit=limit, offset=offset, status=status)


@router.post("/controlled-test", status_code=202)
def launch_controlled_test_job(
    req: CreateTestJobRequest,
    studio: CsrfStudioDep,
) -> dict[str, Any]:
    return studio.job_manager.submit_job(
        job_type="controlled_test_job",
        target_id=req.label,
        provenance=ProvenanceCategory.MOCK_TEST_RUN.value,
        timeout_seconds=max(req.duration_seconds + 15.0, 20.0),
        spec={
            "duration_seconds": req.duration_seconds,
            "label": req.label,
            "fail_after_seconds": req.fail_after_seconds,
        },
    )


@router.get("/{job_id}")
def get_job(job_id: str, studio: StudioDep) -> dict[str, Any]:
    job = studio.persistence.get_job(job_id)
    if job is None:
        raise StudioError(code="JOB_NOT_FOUND", message=f"Unknown job: {job_id}", status_code=404)
    return job


@router.get("/{job_id}/events/history")
def get_job_events_history(
    job_id: str,
    studio: StudioDep,
    after_seq: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    job = studio.persistence.get_job(job_id)
    if job is None:
        raise StudioError(code="JOB_NOT_FOUND", message=f"Unknown job: {job_id}", status_code=404)
    stream_key = str(job.get("target_id") or job_id)
    events = studio.persistence.list_run_events(stream_key, after_seq=after_seq, limit=500)
    if not events:
        events = studio.persistence.list_run_events(job_id, after_seq=after_seq, limit=500)
    return {"job_id": job_id, "events": events}


@router.get("/{job_id}/events")
def stream_job_events(
    job_id: str,
    studio: StreamStudioDep,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    job = studio.persistence.get_job(job_id)
    if job is None:
        raise StudioError(code="JOB_NOT_FOUND", message=f"Unknown job: {job_id}", status_code=404)
    cursor = after_seq
    if last_event_id and last_event_id.strip().isdigit():
        cursor = max(cursor, int(last_event_id.strip()))
    stream_key = str(job.get("target_id") or job_id)
    if job["job_type"] == "controlled_test_job":
        stream_key = job_id
    return StreamingResponse(
        studio.event_bus.stream_run_events(run_id=stream_key, after_seq=cursor),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{job_id}/cancel")
def cancel_job(job_id: str, studio: CsrfStudioDep) -> dict[str, Any]:
    return studio.job_manager.cancel_job(job_id, reason="Cancelled via Studio API")
