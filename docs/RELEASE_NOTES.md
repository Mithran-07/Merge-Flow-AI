# MergeFlow AI — Release Notes (`v0.1.0-rc.3`)

- **Release Candidate Version:** `v0.1.0-rc.3` (Python PEP 440: `0.1.0rc3`; Studio SPA npm package: `0.1.0-rc.3`)
- **Checkpoint Status:** `FINAL-CORRECTIONS PASS — READY FOR CODEX RE-VERIFICATION`
- **Audit Status:** `PENDING_CODEX_REVERIFICATION`
- **License Status:** `PENDING_DEVELOPER_DECISION` (no `LICENSE` file or SPDX classifier assigned)
- **Publication Status:** `NOT_PUBLISHED` (strictly local workspace release candidate; zero Git commits, tags, pushes, or package registry uploads)

---

## 1. Overview & Implemented Capabilities

`v0.1.0-rc.3` preserves the complete **MergeFlow AI** core engine, benchmark, **Warm Minimalism** Studio frontend, and `CP0`–`CP7_UX` / `audit/FINAL_AUDIT/` evidence archives while resolving all 14 independent audit findings (`F-001`–`F-014`):

- **MergeFlow-Core (`src/mergeflow/`):** Zero-dependency Python >= 3.11 standard-library core (`[project].dependencies = []`):
  - **CP1 Deterministic Integration Engine:** Four-revision synthetic Git evaluation (`B`, `X`, `Y`, `XY`), semantic interference detection, SQLite query counting, and deterministic search comparisons (`MF-001`–`MF-006`).
  - **CP2 Change Intelligence Engine:** Immutable Git diff inspection, Python AST extraction, qualified symbol indexing, import/call dependency resolution, SQL/cache resource analysis, revision-aware Shared Change-Impact Graph, and heuristic interaction ranking.
  - **CP3 Agentic AI Engine:** Provider-independent `ModelProvider` abstraction (`ollama`, `mock`), logical `Investigator` and `Joint Reconciler` roles within a single bounded controller, progressive source retrieval, experimental memory, structured edit validation, and 4 strategy arms (`S1`–`S4`).
  - **CP4 Hardened Verification & Benchmarking:** Containerized candidate worker (`--network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges:true --user=65534:65534`), `allow_host_fallback=False`, host-owned `TrustedEvaluator`, `SQLiteResourceBroker`, 9-condition acceptance gate (`VERIFIED_FOR_SCOPE`), unsigned canonical SHA-256 receipts (`cp4-verification-receipt-v1`), and 30-pair bootstrap latency benchmarking.
  - **CP5 AST-Guided Refinement & MergeFlow-Bench (`mergeflow-bench-v1.0.0`):** Immutable AST source anchors, lineage tracking, 18 declared agent tools, 18 scenarios across 18 unique families (`6` dev, `3` cal, `9` held-out; `17 VALIDATED`, `1 UNSUPPORTED` `MF-018`), resumable frozen campaign runner, and statistical hypothesis analysis.
- **MergeFlow Studio (`src/mergeflow/studio/` + `apps/studio-web/`):**
  - Optional `[studio]` FastAPI backend bound strictly to loopback (`127.0.0.1:8420`), WAL SQLite store (`.mergeflow_studio/studio.db`), managed subprocess worker + Docker label cleanup, SSE event streaming with `Last-Event-ID` replay, Host/Origin/CSRF session controls, and idempotent ingestion (`55` historical runs, `1,317` historical events, `7` historical receipts, `26` held-out campaign runs).
  - Lazy code-split **Warm Minimalism** React 18 + TypeScript + Vite 7 SPA (zero Three.js/Motion dependencies; React Router 7 + Vitest 5 + Vite 7 upgrades clearing all `npm audit` advisories) built around light cream (`#F7F4ED` / `#FFFEFA` / `#344B3C` sage), simple original SVG mark, `Cmd/Ctrl+K` Search Command Palette, `@xyflow/react` 2D Change-Impact & lineage graphs + accessible table mode, Recharts analytics, bundled `@fontsource/{inter,jetbrains-mono}` offline typography, bounded 8-hour TTL sessions, 6-category provenance badges, and 10 simplified workspaces.

---

## 2. Supported vs. Unsupported Workflows

### Supported
- Local macOS `arm64` (tested on macOS `27.0.1`, Python `3.11.15`, Node `v24.22.1`, npm `11.19.1`, Docker `29.10.1`, Ollama `0.40.19`).
- Installing core engine/CLI (`pip install --no-deps dist/mergeflow-0.1.0rc3-py3-none-any.whl`) without web/FastAPI dependencies, running static analysis (`analyze`, `graph`, `context`), CLI scenario inspection, benchmark catalog inspection/planning, and receipt verification.
- Running full MergeFlow Studio locally (`[studio]` + `apps/studio-web/dist/`) for historical artifact exploration, live CP2 analysis, receipt verification, dry-run campaign planning, and bounded single-task `MF-001` Ollama/Docker runs.

