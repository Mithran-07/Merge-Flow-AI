# MergeFlow Studio — Architecture (`CP6`)

## 1. Local-First Monolith Integration

MergeFlow Studio runs strictly on loopback (`127.0.0.1:8420`) atop `MergeFlow-Core` without duplicating core algorithms:

```text
Browser SPA (apps/studio-web/dist)
   │  HTTPS/HTTP loopback only · HttpOnly mf_studio_session + X-MergeFlow-Token
   ▼
FastAPI Server (src/mergeflow/studio/app.py · /api/v1/*)
   ├─ Services (runtime, repository, intelligence, agent, benchmark, verification, artifact)
   ├─ SQLite WAL Store (.mergeflow_studio/studio.db — metadata, events, jobs, reviews)
   ├─ Event Bus (StudioEventBus + Last-Event-ID / after_seq SSE dedup)
   └─ StudioJobManager (max 1 concurrent heavy job, subprocess isolation, cancel sentinel)
         │
         ▼
Worker Subprocess (mergeflow.studio.worker)
   ├─ ChangeIntelligenceEngine (CP2 read-only Git/AST/Graph)
   └─ run_agent_scenario (CP3–CP5 BoundedAgentController -> Ollama + Hardened Docker)
```

## 2. Backend Module Layout (`src/mergeflow/studio/`)

- `config.py`, `errors.py`, `security.py`, `schemas.py`: Loopback/Host/Origin/CSRF enforcement, secret/path sanitization, strict Pydantic contracts.
- `database.py`, `persistence.py`, `artifacts.py`: Dedicated WAL SQLite store (`studio.db`) and idempotent read-only ingestion (`HistoricalEvidenceIngestor`) across CP0–CP5 artifacts.
- `jobs.py`, `worker.py`, `events.py`: Bounded subprocess lifecycle manager (`STARTING`/`RUNNING`/`CANCELLING`/`CANCELLED`/`COMPLETED`/`FAILED`/`TIMED_OUT`/`INTERRUPTED`), startup crash recovery, cooperative `cancel.sentinel` handling, Docker container cleanup via `mergeflow_studio_job_id` label, and SSE streaming.
- `services/*` & `routers/*`: 12 REST/SSE router groups under `/api/v1` with dependency injection (`StudioDep`, `CsrfStudioDep`, `StreamStudioDep`).

## 3. Core Hooks Added Without Breaking CP0–CP5 Semantics

- `src/mergeflow/models.py`: Added `RunOutcome.CANCELLED`.
- `src/mergeflow/agents/models.py`: Added `TerminationReason.CANCELLED_BY_USER` and `EventType.RUN_CANCELLED`.
- `src/mergeflow/agents/controller.py` & `strategies.py`: Added optional non-intrusive `on_event` and `should_cancel` callbacks.
- `src/mergeflow/execution/trusted_evaluator.py`: Added optional Docker `--label` propagation (`mergeflow_studio_job_id`) so cancelled Studio jobs reap only containers they spawned.
