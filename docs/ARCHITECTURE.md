# MergeFlow AI — Target Architecture & Mathematical Foundation

> **FINAL-CORRECTIONS Status (`v0.1.0-rc.3` / `0.1.0rc3`):** Deterministic CP1–CP4 core (`repository/`, `evaluation/`, `intelligence/`, hardened Docker `execution/`, `verification/`, `performance/`), CP5 (`source_anchors.py`, `ast_edits.py`, `agents/`, `bench/`), CP6 `MergeFlow Studio` (`src/mergeflow/studio/`), CP7 release engineering (`dist/`, `requirements/`, `docs/`), **Warm Minimalism Studio SPA (`apps/studio-web/`)**, and `FINAL-CORRECTIONS` security/dependency/reproducibility remediations are **implemented** locally with zero-dependency Python 3.11+ stdlib core (`dependencies = []`). Scientific held-out verdict remains **`LIVE_REPAIR_FAILED`** (`2` Phase B dev repairs on `MF-001` `RECEIPT_VALID`; `0/24` held-out verified repairs); Hypothesis verdicts (`HYP-A`/`HYP-B`/`HYP-C`): **`NO_DEMONSTRATED_ADVANTAGE`**. OpenAI Codex independent re-verification of `v0.1.0-rc.3` remains pending.

---

## 1. Target System Flow

```mermaid
flowchart TD
    U[Developer and Git repository] --> C[Run controller]
    C --> R[Repository manager]
    R --> F[Four-revision evaluator]
    F --> G[Shared change intelligence]
    G --> I[Investigator role]
    I --> J[Joint reconciler role]
    J --> E[Restricted experiment runner]
    E --> V[Deterministic joint verification]
    V -->|Development failure and budget remains| J
    V -->|Eligible candidate| H[Independent final evaluator]
    H -->|Pass| P[Recommended patch and evidence]
    H -->|Fail| X[Explicit non-success outcome]
    V -->|Budget exhausted| X
    P --> U2[Human review]
```

---

## 2. Initial Architecture vs. Future Extensions

To avoid premature complexity (rejecting the unapproved eight-tier multi-agent architecture):

- **CP1 (Deterministic Core First):** Starts strictly with `Run controller`, `Repository manager`, `Four-revision evaluator`, `Correctness verifier`, `Performance verifier`, `Joint verification gate`, and original, **reviewed synthetic fixtures**—**without** LLMs, a change-impact graph, or execution of arbitrary generated/untrusted code.
- **CP2 (Progressive Structural Context):** Adds `Change intelligence engine` and a lightweight `Shared change-impact graph`.
- **CP3 (Single Bounded Controller + Required Execution Isolation):** `Investigator role` and `Joint Reconciler role` may initially be implemented as **two logical roles inside one bounded model controller** rather than independent agent processes; five dedicated agents are **not** required unless controlled experiments empirically justify splitting them. Essential **restricted candidate execution isolation is a mandatory prerequisite before running any LLM-generated candidate code in CP3** (not deferred to CP4).
- **CP4–CP6 (Hardening, Benchmark, Studio):** Adds filesystem/process/tool-access separated independent held-out evaluation hardening, statistical latency verification, `MergeFlow-Bench` expansion, and optional `MergeFlow Studio`.

---

## 3. Component Breakdown

