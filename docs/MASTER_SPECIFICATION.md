# MergeFlow AI — Master Specification

> **Provenance Notice (CP0):** Original preliminary research files (`RES-01` through `RES-08` in [docs/research/RESEARCH_INDEX.md](research/RESEARCH_INDEX.md)) were **unavailable** in the local workspace during CP0. Accordingly, all sections below are explicitly based on the **supplied CP0 project brief** (`BRIEF-CP0`, 2026-12-02) rather than direct inspection of those external files. No fictional citations, test results, or external benchmarks are included.

---

## 1. Project Identity

- **Project Name:** MergeFlow AI
- **Full Title:** Autonomous Multi-Agent Semantic Integration and Performance Reconciliation Engine
- **Repository Form:** Single Python modular monolith (`src/mergeflow/`), unifying `MergeFlow-Core`, `MergeFlow-Bench`, and future `MergeFlow Studio` as components of one project rather than three separate applications.
- **License Status:** **Pending developer decision** (no license assigned in CP0).
- **Current Checkpoint Status:** `CP0` (`CONDITIONAL PASS`), `CP1` (`PASS`, fixed-pool pilot), `CP2` (`PASS`: Change Intelligence & Shared Change-Impact Graph), `CP3` (`PASS`: bounded agent controller, structured edits, live Docker+Ollama integration), `CP4` (`PASS` Engineering / `57/58` Gates `PASS`, `G48 NOT APPLICABLE`), and **`CP5` (`CP5 PASS` Engineering | `LIVE_REPAIR_FAILED` on held-out `qwen2.5-coder:7b` | `NO_DEMONSTRATED_ADVANTAGE` across `HYP-A`/`HYP-B`/`HYP-C`)** — implemented cleanly with pure Python stdlib (`dependencies = []`). CP6 Studio and CP7 remain **not implemented**.

---

## 2. Executive Summary

Software teams and AI coding agents increasingly develop features concurrently in isolated Git branches. Even when each branch passes its own unit tests and Git merges the branches cleanly without textual conflicts, the integrated codebase frequently suffers from **joint semantic and performance defects**: broken business invariants, stale caches, redundant database queries, or N+1 regressions.

Moreover, fixing correctness in isolation can breach latency or query budgets, while optimizing performance in isolation can break functional invariants.

MergeFlow AI investigates whether an autonomous software integration engine—starting from a **deterministic four-revision evaluator** and progressing to bounded LLM-assisted investigation and repair search—can generate better integration repairs by jointly tracking **correctness** and **performance feedback** throughout the repair search.

All three preliminary research investigations (as summarized in `BRIEF-CP0`) recommended a **conditional GO** for a tightly scoped deterministic-first architecture, deferring an earlier large eight-tier multi-agent design, API/UI work, and statistical latency harnesses until a deterministic proof of concept succeeds.

---

## 3. Problem Statement

When two Git branches `X` and `Y` diverge from a common base `B`:

1. Branch `X` passes its own test suite.
2. Branch `Y` passes its own test suite.
3. `git merge` of `X` and `Y` into `XY` may succeed with zero textual conflicts.
4. Yet the combined revision `XY` can fail due to:
   - Incorrect or inconsistent runtime behavior.
   - Shared-state inconsistencies (caches, database rows, global state).
   - Violated cross-feature business requirements.
   - Unexpected feature interactions.
   - Multiplicative or redundant database operations.
   - Performance regressions.

Addressing only functional bugs often introduces excessive database queries or latency; optimizing only performance often reintroduces stale state or logic bugs. MergeFlow AI addresses this joint reconciliation problem.

---

## 4. Motivating Example

*(Illustrative scenario from `BRIEF-CP0`; no measured experimental results exist yet.)*

Consider a Python e-commerce application:

