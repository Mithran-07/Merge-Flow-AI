# MergeFlow AI — Development Roadmap

> **Provisional Notice:** All checkpoints after CP0 are **conditional** on empirical verification outcomes from preceding checkpoints. No calendar completion dates are guaranteed. Engineering-hour estimates are planning guides only.

---

## CP0 — Workspace Initialization *(Current Checkpoint)*

**Goal:** Establish a reproducible local Python workspace, shared multi-agent documentation (`AGENTS.md`, specifications, ADRs, roadmap, research inventory), Git repository setup, minimal CLI package (`mergeflow`), smoke tests, and machine-readable verification evidence.

**Scope Boundary:** No semantic conflict detection, four-revision evaluator, LLM integration, benchmark scenarios, or UI code.

---

## CP1 — Deterministic Proof of Concept *(Proposed Next)*

**Estimated Effort:** 8–12 engineering hours *(subject to actual implementation complexity)*.

**Planned Deliverables:**
- Four-revision evaluator (`B`, `X`, `Y`, `XY`) with deterministic workspace management and comparable workloads.
- ~6 original, reviewed synthetic two-branch Python/SQLite integration pilot scenarios (no execution of arbitrary generated or untrusted code in CP1).
- Independently defined functional correctness checks explicitly tracking applicable (passed), applicable (failed), inapplicable, and missing test states without treating inapplicable or missing required tests as passing.
- SQLite database query-count (`Q`) instrumentation reproducible under controlled workload, seeded data, runtime configuration, initialization, and instrumentation.
- Reviewed candidate repair fixtures and deterministic joint eligibility gate.
- Strong **sequential repair-then-optimize** baseline vs. **joint feedback search** comparison.

**Decision Gate:** Pilot evidence must explicitly determine whether continuing the specialized joint repair-search direction is justified over sequential or simpler baselines.

---

## CP2 — Change Intelligence Engine *(Conditional on CP1)*

**Planned Deliverables:**
- Git diff extraction across `B -> X` and `B -> Y`.
- Python AST and symbol extraction.
- Shared-state dependency analysis (database tables, caches, shared globals/modules).
- Lightweight shared change-impact graph.
- Interaction surface prioritization for downstream investigation.

---

## CP3 — Agentic AI Engine *(Implemented — `CP3 PASS`)*

**Implemented Deliverables (`dependencies = []`):**
- **Restricted execution subsystem (`src/mergeflow/execution/`):** `allow_host_fallback=False`, hardened `docker run` construction, `.git`-free disposable workspaces, single-phase `phase_spec.py`, `GuardedSQLiteConnection` + stdin `result_nonce` `worker.py`, structured source edits (`structured_edits.py`), and non-executing `MockCandidateExecutionRunner`.
- **Model providers (`src/mergeflow/agents/providers/`):** Typed `ModelProvider`, `MockModelProvider` test double, `OllamaProvider` (`POST /api/chat` JSON schema mode, `num_ctx=12288`; zero external agent frameworks per `ADR-026`).
- **Bounded Controller, Investigator & Joint Reconciler (`src/mergeflow/agents/`):** 16 explicit states, 18 typed tools, isolated memory + deduplication, matched budgets, `S1`–`S4` workflows, 15-category `experiment_manifest.json`, and `mergeflow agent` CLI (`50/50` CP3 gates `PASS`).

---

## CP4 — Advanced Verification *(Implemented — Engineering `CP4 PASS`, `57/58` Gates `PASS`, `G48 NOT APPLICABLE`)*

**Implemented Deliverables (`dependencies = []`):**
- **Host-owned `TrustedEvaluator`, typed IPC & `SQLiteResourceBroker` (`src/mergeflow/execution/`):** Moved assertions, seeders, and DB ownership completely out of containers onto host; `20/20` Docker isolation probes, `8/8` IPC integrity probes, `11/11` broker checks, and exact CP1==CP4 query-count compatibility verified live against pinned `python@sha256:70328419...`.
- **Independent Final Grading, 9-Clause Acceptance & Canonical Receipts (`src/mergeflow/verification/`):** Fresh container/broker reconstruction, `content_hash` enforcement, canonical SHA-256 receipts (`cp4-verification-receipt-v1`), independent `verify_receipt` (`5/5` valid controlled receipts, `4/4` negative tamper rejections), and 2x reproducibility.
- **Statistical Performance Benchmarking (`src/mergeflow/performance/`):** Equivalent-correctness gate, warmup discard (`5`), `30` seeded `AB`/`BA` paired trials, stdlib `5000`-resample paired bootstrap CIs (`MF-001` `-16.2%`, `MF-002` `-45.2%`, `MF-003` `-81.0%`).
- **Developer-Authorized `qwen2.5-coder:7b` Live Validation:** Pulled & calibrated `qwen2.5-coder:7b` (`3/3` valid, keeping `qwen2.5:3b-instruct`); ran `3` live hardened CLI runs (`2/2` `MF-001` runs passed dev correctness `3/3` at `Q=12 > 6`, `0/3` reached Stage 3 -> `G48 = NOT APPLICABLE`).

> **Mandatory Isolation Rule:** Essential restricted execution isolation is enforced in CP3 and hardened into separate host-owned evaluator vs. minimal worker containers in CP4 before executing any LLM-generated code.

