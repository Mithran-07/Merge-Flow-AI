# MergeFlow AI — Independent OpenAI Codex Audit Handover (`v0.1.0-rc.3`)

This handover equips **OpenAI Codex** to conduct an independent, adversarial re-verification of **MergeFlow AI (`v0.1.0-rc.3` / `0.1.0rc3`, `FINAL-CORRECTIONS`)** after **Antigravity** remediated findings `F-001`–`F-014` from the initial independent audit (`audit/FINAL_AUDIT/FINDINGS.md`). See also `audit/FINAL_CORRECTIONS/CODEX_REVERIFICATION_HANDOVER.md`.

---

## 1. Audit Independence & Operating Rules

1. **First-Party Remediation vs. Independent Re-Verification:** Antigravity implemented CP0–CP7, Warm Minimalism, and `FINAL-CORRECTIONS` (`F-001`–`F-014`). Antigravity's `PASS — FIRST_PARTY_VERIFIED` claims remain **first-party verification**, not independent Codex re-verification.
2. **Start Strictly Read-Only:** Do not modify source files, tests, documentation, or historical artifacts during the initial audit.
3. **Preserve Historical & Audit Archives:** `checkpoints/CP0` through `checkpoints/CP7_UX` as well as `audit/FINAL_AUDIT/` and `.mergeflow_studio/studio.db` must remain untouched.
4. **Keep Verification Outputs Separate:** If running reproduction commands, write audit logs/artifacts only under a separate disposable directory (e.g. `tmp/codex_audit/`).
5. **No Publication, Git Mutation, or Expensive Campaigns:** Do **not** set Git `user.name`/`user.email`, run `git commit`, `git push`, `git tag`, assign a license, deploy to cloud infrastructure, invoke paid APIs, or launch multi-hour live LLM benchmark campaigns without explicit developer approval.
6. **Verify Unfavorable & Favorable Evidence Equally:** Treat negative findings, missing tooling checks, and protected-file co-location with the same priority as passing test suites.

---

## 2. Project Summary & Release Identity

- **Project Identity:** MergeFlow AI — Autonomous Multi-Agent Semantic Integration and Performance Reconciliation Engine
- **Product Identity:** MergeFlow Studio — Evidence-driven AI integration engineering
- **Release Candidate Version:** `v0.1.0-rc.3` (Python `0.1.0rc3`, npm `0.1.0-rc.3`)
- **Authoritative Integrity Identities:**
  - Pre-CP7 baseline manifest: `checkpoints/CP7/pre_cp7_source_manifest.json`
  - Prior RC1 source manifest: `checkpoints/CP7/release_candidate_manifest.json`
  - Updated RC2 source manifest: `checkpoints/CP7_UX/updated_release_manifest.json`
  - Initial Independent Audit Archive: `audit/FINAL_AUDIT/REPORT.md` & `audit/FINAL_AUDIT/FINDINGS.md`
  - Final Audit Corrections & RC3 Manifests: `audit/FINAL_CORRECTIONS/REPORT.md` & `audit/FINAL_CORRECTIONS/corrected_release_manifest.json`
  - Consolidated evidence manifest: `checkpoints/CP7/evidence_manifest.json`
  - Publication classification inventory: `audit/FINAL_CORRECTIONS/publication_inventory.json`
  - Warm Minimalism frontend baseline (superseded visuals documented historically): `checkpoints/CP7_UX/warm_minimalism/warm_release_manifest.json`

---

## 3. Observed Local Environment (Not Cross-Platform Verified)

- **Host OS & Arch:** macOS `27.0.1` (`Build 26A434`), `arm64` (MacBook Air M4, 16 GB unified memory)
- **Python:** `3.11.15` (`.venv/bin/python`)
- **Node / npm:** `v24.22.1` / `11.19.1`
- **Container Runtime:** Docker `29.10.1`, pinned digest `python@sha256:70328419...` (live security probes & `TrustedEvaluator` verified in `audit/FINAL_CORRECTIONS/results/docker_runtime_security.json`)
- **Model Runtime:** Ollama `0.40.19` with `qwen2.5-coder:7b` (`dae161e27b0e`) and `qwen2.5:3b-instruct` (`357c53fb659c`)
- **Git State:** `HEAD` unborn (`git rev-parse --verify HEAD` -> exit 128), `origin` = `https://github.com/Mithran-07/Merge-Flow-AI.git`, no `user.name`/`user.email` configured.