- **Branch `X`:** Introduces product-price caching to reduce read queries.
- **Branch `Y`:** Introduces bulk product-price updates.
- Both branches pass their respective tests independently, and Git merges them cleanly.
- **Combined failure in `XY`:** After a bulk price update executes, the application serves stale cached prices.
- **Candidate repairs and trade-offs:**
  - *Removing caching altogether:* Restores price consistency, but may exceed the frozen database query budget.
  - *Clearing the entire cache:* Restores consistency, but may cause excessive cache misses and query overhead under mixed read/write workloads.
  - *Invalidating only affected entries:* Preserves consistency while staying within the query budget, if affected keys can be accurately tracked across bulk updates.
  - *Version-based cache invalidation:* Offers fine-grained consistency at bounded metadata overhead.
  - *Time-based expiration (TTL):* Reduces query volume, but violates immediate price consistency requirements.

MergeFlow AI is intended to compare candidate repairs against **independently defined correctness checks** and **frozen performance budgets** across controlled workloads.

---

## 5. Target Users

- **Software engineers and tech leads** integrating parallel feature branches (especially branches authored by multiple developers or AI coding agents).
- **Applied AI / SE researchers and evaluators** benchmarking multi-branch semantic and performance integration approaches via `MergeFlow-Bench`.
- **Technical reviewers** inspecting candidate reconciliation patches alongside deterministic correctness and query-cost evidence (eventually via `MergeFlow Studio`).

---

## 6. Project Objectives

1. **Deterministic Foundation (CP1):** Build a deterministic four-revision evaluator (`B`, `X`, `Y`, `XY`) for Python repositories using SQLite query counts as the initial performance signal, plus ~6 controlled pilot scenarios using original, reviewed synthetic fixtures (never executing arbitrary generated/untrusted code) to compare joint feedback search against a strong sequential repair-and-optimization baseline.
2. **Pilot Decision Gate:** Use CP1 empirical results to decide whether the specialized joint repair-search direction outperforms sequential and general-purpose baselines enough to justify further investment.
3. **Change Intelligence (CP2):** Add Git diff analysis, Python AST/symbol extraction, shared-state dependency analysis, and a lightweight shared change-impact graph.
4. **Restricted Execution & Bounded Agentic Search (CP3):** Establish restricted candidate execution isolation as a mandatory prerequisite before running LLM-generated candidate code, then integrate bounded LLM Investigator and Joint Reconciler roles with failed-patch memory and strict search budgets.
5. **Advanced & Independent Verification (CP4):** Strengthen independent grading via filesystem, process, and tool-access separation (since Python module/import boundaries alone are insufficient) and add statistical latency verification where appropriate.
6. **Independent Benchmarking (CP5):** Expand `MergeFlow-Bench` toward ~30 scenarios (dev, calibration, held-out, negative controls, baselines, ablations) if prior results justify it.
7. **Developer Studio & Portfolio Release (CP6–CP7):** Build the FastAPI/React studio and prepare reproducible artifacts only after the core engine is empirically validated.

---

## 7. MergeFlow-Core

The core software integration engine (not yet implemented in CP0), eventually responsible for:

- Cross-branch semantic interference analysis.
- Cross-branch performance interference analysis.
- Shared change-impact intelligence across `B`, `X`, `Y`, `XY`.
- Bounded autonomous investigation of root causes.
- Joint performance-aware repair search with failed-patch memory.
- Controlled candidate patch experiments in restricted environments.
- Deterministic joint verification and evidence reporting.

---

## 8. MergeFlow-Bench

The independent evaluation framework (not yet implemented in CP0), eventually responsible for:

- Original controlled multi-branch integration scenarios.
- Independently authored correctness requirements.
- Repeatable performance workloads and frozen budgets.
- Strong comparative baselines (sequential repair-then-optimize, general-purpose coding agents).
- Held-out scenario evaluation and negative controls.
- Reproducible, honestly reported experimental results (including failures and inconclusive runs).

---

## 9. MergeFlow Studio

The future developer-facing application (deferred to CP6; not implemented in CP0), eventually responsible for:

- Repository and branch selection.
- Triggering and monitoring integration investigations.
- Visualizing agent experiments and candidate search trajectories.
- Inspecting candidate diffs alongside correctness and query/latency evidence.
- Supporting human review and sign-off on recommended patches.

---

## 10. Initial Supported Scope

Per consolidated preliminary decisions in `BRIEF-CP0`:

- **Language & Domain:** Python applications initially, using SQLite for controlled database workloads.
- **Branch Topology:** Two independently developed Git branches (`X` and `Y`) sharing a common base (`B`), evaluated together as merged revision (`XY`).
- **Initial Performance Metric:** Deterministic database query counts (`Q`) measured under comparable controlled workloads.
- **Evaluator-First Order:** Deterministic evaluator and pilot comparison before any LLM integration or UI.

---

## 11. Explicitly Excluded Functionality

Excluded from CP0 (and deferred or explicitly out of initial scope):

- **CP0 Exclusions:** Semantic conflict detection, four-revision evaluator, candidate patch generation, performance algorithms, LLM agents, LangGraph, shared change-impact graph, benchmark scenarios, Docker candidate runner, FastAPI backend, React frontend, cloud deployment, GitHub publishing.
- **Initial Architectural Exclusions:**
  - The original large eight-tier architecture with numerous specialized agents is **not approved** for immediate implementation.
  - Multi-language support beyond Python is excluded initially.
  - `N > 2` simultaneous branch merges are excluded initially.
  - Production deployment, live customer data, and unisolated host execution of untrusted candidate patches are excluded.

---

## 12. Proposed Independent Contribution

*(Research hypothesis — NOT yet demonstrated.)*

MergeFlow AI proposes to test whether **jointly evaluating functional correctness and quantitative performance constraints (starting with deterministic query counts) inside the repair search loop across four revisions (`B`, `X`, `Y`, `XY`)** produces higher-quality integration patches—with fewer correctness/performance ping-pong regressions—than sequential repair-then-optimize pipelines or unguided general-purpose coding agents.

---

## 13. Existing Research Overlap

Based on `BRIEF-CP0` (external research reports `RES-01`–`RES-08` unavailable locally for direct citation verification):

- Existing semantic merge/integration conflict research and automated program repair (APR) literature already address cross-branch behavioral interference, test-based repair, and change-impact analysis.
- Performance regression detection and performance-guided optimization tools (including referenced work such as *PerfAgent*) overlap with performance optimization loops.
- **Unresolved Research Overlap Questions:**
  - Global novelty of MergeFlow AI relative to prior semantic-merge and performance-repair work has **not** been established.
  - `PerfAgent`'s reusable codebase and licensing terms were **not fully verified** in the prior investigations.
  - Whether a specialized joint repair engine meaningfully beats a strong general-purpose coding agent on multi-branch integration scenarios remains an open empirical question.

---

## 14. Open-Source Reuse Strategy

- **Standard Python & Ecosystem Tools:** Use standard Git, Python `ast`, `pytest`, `ruff`, and SQLite (`sqlite3`) instrumentation first without heavy framework dependencies.
- **`mini-swe-agent`:** Treated strictly as a **provisional, optional agent foundation** after CP1 pilot validation—**not** the foundation of the entire MergeFlow AI architecture.
- **Deferred Libraries:** `LangGraph`, `NetworkX`, `LibCST`, `FastAPI`, `React`, `NumPy`, `SciPy`, Docker SDKs, and LLM provider SDKs are deferred until their respective checkpoints (CP2–CP6) are justified and approved.
- **External Code Verification Rule:** No third-party research repository (e.g., `PerfAgent`) will be integrated without directly verifying source availability, compatibility, and license compliance.

---

## 15. High-Level Architecture

A modular Python monolith progressing from deterministic evaluation to bounded agentic repair:

1. **Run Controller & Repository Manager:** Checks out/worktrees revisions `B`, `X`, `Y`, `XY`.
2. **Four-Revision Evaluator:** Runs controlled correctness and workload probes across all four revisions and computes interaction signals.
3. **Change Intelligence & Shared Change-Impact Graph (CP2+):** Maps diffs, AST symbols, and shared state dependencies across branches.
4. **Bounded Reasoning Roles (CP3+):** Logical **Investigator** and **Joint Reconciler** roles (initially one bounded model controller) proposing candidate repairs with failed-patch memory.
5. **Restricted Experiment Runner & Deterministic Joint Gate (CP1 fixtures / CP3+ isolation):** CP1 runs only original, reviewed synthetic fixtures; restricted disposable execution isolation is a mandatory prerequisite before executing LLM-generated candidate code in CP3.
6. **Independent Final Evaluator & Evidence Reporter:** Evaluates surviving candidates against held-out checks isolated via filesystem, process, and tool-access separation before human review.

