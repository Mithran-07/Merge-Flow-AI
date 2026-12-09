"""Evidence registry, verification receipt validation, and sanitized artifact exports."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query
from fastapi.responses import Response

from mergeflow.studio.dependencies import CsrfStudioDep, StudioDep

router = APIRouter(prefix="/evidence", tags=["evidence"])


@router.get("")
def list_evidence_artifacts(
    studio: StudioDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
    artifact_type: Annotated[str | None, Query()] = None,
    checkpoint: Annotated[str | None, Query()] = None,
    query: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    return studio.artifact_service.list_artifacts(
        limit=limit,
        offset=offset,
        artifact_type=artifact_type,
        checkpoint=checkpoint,
        query=query,
    )


@router.get("/receipts")
def list_receipts(studio: StudioDep) -> list[dict[str, Any]]:
    return studio.verification_service.list_receipts()


@router.get("/receipts/{receipt_id}")
def get_receipt(receipt_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.verification_service.get_receipt(receipt_id)


@router.post("/receipts/{receipt_id}/verify")
def verify_receipt_action(receipt_id: str, studio: CsrfStudioDep) -> dict[str, Any]:
    return studio.verification_service.verify_receipt_live(receipt_id)


@router.get("/artifacts/{artifact_id}")
def read_artifact_detail(artifact_id: str, studio: StudioDep) -> dict[str, Any]:
    return studio.artifact_service.read_artifact(artifact_id)


@router.get("/artifacts/{artifact_id}/download")
def download_artifact(artifact_id: str, studio: StudioDep) -> Response:
    filename, content_bytes, media_type, was_sanitized = studio.artifact_service.prepare_download(
        artifact_id
    )
    return Response(
        content=content_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-MergeFlow-Sanitized": "true" if was_sanitized else "false",
        },
    )
