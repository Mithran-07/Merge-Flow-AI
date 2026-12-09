# MergeFlow AI — Reproducibility Guide (`v0.1.0-rc.3`)

## 1. Verified Host Baseline

All `FINAL-CORRECTIONS` (`v0.1.0-rc.3`) verification, packaging, lockfile, clean-install, live Docker security/grader probes, frontend E2E, and historical integrity checks were executed on:

- **Operating System:** `macOS 27.0.1` (`Build 26A434`, Darwin `27.0.0`)
- **Architecture:** `arm64` (Apple Silicon M4, `16 GB` unified memory)
- **Python:** `3.11.15` (Homebrew `/opt/homebrew/bin/python3.11`)
- **Node.js / npm:** `v24.22.1` / `npm 11.19.1`
- **Container Runtime:** Docker Desktop, Docker Engine `29.10.1`, worker base image `python:3.11-slim` (`python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34`)
- **Local Model Runtime:** Ollama `0.40.19` with `qwen2.5-coder:7b` (`dae161e27b0e`, `4.7 GB`) and `qwen2.5:3b-instruct` (`357c53fb659c`, `1.9 GB`)

> **Platform Scope Disclosure:** Lockfiles in `requirements/` were resolved and tested exclusively on `macOS arm64 / Python 3.11.15`. Cross-platform compatibility on Linux or Windows is inferred from pure-Python core modules and Node tooling, **not** directly tested on Linux/Windows hosts.

## 2. Three Reproducibility Tiers (Honest Separation)

| Tier | Scope | Prerequisites | What Reproduces Deterministically |
|---|---|---|---|
| **1. Public Demo Reproducibility** | Core CLI, CP1/CP2 static analysis, Studio SPA, mock agent runs, receipt verification | Python `>=3.11`, Node `24+`, `git` | Bit-exact CP1/CP2 graph extraction, historical artifact inspection (`673` CP0–CP6 files), mock runs, `RECEIPT_VALID` checks |
| **2. Full Local Research Reproducibility** | Hardened Docker execution, CP4 AB/BA performance pairs, CP5 `mergeflow bench validate/run`, live Ollama runs | Above + Docker Desktop (`python:3.11-slim`) + Ollama (`qwen2.5-coder:7b`) + full `src/mergeflow/bench/` specs | Hardened evaluation, SQLite broker parity (`0` drift), `30/30` paired benchmarks; LLM outputs remain stochastic across seeds/hardware |
| **3. Independent Benchmark Validity** | External blind third-party evaluation | Independently authored held-out repositories external to MergeFlow workspace | **Not yet established:** current `18` tasks share implementation workspace authorship (`DATASET_CARD.md`) |

## 3. Clean-Install & Locked Dependency Verification

- **Clean Python Lockfiles (`requirements/`):** `core.txt` (`0` packages), `studio.lock.txt` (`23` packages), `dev.lock.txt` (`6` packages), `full.lock.txt` (`29` packages), and `build-constraints.txt` (`--exclude-editable`, `0` advisories under `pip-audit 2.10.1`).
- **Historical CP7 Clean-Install Archive:** Archived in `checkpoints/CP7/results/clean_install_*.json` (`0.1.0rc1` baseline).
- **Updated `v0.1.0-rc.3` Clean-Install Results (`audit/FINAL_CORRECTIONS/results/`):** Verified clean Core wheel install (`dist/mergeflow-0.1.0rc3-py3-none-any.whl`, `--no-deps`, zero web stack), clean Locked Studio install (`requirements/studio.lock.txt` + `--no-deps` wheel on isolated port `18439`), clean frontend build/audit (`0` `npm audit` advisories), and live Docker `29.10.1` container probes + `TrustedEvaluator` / `IndependentFinalGrader` execution.