---

## CP5 — MergeFlow-Bench & Agent Refinement *(Implemented — `CP5 PASS` Engineering | `LIVE_REPAIR_FAILED` | `NO_DEMONSTRATED_ADVANTAGE`)*

**Delivered (Reduced-Scope 18-Task Controlled Benchmark):**
- Implemented AST-guided immutable source-anchor editing (`ast_edits.py`, `source_anchors.py`), 12k progressive context budgeting (`context_manager.py`), mechanism-level memory, candidate lineage, SQLite resource feedback, and stagnation escape (`cp5-prompts-v1.2.0`).
- Built `mergeflow-bench-v1.0.0` (18 tasks across 18 unique families):
  - Development split (`MF-001`–`MF-006`: 4 repair + 2 controls)
  - Calibration split (`MF-007`–`MF-009`: 3 unseen repair families + 3 pre-freeze generic fixes)
  - Held-out split (`MF-010`–`MF-015` 6 unseen repair blocks + `MF-016`–`MF-017` validated controls + `MF-018` `UNSUPPORTED` textual-conflict control)
- Executed frozen 26-run sequential hardened campaign (`cp5-held-out-v1.0.0`, `S1`–`S4`) with exact two-sided McNemar, Holm-Bonferroni, 6-block factorial, and block-bootstrap analysis:
  - Phase B dev: `2` verified `MF-001` original repairs (`RECEIPT_VALID`); Calibration: `0/4`; Held-out: **`0/24`** verified repairs (`LIVE_REPAIR_FAILED`), `2/2` controls accurate, **`NO_DEMONSTRATED_ADVANTAGE`** across `HYP-A`/`HYP-B`/`HYP-C`.
  - Complete failure taxonomy, limitations disclosure (`RESEARCH_LIMITATIONS.md`), dataset card (`DATASET_CARD.md`), and `11/11` reproducibility suite recorded cleanly.

*(CP5 stop rule active — CP6 and CP7 remain deferred and unstarted.)*

---

## CP6 — MergeFlow Studio *(Implemented — `CP6 PASS`, Evidence-Driven Local Developer Platform)*

**Delivered:**
- FastAPI loopback-only API backend (`src/mergeflow/studio/`) mounted at `/api/v1` with dedicated `.mergeflow_studio/studio.db` WAL persistence, idempotent CP0–CP5 evidence ingestion (`HistoricalEvidenceIngestor`), SSE live streaming (`StudioEventBus`), managed subprocess cancellation/timeout watchdog (`StudioJobManager`), strict `[studio]` optional dependency isolation, and `mergeflow studio {start,status,ingest}` CLI commands.
- React 18 + TypeScript + Vite SPA (`apps/studio-web/`) implementing 10 connected workspaces (`Overview`, `Repositories`, `Change Intelligence`, `Agent Runs`, `Repairs & Diffs`, `Performance`, `Verification`, `MergeFlow-Bench`, `Evidence & Receipts`, `Settings & Runtime`), `@xyflow/react` change-impact & refinement lineage graphs, Recharts visualizations, dark/light themes, receipt verification, dry-run planning, and Playwright E2E Flows A–F.

*(CP6 stop rule active — CP7 remains deferred pending explicit developer approval.)*

---

## CP7 -> `FINAL-CORRECTIONS` — Release Engineering & Audit Remediation *(Local Release Candidate `v0.1.0-rc.3` / `0.1.0rc3` — `PENDING_CODEX_REVERIFICATION`)*

**Delivered:**
- Historical `CP7` (`v0.1.0-rc.1`, [checkpoints/CP7/REPORT.md](../checkpoints/CP7/REPORT.md)) and `CP7-UX` Warm Minimalism frontend refinement ([checkpoints/CP7_UX/REPORT.md](../checkpoints/CP7_UX/REPORT.md)) preserved alongside `audit/FINAL_AUDIT/` findings.
- `FINAL-CORRECTIONS` (`v0.1.0-rc.3`, [audit/FINAL_CORRECTIONS/REPORT.md](../audit/FINAL_CORRECTIONS/REPORT.md)): fresh PEP 517 Python wheel & sdist (`dist/mergeflow-0.1.0rc3-py3-none-any.whl`, `dist/mergeflow-0.1.0rc3.tar.gz`) with zero runtime core dependencies (`dependencies = []`), clean macOS arm64 lockfiles (`requirements/*.lock.txt`, `0` `pip-audit` advisories), upgraded Studio SPA (`0` `npm audit` advisories, Warm Minimalism), bounded 8-hour Studio sessions, `/dev/null` patch pre-validation, live Docker `29.10.1` security & grader verification (`F-012A`), PII/Remotion license remediation (`F-001`–`F-003`), locked CI workflow (`.github/workflows/ci.yml`), and clean Core/Studio outside-repo install verification.
- **Strictly Local Stop Rule Enforced:** Main Git commit, GitHub push, tag creation, package publication, license selection (`PENDING_DEVELOPER_DECISION`), protected-benchmark publication choice (`PENDING_DEVELOPER_DECISION`), and OpenAI Codex re-verification remain deferred to the developer.
