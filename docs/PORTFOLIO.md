# MergeFlow AI — Portfolio Summary & Technical Profile

## One-Line Description
> MergeFlow AI is a local-first agentic software integration system that analyzes cross-branch changes, investigates semantic interactions, generates candidate repairs, and evaluates them against independent correctness and performance requirements.

## GitHub Repository Description & Topics
- **Short Description:** Local-first semantic merge analysis, bounded AST-guided agent repair, container-isolated verification, and full-stack evidence workbench (`MergeFlow Studio`).
- **Suggested Topics:** `agentic-ai`, `software-engineering`, `python-ast`, `git-analysis`, `docker-isolation`, `sqlite`, `fastapi`, `react-typescript`, `server-sent-events`, `benchmarking`, `static-analysis`, `verification`

## Technical Portfolio Summary
Clean Git merges often hide cross-branch semantic bugs and non-additive SQL/cache regressions (`I(X,Y) > 0`). **MergeFlow AI** unifies three components on local Apple Silicon (`M4`, `16 GB`):
1. **MergeFlow-Core (`src/mergeflow/`):** Zero-dependency Python `>= 3.11` stdlib engine executing immutable Git diff/AST/SQL/cache Change-Impact Graph construction, bounded `16`-state autonomous investigation & `ast-guided-v1` editing, host-owned `TrustedEvaluator` + `SQLiteResourceBroker` container isolation (`--network=none --read-only`), paired bootstrap performance benchmarking, and canonical SHA-256 verification receipts.
2. **MergeFlow-Bench (`benchmarks/mergeflow_bench/`):** Controlled 18-task / 18-family synthetic benchmark (`development`/`calibration`/`held_out`) enforcing protected final specification separation and resumable matched `2×2` evaluation.
3. **MergeFlow Studio (`src/mergeflow/studio/`, `apps/studio-web/` `v0.1.0-rc.3`):** Loopback-secured FastAPI + **Warm Minimalism** React 18 TypeScript workbench (`#F7F4ED` cream palette, `#344B3C` sage accent) with SQLite WAL persistence, bounded 8-hour TTL sessions, real-time SSE streams, `Cmd+K` Search Command Palette, `@xyflow/react` 2D dependency & lineage graphs + accessible tables, Recharts analytics, receipt verification, and explicit 6-category data provenance.

## Grounded Resume Bullet Points
- Architected a pure-stdlib Python `3.11+` four-revision semantic integration engine (`B`, `X`, `Y`, `XY`) and AST-guided repair framework achieving **`0.727` precision / `1.000` recall** across 12 static interaction fixtures vs **`0.455 / 0.625`** for diff-only context.
- Designed a host-container trust boundary separating `--network=none --read-only` candidate Docker containers from a host-owned `SQLiteResourceBroker` (`C`-level `set_authorizer`, stdio JSON-line protocol) and 9-clause `IndependentFinalGrader`, catching self-reported cache forgery and reducing controlled reference query costs from **`12→5`**, **`10→4`**, and **`21→2`** (**`16%–81%`** median latency reduction across 90 paired trials).
- Built **MergeFlow Studio**, a loopback-hardened FastAPI + React TypeScript full-stack platform (**Warm Minimalism** design system, zero `npm audit` / `pip-audit` advisories) with WAL SQLite ingestion, `Last-Event-ID` SSE job streaming, `Cmd/Ctrl+K` Command Palette, interactive `@xyflow/react` 2D graphs, cryptographic receipt verification, and automated backend, Vitest (`11/11`), and Playwright E2E verification across 6 viewports.
- Evaluated bounded local `qwen2.5-coder:7b` inference across **24** held-out benchmark runs; transparently documented **`2`** verified `MF-001` dev repairs alongside **`0/24`** held-out repairs (`NO_DEMONSTRATED_ADVANTAGE`) due to 7B semantic reasoning limits.

## Honest Engineering Interview Answers
- **Why did held-out strategies score `0/24`?** At 7B quantized local capacity across unseen 18-family contracts, semantic/functional synthesis errors and tight query budgets dominated; `graph-sequential` lifted applicable edits to `56.52%`, but functional reasoning prevented final verification (`RESEARCH_LIMITATIONS.md`).
- **Why keep `TrustedEvaluator` and SQLite on the host?** In CP3, sharing an in-container Python process allowed candidate modules to inspect test files or forge query metrics. Moving SQLite and assertions across length-bounded JSON-line IPC eliminates in-process tampering.