See [docs/ARCHITECTURE.md](ARCHITECTURE.md) for the complete Mermaid diagram, component breakdown, and mathematical definitions.

---

## 16. Agentic Reasoning Responsibilities

*(Deferred to CP3; not implemented in CP0 or CP1.)*

- Interpret four-revision behavioral and query-cost contrasts alongside shared change-impact summaries.
- Formulate falsifiable hypotheses explaining *why* `X` and `Y` interfere semantically or quantitatively.
- Propose candidate patches explicitly balancing correctness invariants and query budgets.
- Learn from failed candidates via structured failed-patch memory within a strict iteration/token budget.
- **Constraint:** Agents must never modify acceptance tests, budgets, or instrumentation.

---

## 17. Deterministic Verification Responsibilities

- Establish comparable workloads, seeded data, runtime configuration, initialization, and instrumentation across `B`, `X`, `Y`, and `XY`.
- Explicitly distinguish tests across the four revisions as **applicable (passed)**, **applicable (failed)**, **inapplicable**, or **missing**—never treating inapplicable or missing required tests as passing.
- Instrument SQLite query counts under controlled conditions rather than relying on noisy wall-clock timings in early checkpoints.
- Enforce the joint candidate acceptance rule (valid execution, required correctness pass, query cost within frozen budget, protected requirements preserved).
- Treat missing metrics, crashed runs, or missing observations as **failures**, never passes.
- Separate development feedback signals from independent final held-out verification using filesystem, process, and tool-access separation (Python module/import boundaries alone are insufficient).

---

## 18. Performance Measurement Strategy

- **Primary Initial Metric (CP1–CP3):** SQLite database query counts (`Q`) executed during controlled scenario workloads; query counts are reproducible when the workload, seeded data, runtime/SQLite configuration, initialization state, and query-counting instrumentation are controlled.
- **Future Statistical Latency (CP4+):** Controlled wall-clock / latency distributions (with warmups, repeated trials, and statistical testing) added only after query-count measurement is solid, mindful of hardware thermal/memory constraints on Apple M4 16 GB.
- **Comparability Rule:** `Q(B)`, `Q(X)`, `Q(Y)`, and `Q(XY)` are only comparable when executed under controlled, matching workload, seeded data, runtime configuration, initialization, and counting boundaries.

---

## 19. Scientific Evaluation Plan

- **CP1 Pilot (~6 scenarios):** Controlled 2-branch scenarios testing joint feedback search vs. strong sequential repair-then-optimize baseline.
- **Go / No-Go Continuation Criterion:** Expand only if CP1 demonstrates clear feasibility and concrete justification over simpler baselines.
- **CP5 Full Evaluation (toward ~30 scenarios, conditional):**
  - Partition into development, calibration, and held-out suites.
  - Include negative controls (clean merges and intentionally infeasible budgets).
  - Compare against both sequential baselines and general-purpose coding agents.
  - Conduct ablations (e.g., removing performance feedback during repair search, removing shared impact graph).
  - Report all failures, ties, and inconclusive outcomes honestly.

---

## 20. Hardware Constraints

- **Development Host:** MacBook Air M4, `arm64`, 16 GB unified memory (`17,179,869,184` bytes), macOS 27.0.1.
- **Implications:**
  - Keep runtime dependencies minimal and memory footprint small.
  - Avoid spinning up heavyweight multi-container fleets, local vector DB clusters, or large local LLMs during core development.
  - Isolate untrusted candidate execution carefully while respecting 16 GB unified RAM limits (e.g., lightweight single disposable containers or restricted subprocess sandboxes rather than heavy parallel VMs).
  - Statistical latency measurements (CP4+) must account for MacBook Air passive cooling (thermal throttling) through controlled trial ordering and variance reporting.