| # | Component | Stage | Implementation Status | Primary Responsibility |
|---|---|---|---|---|
| 1 | **Repository manager** | Initial (CP1) | **Implemented (CP1)** (`repository/`) | Prepares isolated read-only checkouts/worktrees for base `B`, branch `X`, branch `Y`, and merged `XY`; validates clean merge preconditions. |
| 2 | **Four-revision evaluator** | Initial (CP1) | **Implemented (CP1)** (`evaluation/`) | Executes comparable controlled correctness probes and query workloads across `B`, `X`, `Y`, and `XY`, tracking test applicability (`applicable-passed`, `applicable-failed`, `inapplicable`, `missing`) and interaction contrasts. |
| 3 | **Change intelligence engine** | Progressive (CP2) | **Implemented (CP2)** (`intelligence/`) | Extracts immutable Git diffs (`B->X`, `B->Y`), Python AST symbols/fingerprints, imports/calls/shared state/dataflow, conservative SQLite SQL & cache operations, heuristic candidate rankings, structured hypotheses, and budgeted CP3 `InvestigationContext` without executing analyzed repository code. |
| 4 | **Shared change-impact graph** | Progressive (CP2) | **Implemented (CP2)** (`intelligence/graph.py`) | Lightweight stdlib directed typed graph preserving revision & branch provenance (including `removed_in_branches`), cycle-safe bounded traversal (`max_hops=4`), and deterministic JSON serialization. |
| 5 | **Investigator role** | Agentic (CP3) | **Implemented (CP3)** (`agents/investigator.py`) | Logical role interpreting authorized diffs/graph evidence, tracking `HypothesisEvidenceState`, requesting approved diagnostic probes, and separating facts/inference/uncertainty. |
| 6 | **Joint Reconciler role** | Agentic (CP3) | **Implemented (CP3)** (`agents/reconciler.py`) | Logical role synthesizing original unified diffs balancing X+Y invariants and query budgets with strategy-filtered history. |
| 7 | **Candidate experiment runner** | Restricted (CP1 fixtures / CP3–CP4 container isolation) | **Hardened Container Runner implemented** (`execution/`); live Docker `29.10.1` verified | Validates unified diffs/paths (including bare `/dev/null` headers), strips `.git` in disposable candidate workspaces, mounts `/workspace:ro` + `/worker_runtime:ro`, executes inside hardened `docker run --network=none --read-only --cap-drop=ALL`, prohibits unrestricted host fallback (`allow_host_fallback=False`), and runs `MockCandidateExecutionRunner` non-executing doubles for mock tests. |
| 8 | **Correctness verifier** | Host-Owned (`execution/trusted_evaluator.py`, `phase_specs.py`) | **Implemented (CP1–CP4)** (`phase_specs.py`, `trusted_evaluator.py`) | Executes host-owned deterministic dev and protected final correctness assertions cleanly without exposing held-out tests to candidate containers. |
| 9 | **Performance verifier** | Host-Owned (`execution/resource_broker.py`, `performance/`) | **Implemented (CP4)** (`SQLiteResourceBroker`, `performance/`) | Host-owned `:memory:` SQLite with `set_trace_callback`, C-level `set_authorizer`, query/latency deadlines, and 30-pair AB/BA bootstrap benchmarking. |
| 10 | **Joint verification gate** | Core (`verification/gate.py`) | **Implemented (CP1–CP4)** (`verification/gate.py`, `acceptance.py`) | Applies the strict joint candidate acceptance rule against frozen development requirements and query budgets; feeds structured failure evidence back to search until eligible or budget exhausted. |
| 11 | **Independent final evaluator** | Host-Owned (`verification/independent_grader.py`) | **Implemented (CP4)** (`independent_grader.py`, verified live Docker `29.10.1`) | Reconstructs candidates cleanly (`content_hash`), invokes fresh isolated Docker+broker checks on protected requirements/workloads, checks all 9 acceptance conditions, and writes canonical SHA-256 receipts (`verify_receipt`). |
| 12 | **Evidence reporting** | Initial (CP1+) | **Implemented (CP1–CP5)** (`evidence/`, `agents/reporting.py`, `bench/reporting.py`) | Emits structured, reproducible run artifacts, provenance manifests, and verification receipts for human review and audit. |
| 13 | **MergeFlow-Bench** | Eval Suite (CP1/CP5) | **CP5 Implemented (`mergeflow-bench-v1.0.0`, 18 tasks)** (`bench/`, `benchmarks/mergeflow_bench/`) | Curated 18-family integration scenario suite (`6` dev, `3` cal, `9` held-out including `MF-018` conflict), protected final specs, negative controls, and comparative baselines (`S1`–`S4`). |
| 14 | **MergeFlow Studio (Warm Minimalism)** | Full-Stack UI (CP6–`FINAL-CORRECTIONS`) | **Implemented (`studio/` + `apps/studio-web/`)** | Loopback FastAPI backend (bounded 8h TTL sessions, Host/Origin/CSRF, SSE replay) and Warm Minimalism React 18 TypeScript SPA (`#F7F4ED` cream palette, `Cmd+K` palette, 2D `@xyflow/react` graphs + accessible tables, Recharts, live SSE monitoring, human review). |

---

## 4. Mathematical Foundation (Implemented in CP1 `interference.py` & `gate.py`)

