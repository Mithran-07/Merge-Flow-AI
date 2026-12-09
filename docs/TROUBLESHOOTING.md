# MergeFlow AI & Studio — Troubleshooting Guide

| Symptom / Error | Likely Cause & Safe Resolution |
|---|---|
| **`Studio dependencies are not installed` (`ImportError`)** | Core profile (`pip install -e . --no-deps`) excludes FastAPI/Uvicorn intentionally. Install locked profile `.venv/bin/python -m pip install -r requirements/full.lock.txt && .venv/bin/python -m pip install --no-deps --no-build-isolation -e .` (or `.venv/bin/python -m pip install -e '.[studio,dev]'`). |
| **`python_version` fail (`< 3.11`)** | System Python (`/usr/bin/python3`) was invoked instead of Python 3.11. Recreate `.venv` with `python3.11 -m venv .venv`. |
| **`npm ci` fails due to offline registry or missing Node** | Verify `node --version` (`24+`) and check npm cache / network access. Never commit or reuse partial `node_modules/` across incompatible Node versions. |
| **`Port 8420 on 127.0.0.1 is already in use`** | Stop the existing Studio process (`lsof -ti:8420`) or pass `--port 8425`. Never bind `0.0.0.0`. |
| **`Frontend production bundle not built yet` (`JSON` on `/`)** | Run `./scripts/studio-build.sh` (`cd apps/studio-web && npm ci && npm run build`) so `apps/studio-web/dist/index.html` exists before starting `mergeflow studio start`. |
| **`EXECUTION_UNAVAILABLE` (503) / `Docker unavailable`** | Docker Desktop daemon is stopped or `python:3.11-slim` is missing locally. Start Docker Desktop (`open -a Docker`) and `docker pull python:3.11-slim`. **Never** attempt host execution fallback (`allow_host_fallback` is intentionally `False`). |
| **`Ollama unavailable` / `MODEL_NOT_INSTALLED` (400)** | Start local Ollama (`ollama serve`) and pull approved model (`ollama pull qwen2.5-coder:7b`). Automatic model downloads are disabled by design. |
| **`UNSUPPORTED_SCENARIO` (400) on `MF-018`** | `MF-018` (`app/config_calc.py`) is an unclean Git textual conflict (`merge_clean=False`). Clean-merge autonomous repair refuses textual conflicts intentionally. |
| **`UNSUPPORTED_REPOSITORY_MODE` (400) on local Git repo** | Arbitrary local repositories (`AUTHORIZED_LOCAL_REPO`) support read-only CP2 static analysis only; autonomous code execution requires validated controlled benchmark adapters. |
| **`JOB_CAPACITY_EXCEEDED` (409)** | Maximum `1` concurrent heavy agent/campaign job is active on local hardware. Wait for completion or click **Cancel Run** / `POST /api/v1/jobs/{id}/cancel`. |
| **Job status `INTERRUPTED` after restart** | Studio never auto-restarts interrupted LLM runs on startup; launch a fresh bounded run once ready. |
| **`INVALID_SOURCE_EDIT` / `missing_source_match` / `no_op_ast_edit`** | LLM candidate referenced stale anchor digest, malformed hunk, unauthorized path, or no-op edit. Review rejection detail in `/repairs` without relaxing path/hash validators. |
| **`CORRECTNESS_FAILED` / `RESOURCE_BUDGET_EXCEEDED`** | Patch broke functional checks or exceeded SQLite query budget (`dev Q <= Qmax`). Inspect per-step SQL telemetry in `/repairs`. |
| **Receipt verification `HASH_MISMATCH` / `VERDICT_INCONSISTENT` / `ARTIFACT_MISSING`** | Artifact on disk was modified or deleted after receipt issuance. Re-inspect unmodified `checkpoints/` evidence or `source_manifest.json`. |