### Unsupported / Deferred
- Live autonomous repair against `MF-018` (`UNSUPPORTED_SCENARIO`: textual merge conflict) or arbitrary `AUTHORIZED_LOCAL_REPO` checkouts (`400 UNSUPPORTED_REPOSITORY_MODE`, read-only inspection only).
- Launching full multi-hour benchmark campaigns from Studio (`POST /api/v1/benchmarks/plans` generates frozen dry-run schedules with `executed_runs=0`; actual campaigns run exclusively via `mergeflow bench run`).
- Multi-user authentication, public network exposure, Windows/Linux verification (untested), automatic model downloads, and public cloud deployment.
- Any main-repo Git commit, push, tag, package upload, or license selection until after the independent OpenAI Codex audit.

---

## 3. Experimental Summary (Honest Evidence Scope)

- **CP1 Robustness Caveat (`checkpoints/CP2/results/cp1_robustness.json`):** The initial CP1 fixed-order pilot (`4/4` joint vs `1/4` sequential) degraded under randomized ordering and after removing manually authored refinement links / strategy-family leakage (`24/40` vs `23/40` across randomized pools; eliminated after removing hints).
- **CP2 Graph Ablation (`checkpoints/CP2/results/graph_ablation.json`):** Across `12` small synthetic fixtures, `full_graph` achieved `0.7273` precision / `1.000` recall / `1.000` top-1 vs `diff_only` `0.4545 / 0.625 / 0.500`.
- **CP4 Controlled Reference Baselines (`checkpoints/CP4/results/statistical_analysis.json`):** Comparing pre-written naive vs. efficient reference implementations (30 seeded `AB`/`BA` pairs each): `MF-001` `12 -> 5` queries (`-16.16%` latency), `MF-002` `10 -> 4` (`-45.15%`), `MF-003` `21 -> 2` (`-81.03%`). These do **not** measure autonomous LLM optimization discovery.
- **CP5 Development Phase B:** Under `qwen2.5-coder:7b` + `ast-guided-v1` + `cp5-prompts-v1.2.0`, `2` original live repairs succeeded on development scenario `MF-001` (`RECEIPT_VALID`), excluded from held-out scoring.
- **CP5 Held-Out Matched Evaluation (`0/24`, `LIVE_REPAIR_FAILED`, `NO_DEMONSTRATED_ADVANTAGE`):** Across `MF-010`–`MF-015` x `S1`–`S4` (`24` runs) + `2` held-out negative controls (`2/2` accurate): **`0/6` verified in every arm (`S1`–`S4`)**, zero demonstrated advantage on `HYP-A`, `HYP-B`, or `HYP-C` (`family_bootstrap_ci = [0.0, 0.0]` floor effect at 7.6B parameter capacity).
- **CP6 Studio Live Demo:** One bounded run (`MF-001_graph-joint_studio_558382d6`, `229.1s`, `3` model calls, `2` candidate attempts, `22/22` SSE events) completed as `BUDGET_EXHAUSTED` (`verified_for_scope = false`), demonstrating end-to-end execution plumbing.

---

## 4. Packaging, Security Hygiene & Known Issues

- **Distributions:** `dist/mergeflow-0.1.0rc3-py3-none-any.whl` and `dist/mergeflow-0.1.0rc3.tar.gz` (superseding prior `0.1.0rc1`/`0.1.0rc2` artifacts moved to `tmp/archived_rc_dists/` while preserving historical checkpoint manifests); frontend assets (`apps/studio-web/dist/`) build cleanly via Vite 7 / Node/npm.
- **Dependency Audits (`audit/FINAL_CORRECTIONS/results/`):** `pip-audit 2.10.1` against `requirements/full.lock.txt` (`28` third-party packages scanned) reported **`0` known vulnerabilities**; `npm audit --json` in `apps/studio-web` reported **`0` vulnerabilities** across all severities after upgrading `react-router-dom`, `vite`, `@vitejs/plugin-react`, `@tailwindcss/vite`, `tailwindcss`, and `vitest`.
- **Live Docker & Patch Validation Security:** Live Docker `29.10.1` security/grader probes (`F-012A`, `use_subprocess_transport=False`) and bare `/dev/null` diff header pre-validation (`F-014`) passed with `0` leftover containers; Studio session cookies enforce bounded 8-hour TTL (`F-008`, `MERGEFLOW_STUDIO_SESSION_TTL_SECONDS`).
- **Secret, PII & Historical Integrity:** `0` leaked credentials or `/Users/<username>` / email / Figma ID strings across proposed public files and `audit/FINAL_CORRECTIONS/`; `673/673` CP0–CP6 and `46/46` `audit/FINAL_AUDIT/` artifacts remain unmodified.
- **Residual Risks & Open Decisions:** Unsigned SHA-256 receipts, Docker Desktop VM isolation boundary, Remotion Source-Available media scope (`media/mergeflow-showcase/production/ASSET_LICENSES.md`), protected benchmark co-location policy (`audit/FINAL_CORRECTIONS/DEVELOPER_DECISIONS.md`), deferred root license selection (`docs/LICENSE_OPTIONS.md`), and pending OpenAI Codex re-verification (`audit/FINAL_CORRECTIONS/CODEX_REVERIFICATION_HANDOVER.md`).