---

## 21. Technology Stack

- **CP0 (Implemented):** Python `3.11.15` (Homebrew, `>=3.11` required), standard library (`argparse`, `sqlite3`, `subprocess`, `dataclasses`, `json`, `platform`, `shutil`), `setuptools`, `pytest`, `ruff`, local `git`.
- **CP1–CP2 (Implemented):** Pure Python stdlib (`dependencies = []`) + `git` + `sqlite3` `set_trace_callback` instrumentation + Python `ast` + unified revision-aware adjacency graph (`src/mergeflow/intelligence/`). No `NetworkX`, `LibCST`, or Neo4j introduced.
- **CP5 (Implemented):** Pure Python stdlib (`dependencies = []`) bounded LLM provider abstraction, hardened Docker + host `TrustedEvaluator`, AST-guided source anchors (`ast_edits.py`), 12k context manager, and 18-task `MergeFlow-Bench`.
- **CP6 (Implemented — Optional `[studio]` Extra):** FastAPI loopback backend (`src/mergeflow/studio/`), WAL SQLite metadata store, SSE event bus, and React 18 + TypeScript + Vite web application (`apps/studio-web/`).
- **Optional Future Deployment (CP7):** Optional Azure deployment (explicitly deferred; local-first execution takes priority).

---

## 22. Implementation Checkpoints

Provisional sequence (see [docs/DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) for details):

- **CP0:** Workspace initialization and development foundation *(done — `CP0 CONDITIONAL PASS`)*.
- **CP1:** Deterministic proof of concept (`MF-001`–`MF-006` pilot; *done — `CP1 PASS`*).
- **CP2:** Change Intelligence Engine *(done — `CP2 PASS`)*.
- **CP3:** Agentic AI Engine & Restricted Candidate Execution *(done — `CP3 PASS` after live Docker/Ollama activation & structured-edit finalization)*.
- **CP4:** Advanced Verification, Evaluator Isolation, Statistical Performance Benchmarking & Live Repair Validation *(done — engineering `CP4 PASS` (`57/58`, `G48 N/A`); `20/20` Docker isolation, `30/30` paired benchmarks per scenario, controlled receipts valid, live `qwen2.5-coder:7b` `0/3` final repairs)*.
- **CP5:** AST-Guided Repair, Agent Refinement & `MergeFlow-Bench` (`mergeflow-bench-v1.0.0`, 18 tasks across 18 distinct families; *done — engineering `CP5 PASS`, live held-out repair `LIVE_REPAIR_FAILED` (`0/24` verified; 2 dev repairs on `MF-001` `RECEIPT_VALID`), `HYP-A`/`HYP-B`/`HYP-C` `NO_DEMONSTRATED_ADVANTAGE`*).
- **CP6:** MergeFlow Studio (FastAPI + React TypeScript full-stack loopback developer platform; *done — `CP6 PASS`*).
- **CP7:** Portfolio release & optional Azure deployment *(deferred pending developer approval)*.

---

## 23. Research Limitations

Explicitly carried forward from `BRIEF-CP0` (and unverified primary reports):

1. Global research novelty has **not** been established.
2. Superiority of joint repair search over sequential repair-then-optimize has **not** been demonstrated.
3. **Zero** actual MergeFlow AI benchmark results exist yet.
4. General-purpose coding agents may achieve comparable or better results on these integration tasks.
5. Existing semantic integration and performance optimization research must be acknowledged and compared fairly once primary literature files are reviewed.
6. `PerfAgent`'s reusable implementation and license were not fully verified in prior investigations.
7. `mini-swe-agent` is a provisional optional foundation, not a complete project architecture.
8. Preliminary reports (`RES-01` through `RES-08`) were absent from the local workspace during CP0, so exact document-level disagreements beyond the points summarized in `BRIEF-CP0` remain unverified directly.

### Documented Tension / Disagreement Points From Preliminary Synthesis (`BRIEF-CP0`)

