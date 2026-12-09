# MergeFlow AI — CP6 Checkpoint Report: MergeFlow Studio

**Date:** 2026-12-03  
**Checkpoint:** `CP6` — MergeFlow Studio (**Evidence-driven AI integration engineering**)  
**Platform Engineering Verdict:** **`CP6 PASS`** (`183/183` full-repo pytest pass, `6/6` Vitest/RTL pass, `2/2` Playwright E2E multi-flow suites pass, `633/633` historical CP0–CP5 files `0` SHA-256 drift)  
**Historical Autonomous Repair Baseline Preserved:** `2` Phase B `MF-001` dev repairs (`RECEIPT_VALID`), `0/24` held-out verified repairs under `qwen2.5-coder:7b` (`LIVE_REPAIR_FAILED`, `HYP-A`–`HYP-C` `NO_DEMONSTRATED_ADVANTAGE`)  
**CP6 Live Studio Demo (`MF-001`, `ollama:qwen2.5-coder:7b`):** `MF-001_graph-joint_studio_558382d6` (`NEW_LIVE_MODEL_RUN`) executed end-to-end inside hardened Docker (`COMPLETED` job, `22/22` streamed/persisted events, `BUDGET_EXHAUSTED` / `candidate_attempt_budget_exhausted`, `2` candidate attempts, `3` model calls, `229.1s`, `verified_for_scope=false`)

---

## 1. Executive Summary

MergeFlow Studio delivers a local-first full-stack developer application integrated directly with `MergeFlow-Core` (`CP1`–`CP5`) without duplicating core engines or adding dependencies to `[project].dependencies` (preserved as `[]`). Studio packages (`fastapi`, `uvicorn[standard]`, `pydantic`, `httpx`) live strictly inside `[project.optional-dependencies].studio`, backed by a dedicated SQLite WAL store (`.mergeflow_studio/studio.db`) and a React 18 + TypeScript + Vite web application (`apps/studio-web/`) implementing all 10 workspaces across desktop, tablet, and mobile viewports.

## 2. Implemented Backend (`src/mergeflow/studio/`)

- **Configuration, Errors, Security (`config.py`, `errors.py`, `security.py`, `schemas.py`):** Enforces loopback bind (`127.0.0.1:8420`), `Host` allowlist (`INVALID_HOST_HEADER`), `Origin` matching on mutating requests (`INVALID_ORIGIN`), `HttpOnly; SameSite=Strict` signed cookie + `X-MergeFlow-Token` CSRF validation, repository path traversal & symlink escape rejection, sensitive file blocking (`.env`, `.git/`, `protected_specs`), and client path sanitization.
- **Persistence & Idempotent Evidence Ingestion (`database.py`, `persistence.py`, `artifacts.py`):** Dedicated `.mergeflow_studio/studio.db` WAL database storing repositories, CP2–CP6 analyses, agent runs, monotonic run events, managed jobs, verification receipts, searchable artifacts, local human review markers, and UI preferences. `HistoricalEvidenceIngestor` resolves authoritative run directories from `campaign_status.json` (`18` repos, `6` CP2 analyses, `55` historical runs, `1317` events, `1` held-out campaign, `7` receipts, `89` artifacts; `0` new events on re-ingestion).
- **Managed Jobs, SSE Streaming & Worker (`jobs.py`, `events.py`, `worker.py`):** Subprocess worker isolation (`max_concurrent_heavy_jobs=1`), startup orphan recovery (`INTERRUPTED`), watchdog timeout enforcement (`TIMED_OUT`), cooperative `cancel.sentinel` + deferred `CANCELLED` finalization until OS PID reaping and `mergeflow_studio_job_id`-labeled Docker container cleanup finish, and `Last-Event-ID`/`after_seq` SSE streaming.
- **Core Non-Intrusive Hooks (`src/mergeflow/{models.py,agents/models.py,agents/controller.py,agents/strategies.py,execution/trusted_evaluator.py}`):** Added `RunOutcome.CANCELLED`, `TerminationReason.CANCELLED_BY_USER`, `EventType.RUN_CANCELLED`, optional `on_event`/`should_cancel` callbacks, and container label propagation while preserving all CP0–CP5 semantics (`170` existing core tests intact).
- **12 FastAPI Routers (`routers/*.py`) + CLI (`src/mergeflow/cli.py`):** `/api/v1/{health,readiness,runtime,overview,repositories,analyses,agent-runs,performance,verification,benchmarks,evidence,jobs,settings}` and `.venv/bin/mergeflow studio {start,status,ingest}` plus `scripts/studio-{dev,build}.sh`.

