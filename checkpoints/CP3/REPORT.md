# MergeFlow AI — CP3 Handover Report

**Checkpoint:** CP3 — Autonomous Agentic Investigation, Performance-Aware Repair and Restricted Experimentation Engine  
**Date:** 2026-12-02  
**Protocol Version:** `cp3-v1.0.0` ([PROTOCOL.md](PROTOCOL.md), [experiment_manifest.json](experiment_manifest.json))  
**Engineering Checkpoint Verdict:** **`CP3 CONDITIONAL PASS`** *(46/50 gates `PASS`; 4 live-runtime gates `G23`, `G39`, `G40`, `G41` marked **`NOT VERIFIED`** because Docker Desktop daemon and Ollama server are stopped on this host)*  
**Research Evaluation Verdict:** **`LIVE EVALUATION NOT RUN`** *(deterministic mock-controller runs validate engineering wiring only and are excluded from scientific effectiveness claims)*  
**Independent Audit Status:** Deferred (implemented in Antigravity; OpenAI Codex comprehensive audit remains reserved for post-development)

---

## 1. Executive Summary

CP3 implemented the bounded autonomous agent engine (`src/mergeflow/agents/`) and restricted candidate execution subsystem (`src/mergeflow/execution/`) using Python 3.11+ standard-library modules (`dependencies = []`, zero third-party agent frameworks). All historical CP0, CP1, and CP2 modules, tests, and evidence artifacts were preserved untouched (`0` SHA-256 drift against [source_manifest.json](source_manifest.json)).

Two foundational CP2 issues were resolved cleanly inside CP3 (`ADR-024`, `ADR-025`): scenario-level failures no longer over-claim specific causal mechanism confirmation without relevant executed diagnostic probes (`HypothesisEvidenceState`), and a 15-category SHA-256 `experiment_manifest.json` now binds specs, budgets, prompts, controller code, tool schemas, and execution configuration.

All **83/83** automated tests (`61` CP0–CP2 + `22` new CP3 across 10 modules), Ruff checks, CLI subcommands, deterministic 2-run mock reproducibility checks, and mock-provider strategy semantics checks passed. Live container execution (`G23`, `G40`) and live local Ollama inference (`G39`, `G41`) remain **`NOT VERIFIED` / `NOT RUN`** without automatic daemon startup, model downloading, or unsafe host execution fallback (`agent run --provider ollama` cleanly exits with `EXECUTION_UNAVAILABLE`).

---

## 2. Targeted Foundation Corrections & Regression Checks

- **CP1 & CP2 Preservation ([results/cp2_regression.json](results/cp2_regression.json)):** Reproduced static CP2 intelligence suite cleanly in CP3 without touching `checkpoints/CP0/`–`checkpoints/CP2/` (`full_graph` all-12 precision `0.7273`, recall `1.000`, top-1 `1.000`, `deterministic_match: true`).
- **Corrected Hypothesis Confirmation Semantics (`ADR-024`):**
  - Added `HypothesisEvidenceState` (`STATIC_SUSPECTED`, `SCENARIO_FAILURE_OBSERVED`, `PROBE_SUPPORTED`, `PROBE_REJECTED`, `INCONCLUSIVE`) and `apply_probe_result_to_hypothesis` in `src/mergeflow/intelligence/`.
  - `MF-001` scenario failure without a targeted probe now resolves to `SCENARIO_FAILURE_OBSERVED` (not `PROBE_SUPPORTED` or confirmed failure); `MF-005` single-branch failure resolves to `INCONCLUSIVE` rather than rejecting unprobed interactions. Updated `tests/test_intelligence_integration.py` accordingly and added regression coverage in `tests/test_agent_models.py`.
- **Stronger Experiment Provenance (`experiment_manifest.json`):** Binds 15 component categories cleanly while keeping `protected_final_manifest` stripped from model-visible summaries (`build_model_visible_manifest_summary`).

---

## 3. Local Runtime Environment Observations & Live Blockers

Read-only probes recorded in [results/provider_capabilities.json](results/provider_capabilities.json), [results/execution_capabilities.json](results/execution_capabilities.json), [results/isolation_verification.json](results/isolation_verification.json), and [results/live_agent_results.json](results/live_agent_results.json):

