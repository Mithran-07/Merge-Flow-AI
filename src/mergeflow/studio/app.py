"""FastAPI application factory, lifespan orchestrator, security middleware, and SPA mount."""

from __future__ import annotations

import socket
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from mergeflow.studio.config import STUDIO_API_PREFIX, STUDIO_API_VERSION, StudioConfig
from mergeflow.studio.dependencies import StudioContainer
from mergeflow.studio.errors import ErrorDetail, ErrorEnvelope, install_error_handlers
from mergeflow.studio.routers import (
    agents,
    benchmarks,
    evidence,
    health,
    intelligence,
    jobs,
    overview,
    performance,
    repairs,
    repositories,
    settings,
    verification,
)
from mergeflow.studio.security import validate_host_header, validate_origin_header

_MUTATING_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def create_studio_app(config: StudioConfig | None = None) -> FastAPI:
    """Create configured FastAPI MergeFlow Studio application."""
    cfg = config or StudioConfig.from_env()
    cfg.validate()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        container = StudioContainer.build(cfg)
        app.state.studio = container
        container.job_manager.start()
        if cfg.enable_startup_ingestion:
            container.last_ingestion_summary = container.ingestor.ingest_all()
        try:
            yield
        finally:
            container.job_manager.shutdown()

    app = FastAPI(
        title="MergeFlow Studio API",
        description="Local-first API for MergeFlow AI evidence-driven integration engineering.",
        version=STUDIO_API_VERSION,
        lifespan=lifespan,
        docs_url=f"{STUDIO_API_PREFIX}/docs",
        redoc_url=None,
        openapi_url=f"{STUDIO_API_PREFIX}/openapi.json",
    )

    install_error_handlers(app, workspace_root=cfg.resolved_workspace_root())

    @app.middleware("http")
    async def local_security_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        req_id = f"req-{uuid.uuid4().hex[:12]}"
        request.state.request_id = req_id
        host_hdr = request.headers.get("host", "")
        if not host_hdr or not validate_host_header(
            host_hdr, allow_testclient=cfg.allow_test_client_host
        ):
            return JSONResponse(
                status_code=403,
                content=ErrorEnvelope(
                    error=ErrorDetail(
                        code="INVALID_HOST_HEADER",
                        message="Rejected non-loopback Host header.",
                        request_id=req_id,
                    )
                ).model_dump(),
            )

        if request.method.upper() in _MUTATING_METHODS:
            origin = request.headers.get("origin")
            if not validate_origin_header(
                origin,
                request_host=host_hdr,
                dev_mode=cfg.dev_mode,
                allow_testclient=cfg.allow_test_client_host,
            ):
                return JSONResponse(
                    status_code=403,
                    content=ErrorEnvelope(
                        error=ErrorDetail(
                            code="INVALID_ORIGIN",
                            message="Rejected cross-site Origin header on state-changing request.",
                            request_id=req_id,
                        )
                    ).model_dump(),
                )

        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    for r in (
        health.router,
        overview.router,
        repositories.router,
        intelligence.router,
        agents.router,
        repairs.router,
        performance.router,
        verification.router,
        benchmarks.router,
        evidence.router,
        jobs.router,
        settings.router,
    ):
        app.include_router(r, prefix=STUDIO_API_PREFIX)

    dist_dir = cfg.resolved_frontend_dist_dir()
    assets_dir = dist_dir / "assets"
    if assets_dir.exists() and assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="studio-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):  # type: ignore[no-untyped-def]
        if full_path.startswith("api/"):
            return JSONResponse(
                status_code=404,
                content=ErrorEnvelope(
                    error=ErrorDetail(
                        code="NOT_FOUND",
                        message=f"Unknown API route: /{full_path}",
                        request_id=f"req-{uuid.uuid4().hex[:12]}",
                    )
                ).model_dump(),
            )
        index_file = dist_dir / "index.html"
        if index_file.exists():
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_relative_to(dist_dir) and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(index_file))
        return JSONResponse(
            status_code=200,
            content={
                "app": "MergeFlow Studio API",
                "message": (
                    "Frontend production bundle not built yet. "
                    "Run `cd apps/studio-web && npm run build` or start Vite dev server."
                ),
                "api_docs": f"{STUDIO_API_PREFIX}/docs",
            },
        )

    return app


def ensure_port_available(host: str, port: int) -> None:
    """Verify target loopback TCP port is free or raise an informative OSError."""
    if port == 0:
        return
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError as exc:
            raise OSError(
                f"Port {port} on {host} is already in use ({exc}). "
                "Stop the conflicting service or choose another port with --port."
            ) from exc


def serve_studio(config: StudioConfig) -> None:
    """Validate configuration, check port availability, and start Uvicorn cleanly."""
    import uvicorn

    config.validate()
    ensure_port_available(config.host, config.port)
    app = create_studio_app(config)
    uvicorn.run(app, host=config.host, port=config.port, log_level="info")


if __name__ == "__main__":
    serve_studio(StudioConfig.from_env())