## 3. Implemented Frontend (`apps/studio-web/`)

- **Design System:** Obsidian Dark default (`#0A0D12`) and Crisp Light theme (`html.light`) persisted via `PATCH /api/v1/settings`, bundled `@fontsource/inter` and `@fontsource/jetbrains-mono` offline fonts, high-contrast `:focus-visible`, tabular numeric typography, and `@media (prefers-reduced-motion: reduce)`.
- **10 Connected Workspaces:** Overview (`/`), Repositories (`/repositories`), Change Intelligence (`/intelligence` with interactive `@xyflow/react` Change-Impact Graph, `heuristic_priority_score (non-probabilistic)` interactions, `B`/`X`/`Y`/`XY` source viewer & AST symbol anchors), Agent Runs (`/agents` with real `EventSource` timeline, `BudgetMeter`, launcher & confirmation-gated cancellation), Repairs & Diffs (`/repairs` with candidate lineage graph + diff viewer), Performance (`/performance` showing CP4 `12->5` / `-16.16%`, `10->4` / `-45.15%`, `21->2` / `-81.03%` + Recharts & AB/BA samples), Verification (`/verification` with condition matrix & local persisted human review markers), MergeFlow-Bench (`/benchmarks` displaying `0/24` held-out & `NO_DEMONSTRATED_ADVANTAGE` + Dry-Run Campaign Planner excluding `MF-018`), Evidence & Receipts (`/evidence` with live `Verify Receipt` `RECEIPT_VALID` & sanitized download), and Settings & Runtime (`/settings`).

## 4. Verification Summary

- **Backend & Core Suite:** `.venv/bin/python -m ruff format --check .` (`219 files already formatted`), `.venv/bin/python -m ruff check .` (`All checks passed!`), `.venv/bin/python -m pytest -q` -> **`183 passed, 1 warning in 332.45s (0:05:32)`** (`0` failed, `0` skipped).
- **Frontend Static & Unit Checks:** `npm run lint` (`0` errors), `npm run typecheck` (`0` errors), `npm run test` (**`6 passed`** Vitest + React Testing Library), `npm run build` (**`dist/`** built in `1.39s`).
- **Playwright Real Full-Stack E2E (Flows A–F):** **2/2 multi-flow Playwright specs passed** against live `127.0.0.1:8420` (production server) and `127.0.0.1:8421` (`--simulate-unavailable`), `0` console errors, `0` 5xx API errors, `0` horizontal overflow across `1440x900`, `1280x800`, `1024x768`, `768x1024`, `390x844`, and `13` real screenshots saved under `checkpoints/CP6/screenshots/`.
- **Live Bounded Demo Run:** `MF-001_graph-joint_studio_558382d6` (`ollama` `qwen2.5-coder:7b`, hardened Docker, `cp6-studio-demo-v1`), `22/22` SSE & DB events, archived in `checkpoints/CP6/runs/MF-001_graph-joint_studio_558382d6/`.
- **Historical & Security Integrity:** `633/633` CP0–CP5 files `0` SHA-256 drift (`historical_integrity.json`), `0` leftover `mergeflow_studio_job_id` Docker containers, `0` personal path leaks in CP6 result JSONs or live bundle.