| Prerequisite | Observed Local State | Blocking Gap | Manual Resolution Command |
|---|---|---|---|
| **Restricted Container Backend** | `docker` CLI `29.6.1` (`Desktop` bundle present), hardened `docker run` argv validated | **Docker daemon stopped** (`unix://~/.docker/run/docker.sock` absent); `python:3.11-slim` image unverified locally | `open -a Docker` then `docker pull python:3.11-slim` |
| **Local LLM Inference (Ollama)** | `Ollama.app` + client `0.40.13` present; manifest `qwen2.5:3b-instruct` found under `~/.ollama/models/manifests` | **Ollama HTTP daemon stopped** (`http://127.0.0.1:11434` refused) | `ollama serve` (or `open -a Ollama`) |
| **Non-Fallback Live Check** | `MF-001_graph-joint_ollama_blocked` (`runs/MF-001_graph-joint_ollama_blocked/`) | Cleanly refused execution -> `EXECUTION_UNAVAILABLE` (`units=0`, exit code `4`) | Auto-unblocked once prerequisites start |

---

## 4. Architecture & Verification Summary

- **Restricted Execution (`src/mergeflow/execution/`):** `policy.py`, `patch_validator.py`, `workspace.py`, `worker.py`, `phase_specs.py`, `container_runner.py`, `runner.py`. Validates patch allowlists, traversal/`.env`/`.git`/`checkpoints/` blocks (catching leading-dot stripping during self-testing), `apply` cleanly into `.git`-free workspaces, runs `worker.py` inside a subprocess test verifying `GuardedSQLiteConnection` + `SELECT 1` canary integrity + phase spec isolation, and enforces `allow_host_fallback = False`.
- **Model Providers (`src/mergeflow/agents/providers/`):** Typed `ModelProvider`, deterministic `MockModelProvider` (`is_mock=True`, scripted/adaptive/fault-injection modes), `OllamaProvider` (`POST /api/chat` with `format="json"`, timeout/404 handling, `provider_reported` vs `unknown` usage telemetry, zero external/hosted API calls).
- **Bounded Controller, Roles & Tools (`src/mergeflow/agents/`):** 16 explicit states with strict transitions (`FINAL_EVALUATION` allows zero retries back to search), Investigator + Joint Reconciler logical roles, 12 typed tools with state/strategy gating, append-only `(scenario_id, strategy_name, run_id)` memory with hash deduplication, 10-cap `AgentBudgetTracker`, and structured `AgentEvent` JSONL bundles.
- **Deterministic Mock Verification ([results/mock_agent_results.json](results/mock_agent_results.json), [results/strategy_comparison.json](results/strategy_comparison.json), [results/reproducibility.json](results/reproducibility.json)):**
  - `MF-001`: 2 attempts (over-budget flush rejected -> selective pop verified: `dev Q=4`, `final Q=6`).
  - `MF-002`: 2 attempts (per-order loop rejected -> batched IN preserving page order verified: `dev Q=4`, `final Q=4`).
  - `MF-003`: 2 attempts (N+1 loop rejected -> batched JOIN verified: `dev Q=2`, `final Q=2`).
  - `MF-004` / `MF-005`: non-repair controls handled cleanly (`NO_REPAIR_REQUIRED` / `SINGLE_BRANCH_FAILURE`).
  - `MF-006`: 1 attempt (`dev Q=2`, `final Q=2`).
  - Matched `S1`–`S4` controller verification confirms graph-tool gating, Stage 1 Sequential workload skipping (`test_sequential_vs_joint_skips_workload_on_stage1_correctness_failure`), isolated memories, and exact `2/2` reproducibility (`signature_sha256: dcf57ebe5a9d...`).

---

## 5. Known Limitations, Defects & Verdicts

- **Confirmed Open Defects:** None in the implemented Python package; 2 self-detected defects during CP3 development (`is_forbidden_path` `.env` leading-dot stripping and `MockCandidateExecutionRunner` `full_clear` correctness boolean) were fixed and verified before report sign-off.
- **Environmental / Verification Limitations:**
  - Gates **`G23`** (live restricted container flags/limits runtime probe), **`G39`** (live Ollama invocation), **`G40`** (live generated-patch container execution), and **`G41`** (live end-to-end repair run) are **`NOT VERIFIED`** because Docker Desktop and Ollama services are not running.
  - `worker.py` container threat model relies on constrained SQLite connection passing + Docker VM boundaries rather than kernel seccomp/AppArmor hardening.
  - Mock runs cannot establish scientific advantage between strategies (`LIVE EVALUATION NOT RUN`).
- **Engineering Checkpoint Verdict:** **`CP3 CONDITIONAL PASS`** (`46/50` gates `PASS`; `4/50` live gates `NOT VERIFIED` in [verification.json](verification.json)).
- **Research Evaluation Verdict:** **`LIVE EVALUATION NOT RUN`**.

**Stop Rule:** CP3 implementation, deterministic tests, and conditional reporting are complete. Zero CP4 implementation was started; main-project Git commit and GitHub push remain deferred; OpenAI Codex audit remains deferred.