"""Dependency container and FastAPI request extractors for MergeFlow Studio."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Annotated

from fastapi import Depends, Request

from mergeflow.studio.artifacts import HistoricalEvidenceIngestor
from mergeflow.studio.config import StudioConfig
from mergeflow.studio.database import StudioDatabase
from mergeflow.studio.events import StudioEventBus
from mergeflow.studio.jobs import StudioJobManager
from mergeflow.studio.persistence import StudioPersistence
from mergeflow.studio.security import LocalSessionManager
from mergeflow.studio.services.agent_service import AgentService
from mergeflow.studio.services.artifact_service import ArtifactService
from mergeflow.studio.services.benchmark_service import BenchmarkService
from mergeflow.studio.services.intelligence_service import IntelligenceService
from mergeflow.studio.services.repository_service import RepositoryService
from mergeflow.studio.services.runtime_service import RuntimeService
from mergeflow.studio.services.verification_service import VerificationService


@dataclass
class StudioContainer:
    """Owns Studio singletons tied cleanly to FastAPI lifespan."""

    config: StudioConfig
    database: StudioDatabase
    persistence: StudioPersistence
    sessions: LocalSessionManager
    job_manager: StudioJobManager
    event_bus: StudioEventBus
    ingestor: HistoricalEvidenceIngestor
    runtime_service: RuntimeService
    repository_service: RepositoryService
    intelligence_service: IntelligenceService
    agent_service: AgentService
    benchmark_service: BenchmarkService
    verification_service: VerificationService
    artifact_service: ArtifactService
    started_monotonic: float = field(default_factory=time.monotonic)
    last_ingestion_summary: dict[str, object] = field(default_factory=dict)

    @classmethod
    def build(cls, config: StudioConfig) -> StudioContainer:
        config.validate()
        db = StudioDatabase(config.resolved_db_path())
        persistence = StudioPersistence(db)
        persistence.initialize()
        sessions = LocalSessionManager(ttl_seconds=config.session_ttl_seconds)
        job_manager = StudioJobManager(config=config, persistence=persistence)
        event_bus = StudioEventBus(
            persistence=persistence, heartbeat_seconds=config.sse_heartbeat_seconds
        )
        ingestor = HistoricalEvidenceIngestor(
            workspace_root=config.resolved_workspace_root(),
            persistence=persistence,
        )
        runtime_service = RuntimeService(config=config, persistence=persistence)
        repository_service = RepositoryService(
            config=config, persistence=persistence, job_manager=job_manager
        )
        intelligence_service = IntelligenceService(config=config, persistence=persistence)
        agent_service = AgentService(
            config=config,
            persistence=persistence,
            job_manager=job_manager,
            runtime_service=runtime_service,
        )
        benchmark_service = BenchmarkService(config=config, persistence=persistence)
        verification_service = VerificationService(config=config, persistence=persistence)
        artifact_service = ArtifactService(config=config, persistence=persistence)
        return cls(
            config=config,
            database=db,
            persistence=persistence,
            sessions=sessions,
            job_manager=job_manager,
            event_bus=event_bus,
            ingestor=ingestor,
            runtime_service=runtime_service,
            repository_service=repository_service,
            intelligence_service=intelligence_service,
            agent_service=agent_service,
            benchmark_service=benchmark_service,
            verification_service=verification_service,
            artifact_service=artifact_service,
        )


def get_studio(request: Request) -> StudioContainer:
    return request.app.state.studio  # type: ignore[no-any-return]


def require_csrf(request: Request) -> StudioContainer:
    studio = get_studio(request)
    studio.sessions.verify_mutation_request(request)
    return studio


def require_stream_auth(request: Request) -> StudioContainer:
    studio = get_studio(request)
    studio.sessions.verify_stream_session(request)
    return studio


StudioDep = Annotated[StudioContainer, Depends(get_studio)]
CsrfStudioDep = Annotated[StudioContainer, Depends(require_csrf)]
StreamStudioDep = Annotated[StudioContainer, Depends(require_stream_auth)]