---

## 4. Repository & Architecture Entry Points

| Area | Entry Points & Modules | Primary Purpose |
|---|---|---|
| CLI | `src/mergeflow/cli.py`, `src/mergeflow/__init__.py` | `mergeflow` command router (`status`, `doctor`, `scenarios`, `evaluate`, `compare`, `pilot`, `analyze`, `graph`, `context`, `intelligence`, `agent`, `execution`, `verification`, `benchmark`, `receipt`, `bench`, `studio`) |
| CP1 Integration | `src/mergeflow/repository/`, `src/mergeflow/evaluation/`, `src/mergeflow/pilot/` | Git `B/X/Y/XY` evaluation, semantic check execution, SQLite instrumentation, deterministic search |
| CP2 Intelligence | `src/mergeflow/intelligence/` | Immutable Git diffing, Python AST symbols, SQL/cache extraction, Change-Impact Graph, `HypothesisEvidenceState` |
| CP3/CP5 Agents | `src/mergeflow/agents/` | `ModelProvider` (`ollama`, `mock`), `controller.py`, `context_manager.py`, `memory.py`, `diversity.py`, `repair_planner.py`, `performance_feedback.py` |
| CP4/CP5 Execution | `src/mergeflow/execution/` | Restricted Docker runner, `BrokerProxyConnection`, host `SQLiteResourceBroker`, `source_anchors.py`, `ast_edits.py` |
| CP4 Verification | `src/mergeflow/verification/`, `src/mergeflow/performance/` | `TrustedEvaluator`, `IndependentFinalGrader`, 9-clause acceptance, canonical SHA-256 receipts, 30-pair bootstrap timing |
| CP5 Benchmark | `src/mergeflow/bench/`, `benchmarks/mergeflow_bench/` | 18-task registry (`MF-001`–`MF-018`), `protected_specs.py`, `runner.py`, `statistics.py` |
| CP6 Studio Backend | `src/mergeflow/studio/` | FastAPI app (`app.py`), auth/Origin/CSRF middleware, WAL SQLite DB (`db.py`), `ingestor.py`, `event_bus.py`, `job_manager.py`, `worker.py` |
| CP6–CP7-UX Studio Frontend | `apps/studio-web/src/` | **Warm Minimalism** React 18 TypeScript SPA (`App.tsx` lazy-loaded 10 routes, light cream `#F7F4ED` palette, Inter + JetBrains Mono, `CommandPalette`, 2D `@xyflow/react` graphs + accessible tables, Recharts, SSE streaming, zero Three.js/Motion dependencies) |
| Build & CI | `pyproject.toml`, `requirements/*.txt`, `apps/studio-web/package*.json`, `.github/workflows/ci.yml` | Packaging profiles (`core`, `[studio]`, `[dev]`), lockfiles, draft CI |

---

## 5. Threat Models & Key Architectural Decisions

- **Security & Trust Boundaries:** `docs/SECURITY_MODEL.md`, `checkpoints/CP4/THREAT_MODEL.md`, `checkpoints/CP6/LOCAL_SECURITY_MODEL.md`
- **Architecture & Decisions:** `docs/ARCHITECTURE.md`, `docs/DECISION_LOG.md` (`ADR-001` through `ADR-048`), `checkpoints/CP6/ARCHITECTURE.md`, `checkpoints/CP6/API_CONTRACT.md`

Key boundaries Codex should probe adversarially:
1. Studio `127.0.0.1` binding, `Host`/`Origin`/CSRF session cookie checks, `AUTHORIZED_LOCAL_REPO` path traversal/symlink handling, and `400 UNSUPPORTED_REPOSITORY_MODE` enforcement.
2. Container hardening (`--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--user=65534:65534`, `allow_host_fallback=False`) and host `SQLiteResourceBroker` IPC sanitization.
3. Exclusion of `protected_specs` / reference solutions from runtime agent tools, Studio APIs, and sanitized artifact exports, contrasted with their physical co-location inside `src/mergeflow/bench/{protected_specs.py, tasks_extra.py}` and `src/mergeflow/pilot/scenarios.py`.

---

## 6. Verification & Reproduction Commands

Run read-only or disposable-dir verification without mutating `checkpoints/CP0`–`checkpoints/CP6`:

