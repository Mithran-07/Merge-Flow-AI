"""Structured API errors and path-sanitizing FastAPI exception handlers."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from mergeflow.errors import (
    ExecutionUnavailableError,
    InvalidEvidenceError,
    MergeFlowError,
    UnknownScenarioError,
)
from mergeflow.studio.security import sanitize_text_for_client


class ErrorDetail(BaseModel):
    """Structured error body never exposing Python tracebacks or personal paths."""

    code: str
    message: str
    request_id: str
    details: dict[str, Any] = {}


class ErrorEnvelope(BaseModel):
    """Top-level error response shape."""

    error: ErrorDetail


class StudioError(Exception):
    """Domain error with explicit HTTP status code and machine-readable code."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if isinstance(rid, str) and rid:
        return rid
    return f"req-{uuid.uuid4().hex[:12]}"


def install_error_handlers(app: FastAPI, *, workspace_root: Any) -> None:
    """Attach structured exception handlers across Studio routes."""

    @app.exception_handler(StudioError)
    async def handle_studio_error(request: Request, exc: StudioError) -> JSONResponse:
        msg = sanitize_text_for_client(exc.message, workspace_root=workspace_root)
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorEnvelope(
                error=ErrorDetail(
                    code=exc.code,
                    message=msg,
                    request_id=_request_id(request),
                    details=exc.details,
                )
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        safe_errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": sanitize_text_for_client(
                    str(err.get("msg", "Invalid input")), workspace_root=workspace_root
                ),
                "type": str(err.get("type", "validation_error")),
            }
            for err in exc.errors()[:10]
        ]
        return JSONResponse(
            status_code=422,
            content=ErrorEnvelope(
                error=ErrorDetail(
                    code="VALIDATION_ERROR",
                    message="Request validation failed.",
                    request_id=_request_id(request),
                    details={"fields": safe_errors},
                )
            ).model_dump(),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else f"HTTP_{exc.status_code}"
        detail = sanitize_text_for_client(str(exc.detail), workspace_root=workspace_root)
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorEnvelope(
                error=ErrorDetail(
                    code=code,
                    message=detail,
                    request_id=_request_id(request),
                )
            ).model_dump(),
        )

    @app.exception_handler(ExecutionUnavailableError)
    async def handle_exec_unavailable(
        request: Request, exc: ExecutionUnavailableError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content=ErrorEnvelope(
                error=ErrorDetail(
                    code="EXECUTION_UNAVAILABLE",
                    message=sanitize_text_for_client(str(exc), workspace_root=workspace_root),
                    request_id=_request_id(request),
                )
            ).model_dump(),
        )

    @app.exception_handler(UnknownScenarioError)
    async def handle_unknown_scenario(request: Request, exc: UnknownScenarioError) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content=ErrorEnvelope(
                error=ErrorDetail(
                    code="UNKNOWN_SCENARIO",
                    message=sanitize_text_for_client(str(exc), workspace_root=workspace_root),
                    request_id=_request_id(request),
                )
            ).model_dump(),
        )

    @app.exception_handler(InvalidEvidenceError)
    async def handle_invalid_evidence(request: Request, exc: InvalidEvidenceError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=ErrorEnvelope(
                error=ErrorDetail(
                    code="INVALID_EVIDENCE",
                    message=sanitize_text_for_client(str(exc), workspace_root=workspace_root),
                    request_id=_request_id(request),
                )
            ).model_dump(),
        )

    @app.exception_handler(MergeFlowError)
    async def handle_mergeflow_error(request: Request, exc: MergeFlowError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content=ErrorEnvelope(
                error=ErrorDetail(
                    code="MERGEFLOW_ERROR",
                    message=sanitize_text_for_client(str(exc), workspace_root=workspace_root),
                    request_id=_request_id(request),
                )
            ).model_dump(),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=ErrorEnvelope(
                error=ErrorDetail(
                    code="INTERNAL_ERROR",
                    message="An unexpected internal server error occurred.",
                    request_id=_request_id(request),
                )
            ).model_dump(),
        )
