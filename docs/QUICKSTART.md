# MergeFlow AI — Quick Start (`v0.1.0-rc.3`)

Tested directly on **macOS `27.0.1` (`arm64`, Apple Silicon M4, 16 GB RAM)** with **Python `3.11.15`** and **Node `v24.22.1` (`npm 11.19.1`)**.

## 1. Prerequisites

- Python `>= 3.11` and `git` (required for `MergeFlow-Core`)
- Node.js `24+` and `npm` (required to build `apps/studio-web/`)
- **Optional (only for live agent inference & isolated candidate execution):**
  - Docker Desktop running with `python:3.11-slim` pulled locally (`docker pull python:3.11-slim`)
  - Ollama running on `127.0.0.1:11434` with `qwen2.5-coder:7b` (`ollama pull qwen2.5-coder:7b`)

> Static analysis, historical artifact browsing, and cryptographic receipt verification work cleanly even when Docker and Ollama are unavailable.

## 2. Create Local Python Environment & Install Profile

```bash
python3.11 -m venv .venv

# Option A: Core CLI & deterministic integration engine only (zero PyPI runtime deps)
.venv/bin/python -m pip install -e . --no-deps

# Option B: Reproducible locked Studio + dev install (recommended on macOS arm64 / Python 3.11)
.venv/bin/python -m pip install -r requirements/full.lock.txt
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
# Unlocked editable alternative (other OS/Python platforms):
# .venv/bin/python -m pip install -e '.[studio,dev]'
```

## 3. Build Frontend Production Assets

```bash
./scripts/studio-build.sh
# Equivalent explicit commands:
# cd apps/studio-web && npm ci && npm run build
```

## 4. Verify Environment

```bash
.venv/bin/mergeflow doctor
.venv/bin/mergeflow studio status --json
```

## 5. Start MergeFlow Studio

```bash
.venv/bin/mergeflow studio start
# Default loopback address: http://127.0.0.1:8420
```

For frontend hot-reload alongside the FastAPI backend:

```bash
./scripts/studio-dev.sh
# Opens backend on 127.0.0.1:8420 and Vite dev server on 127.0.0.1:5173
```

## 6. First Analysis & Clean Shutdown

1. Open `http://127.0.0.1:8420` in your browser.
2. Navigate to **Repositories**, click `bench:MF-001`, inspect its `B`/`X`/`Y`/`XY` revisions, and click **Run CP2 Change Intelligence**.
3. Explore the interactive Change-Impact Graph, `heuristic_priority_score` interactions, and `app/store.py` revision source viewer.
4. To stop Studio gracefully: press `Ctrl+C` (or send `SIGTERM`), which triggers cooperative job cancellation, subprocess PID reaping, and `mergeflow_studio_job_id`-scoped Docker cleanup.