```bash
# Python formatting, lint, and full test suite
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/python -m pytest -q

# Frontend checks & build
cd apps/studio-web && npm run lint && npm run typecheck && npm run test && npm run build

# Playwright E2E WITHOUT overwriting checkpoints/CP6/screenshots/
MERGEFLOW_E2E_SCREENSHOT_DIR="../../tmp/codex_e2e_shots" \
  npx playwright test   # run with temporary Studio ports per e2e/studio.spec.ts

# Core CLI & receipt verification
.venv/bin/mergeflow --version
.venv/bin/mergeflow doctor
.venv/bin/mergeflow execution doctor --json
.venv/bin/mergeflow receipt verify \
  --receipt checkpoints/CP5/runs/dev_phase_b_v1/MF-001_graph-joint_231914a4/receipt.json \
  --base-dir checkpoints/CP5/runs/dev_phase_b_v1/MF-001_graph-joint_231914a4 --json
```

---

## 7. Unfavorable Evidence, Known Defects, Unverified Scope & Deferred Items

Codex can inspect all limitations and unfavorable results directly at these exact paths:

1. **Held-Out Zero-Success Floor Effect (`LIVE_REPAIR_FAILED`, `NO_DEMONSTRATED_ADVANTAGE`):**
   - `checkpoints/CP5/REPORT.md`, `checkpoints/CP5/RESEARCH_LIMITATIONS.md`, `checkpoints/CP5/results/statistical_analysis.json`, `docs/RESEARCH_LIMITATIONS.md`
   - `0/24` verified repairs across `MF-010`–`MF-015` x `S1`–`S4` (`qwen2.5-coder:7b`); `HYP-A`/`HYP-B`/`HYP-C` all `NO_DEMONSTRATED_ADVANTAGE` (`bootstrap_ci = [0.0, 0.0]`); `2` Phase B dev `MF-001` `RECEIPT_VALID` wins excluded from held-out numerator.
2. **CP1 Methodological Weakness:**
   - `checkpoints/CP2/results/cp1_robustness.json`: initial fixed-order `4/4` vs `1/4` collapsed to `24/40` vs `23/40` randomized, then disappeared when author hints/links were removed.
3. **CP6 Studio Live Demo Outcome:**
   - `checkpoints/CP6/runs/MF-001_graph-joint_studio_558382d6/`: `COMPLETED` as `BUDGET_EXHAUSTED` (`verified_for_scope = false`, `22/22` events), proving pipeline integration rather than repair success.
4. **Public-Safe vs. Protected Co-Location Conflict:**
   - `checkpoints/CP7/publication_inventory.json`: `src/mergeflow/bench/protected_specs.py`, `src/mergeflow/bench/tasks_extra.py`, and `src/mergeflow/pilot/scenarios.py` combine reference fixes and final assertions needed by local CLI evaluation (`PROTECTED_RESEARCH`). Removing them breaks local execution; publishing them compromises blind held-out tasks.
5. **Resolved Dependency Advisories & Open Decisions (`audit/FINAL_CORRECTIONS/`):**
   - `npm audit --json` in `apps/studio-web` and `pip-audit` (`2.10.1`) on `requirements/full.lock.txt` both report **`0` known vulnerabilities** after `FINAL-CORRECTIONS` (`F-007`, `F-012B`, `F-004`).
   - Remotion Source-Available license scope (`media/mergeflow-showcase/production/ASSET_LICENSES.md`) and developer choices (root license, protected-benchmark policy, media binary hosting) remain `PENDING_DEVELOPER_DECISION` (`audit/FINAL_CORRECTIONS/DEVELOPER_DECISIONS.md`).
6. **Residual Security & Verification Gaps:**
   - Receipts use unsigned SHA-256 digests (`THREAT_MODEL.md`), not HMAC/asymmetric signatures.
   - Single-OS validation only (`macOS 27.0.1 arm64`); Linux/Windows untested.
   - `.github/workflows/ci.yml` is `REMOTE_CI_NOT_RUN`.
   - `license` omitted (`PENDING_DEVELOPER_DECISION`, `docs/LICENSE_OPTIONS.md`).
   - `npm test` (Vitest) and `pytest` include Antigravity-authored mocks alongside live subprocess/Docker/Playwright checks.
