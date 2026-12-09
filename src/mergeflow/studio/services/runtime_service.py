"""Bounded runtime readiness, model availability, and capability probing for Studio."""

from __future__ import annotations

import platform
import sqlite3
import threading
import time
from typing import Any

from mergeflow import CURRENT_CHECKPOINT, __version__
from mergeflow.agents.providers.ollama import inspect_ollama_capabilities
from mergeflow.execution.container_runner import inspect_execution_capabilities
from mergeflow.execution.models import ExecutionPolicy
from mergeflow.studio.config import STUDIO_API_VERSION, StudioConfig
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.schemas import (
    ReadinessComponent,
    ReadinessResponse,
    RuntimeCapabilitiesResponse,
    RuntimeModelsResponse,
)


class RuntimeService:
    """Provides bounded cached readiness checks without hammering Docker or Ollama."""

    def __init__(self, *, config: StudioConfig, persistence: StudioPersistence) -> None:
        self._cfg = config
        self._db = persistence
        self._lock = threading.Lock()
        self._cached_at: float = 0.0
        self._cached_readiness: ReadinessResponse | None = None
        self._cached_ollama: dict[str, Any] = {}
        self._cached_exec: dict[str, Any] = {}

    def invalidate_cache(self) -> None:
        with self._lock:
            self._cached_at = 0.0
            self._cached_readiness = None

    def get_readiness(self, *, force_refresh: bool = False) -> ReadinessResponse:
        now = time.monotonic()
        with self._lock:
            if (
                not force_refresh
                and self._cached_readiness is not None
                and (now - self._cached_at) < 10.0
            ):
                return self._cached_readiness

        if self._cfg.simulate_unavailable_runtime:
            resp = ReadinessResponse(
                ready_for_live_execution=False,
                ready_for_static_analysis=True,
                hardened_execution_mandatory=True,
                allow_host_fallback=False,
                docker_ready=False,
                ollama_ready=False,
                worker_ready=False,
                database_ready=self._cfg.resolved_db_path().exists(),
                blocker_reasons=[
                    "Runtime availability simulation active (Docker and Ollama disabled).",
                    "Unrestricted host fallback is strictly prohibited.",
                ],
                components=[
                    ReadinessComponent(
                        name="docker",
                        ready=False,
                        status="UNAVAILABLE",
                        detail="Docker unavailable under simulated failure mode.",
                    ),
                    ReadinessComponent(
                        name="ollama",
                        ready=False,
                        status="UNAVAILABLE",
                        detail="Ollama unavailable under simulated failure mode.",
                    ),
                    ReadinessComponent(
                        name="trusted_evaluator",
                        ready=False,
                        status="BLOCKED",
                        detail="Hardened container execution requires Docker daemon.",
                    ),
                    ReadinessComponent(
                        name="sqlite_resource_broker",
                        ready=True,
                        status="READY",
                        detail=f"SQLite {sqlite3.sqlite_version} operational",
                    ),
                    ReadinessComponent(
                        name="studio_database",
                        ready=self._cfg.resolved_db_path().exists(),
                        status="READY",
                        detail="Studio persistence store operational",
                    ),
                ],
            )
            with self._lock:
                self._cached_at = now
                self._cached_readiness = resp
                self._cached_ollama = {
                    "available": False,
                    "version": None,
                    "installed_models": [],
                    "recommended_model": None,
                }
                self._cached_exec = {
                    "daemon_running": False,
                    "docker_version": None,
                    "ready_for_live_execution": False,
                }
            return resp

        exec_caps = inspect_execution_capabilities(ExecutionPolicy(allow_host_fallback=False))
        ollama_caps = inspect_ollama_capabilities()
        db_ok = self._cfg.resolved_db_path().exists()

        docker_ok = bool(exec_caps.ready_for_live_execution)
        ollama_ok = bool(ollama_caps.available and len(ollama_caps.installed_models) > 0)
        blockers: list[str] = []
        if not docker_ok and exec_caps.blocker_reason:
            blockers.append(exec_caps.blocker_reason)
        if not ollama_ok:
            blockers.append(
                ollama_caps.blocker_reason
                or "Ollama local server or installed runtime model is unavailable."
            )

        components = [
            ReadinessComponent(
                name="docker",
                ready=docker_ok,
                status="READY" if docker_ok else "UNAVAILABLE",
                detail=(
                    f"{exec_caps.docker_version or 'Docker'} | {exec_caps.configured_image}"
                    if docker_ok
                    else (exec_caps.blocker_reason or "Docker daemon unavailable")
                ),
            ),
            ReadinessComponent(
                name="ollama",
                ready=ollama_ok,
                status="READY" if ollama_ok else "UNAVAILABLE",
                detail=(
                    f"Ollama {ollama_caps.version} ({len(ollama_caps.installed_models)} models)"
                    if ollama_ok
                    else (ollama_caps.blocker_reason or "Ollama unavailable")
                ),
            ),
            ReadinessComponent(
                name="trusted_evaluator",
                ready=docker_ok,
                status="READY" if docker_ok else "BLOCKED",
                detail="Host TrustedEvaluator + cp4-exec-proto-v1 stdio IPC",
            ),
            ReadinessComponent(
                name="sqlite_resource_broker",
                ready=True,
                status="READY",
                detail=f"Host SQLite {sqlite3.sqlite_version} broker (cp4-broker-query-count-v1)",
            ),
            ReadinessComponent(
                name="independent_final_grader",
                ready=docker_ok,
                status="READY" if docker_ok else "BLOCKED",
                detail="9-condition final acceptance & SHA-256 verification receipts",
            ),
            ReadinessComponent(
                name="studio_database",
                ready=db_ok,
                status="READY" if db_ok else "MISSING",
                detail="Dedicated Studio WAL SQLite metadata store",
            ),
        ]

        resp = ReadinessResponse(
            ready_for_live_execution=docker_ok and ollama_ok and db_ok,
            ready_for_static_analysis=db_ok,
            hardened_execution_mandatory=True,
            allow_host_fallback=False,
            docker_ready=docker_ok,
            ollama_ready=ollama_ok,
            worker_ready=docker_ok,
            database_ready=db_ok,
            blocker_reasons=blockers,
            components=components,
        )
        with self._lock:
            self._cached_at = now
            self._cached_readiness = resp
            self._cached_ollama = {
                "available": ollama_caps.available,
                "version": ollama_caps.version,
                "installed_models": list(ollama_caps.installed_models),
                "recommended_model": ollama_caps.recommended_model,
            }
            self._cached_exec = {
                "daemon_running": exec_caps.daemon_running,
                "docker_version": exec_caps.docker_version,
                "ready_for_live_execution": docker_ok,
                "configured_image": exec_caps.configured_image,
            }
        return resp

    def get_models(self, *, force_refresh: bool = False) -> RuntimeModelsResponse:
        self.get_readiness(force_refresh=force_refresh)
        with self._lock:
            ol = dict(self._cached_ollama)
        return RuntimeModelsResponse(
            ollama_available=bool(ol.get("available")),
            ollama_version=ol.get("version"),
            installed_models=list(ol.get("installed_models", [])),
            recommended_model=ol.get("recommended_model"),
            mock_available=True,
            simulated_unavailable=self._cfg.simulate_unavailable_runtime,
        )

    def get_capabilities(self, *, force_refresh: bool = False) -> RuntimeCapabilitiesResponse:
        self.get_readiness(force_refresh=force_refresh)
        with self._lock:
            ol = dict(self._cached_ollama)
            ex = dict(self._cached_exec)
        db_path = self._cfg.resolved_db_path()
        db_size = db_path.stat().st_size if db_path.exists() else 0
        _, art_total = self._db.list_artifacts(limit=1, offset=0)
        return RuntimeCapabilitiesResponse(
            python_version=platform.python_version(),
            mergeflow_version=__version__,
            api_version=STUDIO_API_VERSION,
            active_checkpoint=CURRENT_CHECKPOINT,
            execution_backend="hardened_trusted_evaluator",
            hardened_image=str(ex.get("configured_image") or ExecutionPolicy().container_image),
            max_concurrent_heavy_jobs=self._cfg.max_concurrent_heavy_jobs,
            active_heavy_jobs=self._db.count_active_heavy_jobs(),
            database_path=db_path.name,
            database_size_bytes=db_size,
            evidence_artifacts_count=art_total,
            docker_version=ex.get("docker_version"),
            docker_daemon_running=bool(ex.get("daemon_running")),
            ollama_version=ol.get("version"),
            ollama_available=bool(ol.get("available")),
            installed_models=list(ol.get("installed_models", [])),
            allowed_roots_count=len(self._cfg.resolved_allowed_roots()),
            limitations=[
                "Local-first single-developer loopback instance only (no public SaaS auth).",
                "Arbitrary registered repositories support read-only CP2 static analysis only; "
                "live repair execution requires validated controlled benchmark adapters.",
                "Local 7B inference achieved 0/24 held-out verified repairs in CP5.",
            ],
        )