- **Architectural Scope Tension:** Earlier exploratory concepts proposed a large eight-tier multi-agent architecture (and an earlier "MergeMind" blueprint), whereas consolidated independent verification rejected immediate implementation of that complex architecture in favor of a deterministic-first, two-branch modular monolith.
- **Agent Foundation Tension:** While `mini-swe-agent` was identified as a potential building block, independent verification noted it must remain provisional and optional rather than dictating the system architecture.
- **Value-Add Uncertainty:** Whether MergeFlow AI provides measurable advantages over general-purpose coding agents remains an empirical hypothesis rather than an established conclusion.

---

## 24. Open Technical Decisions

1. **Software License:** Needs explicit developer choice before any public release or external distribution.
2. **Git Author Identity & Publication Approval:** Official `origin` remote (`https://github.com/Mithran-07/Merge-Flow-AI.git`) is configured; repository-local `user.name`/`user.email` and explicit push authorization remain pending.
3. **CP1 Pilot Scenario Selection & Workload Design:** Exact schemas and correctness assertions for the ~6 pilot scenarios to be designed in CP1.
4. **Restricted Execution Mechanism (CP3 Prerequisite / CP4 Hardening):** Exact choice between lightweight Docker containers vs. restricted OS subprocess isolation on macOS Apple Silicon (must be established before executing LLM-generated candidate code in CP3, not deferred to CP4; CP1 uses reviewed synthetic fixtures only).
5. **LLM Provider & `mini-swe-agent` Decision (CP3):** Contingent on CP1 pilot continuation verdict and cost/API preferences.
6. **Integration of Missing Preliminary Research Files:** Reconciliation of `RES-01`–`RES-08` if supplied to `docs/research/` (non-blocking for CP1 progression).

---

## 25. CP5 Additions: AST-Guided Repair, Progressive Context, Performance Feedback & MergeFlow-Bench

Implemented inside `src/mergeflow/{execution,agents,bench}/` (pure Python stdlib, `dependencies = []`):

1. **AST-Guided Editing (`execution/source_anchors.py`, `execution/ast_edits.py`):** Immutable SHA-256 `SourceAnchor` symbol cataloging (`>=12`-char unambiguous prefix + full hash validation, no-op rejection, overlap rejection, AST syntax check, deterministic diff synthesis, legacy `structured_edits` and `unified_diff` compatibility preserved).
2. **Progressive Agent Refinement (`agents/{context_manager,memory,diversity,repair_planner,performance_feedback}.py`):** Hard `12000`-character context ceiling, Stage-1 redaction with truncation reporting, mechanism-level memory, candidate lineage (`parent_candidate_id`), workload resource attribution feedback, and bounded stagnation escape (`cp5-prompts-v1.2.0`).
3. **MergeFlow-Bench (`benchmarks/mergeflow_bench/`, `src/mergeflow/bench/`):** Reduced-scope 18-task benchmark (`17 VALIDATED`, `1 UNSUPPORTED` `MF-018`) across 18 unique families (`6` development, `3` calibration, `9` held-out), protected final specification exclusion, resumable frozen campaign runner, exact two-sided McNemar + Holm-Bonferroni + 6-block factorial + block-bootstrap statistical reporting, and honest empirical disclosure (`2` dev `MF-001` `RECEIPT_VALID` repairs; `0/24` held-out repairs under `qwen2.5-coder:7b`; `2/2` held-out controls accurate; `NO_DEMONSTRATED_ADVANTAGE` across `HYP-A`/`HYP-B`/`HYP-C`).
4. **MergeFlow Studio & Release Candidate (`src/mergeflow/studio/`, `apps/studio-web/`, `v0.1.0-rc.3` / `0.1.0rc3`):** Local-first loopback (`127.0.0.1:8420`) FastAPI (bounded 8h TTL sessions, Host/Origin/CSRF) + SQLite WAL + SSE developer platform and **Warm Minimalism** React 18 TypeScript SPA packaged cleanly with `[studio]` optional isolation, isolated clean-install verification, `0/673` historical CP0–CP6 drift, `0` npm/pip advisories, live Docker `29.10.1` probes, security/license/publication inventories, and `audit/FINAL_CORRECTIONS/` Codex re-verification handover.