> **Implementation Notice:** `I(X,Y)`, additive expected cost, absolute budget excess, and `eligible(candidate)` are implemented in `src/mergeflow/evaluation/interference.py` and `src/mergeflow/verification/gate.py`.

### 4.1 Four-Revision Interaction Contrast

To quantify non-additive performance interference across two branches `X` and `Y` sharing base `B`, MergeFlow AI uses a standard $2 \times 2$ factorial interaction contrast on query cost $Q$:

$$
I(X, Y) = Q(XY) - Q(X) - Q(Y) + Q(B)
$$

Where:

- $B$: Base revision (common ancestor).
- $X$: First feature branch revision.
- $Y$: Second feature branch revision.
- $XY$: Combined (merged) revision integrating $X$ and $Y$.
- $Q(\cdot)$: Deterministic database query cost measured under an identical, comparable controlled workload.

*(Note: Equivalently, $I(X, Y) = [Q(XY) - Q(X)] - [Q(Y) - Q(B)]$, measuring whether adding $Y$ on top of $X$ costs more or less than adding $Y$ to $B$.)*

#### Interpretation

- **Positive interaction ($I(X, Y) > 0$):** Super-additive query regression in `XY` (e.g., `Y`'s bulk price update breaks `X`'s cache invalidation or triggers N+1 queries that neither branch exhibited alone).
- **Negative interaction ($I(X, Y) < 0$):** Sub-additive query reduction in `XY` (e.g., `X`'s new caching absorbs queries added by `Y`, or an interaction short-circuits work—note that negative interaction can also accompany a *broken stale-read correctness bug*, so low $Q(XY)$ never substitutes for correctness verification).
- **Zero additive interaction ($I(X, Y) = 0$):** Query cost of integrating `X` and `Y` equals the linear sum of each branch's standalone delta relative to `B` ($Q(XY) - Q(B) = (Q(X) - Q(B)) + (Q(Y) - Q(B))$).

#### Comparability & Attribution Limitations

1. **Metric and workload comparability:** $I(X, Y)$ is valid **only** when $Q(B)$, $Q(X)$, $Q(Y)$, and $Q(XY)$ are collected using comparable workloads, seeded data, runtime/SQLite configuration, initialization state, and query-counting instrumentation.
2. **Test applicability across four revisions:** Because features introduced in `X` or `Y` do not necessarily exist in `B` or in the sibling branch, verification across `B`, `X`, `Y`, and `XY` must explicitly distinguish tests that are **applicable (passed)**, **applicable (failed)**, **inapplicable** (target feature absent by design in that revision), and **missing**. Inapplicable or missing required tests must **never** be treated as passing.
3. **Root-cause attribution limit:** A non-zero $I(X, Y)$ signals *that* an interaction exists, **not** *why* it occurred or which code symbol caused it. Root-cause localization requires diff/AST/state analysis and functional inspection.
4. **Not a novel algorithm:** This factorial interaction contrast is standard experimental design terminology applied to four-revision Git integration, not a claimed algorithmic novelty.

### 4.2 Joint Candidate Acceptance Rule

During candidate repair evaluation, a candidate patch is marked eligible only when all four conditions hold simultaneously:

```text
eligible(candidate) =
    valid_execution
    AND required_correctness_checks_pass
    AND measured_query_cost <= frozen_query_budget
    AND protected_requirements_preserved
```

Where:

- `valid_execution`: Candidate applies cleanly, executes without unhandled crashes/timeouts, and produces complete instrumentation observations (missing observations evaluate to `False`).
- `required_correctness_checks_pass`: All required scenario-level functional checks for `X`, `Y`, and combined `XY` are applicable, present, and pass deterministically (missing or inapplicable required checks fail this condition).
- `measured_query_cost <= frozen_query_budget`: Total measured query cost $Q(\text{candidate})$ under the controlled workload and runtime configuration does not exceed the frozen pre-declared budget.
- `protected_requirements_preserved`: Protected invariants (such as non-regression on baseline checks and integrity of instrumentation/grading rules) remain intact.

#### Requirement for Independent Final Verification

Passing the development-loop `eligible(candidate)` gate is **necessary but not sufficient** for final success. Every eligible candidate must still pass the **Independent Final Evaluator** using held-out workloads and protected checks isolated via **filesystem, process, and tool-access separation** (Python module and import boundaries alone are insufficient). Passing development tests alone provides bounded evidence, not proof of general correctness.


---

## 5. CP2 Change Intelligence & Shared Change-Impact Graph (`src/mergeflow/intelligence/`)

Implemented purely with Python 3.11+ standard-library modules (`dependencies = []`) and read-only Git object commands (zero repository Python execution; zero LLM calls):

- **Immutable Git Change Extraction (`diff_analyzer.py`):** Extracts `B -> X` and `B -> Y` independently via NUL-delimited (`-z`) `git diff --raw`, `--numstat`, and `-U0` hunks plus `git cat-file blob`, handling spaces in filenames, binary files, decode/oversized guards, and dirty working trees without touching checkouts.
- **Pure Python AST & Localization (`ast_analyzer.py`, `symbol_index.py`):** Parses `.py` blobs via `ast.parse` into qualified symbol identities (`module.Class.method`), tracks AST & parameter+body fingerprints to distinguish structural edits from formatting-only edits and heuristic renames (`>= 0.55` signature/name or body match), localizes touched leaf symbols from Git hunks without double-counting unchanged parent classes, and flags syntax/decode errors explicitly.
- **Dependencies & Resources (`dependency_analyzer.py`, `resource_analyzer.py`):** Resolves local/aliased/relative imports, conservative static calls, intra-procedural variable-from-call dataflow pipelines, scoped class/module shared state (`state:<scope>.<attr>`), SQLite SQL resource access (`SELECT`/`JOIN`/`INSERT`/`UPDATE`/`DELETE`/`REPLACE`, literal DB connection scoping, loop nesting, dynamic/unresolved SQL diagnostics), and cache access/invalidation operations plus `POSSIBLE_DATA_DEPENDENCY` inference.
- **Revision-Aware Shared Change-Impact Graph (`graph.py`):** Stdlib adjacency graph unifying `REVISION`, `BRANCH_CHANGE`, `FILE`, `MODULE`, `SYMBOL`, `SQL_RESOURCE`, `SHARED_STATE`, `CACHE_RESOURCE`, and `UNRESOLVED_RESOURCE` nodes connected by `CHANGES`, `DEFINES`, `CONTAINS`, `IMPORTS`, `CALLS`, `READS`, `WRITES`, `MUTATES`, `CACHE_LOOKUP`, `CACHE_POPULATE`, `CACHE_INVALIDATE`, and `POSSIBLE_DATA_DEPENDENCY` edges, preserving per-revision provenance and excluding edges in `removed_in_branches` from active `XY` traversal.
- **Interaction Discovery, Heuristic Ranking & Hypotheses (`interaction_detector.py`, `ranking.py`):** Suppresses redundant duplicates per changed `(sym_x, sym_y)` pair, traverses cycles safely up to `max_hops = 4`, computes frozen deterministic heuristic priority scores `cp2-heuristic-rank-v1` (explicitly non-probabilistic), emits `potential_interaction` templates with unexecuted diagnostic probes, and reconciles separately with CP1 dev runtime classifications (`--with-runtime`).
- **Provider-Independent CP3 Context Interface (`context_builder.py`):** Produces JSON `InvestigationContext` (`schema_version = "cp2-investigation-context-v1"`) enforcing count limits, hard UTF-8 serialized byte caps with `truncation_summary`, sensitive-file exclusions (`.env*`, `*.pem`, `*secret*`, `*credentials*`), hidden check/full-pool isolation, repo-relative paths only, and explicit `UNTRUSTED_REPOSITORY_SOURCE_DATA` snippet markers.

---

## 6. CP3 Bounded Agent Controller & Restricted Execution (`src/mergeflow/agents/`, `src/mergeflow/execution/`)

- **Explicit 16-State Bounded Controller (`agents/controller.py`, `agents/models.py`):** Enforces explicit transitions from `INITIALIZING` through `CONTEXT_READY`, `INVESTIGATING`, `HYPOTHESIS_FORMED`, bounded repair loop (`PROPOSING_REPAIR` -> `VALIDATING_PATCH` -> `RUNNING_DEVELOPMENT_EXPERIMENT` -> `REVIEWING_FEEDBACK`), `DEVELOPMENT_ELIGIBLE`, single-shot `FINAL_EVALUATION` (forbidding retries back to search), and structured terminals (`VERIFIED_FOR_SCOPE`, `ESCALATED`, `BUDGET_EXHAUSTED`, `PROVIDER_FAILURE`, `INVALID_EVIDENCE`, `EXECUTION_UNAVAILABLE`).
- **Model Providers (`agents/providers/`):** Typed `ModelProvider`, `MockModelProvider` (`is_mock=True` deterministic test double), and `OllamaProvider` (`POST /api/chat` JSON mode with explicit `provider_reported` vs `estimated` vs `unknown` usage telemetry; external hosted APIs inactive by default).
- **18 Typed Tools, Scoped Memory & Matched Budgets (`tools.py`, `memory.py`, `budgets.py`):** Confines file reads to `SanitizedTaskExport` (blocking `scenarios.py`, `.env*`, `checkpoints/*`, CP1 pools), gates `inspect_*` tools to `graph-*` workflows and Stage 1 `measure_queries` in `*-sequential` workflows, deduplicates patches by both `patch_hash` and resulting workspace `content_hash`, and enforces matched `cp3_matched_default` limits across `S1`–`S4`.
- **15-Category Experiment Provenance (`agents/provenance.py`):** Binds scenario sources, SHAs, dev/final specs, budgets, instrumentation, controller/strategy code, prompts, model config, tool schemas, execution config, and provider identity with SHA-256 (`protected_final_manifest` stripped before model calls).
- **Restricted Execution Backend (`src/mergeflow/execution/`):** Validates diffs, strips `.git`, isolates single-phase `phase_spec.py` (never writing held-out final tests into dev containers), constructs hardened `docker run --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges:true --user=65534:65534` commands, wraps SQLite in `GuardedSQLiteConnection` + `SELECT 1` canary inside `worker.py`, and refuses live runs (`EXECUTION_UNAVAILABLE`) when Docker daemon/image is unavailable (`allow_host_fallback=False`).

---

## 7. CP4 Hardened Evaluator Isolation, Independent Final Grading, Receipts & Statistical Benchmarking (`src/mergeflow/{execution,verification,performance}/`)

- **Host-Owned `TrustedEvaluator` & Minimal Container Worker (`execution/trusted_evaluator.py`, `execution/candidate_worker.py`, `execution/protocol.py`):** Removes all correctness assertions, dataset seeders, workload loops, and diagnostic checks from container images. Containers mount only `/workspace:ro` and minimal stdlib-only `/worker_runtime/candidate_worker.py:ro`, communicating over length-bounded JSON-line stdio (`cp4-exec-proto-v1`, `allow_nan=False`, monotonic `seq`/`request_id`, `fd=1` redirected to `stderr`).
- **Host `SQLiteResourceBroker` (`execution/resource_broker.py`):** Owns `:memory:` SQLite on host (`cp4-broker-query-count-v1`), sets `set_trace_callback`, enforces C-level `set_authorizer` blocking `PRAGMA`/`ATTACH`/`ALTER`/`DROP`/`CREATE TRIGGER`/`CREATE VIEW` and denying DDL outside host setup, enforces byte/param/row/request bounds and `set_progress_handler` deadlines, separates `setup`/`warmup`/`measured`/`verify` phases, and validates `MF-001` cache hits via external `reads_delta == 0`.
- **9-Clause Acceptance, `IndependentFinalGrader` & Receipts (`src/mergeflow/verification/`):** Reconstructs selected candidates outside search memory, asserts `ws_spec.content_hash == expected_content_hash`, spawns fresh Docker+broker sessions for independent final grading, checks all 9 `AcceptanceConditions` across 15 `VerificationRejectionReason` codes (`acceptance.py`), and issues canonical SHA-256 receipts (`cp4-verification-receipt-v1`) verified offline by `verify_receipt` (including anti-forgery verdict recomputation).
- **Stdlib Paired Statistical Performance Benchmarking (`src/mergeflow/performance/`):** Requires equivalent correctness before timing, discards warmup pairs (`5`), runs seeded `AB`/`BA` repetitions (`30`, `seed=4204`) with host `time.perf_counter_ns()` stage boundaries, computes edge-safe descriptive statistics + `5000`-resample paired bootstrap CIs, keeps `median_paired_relative_change` distinct from `ratio_of_aggregate_medians`, and evaluates `PerformanceGatePolicy`.

---

## 8. CP5 AST-Guided Editing, Agent Refinement & MergeFlow-Bench (`src/mergeflow/{execution,agents,bench}/`)

- **Immutable Source Anchors & AST-Guided Edits (`execution/source_anchors.py`, `execution/ast_edits.py`):** Indexes Python AST symbols into deterministic `SourceAnchor` identities (`path`, `symbol`, `kind`, `start_line`, `end_line`, `source_sha256`), validates full or unambiguous `>=12`-char prefix SHAs, normalizes class-method indentation cleanly, rejects `no_op_ast_edit`, overlapping line ranges, unauthorized production paths, and syntax errors, and synthesizes canonical diffs while preserving `structured_edits.py` and `unified_diff`.
- **Progressive 12k Context, Mechanism Memory, Lineage & Search Refinement (`agents/{context_manager,memory,diversity,repair_planner,performance_feedback}.py`):** Enforces bounded prompt sections (`max_prompt_chars=12000`, `max_source_chars=4800`, `max_anchor_catalog_chars=1800`, `max_diff_chars=1800`, `max_graph_chars=1600`, `max_history_chars=1400`, `max_perf_chars=1200`), reports explicit truncation metadata, tracks canonical patch/content deduplication and mechanism memory, preserves `parent_candidate_id` lineage for parent-aware retrieval, feeds structured SQLite workload metrics (`read_queries` / `dml_queries`), and applies stagnation escalation (`temperature=0.2` + fallback from stuck parent refinement) in `BoundedRepairPlanner`.
- **MergeFlow-Bench Dataset, Protected Exports & Frozen Campaigns (`src/mergeflow/bench/`, `benchmarks/mergeflow_bench/`):** Implements schema/registry validation (`schema.py`, `registry.py`, `splits.py`, `validation.py`, `tasks_extra.py`), protected final-spec stripping (`task_export.py`, `protected_specs.py`), 32-factor SHA-256 frozen protocols (`protocol.py`), atomic resumable sequential campaign execution (`scheduler.py`, `runner.py`) enforcing hardened Docker + `TrustedEvaluator` + `SQLiteResourceBroker` (`BrokerProxyConnection.__enter__`/`__exit__`), failure taxonomy (`metrics.py`), exact McNemar + Holm-Bonferroni + factorial + block-bootstrap analysis (`statistics.py`), and markdown/receipt exporters (`reporting.py`).

---

## 9. CP6–`FINAL-CORRECTIONS` MergeFlow Studio (`src/mergeflow/studio/`, `apps/studio-web/`)

- **Optional Dependency Isolation & Security Boundary (`studio/{config,errors,security,app}.py`):** Preserves `[project].dependencies = []`; mounts loopback-only `/api/v1` FastAPI routers enforcing non-loopback `Host` rejection, cross-origin rejection, bounded 8-hour TTL `HttpOnly; SameSite=Strict` opaque session cookies (`MERGEFLOW_STUDIO_SESSION_TTL_SECONDS`, automatic expired-session pruning), `X-MergeFlow-Token` CSRF tokens, path sanitization, and exclusion of protected final specifications.
- **Indexed WAL Store, Ingestion & Managed Worker Lifecycle (`studio/{database,persistence,artifacts,jobs,worker,events}.py`):** Idempotently indexes CP0–CP5 artifacts into `.mergeflow_studio/studio.db`, orchestrates `max_concurrent_heavy_jobs=1` subprocess workers with cooperative `cancel.sentinel`, PID reaping, `mergeflow_studio_job_id`-scoped Docker cleanup, and monotonic SSE event streaming (`Last-Event-ID`/`after_seq`).
- **Warm Minimalism React 18 + TypeScript SPA (`apps/studio-web/` `v0.1.0-rc.3`):** Built with Vite 7 + React Router 7 + Tailwind CSS v4 + `@tanstack/react-query` + `@xyflow/react` + Recharts + bundled `@fontsource/{inter,jetbrains-mono}` (`0` `npm audit` advisories) across 10 warm cream (`#F7F4ED` / `#FFFEFA` / `#344B3C` sage) workspaces with explicit 6-category provenance labeling, `Cmd/Ctrl+K` Search Command Palette, interactive 2D Change-Impact & lineage graphs + accessible table mode, live SSE monitors, statistical benchmark charts, receipt verification, and dry-run campaign planning (zero Three.js or Motion dependencies).
