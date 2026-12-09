"""Health, readiness, local session bootstrap, and runtime capability endpoints."""

from __future__ import annotations

import time
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from mergeflow import CURRENT_CHECKPOINT, __version__
from mergeflow.studio.config import STUDIO_API_VERSION
from mergeflow.studio.dependencies import StudioDep
from mergeflow.studio.schemas import (
    HealthResponse,
    ReadinessResponse,
    RuntimeCapabilitiesResponse,
    RuntimeModelsResponse,
    SessionResponse,
)

router = APIRouter(tags=["runtime"])


@router.get("/session", response_model=SessionResponse)
def get_or_create_session(
    request: Request,
    response: Response,
    studio: StudioDep,
) -> SessionResponse:
    """Issue loopback session cookie + CSRF header token cleanly over SameSite=Strict."""
    sid, csrf = studio.sessions.create_or_reuse_session(request.cookies.get("mf_studio_session"))
    ttl_seconds = max(1, int(round(studio.sessions.ttl_seconds)))
    response.set_cookie(
        key="mf_studio_session",
        value=sid,
        httponly=True,
        samesite="strict",
        max_age=ttl_seconds,
        path="/",
    )
    response.set_cookie(
        key="mf_studio_csrf",
        value=csrf,
        httponly=False,
        samesite="strict",
        max_age=ttl_seconds,
        path="/",
    )
    return SessionResponse(
        authenticated=True,
        csrf_token=csrf,
        mode="local_loopback",
        checkpoint=CURRENT_CHECKPOINT,
        api_version=STUDIO_API_VERSION,
    )


@router.get("/health", response_model=HealthResponse)
def get_health(studio: StudioDep) -> HealthResponse:
    return HealthResponse(
        status="ok",
        app_name="MergeFlow Studio",
        subtitle="Evidence-driven AI integration engineering",
        package_version=__version__,
        api_version=STUDIO_API_VERSION,
        checkpoint=CURRENT_CHECKPOINT,
        uptime_seconds=round(time.monotonic() - studio.started_monotonic, 2),
    )


@router.get("/readiness", response_model=ReadinessResponse)
def get_readiness(
    studio: StudioDep,
    refresh: Annotated[bool, Query()] = False,
) -> ReadinessResponse:
    return studio.runtime_service.get_readiness(force_refresh=refresh)


@router.get("/runtime/models", response_model=RuntimeModelsResponse)
def get_runtime_models(
    studio: StudioDep,
    refresh: Annotated[bool, Query()] = False,
) -> RuntimeModelsResponse:
    return studio.runtime_service.get_models(force_refresh=refresh)


@router.get("/runtime/capabilities", response_model=RuntimeCapabilitiesResponse)
def get_runtime_capabilities(
    studio: StudioDep,
    refresh: Annotated[bool, Query()] = False,
) -> RuntimeCapabilitiesResponse:
    return studio.runtime_service.get_capabilities(force_refresh=refresh)
