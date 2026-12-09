# Architectural Decision Log (ADR)

This log records all accepted architectural decisions, provisional research hypotheses, and open pending decisions for **MergeFlow AI**.

## Decision Classification

- **Accepted Initial Decisions:** Binding implementation constraints for CP0 and immediate foundational work unless formally revised via a new ADR.
- **Provisional Research Hypotheses:** Empirical hypotheses to be tested (and potentially falsified) in CP1 and CP5; never treated as established facts.
- **Pending Decisions:** Items requiring explicit future developer authorization.

---

## Accepted Initial Decisions

### ADR-001: Modular Python Monolith
- **Decision ID:** ADR-001
- **Status:** Accepted
- **Context:** The project spans core integration logic (`MergeFlow-Core`), an evaluation suite (`MergeFlow-Bench`), and a future UI (`MergeFlow Studio`). Multi-service orchestration would slow solo/dual-agent iteration on a 16 GB MacBook Air M4.
- **Decision:** Structure MergeFlow AI as a single Python modular monolith using standard `src/` packaging (`src/mergeflow/`), separating components cleanly by module rather than microservices.
- **Rationale:** Minimizes deployment, IPC, dependency, and testing overhead while preserving clear module boundaries for future extraction if ever needed.
- **Alternatives:** Separate repositories or microservices per subsystem (Core, Bench, Studio) communicating over HTTP/queues from day one.
- **Consequences:** Single repository, single `.venv`, fast local `pytest`/`ruff` feedback; requires strict import boundaries between core logic and benchmark harnesses so the repair agent cannot read held-out tests.
- **Reconsideration Conditions:** Revisit only if runtime isolation or multi-language workers strictly require process/service separation beyond CP4.
- **Amendment (2026-12-02 — CP0 Finalization):** Clarified that Python module and import boundaries alone are insufficient to prevent candidate agents or generated patches from accessing held-out evaluation material. Independent grading requires explicit **filesystem, process, and tool-access separation** rather than relying solely on Python import layout.

### ADR-002: Deterministic Evaluator Before LLM Integration
- **Decision ID:** ADR-002
- **Status:** Accepted
- **Context:** Preliminary research rejected jumping directly into a complex eight-tier LLM agent system without deterministic measurement and pilot validation.
- **Decision:** Build and validate a deterministic four-revision evaluator and pilot repair-search baseline (CP1) *before* adding LLM-based reasoning (CP3).
- **Rationale:** Establishes reproducible ground truth, isolates verification bugs from model nondeterminism, and validates whether joint feedback search provides value before incurring API complexity/cost.
- **Alternatives:** Immediate LLM-first agent implementation using LangGraph or coding agent frameworks in CP1.
- **Consequences:** CP0 and CP1 carry zero LLM SDK dependencies; CP3 remains strictly conditional on CP1 pilot findings.
- **Reconsideration Conditions:** Do not bypass unless developer explicitly overrides the conditional GO roadmap.

### ADR-003: Two-Branch Support for Initial Scope
- **Decision ID:** ADR-003
- **Status:** Accepted
- **Context:** Multi-way branch merges (`N > 2`) introduce combinatorial revision explosion ($2^N$ interactions) and complex conflict graph states.
- **Decision:** Scope initial development and pilot benchmarking strictly to two independent Git branches (`X` and `Y`) diverging from one common base (`B`).
- **Rationale:** Enables crisp four-revision factorial comparison (`B`, `X`, `Y`, `XY`) and tractable controlled scenario design.
- **Alternatives:** Arbitrary $N$-branch octopus merge analysis from initial release.
- **Consequences:** Repository manager and evaluator interfaces assume `(base, branch_x, branch_y)` inputs in CP1–CP5.
- **Reconsideration Conditions:** Revisit only after two-branch joint reconciliation demonstrates clear empirical benefit in CP5.

### ADR-004: Four-Revision Comparison
- **Decision ID:** ADR-004
- **Status:** Accepted
- **Context:** Evaluating only the merged revision `XY` cannot distinguish pre-existing regressions in `X` or `Y` from new cross-branch integration interference.
- **Decision:** Evaluate all four revisions—base `B`, branch `X`, branch `Y`, and combined `XY`—under identical controlled probes and workloads.
- **Rationale:** Provides the minimum factorial baseline needed to isolate integration interaction effects ($I(X, Y)$) from single-branch behavior.
- **Alternatives:** Evaluating `XY` alone, or evaluating `(B, XY)` without individual branch baselines.
- **Consequences:** Benchmark scenarios require deterministic setup runnable across all four revisions (4x probe execution per scenario baseline).
- **Reconsideration Conditions:** Revisit caching/skipping optimizations only if evaluation runtime becomes prohibitive on larger benchmarks while preserving exact equivalence.
- **Amendment (2026-12-02 — CP0 Finalization):** `B`, `X`, `Y`, and `XY` must be compared using comparable workloads and instrumentation. Verification reporting must explicitly distinguish tests that are **applicable (passed)**, **applicable (failed)**, **inapplicable**, or **missing**, and must never treat inapplicable or missing required tests as passing.

### ADR-005: Query Counts as the Primary Initial Performance Metric
- **Decision ID:** ADR-005
- **Status:** Accepted *(amended 2026-12-02)*
- **Context:** Wall-clock latency on a passively cooled MacBook Air M4 (16 GB) suffers from thermal drift, OS background jitter, and sub-millisecond noise on small SQLite fixtures.
- **Decision:** Use deterministic SQLite database query counts (`Q`) as the primary initial performance metric in CP1–CP3, deferring statistical wall-clock latency verification to CP4 where appropriate.
- **Rationale:** Query counts are hardware-independent, strictly reproducible across runs, and directly capture N+1, missing-cache, and bulk-invalidation regressions. *(Note: Overly broad invariance wording superseded by the 2026-12-02 amendment below; preserved here for decision history.)*
- **Alternatives:** Wall-clock latency thresholds or CPU instruction profiling from CP1.
- **Consequences:** Initial scenarios center on Python + SQLite database workloads; CPU-bound non-DB regressions are outside CP1–CP3 scope unless explicitly modeled later.
- **Reconsideration Conditions:** Extend with controlled latency statistics in CP4 once query-count evaluation is proven stable.
- **Amendment (2026-12-02 — CP0 Finalization):** Replaced universal hardware-invariance and unconditional strict-reproducibility claims with the accurate operational condition: **SQLite query counts are reproducible when the workload, seeded data, runtime/SQLite configuration, initialization state, and query-counting instrumentation are controlled**.

### ADR-006: Independent Correctness and Performance Verification
- **Decision ID:** ADR-006
- **Status:** Accepted *(amended 2026-12-02)*
- **Context:** Letting a repair loop grade itself on self-modified checks or development-only metrics risks overfitting, metric gaming, and silent requirement erosion.
- **Decision:** Keep correctness assertions, frozen query budgets, instrumentation hooks, and held-out evaluation tests strictly independent from candidate patch generation.
- **Rationale:** Ensures scientific validity of `MergeFlow-Bench` and prevents candidate patches from tampering with grading logic or counters.
- **Alternatives:** Shared editable test directories or candidate-modifiable benchmark configurations.
- **Consequences:** Requires directory/permission separation in repository design and restricted execution isolation before running generated candidate code.
- **Reconsideration Conditions:** Non-negotiable verification integrity constraint; never relax.
- **Amendment (2026-12-02 — CP0 Finalization):** Clarified two mandatory boundaries: (a) Python module and import boundaries alone are insufficient to prevent candidate agents from reading held-out material—future independent grading requires **filesystem, process, and tool-access separation**; and (b) **restricted candidate execution is a mandatory prerequisite for running LLM-generated candidate code during CP3** (not deferred to CP4). CP1 may execute only original, reviewed synthetic fixtures and must never execute arbitrary generated or untrusted code.

### ADR-007: Bounded Adaptive Repair Search
- **Decision ID:** ADR-007
- **Status:** Accepted *(implementation in CP1/CP3; provisional hypothesis regarding superiority)*
- **Context:** Unbounded agent loops waste compute, hit context limits on local workflows, and risk overfitting patches to development signals.
- **Decision:** Enforce explicit iteration budgets, candidate counts, failed-patch memory, and deterministic joint eligibility gates (`valid_execution AND correctness AND query_budget AND protected_requirements`).
- **Rationale:** Bounds cost and runtime on 16 GB hardware while preserving principled comparison against sequential repair-then-optimize baselines.
- **Alternatives:** Unbounded retry loops or open-ended agent autonomy without search budgets.
- **Consequences:** Search may terminate in an explicit non-success state (`budget_exhausted`), which must be reported transparently rather than masked.
- **Reconsideration Conditions:** Tune budget parameters based on CP1 calibration results.

### ADR-008: Optional `mini-swe-agent` Integration After the Pilot
- **Decision ID:** ADR-008
- **Status:** Accepted
- **Context:** Preliminary research identified `mini-swe-agent` as a lightweight agent scaffold, while cautioning against building the entire project around it prematurely.
- **Decision:** Keep `mini-swe-agent` uninstalled in CP0–CP2 and evaluate it strictly as a provisional, optional foundation during CP3 *only if* CP1 pilot results justify proceeding.
- **Rationale:** Prevents premature coupling and avoids polluting early deterministic evaluation with external agent framework assumptions.
- **Alternatives:** Adopting `mini-swe-agent`, LangGraph, or OpenHands immediately in CP0/CP1.
- **Consequences:** Custom bounded controller interfaces in CP3 should remain clean enough to either wrap `mini-swe-agent` or call a minimal provider abstraction directly.
- **Reconsideration Conditions:** Re-evaluate at the CP1 -> CP2/CP3 continuation gate.

### ADR-009: Lightweight Shared Change-Impact Graph After CP1
- **Decision ID:** ADR-009
- **Status:** Accepted
- **Context:** Full program dependence graphs and heavy static analysis libraries (`LibCST`, `NetworkX`) are unnecessary before proving the four-revision deterministic evaluator works.
- **Decision:** Defer Git diff + AST symbol + shared-state dependency graph construction (`Change Intelligence Engine`) to CP2, keeping the graph lightweight and Python-native initially.
- **Rationale:** Focuses CP1 engineering hours (8–12h budget) on proving the core four-revision evaluation and joint vs. sequential comparison.
- **Alternatives:** Building full AST/call-graph infrastructure in CP0/CP1 before having working integration scenarios.
- **Consequences:** CP1 pilot relies on controlled scenario definitions without automated impact graph pruning.
- **Reconsideration Conditions:** Introduce `NetworkX` or `LibCST` in CP2 only if standard library `ast` and lightweight graph structures prove insufficient.

### ADR-010: Local-First Execution and Optional Azure Deployment
- **Decision ID:** ADR-010
- **Status:** Accepted
- **Context:** Development takes place locally on a MacBook Air M4 (16 GB unified memory) with no approved cloud infrastructure or budget yet.
- **Decision:** Design all core workflows, storage (SQLite/filesystem), and tests for local-first execution; treat Azure deployment strictly as an optional CP7 target.
- **Rationale:** Guarantees reproducibility, zero cloud cost during research validation, and offline capability for core deterministic checks.
- **Alternatives:** Requiring cloud databases, remote containers, or Azure services during CP0–CP4.
- **Consequences:** Local execution boundaries must respect 16 GB RAM limits and keep generated candidate execution isolated locally (e.g., restricted subprocess/container runner).
- **Reconsideration Conditions:** Revisit Azure provisioning only at CP7 with explicit developer authorization.
- **Amendment (2026-12-02 — CP0 Finalization):** Clarified that essential restricted candidate execution isolation is a **CP3 prerequisite** before running any LLM-generated candidate code (not deferred to CP4), while CP1 executes only original, reviewed synthetic fixtures.

### ADR-011: Antigravity and Codex Collaborative Development
- **Decision ID:** ADR-011
- **Status:** Accepted
- **Context:** Both Google Antigravity and OpenAI Codex are opened on the same local workspace (the shared local repository root).
- **Decision:** Maintain all authoritative project instructions (`AGENTS.md`), specifications, ADRs, status, and verification outputs inside shared Git-tracked repository files; forbid silent overwrites or out-of-band state assumptions.
- **Rationale:** Prevents cross-tool context drift and preserves single-source-of-truth continuity across agent switches.
- **Alternatives:** Relying on IDE/platform chat histories or maintaining separate agent-specific instruction files.
- **Consequences:** Every checkpoint concludes with updated `PROJECT_STATUS.md`, `checkpoints/<CP>/REPORT.md`, and `checkpoints/<CP>/verification.json`.
- **Reconsideration Conditions:** Permanent workflow standard for this repository.

### ADR-012: UI Development Deferred Until Core Validation
- **Decision ID:** ADR-012
- **Status:** Accepted
- **Context:** Building a FastAPI + React studio before the core integration and verification engine delivers real results risks polishing a facade over an unvalidated backend.
- **Decision:** Defer `MergeFlow Studio` (FastAPI backend + React/TypeScript frontend) completely until CP6, conditional on successful validation of `MergeFlow-Core` and `MergeFlow-Bench`.
- **Rationale:** Concentrates effort on scientific validity and core engine correctness first.
- **Alternatives:** Scaffolding FastAPI/React in CP0 alongside the Python package.
- **Consequences:** No frontend or web API code/dependencies exist in CP0–CP5; CLI and structured JSON artifacts provide the sole interface until CP6.
- **Reconsideration Conditions:** Revisit only after CP1–CP5 milestones pass.

### ADR-013: Selection of Homebrew Python 3.11.15 for CP0 Environment
- **Decision ID:** ADR-013
- **Status:** Accepted
- **Context:** Workspace inspection detected four local Python interpreters: `~/.local/bin/python3.12` (3.12.16, symlinked into an unrelated external project directory), `/opt/homebrew/bin/python3.11` (3.11.15), `/opt/homebrew/bin/python3.14` (3.14.3), and `/usr/bin/python3` (3.9.6).
- **Decision:** Use `/opt/homebrew/bin/python3.11` (Python 3.11.15) to create `.venv/`, while configuring `requires-python = ">=3.11"` in `pyproject.toml`.
- **Rationale:** System Python 3.9.6 is unsupported; `~/.local/bin/python3.12` points inside an unrelated external project directory, creating brittle cross-project dependency risk; Python 3.14.3 is very new for future ecosystem wheel compatibility. Homebrew Python 3.11.15 is clean, self-contained, and includes `venv`, `pip`, and SQLite 3.53.4.
- **Alternatives:** Using the symlinked external-project Python 3.12.16 interpreter or Python 3.14.3.
- **Consequences:** `.venv` is anchored cleanly to Homebrew Python 3.11.15; `pyproject.toml` retains `>=3.11` compatibility so Python 3.12 can also be adopted cleanly later if a standalone 3.12 interpreter is installed.
- **Reconsideration Conditions:** Revisit if a standalone Python 3.12 interpreter (not tied to another project directory) is installed and required by a CP2+ dependency.

### ADR-014: Official Public GitHub Origin Remote
- **Decision ID:** ADR-014
- **Status:** Accepted
- **Context:** During CP0 Finalization, the developer created and authorized the official public GitHub repository `https://github.com/Mithran-07/Merge-Flow-AI.git` as the local `origin` remote while preserving manual approval before publishing commits.
- **Decision:** Configure `origin` to `https://github.com/Mithran-07/Merge-Flow-AI.git`, verify read-only remote connectivity (`git ls-remote origin`), keep public repository hygiene strictly enforced (no secrets, local paths, private emails, or `.venv` tracked), and never push without explicit developer approval.
- **Rationale:** Enables clean upstream synchronization once the developer sets local Git identity and approves publication, without risking unintended public exposure of private paths or credentials.
- **Alternatives:** Leaving no remote configured or pushing automatically prior to identity/hygiene verification.
- **Consequences:** `git remote -v` resolves `origin` to the official public GitHub repository; pushing/publishing remains gated on developer identity setup and explicit push authorization.
- **Reconsideration Conditions:** Revisit only if the developer changes repository ownership/URL or visibility policy.

### ADR-015: SQLite `set_trace_callback` Query-Counting Convention (`sqlite3-trace-stmt-v1`)
- **Decision ID:** ADR-015
- **Status:** Accepted (CP1)
- **Context:** CP1 requires deterministic query counting on Python/SQLite fixtures without C extensions or third-party database proxies, while clearly isolating schema setup and warmup from measured workloads.
- **Decision:** Instrument fresh per-run `:memory:` SQLite connections with `sqlite3.Connection.set_trace_callback`, classifying stripped leading SQL verbs into `reads` (`SELECT`, read `WITH` CTE), `inserts`, `updates`, `deletes`, `transactions`, and `ddl_or_pragma`, with phase buckets (`setup`, `warmup`, `measured`). Expose `read_queries` (`reads`) and `dml_queries` (`reads + inserts + updates + deletes`), excluding transaction control and DDL/PRAGMA.
- **Rationale:** Uses Python stdlib directly, traces `executemany` and runtime SQL errors consistently, and preserves strict phase separation.
- **Alternatives:** Authorizer callbacks (`set_authorizer`), custom connection wrapper classes, or OS-level tracing.
- **Consequences:** Nested trigger sub-statements and prepare-time syntax errors are not traced by SQLite `SQLITE_TRACE_STMT`; CP1 fixtures intentionally avoid SQL triggers and disclose these boundaries in `INSTRUMENTATION_CONVENTION`.
- **Reconsideration Conditions:** Revisit in CP2/CP4 if scenarios require SQL triggers or multi-connection/ORM workloads.

### ADR-016: Disposable Synthetic Git Fixture Identity and Workspace Guard
- **Decision ID:** ADR-016
- **Status:** Accepted (CP1)
- **Context:** CP1 builds genuine four-revision Git repositories (`B`, `X`, `Y`, `XY`) while main-project Git identity and commits are deferred by developer instruction.
- **Decision:** Scope a synthetic author identity (`MergeFlow Synthetic Fixture <synthetic-fixture@mergeflow.invalid>`) and deterministic commit timestamps exclusively inside disposable temporary fixture directories, enforced by `assert_disposable_fixture_path` rejecting the main project tree (outside `tmp/`).
- **Rationale:** Enables real Git commit/branch/merge/worktree operations with deterministic commit SHAs without touching global Git config or mutating the main workspace.
- **Alternatives:** Directory-copy mock revisions without Git or mutating the main repo.
- **Consequences:** All CP1 Git fixture tests leave the main working tree untouched and clean up temporary worktrees automatically.
- **Reconsideration Conditions:** Permanent safety rule for synthetic fixture builders.

### ADR-017: Unified Search Resource Cost Accounting (`1+1` Units) and Sensitivity Sweep
- **Decision ID:** ADR-017
- **Status:** Accepted (CP1)
- **Context:** Fair comparison between correctness-first `StrongSequentialPolicy` and early-feedback `JointFeedbackPolicy` requires charging both policies identically for correctness checks and workload probes.
- **Decision:** Charge `1` experiment unit per correctness execution and `1` unit per workload execution (`2` units when evaluating both), bounded by identical `max_candidates`, `max_correctness_runs`, `max_workload_runs`, and `max_total_units` caps, and run a sensitivity sweep across `tight_3c_6u`, `standard_4c_8u`, and `expanded_5c_10u`.
- **Rationale:** Ensures early workload probes are never free and reveals sensitivity to budget tightness honestly (including `MF-006` equal-cost overhead and `expanded_5c_10u` convergence).
- **Alternatives:** Unbounded or asymmetric workload-probe accounting.
- **Consequences:** Under `MF-006` (equal-cost repairs), Joint pays `6` units vs Sequential `4` units, transparently surfacing when early workload probes add cost without benefit.
- **Reconsideration Conditions:** Re-calibrate unit weights in CP3 when LLM token/proposal latency enters the budget model.

### ADR-018: Documented CP1 Evolution of `mergeflow status` Checkpoint Tag and Smoke Tests
- **Decision ID:** ADR-018
- **Status:** Accepted (CP1)
- **Context:** CP0 smoke tests in `tests/test_smoke.py` checked `CURRENT_CHECKPOINT == "CP0"` and CP0 initialization text; implementing CP1 updated `mergeflow.__init__.CURRENT_CHECKPOINT` to `"CP1"`.
- **Decision:** Update `tests/test_smoke.py` checkpoint string assertions from `"CP0"` to `"CP1"` while retaining all 8 CP0 smoke tests, all 4 JSON keys in `status --json`, and all `doctor` checks intact.
- **Rationale:** Keeps `mergeflow status` truthful about implemented state without breaking existing CLI contracts.
- **Alternatives:** Keeping `CURRENT_CHECKPOINT = "CP0"` permanently stale.
- **Consequences:** All 8 smoke tests remain active and passing alongside 32 new CP1 unit/integration tests.
- **Reconsideration Conditions:** Update identically upon future approved checkpoint transitions.

### ADR-019: Documented CP2 Evolution of `mergeflow status` Checkpoint Tag and Smoke Tests
- **Decision ID:** ADR-019
- **Status:** Accepted (CP2)
- **Context:** Following the precedent established in ADR-018, implementing CP2 adds `src/mergeflow/intelligence/` and extends `mergeflow.cli` with `analyze`, `graph`, `context`, and `intelligence evaluate`.
- **Decision:** Update `mergeflow.__init__.CURRENT_CHECKPOINT` and `tests/test_smoke.py` string expectations from `"CP1"` to `"CP2"`, preserving all 8 smoke tests, all 32 CP1 unit/integration tests, and all CP0/CP1 CLI interfaces.
- **Rationale:** Keeps CLI metadata truthful across checkpoints without weakening smoke checks.
- **Alternatives:** Leaving `CURRENT_CHECKPOINT = "CP1"` stale after CP2 implementation.
- **Consequences:** Existing CP1 regression guarantees remain enforced across all 32 CP1 tests.
- **Reconsideration Conditions:** Update identically upon approved CP3 entry.

### ADR-020: Python Standard-Library-Only AST and Adjacency Graph for CP2 (`dependencies = []`)
- **Decision ID:** ADR-020
- **Status:** Accepted (CP2)
- **Context:** ADR-009 permitted introducing `NetworkX` or `LibCST` in CP2 only if Python `ast` and lightweight standard-library structures proved insufficient.
- **Decision:** Implement CP2 parsing, symbol indexing, dependency/resource analysis, and `ChangeImpactGraph` strictly with Python 3.11+ standard-library modules (`ast`, `collections`, `dataclasses`, `difflib`, `enum`, `hashlib`, `json`, `re`), adding **zero** third-party runtime dependencies (`dependencies = []`) and no Neo4j/external graph database.
- **Rationale:** Stdlib `ast` natively exposes 1-based line/column spans (`lineno`, `end_lineno`, `col_offset`, `end_col_offset`) and structural dumping (`include_attributes=False`), while a custom adjacency dictionary maintains revision-aware branch/removed-edge provenance cleanly with `< 1 ms` graph build times on current fixtures.
- **Alternatives:** Introducing `LibCST` and/or `NetworkX` or Neo4j.
- **Consequences:** Zero supply-chain or install overhead; zero runtime dependencies beyond stdlib; format-preserving CST refactoring is unneeded because CP2 only reads/analyzes source code without rewriting files.
- **Reconsideration Conditions:** Revisit in CP3+ only if concrete multi-file type inference or large-repository graph algorithms demonstrate a clear limitation in stdlib structures.

### ADR-021: Unified Revision-Aware Graph Representation with Explicit Removed-Branch Edges
- **Decision ID:** ADR-021
- **Status:** Accepted (CP2)
- **Context:** Merging dependencies from `B`, `X`, `Y`, and `XY` indiscriminately causes deleted relationships (such as `apply_bulk_adjustment -> CALLS -> get_price` removed in `MF-001` Branch Y) to appear active in `XY`.
- **Decision:** Represent all four revisions in one unified `ChangeImpactGraph` where every node and edge stores `revisions`, `branches`, and `removed_in_branches` (`GraphEdge`), plus a post-population `finalize_combined_provenance()` pass excluding edges removed in X or Y from `BranchSide.COMBINED` active traversals.
- **Rationale:** Prevents stale Base-only call edges from misleading cross-branch discovery while remaining compact and serializable to one per-scenario JSON artifact (`checkpoints/CP2/graphs/*.json`).
- **Alternatives:** Maintaining four disconnected per-revision graph objects queried via a separate synchronization table.
- **Consequences:** Graph queries accept `active_in_combined_only=True` by default while still preserving historical removal provenance in the serialized graph.
- **Reconsideration Conditions:** Revisit if future `N > 2` branch merging requires arbitrary multi-branch lattice overlays.

### ADR-022: Conservative Static SQL Subset, Scoped Identity, and Explicit Unresolved Diagnostics
- **Decision ID:** ADR-022
- **Status:** Accepted (CP2)
- **Context:** Full dynamic SQL and pointer/alias analysis in Python is undecidable statically; fabricated guessing or naive table/attribute name collision causes high false-positive rates (e.g., `AlphaService._cache` vs `BetaService._cache`, or `AccountService.users` vs `audit_log` sharing `self.conn`).
- **Decision:** Restrict SQL extraction to statically inspectable SQLite `execute`/`executemany`/`executescript` calls over `SELECT` (plus `JOIN`), `INSERT`, `REPLACE`, `UPDATE`, and `DELETE`, ignoring DDL in runtime overlap; scope SQLite table IDs with literal `sqlite3.connect("db")` filenames where present and retain `unresolved_connection` uncertainty otherwise; scope shared-state/cache IDs strictly to `state:<module_or_class>.<attr>`; classify connection attributes used solely for `.execute`/`.commit` as `is_handle_receiver=True`; and emit explicit `UNRESOLVED` / `PARTIAL` records + `AnalysisDiagnostic` entries whenever dynamic SQL (`f"FROM {tbl}"`) or dynamic calls (`getattr`) appear.
- **Rationale:** Separates static suspicion honesty from false precision and avoids polluting clean multi-method classes (`MF-004`, `SA-002`) with unrelated resource overlaps.
- **Alternatives:** Executing target code to extract queries dynamically (violates non-execution rule) or regex-matching arbitrary variable names globally.
- **Consequences:** Static precision is high across disjoint resources (`MF-004`, `SA-002`, `SA-006`) while multi-file ORM/query-builder frameworks outside raw SQLite calls remain marked unanalyzed unless explicitly supported later.
- **Reconsideration Conditions:** Extend in CP5 if non-SQLite adapters or ORM constructs enter benchmark scenarios.

### ADR-023: Frozen Heuristic Ranking (`cp2-heuristic-rank-v1`) and Provider-Independent CP3 Context Contract
- **Decision ID:** ADR-023
- **Status:** Accepted (CP2)
- **Context:** CP3 Investigator/Reconciler roles need bounded, sanitized change context without coupling CP2 to a specific LLM SDK or leaking hidden final checks/workloads or `.env` secrets.
- **Decision:** Freeze the additive linear heuristic priority score (`cp2-heuristic-rank-v1`, clamped to `[0.0, 1.0]`, explicitly labeled not a failure probability) before running measured evaluation, and output a provider-independent JSON `InvestigationContext` enforcing item limits, hard `max_serialized_bytes` compaction, `UNTRUSTED_REPOSITORY_SOURCE_DATA` snippet isolation, sensitive filename blocking, and exclusion of hidden final checks and full-pool histories.
- **Rationale:** Prevents overfitting ranking weights to evaluation fixtures and preserves clean architectural separation for CP3's mandatory sandboxed agent integration.
- **Alternatives:** Fitting weights empirically on `MF-001`–`MF-006` or integrating tokenizer libraries / LLM SDKs prematurely in CP2.
- **Consequences:** Context byte caps are enforced deterministically using UTF-8 byte length (`serialized_bytes != tokenizer tokens`) with explicit `truncation_summary`.
- **Reconsideration Conditions:** Re-evaluate ranking weights against future independent held-out CP5 suites only with versioned weight revisions.

### ADR-024: Hypothesis Confirmation Semantics Split (`HypothesisEvidenceState` & Probe Relevance)
- **Decision ID:** ADR-024
- **Status:** Accepted (CP3)
- **Context:** CP2 runtime reconciliation previously labeled top hypotheses `RUNTIME_CONFIRMED_FAILURE` on scenario-level combined failures and `RUNTIME_REJECTED_HYPOTHESIS` on single-branch defects without running mechanism-specific diagnostic probes.
- **Decision:** Add `HypothesisEvidenceState` (`STATIC_SUSPECTED`, `SCENARIO_FAILURE_OBSERVED`, `PROBE_SUPPORTED`, `PROBE_REJECTED`, `INCONCLUSIVE`) and `apply_probe_result_to_hypothesis(...)` in `src/mergeflow/intelligence/`. Scenario-level failures resolve to `SCENARIO_FAILURE_OBSERVED`, clean/single-branch outcomes resolve to `INCONCLUSIVE`, and only a relevant executed probe directly promotes a specific hypothesis to `PROBE_SUPPORTED` or `PROBE_REJECTED`. Update `tests/test_intelligence_integration.py` assertions accordingly while keeping frozen `checkpoints/CP2/` history immutable.
- **Rationale:** Prevents over-claiming causal confirmation or disproof across unrelated checks.
- **Alternatives:** Keeping coarse scenario-wide boolean confirmation labels.
- **Consequences:** All investigator hypotheses start unconfirmed until targeted probes or verified repairs supply direct evidence.
- **Reconsideration Conditions:** Extend probe schemas as new fault classes enter CP5.

### ADR-025: 15-Category Experiment Provenance Manifest (`experiment_manifest.json`)
- **Decision ID:** ADR-025
- **Status:** Accepted (CP3)
- **Context:** CP2's self-review noted `cp1_protocol.json` did not bind check, workload, and policy source files.
- **Decision:** Implement `build_cp3_experiment_manifest` (`src/mergeflow/agents/provenance.py`) hashing 15 categories (sources, commit SHAs, dev specs, protected final specs, budgets, instrumentation, controller/roles, policies, prompts, model config, tool schemas, execution config, provider identity), keeping `protected_final_manifest` strictly stripped from `build_model_visible_manifest_summary`.
- **Rationale:** Strengthens identity binding and reproducibility while documenting that SHA-256 digests alone do not enforce OS isolation.
- **Alternatives:** Hashing fixture trees only.
- **Consequences:** Code or prompt changes invalidating experimental identity are immediately detectable across runs.
- **Reconsideration Conditions:** Add container image digest pinning once live Docker runs execute.

### ADR-026: Stdlib Provider Abstraction (`ModelProvider`) and Minimal Bounded State Machine
- **Decision ID:** ADR-026
- **Status:** Accepted (CP3)
- **Context:** CP3 needed provider-independent inference (`MockModelProvider`, `OllamaProvider`), strict schema validation, and explicit 16-state control flow.
- **Decision:** Implement an independently owned Python 3.11 stdlib controller (`BoundedAgentController`) + logical `InvestigatorRole` and `JointReconcilerRole` + `OllamaProvider` (`urllib.request` to local `POST /api/chat` JSON mode) with zero external frameworks (`mini-swe-agent`, LangGraph, CrewAI, AutoGen, OpenHands) and zero runtime dependencies (`dependencies = []`). Keep hosted APIs unconfigured and inactive by default.
- **Rationale:** Zero dependency/licensing risk, deterministic testability on Apple Silicon 16 GB RAM, and exact enforcement of tool/budget/single-shot final gates.
- **Alternatives:** Installing third-party orchestration graphs or hosted SDKs.
- **Consequences:** Provider swaps remain clean without coupling agent semantics to an external framework.
- **Reconsideration Conditions:** Revisit only if CP5 live evaluations demonstrate a concrete capability gap requiring external SDK tooling.

### ADR-027: Container-Only Restricted Candidate Execution (`allow_host_fallback = False`) & Phase-Split Harness
- **Decision ID:** ADR-027
- **Status:** Accepted (CP3)
- **Context:** CP1 imported trusted synthetic modules in process, whereas arbitrary LLM-generated diffs require mandatory process, filesystem, network, and capability isolation before execution.
- **Decision:** Implement `ContainerExecutionRunner` (`--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, UID `65534:65534`, `--cpus=1.0`, `--memory=256m`, `--pids-limit=64`, single-phase `phase_spec.py` mount without `.git`, `GuardedSQLiteConnection` + `SELECT 1` canary) and prohibit host fallback (`allow_host_fallback=False`). If Docker daemon or configured image is absent, live execution refuses cleanly (`EXECUTION_UNAVAILABLE`), while deterministic controller tests use non-executing `MockCandidateExecutionRunner`.
- **Rationale:** Enforces hard safety boundaries without claiming adversarial kernel hardening beyond container VM limits or silently falling back to unsafe host Python execution.
- **Alternatives:** Unisolated subprocess execution (insufficient).
- **Consequences:** On hosts where Docker Desktop or Ollama is stopped, CP3 achieves `CP3 CONDITIONAL PASS` with live gates `G23`, `G39`–`G41` honestly marked `NOT VERIFIED`.
- **Reconsideration Conditions:** Verify `G23`, `G39`–`G41` once Docker Desktop (`python:3.11-slim`) and local Ollama daemon are manually started.

### ADR-028: CP3 Checkpoint Tag Update (`CURRENT_CHECKPOINT = "CP3"`) and Smoke Test Evolution
- **Decision ID:** ADR-028
- **Status:** Accepted (CP3)
- **Context:** Adding `execution/`, `agents/`, and `mergeflow agent ...` CLI commands transitions active codebase status to CP3.
- **Decision:** Update `CURRENT_CHECKPOINT = "CP3"` in `src/mergeflow/__init__.py` and `tests/test_smoke.py` assertions while preserving all CP0–CP2 regression checks.
- **Rationale:** Preserves CLI status accuracy cleanly under documented governance.
- **Alternatives:** Leaving `CURRENT_CHECKPOINT = "CP2"`.
- **Consequences:** Automated suite reaches `83` tests (`61` preserved + `22` new CP3).
- **Reconsideration Conditions:** Update identically upon approved CP4 entry.

### ADR-029: Live-Activation Hardening (Stdin Nonce Anti-Forgery, Ollama Schema/Context Fixes, Containerd Image Fallback & Offline Test Guard)
- **Decision ID:** ADR-029
- **Status:** Accepted (CP3 Live Activation)
- **Context:** Activating live Docker Desktop (`29.6.1`, `python@sha256:70328419...`) and Ollama (`0.40.13`, `qwen2.5:3b-instruct`) exposed concrete engineering defects: (1) an adversarial candidate `print(forged_json); sys.exit(0)` forged `COMPLETED` workload metrics on the unmodified worker/runner and `run_correctness` opened raw SQLite connections without `GuardedSQLiteConnection`; (2) `tempfile.mkdtemp()` created `0o700` mount dirs; (3) `OllamaProvider` passed unconstrained `"format": "json"` without explicit `num_ctx`, truncating ~5.2k-token prompts at `2050` tokens and emitting empty `{}` objects across identical cached retries; (4) valid diffs omitting EOF `\n` failed `git apply`; (5) Docker Desktop `29.6.1` containerd snapshotter intermittently returned `No such image` on `docker image inspect <repo@sha256:...>` even while the image existed in `docker image ls`; and (6) `tests/test_agent_integration.py` triggered live Ollama runs when local daemons were active.
- **Decision:** (a) Pass ephemeral stdin `result_nonce` over `docker run -i` verified with `hmac.compare_digest` (never stored in `task.json`), redirect candidate stdout to `stderr` during `execute_task`, wrap correctness SQLite connections with `GuardedSQLiteConnection`, and set explicit `0755`/`0644` permissions (`make_mount_tree_readable`); (b) pass `request.response_schema` in Ollama `format`, set default `options.num_ctx=12288`, normalize trailing newline before `git apply`, and inject `prior_validation_errors` + incremented `seed` on controller retries; (c) add strict `docker image ls --digests --no-trunc` fallback in `inspect_execution_capabilities`; (d) add optional `--container-image`, `--wall-clock-seconds`, `--request-timeout`, `--budget-name` CLI flags and preserve `patch_diff` + `raw_output_excerpt` in run artifacts; and (e) isolate `tests/test_agent_integration.py` refusal and `write_cp3_evidence` checks from live daemons via nonexistent image tag / `shutil.which` monkeypatch while preserving real live refusal behavior.
- **Rationale:** Closes observed live forgery and truncation/runtime failures cleanly without weakening isolation, patch checks, or research honesty, while keeping `pytest` fast and deterministic (`87/87`).
- **Alternatives:** Relying only on unhardened stdout JSON parsing, relaxing `git apply` validation, or permitting host fallback.
- **Consequences:** Resolves gates `G23`, `G39`, and `G41` to `PASS` (`49/50`); documents honestly that `worker.py` still shares one Python process with candidate modules inside containers (CP4 scope) and that `G40` remains `NOT VERIFIED` (`0/12` 3B diffs passed `git apply`).
- **Reconsideration Conditions:** Replace single-process `worker.py` with separate-process harness isolation in CP4 and evaluate `G40` with a stronger coding model.

### ADR-030: Provider-Independent Structured Source Edit Repair Interface & Candidate Crash vs. Canary Separation
- **Decision ID:** ADR-030
- **Status:** Accepted (CP3 Targeted Repair Interface Finalization)
- **Context:** Across `3` frozen live activation runs (`0/12` valid patches), `qwen2.5:3b-instruct` failed strictly on unified-diff headers (`7/12`), hunk line arithmetic (`1/12`), context matching (`1/12`), and duplicates (`3/12`) prior to container execution (`G40 = NOT VERIFIED`). Subsequently, the first live structured-edit run (`MF-001_graph-joint_dc13acaa`) demonstrated clean patch synthesis (`candidate_001` executed in Docker) while exposing `DEF-RI-01`: a candidate runtime exception (`KeyError: 1`) during `dev_workload` caused `worker.py` to skip its post-workload canary read and report `canary_verified=False`, prematurely aborting search in `controller.py` as `INVALID_EVIDENCE` with empty `candidates.json`/`experiments.json`.
- **Decision:** (a) Add a provider-independent `RepairRepresentation.STRUCTURED_EDITS` interface (`StructuredFileEdit{path, old_text, new_text}`) via `apply_structured_edits_to_diff` enforcing byte-exact unique substring matching (zero fuzzy/regex matching), overlap rejection, path/parent bounds, AST verification (`verify_applied_workspace`), deterministic Git unified-diff synthesis, and existing `validate_candidate_patch`, alongside `PROMPT_VERSION="cp3-prompts-v2.0.0"`, `RESPONSE_SCHEMA_VERSION="cp3-schemas-v2.0.0"`, `--repair-format {structured-edits,unified-diff}`, and `cp3-repair-interface-v1.0.0`; (b) separate candidate exceptions inside `phase_spec.run_workload(...)` from instrumentation canary integrity in `worker.py` and `runner.py`, record every executed `CandidateExperiment` even on `INVALID_EVIDENCE` in `controller.py`, and surface `diagnostics[:3]` in `AgentMemory`.
- **Rationale:** Decouples unified-diff syntax mechanics from semantic repair reasoning without loosening patch validation, AST checks, or container isolation, and preserves diagnostic crash feedback for iterative bounded repair while still catching genuine trace tampering (`canary_reads < 2`).
- **Alternatives:** Auto-fixing malformed unified diffs via fuzzy patch matching (rejected as fragile/non-deterministic) or continuing to treat candidate runtime exceptions as instrumentation tampering (rejected as factually incorrect).
- **Consequences:** Post-fix live `MF-001_graph-joint_9d07b5c2` verified zero schema retries (`0/5`), `0` duplicate proposals, and `1/4` candidate (`candidate_001`) synthesized into a valid diff and executed across `dev_correctness` + `dev_workload` inside Docker (`canary_verified=true`), resolving `G40` to **`PASS`** (**`50/50` CP3 gates `PASS`** -> **`CP3 PASS`**). Simultaneously confirms `3.1B` `qwen2.5:3b-instruct` remains insufficient for semantic repair (`0/1` repaired) and recommends `qwen2.5-coder:7b` (`~4.7 GB` on 16 GB RAM / 97 GiB disk, not downloaded).
- **Reconsideration Conditions:** Evaluate comparative strategies `S1`–`S4` under `qwen2.5-coder:7b` when authorized in CP5 and complete separate-process harness hardening inside containers in CP4.

### ADR-031: Host-Owned `TrustedEvaluator`, Bounded Typed IPC (`cp4-exec-proto-v1`) & `SQLiteResourceBroker`
- **Decision ID:** ADR-031
- **Status:** Accepted (CP4)
- **Context:** CP3 mounted `phase_spec.py` inside containers and executed candidate code in the same Python interpreter as evaluation assertions and SQLite connections. Adversarial or buggy code inside the container could inspect oracle code, hijack stdout, mutate SQLite state, or inflate `cache_hits` without reducing DB queries.
- **Decision:** Move all scenario seeders, correctness assertions, workload drivers, and SQLite state strictly to host (`src/mergeflow/execution/trusted_evaluator.py`, `resource_broker.py`). Mount only `/workspace:ro` and minimal stdlib-only `/worker_runtime/candidate_worker.py:ro` inside restricted Docker containers (`python@sha256:70328419...`), communicating exclusively over bounded JSON-line stdio (`cp4-exec-proto-v1`: `65 KiB` frame / `2 MiB` session caps, `allow_nan=False`, monotonic `seq`/`request_id`, `fd=1` redirected to `stderr`). Expose DB queries via `BrokerProxyConnection`/`Cursor` backed by host `:memory:` SQLite with `set_trace_callback` (`cp4-broker-query-count-v1`), C-level `set_authorizer`, request/row/byte limits, and external `reads_delta == 0` cache-hit verification (`_mf001_c2`/`_mf001_f2`), exposed cleanly via `HardenedCandidateExecutionRunner` while keeping `--execution-backend legacy-cp3` for controlled regression compatibility.
- **Rationale:** Removes oracle specs and SQLite connection objects from container memory/filesystem without leaving zero-runtime-dependency stdlib boundaries.
- **Alternatives:** Keeping shared-process `worker.py` or relying on host subprocesses (both fail CP4 isolation guarantees).
- **Consequences:** `20/20` Docker isolation probes, `8/8` communication integrity probes, `11/11` broker security/limit checks, and `6/6` CP1==CP4 measurement compatibility checks verified live; forged `cache_hits` candidate caught externally.
- **Reconsideration Conditions:** Revisit OS microVM isolation (e.g., gVisor/Firecracker) if arbitrary host-extension native libraries enter scope beyond CP4 synthetic Python fixtures.

### ADR-032: 9-Clause `StructuredAcceptanceResult` & Canonical SHA-256 `VerificationReceipt`s (`cp4-verification-receipt-v1`)
- **Decision ID:** ADR-032
- **Status:** Accepted (CP4)
- **Context:** Ambiguous boolean `success` checks risk masking identity drift, skipped/missing tests, held-out regressions, or post-hoc verdict manipulation.
- **Decision:** Implement `IndependentFinalGrader` (`src/mergeflow/verification/independent_grader.py`), `evaluate_structured_acceptance` (`acceptance.py`), and `VerificationReceipt` / `verify_receipt` (`receipts.py`). Independent grading reconstructs the candidate outside search memory, asserts `ws_spec.content_hash == expected_content_hash`, spawns fresh Docker+broker sessions for final checks/workload, evaluates all 9 `AcceptanceConditions` across 15 explicit `VerificationRejectionReason` codes, and writes canonical SHA-256 receipts (`cp4-verification-receipt-v1`) whose verifier re-checks schema, canonical digest, relative artifact SHA-256s, AND independently recomputes the 9-clause verdict from raw observations (`VERDICT_INCONSISTENT` protection). Use lazy `__getattr__` in `verification/__init__.py` to eliminate package initialization cycles.
- **Rationale:** Prevents contradictory forged-pass claims even when raw evidence contradicts a recomputed digest and ensures deterministic offline auditability.
- **Alternatives:** Storing unverified boolean flags or signing with local developer private keys prematurely.
- **Consequences:** `5/5` controlled receipts (`MF-001-C5`, `MF-001-C7` negative receipt, `MF-002-C5`, `MF-003-C5`, `MF-006-C3`) verified `RECEIPT_VALID` (`cli` rc=0), `4/4` negative tamper/mismatch/missing cases rejected, and 2x live Docker grading matched 100% deterministically. Unkeyed SHA-256 integrity limits are documented explicitly (`signature_disclaimer`).
- **Reconsideration Conditions:** Add asymmetric signing if remote artifact attestations are introduced in CP6/CP7.

### ADR-033: Stdlib Paired Bootstrap Statistical Performance Benchmarking (`cp4-bench-proto-v1`)
- **Decision ID:** ADR-033
- **Status:** Accepted (CP4)
- **Context:** Single-run timings on laptop hardware conflate cold cache/container startup noise with algorithmic regression, and installing NumPy/SciPy/pandas would break CP0–CP3 `dependencies = []` reproducibility.
- **Decision:** Implement `src/mergeflow/performance/` in pure Python 3.11 stdlib: verify functional equivalence before latency trials, discard `5` unmeasured warmup pairs, execute `30` seeded `AB`/`BA` interleaved pairs (`seed=4204`) with host `time.perf_counter_ns()` boundaries isolating `measured_ns` from `startup_ns`/`init_ns`/`warmup_ns`/`cleanup_ns`, compute edge-safe descriptive statistics + disclosed nearest-rank `p95`, compute `5000`-resample paired bootstrap 95% CIs, keep `median_paired_relative_change` distinct from `ratio_of_aggregate_medians`, evaluate practical equivalence (`tolerance_ratio=0.10`), and support `PerformanceGatePolicy` (`QUERY_BUDGET_ONLY` / `QUERY_BUDGET_AND_LATENCY` / `QUERY_BUDGET_EXPLORATORY_LATENCY`).
- **Rationale:** Provides statistically disciplined regression checks over noisy local IPC without external numerical dependencies.
- **Alternatives:** Single-shot `time.time()` comparisons or importing NumPy/SciPy.
- **Consequences:** Frozen live Docker campaign (`Ollama` idle) across `MF-001`/`MF-002`/`MF-003` (`30/30` valid pairs each) measured `-16.2%`, `-45.2%`, and `-81.0%` latency improvements aligned with `-7`, `-6`, and `-19` query reductions (`PERFORMANCE_IMPROVEMENT_SUPPORTED`).
- **Reconsideration Conditions:** Expand sample size (`n >= 50`) in CP5 if cross-strategy LLM latency comparisons exhibit higher variance.

### ADR-034: CP4 Checkpoint Tag, CLI Surface & Live `qwen2.5-coder:7b` Hardened Validation
- **Decision ID:** ADR-034
- **Status:** Accepted (CP4)
- **Context:** Completing CP4 hardened execution, receipts, statistical benchmarking, and developer-authorized `qwen2.5-coder:7b` evaluation shifts active codebase state to `CP4`.
- **Decision:** Set `CURRENT_CHECKPOINT = "CP4"` (`src/mergeflow/__init__.py`), add `execution {doctor,verify-isolation}`, `verification evaluate`, `benchmark run`, `receipt verify`, 11-check `agent doctor`, `--execution-backend {hardened,legacy-cp3}`, `--num-ctx`, `--keep-alive`, and `inspect_ollama_model_details`, bind CP4 modules in `provenance.py` (`cp4-v1.0.0`), pull & calibrate `qwen2.5-coder:7b` (`7.6B Q4_K_M`, keeping `qwen2.5:3b-instruct`), execute `3` live CLI hardened runs under frozen protocols, and keep `G48 = NOT APPLICABLE` rather than bypassing dev eligibility when `0/3` LLM candidates cleared dev budgets.
- **Rationale:** Preserves absolute honesty separating infrastructure/grading readiness (`CP4 PASS`) from local 7B model optimization capability (`MF-001` correctness solved at `Q=12 > 6`).
- **Alternatives:** Relaxing `dev_query_budget` or claiming `G48 PASS` from controlled fixtures alone (explicitly forbidden).
- **Consequences:** Suite expands cleanly from `92` to `117` tests (`ruff` spotless); `151` historical CP0–CP3 files remain unchanged.
- **Reconsideration Conditions:** Evaluate prompt/context refinements (`full app/catalog.py` context or multi-step cache hints) and ~30 scenarios once CP5 is authorized.

---

### ADR-035: Immutable AST Source-Anchor Indexing & Deterministic Patch Synthesis
- **Decision ID:** ADR-035
- **Status:** Accepted (CP5)
- **Context:** CP3/CP4 live runs demonstrated frequent `missing_source_match` and `expected_source_sha256_mismatch` rejections when local 7B models reproduced multi-line `old_text` strings verbatim or echoed 64-character SHA-256 digests.
- **Decision:** Add stdlib `ast`-based `SourceAnchor` cataloging (`execution/source_anchors.py`) and AST-guided edit translation (`execution/ast_edits.py`) accepting `ast-guided-v1` symbol operations (`replace_method`, `replace_function`, etc.) keyed by qualified symbol name + immutable `source_sha256` (`>=12`-char unambiguous prefix or 64-char full digest), normalizing class-method indentation and rejecting no-op copies, overlaps, stale anchors, unauthorized paths, and syntax errors while preserving `structured_edits.py` and `unified_diff`.
- **Rationale:** Separates mechanical diff formatting from semantic repair reasoning while keeping tamper-resistant exactness guarantees.
- **Alternatives:** Fuzzy string matching or relaxing path/hash validation (explicitly rejected for verification integrity).
- **Consequences:** Eliminated `missing_source_match` on `MF-003` (`ast-guided v1.1.0` 0 anchor mismatches vs 4/4 `missing_source_match` in `structured_edits`); surfaced `no_op_ast_edit` loops handled in ADR-036.

### ADR-036: 12k Progressive Context Budgeting, Mechanism Memory, Candidate Lineage & Stagnation Escape
- **Decision ID:** ADR-036
- **Status:** Accepted (CP5)
- **Context:** Unbounded prompt duplication triggered `120s` Ollama timeouts (~17k prompt chars on `MF-003`), while greedy retries (`temp=0.0, seed=42`) repeated identical rejected edits.
- **Decision:** Enforce a `12000`-character `ContextBudgetSpec` with explicit section caps and Stage-1 redaction (`agents/context_manager.py`), mechanism-level `AttemptMemoryEntry` + `resulting_content_hash` deduplication (`agents/memory.py`, `diversity.py`), `parent_candidate_id` lineage (`agents/provenance.py`), SQLite resource feedback (`agents/performance_feedback.py`), and `BoundedRepairPlanner` stagnation escalation (`temp=0.2` + shifted seed on stagnation=1, refinement fallback on stagnation>=2 under `cp5-prompts-v1.2.0`).
- **Rationale:** Keeps all 4 strategies (`S1`–`S4`) under comparable `num_ctx=12288` budgets and breaks greedy retry loops generically without task-specific hints.
- **Consequences:** Eliminated the `MF-003` prompt timeout and yielded 2 verified Phase B `MF-001` original repairs (`RECEIPT_VALID`), while revealing persistent 7B semantic limitations on unseen held-out families.

### ADR-037: Reduced-Scope 18-Task MergeFlow-Bench (`mergeflow-bench-v1.0.0`) & Protected Final Spec Boundary
- **Decision ID:** ADR-037
- **Status:** Accepted (CP5)
- **Context:** Target ~30 synthetic tasks exceeded practical per-family authoring budget; creating near-duplicate clones would violate unique family separation and inflate paired sample independence.
- **Decision:** Materialize `mergeflow-bench-v1.0.0` at reduced scope (`18` tasks across `18` distinct task families: `6` dev `MF-001`–`MF-006`, `3` cal `MF-007`–`MF-009`, `9` held-out `MF-010`–`MF-018`), strip hidden final checks/workloads/budgets and reference repairs from `benchmarks/mergeflow_bench/task_specs/` (`protected_specs.py`, `task_export.py`), validate all tasks under hardened Docker (`17 VALIDATED`, `13` primary repair tasks with `13/13` positive + `2/2` negative reference passes and `0` broker/host drift), and mark `MF-018` (`genuine_git_textual_merge_conflict:app/config_calc.py`) `UNSUPPORTED`.
- **Rationale:** Preserves 100% unique-family integrity and transparent boundary handling over artificial dataset inflation.
- **Consequences:** Yields 6 complete matched held-out blocks (`N=6`) + 2 validated held-out controls (`MF-016`, `MF-017`).

### ADR-038: Calibration-Phase Generic Fixes (`CAL-FIX-1`, `CAL-FIX-2`, `CAL-PARAM-3`) Prior to Held-Out Protocol Freeze
- **Decision ID:** ADR-038
- **Status:** Accepted (CP5)
- **Context:** Four pre-freeze runs on `MF-007`–`MF-009` under `cp5-calibration-v1.0.0` exposed a missing `BrokerProxyConnection.__enter__`/`__exit__` context manager inside Docker ledgers (`cal_01`, `cal_02`, `cal_03`), a hardcoded `max_output_tokens=1200` overriding protocol `1800` (`strategies.py`), and `433.62s` > `420.0s` wall-clock run duration (`cal_02`).
- **Decision:** Implement `CAL-FIX-1` (`BrokerProxyConnection` context-manager parity), `CAL-FIX-2` (`max_output_tokens=1800` wiring), and `CAL-PARAM-3` (`run_deadline_seconds=450.0` across `S1`–`S4`) **strictly before** freezing `cp5-held-out-v1.0.0`, recording all changes in `checkpoints/CP5/results/calibration_results.json`.
- **Rationale:** Fixes genuine harness defects and run-timeout truncation identically across all 4 strategies without any held-out observation or tuning.
- **Consequences:** Zero held-out protocol drift (`verify_protocol_hash == True`), `0` `infra_blocked_runs`, `26/26` valid held-out completions.

### ADR-039: Separate Three-Part CP5 Verdicts & Honest Reporting of Zero Held-Out Repair Advantage
- **Decision ID:** ADR-039
- **Status:** Accepted (CP5)
- **Context:** Engineering verification (18-task benchmark, hardened isolation, resumable frozen campaign, reproducibility) succeeded while live `qwen2.5-coder:7b` achieved `0/24` held-out repairs despite `2` Phase B dev successes on `MF-001`.
- **Decision:** Exclude Phase B dev successes from held-out numerators (§104), exclude clean zero-failure negative controls from failure counts in `bench/reporting.py`, and report three separate verdicts verbatim: Engineering **`CP5 PASS`**, Autonomous Repair **`LIVE_REPAIR_FAILED`**, and Hypotheses (`HYP-A`, `HYP-B`, `HYP-C`) **`NO_DEMONSTRATED_ADVANTAGE`**.
- **Rationale:** Enforces CP5 scientific integrity rules prohibiting overclaiming from engineering passes or dev-only wins.
- **Consequences:** `STOP` after CP5 cleanly; CP6 Studio and Codex independent audit await developer direction.

### ADR-040: Optional Dependency Group `[project.optional-dependencies].studio` Preserving Zero-Dependency Core
- **Decision ID:** ADR-040
- **Status:** Accepted (CP6)
- **Context:** CP6 introduces FastAPI, Uvicorn, Pydantic, and HTTPX while `MergeFlow-Core` (`repository/`, `evaluation/`, `intelligence/`, `execution/`, `agents/`, `verification/`, `performance/`, `bench/`) must remain pure Python stdlib.
- **Decision:** Keep `[project].dependencies = []` unchanged, place `fastapi>=0.115`, `uvicorn[standard]>=0.32`, `pydantic>=2.9`, `httpx>=0.27` strictly inside `[project.optional-dependencies].studio`, and import Studio packages lazily inside CLI handlers (`mergeflow studio`).
- **Rationale:** Core CLI/evaluator/broker execution remains zero-dependency while Studio web serving is cleanly composable.

### ADR-041: Loopback-Only Server Security, Signed `HttpOnly; SameSite=Strict` Session Cookie & CSRF Token Header
- **Decision ID:** ADR-041
- **Status:** Accepted (CP6)
- **Context:** Local developer platforms run high-capability subprocesses (Git analysis, Docker + Ollama execution); browser-based CSRF/Origin or Host rebinding attacks pose local risks.
- **Decision:** Default `StudioConfig` bind host to `127.0.0.1` (`allow_non_loopback=False`), reject non-loopback `Host` and cross-site `Origin` headers, issue `mf_studio_session` cookie (`HttpOnly; SameSite=Strict`) from `GET /api/v1/session`, require `X-MergeFlow-Token` via `hmac.compare_digest` on all state-changing routes, and sanitize personal home/temp paths in API responses and downloads.
- **Rationale:** Blocks browser DNS-rebinding and cross-origin mutations without introducing heavy external auth infrastructure.

### ADR-042: Dedicated `.mergeflow_studio/studio.db` WAL Metadata Store & Idempotent Evidence Ingestion
- **Decision ID:** ADR-042
- **Status:** Accepted (CP6)
- **Context:** Historical CP2–CP5 artifacts reside as read-only files under `checkpoints/`; direct mutation or ad-hoc directory scanning on every request would risk drift or poor API responsiveness.
- **Decision:** Store indexed metadata, run events, job states, UI preferences, and local review markers in dedicated SQLite WAL `.mergeflow_studio/studio.db` populated via idempotent `HistoricalEvidenceIngestor`, resolving authoritative campaign run paths from `campaign_status.json` (accurately capturing all `26/26` held-out runs).
- **Rationale:** Achieves sub-millisecond indexed reads while maintaining `0` byte drift across all `633` CP0–CP5 historical files.

### ADR-043: Direct MergeFlow-Core Delegation & Strict Repository-Mode Separation (`AUTHORIZED_LOCAL_REPO`)
- **Decision ID:** ADR-043
- **Status:** Accepted (CP6)
- **Context:** Re-implementing graphs, repairs, or receipt verification in TypeScript/FastAPI risks drift from scientific evaluators, while allowing arbitrary local Git repos to trigger LLM repair execution violates benchmark safety.
- **Decision:** Delegate all static analysis, agent loops, campaign plans, and cryptographic receipt verification directly to `MergeFlow-Core` inside isolated worker subprocesses (`mergeflow.studio.worker`), enforce `allow_host_fallback=False`, block arbitrary `AUTHORIZED_LOCAL_REPO` targets from live repair (`400 UNSUPPORTED_REPOSITORY_MODE`), and reject `MF-018` textual conflicts (`400 UNSUPPORTED_SCENARIO`).
- **Rationale:** Guarantees single source of truth between CLI/benchmark evaluations and Studio views.

### ADR-044: Managed Subprocess Job Lifecycle, Deferred Cancel Finalization & Label-Scoped Docker Cleanup
- **Decision ID:** ADR-044
- **Status:** Accepted (CP6)
- **Context:** Early worker exit during cancellation caused POSIX zombie `os.kill(pid, 0)` races and left Docker cleanup timing non-deterministic.
- **Decision:** Tag hardened Studio evaluation containers with `mergeflow_studio_job_id=<id>`, signal cooperative cancellation via `cancel.sentinel` + non-intrusive core `on_event`/`should_cancel` callbacks, and let parent `StudioJobManager` finalize `CANCELLED` only after reaping the worker PID (`proc.wait()`) and cleaning owned containers.
- **Rationale:** Ensures zero orphaned processes or Docker containers after job cancellation or server shutdown.

### ADR-045: Strict Six-Category Provenance UI Grammar & Offline Typography Bundle
- **Decision ID:** ADR-045
- **Status:** Accepted (CP6)
- **Context:** Displaying historical runs (`MF-001` dev `2` verified vs `0/24` held-out), new Studio runs, controlled CP4 baselines, mock runs, and static analyses in one UI risks visual conflation or external CDN dependencies.
- **Decision:** Render mandatory `ProvenanceLabel` pills across all views using the 6 backend `ProvenanceCategory` enums, prominently display the CP5 `0/24` held-out and `NO_DEMONSTRATED_ADVANTAGE` verdict, bundle `@fontsource/inter` and `@fontsource/jetbrains-mono` locally with zero external CDNs, and set `CURRENT_CHECKPOINT = "CP6"`.
- **Rationale:** Preserves local-first offline execution and honest scientific framing while completing CP6 before stopping prior to CP7.

### ADR-046: Release Candidate Versioning (`0.1.0rc1` / `v0.1.0-rc.1`), Platform Lockfiles & Deferred License Governance
- **Decision ID:** ADR-046
- **Status:** Accepted (CP7)
- **Context:** CP7 requires consistent semantic versioning across Python PEP 440 (`pyproject.toml`, `mergeflow.__version__`) and npm (`apps/studio-web/package.json`), deterministic local dependency locking, and strict preservation of the developer's deferred license/Git/publication authority.
- **Decision:** Adopt `0.1.0rc1` (Python PEP 440) paired with `0.1.0-rc.1` (npm / `v0.1.0-rc.1` tag target), set `CURRENT_CHECKPOINT = "CP7"`, keep `pyproject.toml` `[project].dependencies = []` and omit `license` (`PENDING_DEVELOPER_DECISION`, documented in `docs/LICENSE_OPTIONS.md`), generate platform-labeled lockfiles under `requirements/` (`macOS 27.0.1 arm64 / Python 3.11.15`) rather than claiming universal cross-OS locking, and update `e2e/studio.spec.ts` to support `MERGEFLOW_E2E_SCREENSHOT_DIR` so browser verification never mutates `checkpoints/CP6/screenshots/`.
- **Rationale:** Aligns packaging with PEP 440/SemVer while making platform scope, deferred license choice, and zero historical drift cryptographically verifiable.

### ADR-047: Route-Level Frontend Lazy Code Splitting (`React.lazy`) & Clean-Install Verification Gate
- **Decision ID:** ADR-047
- **Status:** Accepted (CP7)
- **Context:** The CP6 SPA bundle consolidated all 10 routes and graph/chart libraries into one large entry chunk and lacked isolated outside-repo wheel/sdist/Studio smoke validation.
- **Decision:** Split all 10 Studio route components in `apps/studio-web/src/App.tsx` via `React.lazy()` + `<Suspense>`, verify PEP 517 wheel and sdist contents against leak rules, and run isolated temporary-venv / temporary-directory clean-install checks (`core` CLI without FastAPI, `full` test suite, `npm ci` + `build`, and loopback `--simulate-unavailable` Studio health/ingest/analyze/receipt-verify/SIGTERM).
- **Rationale:** Reduces initial entry-chunk weight while proving reproducibility outside the development repository without touching historical artifacts.

### ADR-048: Public-Safe vs. Protected-Research Inventory Disclosure & Audit Handover Separation
- **Decision ID:** ADR-048
- **Status:** Accepted (CP7)
- **Context:** `src/mergeflow/bench/{protected_specs.py, tasks_extra.py}` and `src/mergeflow/pilot/scenarios.py` bundle reference solutions alongside final assertions required locally by the host `TrustedEvaluator`, and `npm audit` reports 8 advisories in frontend packages.
- **Decision:** Retain all evaluator modules locally to keep verification functional without breakage, classify every top-level component and protected spec explicitly in `checkpoints/CP7/publication_inventory.json` (`PUBLIC_SAFE` vs `PROTECTED_RESEARCH` vs `LOCAL_ONLY`), disclose all 8 `npm audit` findings and `pip-audit = NOT_RUN` transparently, and prepare `docs/AUDIT_HANDOVER.md` + `docs/CODEX_FINAL_AUDIT_PROMPT.md` while stopping before Git commit, GitHub push, or Codex execution.
- **Rationale:** Preserves local reproducibility for the independent OpenAI Codex audit while giving the developer an explicit pre-publication triage checklist.

### ADR-049: Prism Nexus Visual Identity, Motion Grammar & Global Command Palette
- **Decision ID:** ADR-049
- **Status:** Accepted (CP7-UX; superseded on visuals by ADR-051)
- **Context:** Post-CP7 visual review revealed generic admin aesthetics, uncontained long left-hand tables leaving dead horizontal space on `Agents`, `Verification`, and `Evidence`, and absent brand/keyboard navigation ergonomics.
- **Decision:** Adopt the **Prism Nexus Observatory** design system (`#050814`–`#111A2E` Dark Observatory and `#F4F7FC`–`#FFFFFF` Porcelain Light; fixed semantic hues `Branch X #387BFF`, `Branch Y #8B5CF6`, `Prism Cyan #22D3EE`), author an original inline & public SVG brand mark (`MergeFlowMark` + `public/mergeflow-mark.svg`), bundle `@fontsource/space-grotesk` alongside `@fontsource/{inter,jetbrains-mono}`, add a `Cmd/Ctrl+K` live-API `CommandPalette`, bound scrollable data panes cleanly with sticky headers, and govern animations through `MotionAndVisualContext` (`LazyMotion` `domAnimation` + `prefers-reduced-motion`).
- **Rationale:** Elevates MergeFlow Studio to commercial developer-tool ergonomics with zero external CDN requests and full scientific provenance clarity.

### ADR-050: React-Three-Fiber WebGL Isolation, 2D/SVG Fallbacks & `v0.1.0-rc.2` Release Candidate Update
- **Decision ID:** ADR-050
- **Status:** Accepted (CP7-UX; superseded on frontend visuals by ADR-051)
- **Context:** Introducing immersive 3D experiences (`MergeFlowNexus` on Overview, `SpatialGraphView` on Change Intelligence, `VerificationSeal` on Verification) risked bundling `three` onto all routes, crashing in WebGL-less environments, or blurring illustrative geometry with verified scientific metrics.
- **Decision:** Pin React 18-compatible `three@^0.170.0`, `@react-three/fiber@^8.18.0`, and `@react-three/drei@^9.122.0`; isolate every 3D canvas via `React.lazy()` + `WebGLErrorBoundary` + `prefers-reduced-motion`/toggle fallbacks (2D SVG `MergeFlowNexusFallback`, `@xyflow/react` + Accessible Table on `/intelligence`, SVG gate seal on `/verification`); mark Overview's convergence graphic explicitly `Illustrative Showcase`; preserve all `checkpoints/CP0`–`checkpoints/CP7/` artifacts untouched; and bump local release packaging consistently to **`v0.1.0-rc.2`** (`0.1.0rc2`, `CURRENT_CHECKPOINT = "CP7-UX"`, manifest `checkpoints/CP7_UX/updated_release_manifest.json`).
- **Rationale:** Keeps 3D payload (`876.86 kB`) completely off non-3D routes, ensures zero failure on software/headless contexts, and keeps historical CP0–CP7 manifests auditable alongside CP7-UX.

### ADR-051: Final Warm Minimalism Frontend Refinement & Removal of 3D/Motion/Observatory Bloat (`v0.1.0-rc.2`)
- **Decision ID:** ADR-051
- **Status:** Accepted (Final UX Refinement on `v0.1.0-rc.2`)
- **Context:** Developer review rejected futuristic dark observatory aesthetics, WebGL 3D scenes, heavy continuous animations, and decorative chrome in favor of clean, light cream minimalism balancing clarity, warmth, and everyday usability.
- **Decision:** Adopt **Warm Minimalism** with light cream primary background (`#F7F4ED`), warm white cards (`#FFFEFA`), warm ivory sidebar (`#FBF9F4`), sage primary accent (`#344B3C`), soft sage (`#A8B9A3`), terracotta (`#C89576`), muted lavender (`#DCD6E8`), and single UI typeface (`@fontsource/inter`) + code monospace (`@fontsource/jetbrains-mono`); default Studio to light cream on initial load (`index.html` + frontend state, optional Warm Stone dark theme only); simplify navigation and workspace headings (removing Observatory, Mission Control, Verification Chamber, 3D graphics, and 3D settings); keep real `@xyflow/react` 2D Change-Impact Graph, Accessible Table mode, Recharts analytics, SSE streaming, receipt verification, and `Cmd/Ctrl+K` Search Command Palette; uninstall all unused `three`, `@react-three/fiber`, `@react-three/drei`, `@types/three`, `motion`, and `@fontsource/space-grotesk` dependencies; and record updated build metrics (`total_js_bytes = 931,587`, `-52%` JS reduction) and manifest under `checkpoints/CP7_UX/warm_minimalism/` while preserving `MergeFlow-Core`, `MergeFlow-Bench`, FastAPI boundaries, and `CP0`–`CP7` archives untouched.
- **Rationale:** Matches developer UX goals with half the JavaScript bundle size and zero compromises to backend security or scientific evidence integrity.

### ADR-052: Final Independent Audit Remediation (`F-001`–`F-014`), Live Docker Verification & `v0.1.0-rc.3` Freeze
- **Decision ID:** ADR-052
- **Status:** Accepted (`FINAL-CORRECTIONS`, `v0.1.0-rc.3`)
- **Context:** The independent audit (`audit/FINAL_AUDIT/FINDINGS.md`) identified 14 findings across PII/path leakage in showcase production helpers (`F-001`), missing `.gitignore` exclusions for local/audit/media binaries (`F-002`), undisclosed Remotion Source-Available licensing (`F-003`), lockfile editable/build-tool contamination (`F-004`), stale pre-UX `0.1.0rc2` wheel/sdist build (`F-005`), deferred protected-benchmark public repo separation policy (`F-006`), `8` frontend npm advisories (`F-007`), unbounded Studio session table lifetime (`F-008`), documentation drift (`F-009`), incomplete CI lockfile/pytest coverage (`F-010`), unlinted media script (`F-011`), unexecuted live Docker security/grader probes & `pip-audit` (`F-012A`/`F-012B`), missing V2 media checksums (`F-013`), and bare `/dev/null` diff header handling (`F-014`).
- **Decision:** Remediate all technical defects cleanly inside `v0.1.0-rc.3` (`0.1.0rc3`, `CURRENT_CHECKPOINT = "FINAL-CORRECTIONS"`) while preserving Warm Minimalism UX and immutable `CP0`–`CP7_UX` / `audit/FINAL_AUDIT/` history: redact personal identifiers/paths, harden `.gitignore`, document Remotion/developer policy choices (`DEVELOPER_DECISIONS.md`) without setting a root `LICENSE` or modifying protected benchmark secrecy unilaterally, upgrade frontend toolchain to `0` `npm audit` advisories and regenerate clean `requirements/*.lock.txt` (`0` `pip-audit` advisories), enforce bounded 8-hour Studio session TTLs (`MERGEFLOW_STUDIO_SESSION_TTL_SECONDS`) + SSE session refresh on reconnect + bare `/dev/null` header rejection outside hunks, verify live Docker `29.10.1` security & grader probes (`F-012A`), reconcile active docs & CI workflow, rebuild `dist/mergeflow-0.1.0rc3*`, and freeze for independent Codex re-verification (`audit/FINAL_CORRECTIONS/CODEX_REVERIFICATION_HANDOVER.md`).
- **Rationale:** Resolves every reproducible engineering, packaging, privacy, and verification gap directly while preserving developer governance over licensing, publication, and Git history.

---

## Provisional Research Hypotheses (Updated Through CP5)

| Hypothesis ID | Hypothesis Statement | Planned Validation Gate | Current Evidence & CP5 Verdict |
|---|---|---|---|
| **HYP-001** | Jointly feeding correctness and query-cost feedback during repair search produces better patches (or fewer search iterations) than a strong sequential repair-then-optimize baseline. | CP1 Pilot & CP5 Held-Out | **CP1 Fixed-Pool Pilot:** Joint `4/4` vs Sequential `1/4` (`cp1_robustness.json`: random order `24/40` vs `23/40`). **CP5 Held-Out (`qwen2.5-coder:7b`, 6 blocks):** `0/6` verified in all arms (`mean_feedback_effect=0.0`, `McNemar p=None`) -> **No demonstrated live advantage at 7B capacity.** |
| **HYP-002** | A lightweight shared change-impact graph improves candidate localization and reduces wasted search budget relative to diff-only context. | CP2 / CP5 Ablations | **CP2 Static Evaluation (12 fixtures):** `full_graph` micro-precision `0.7273`, recall `1.000`, top-1 `1.000` vs `diff_only` `0.4545 / 0.625 / 0.500`. **CP5 Held-Out Live:** `graph-sequential` applicable rate `56.52%` vs `diff-sequential` `39.13%`, `graph-joint` fewest calls (`mean=3.33`), but `0/6` final verified across all arms (`mean_graph_effect=0.0`). |
| **HYP-A** *(CP3+)* | Graph-assisted source context improves autonomous agent repair effectiveness over matched diff-only context. | CP5 (`S3`/`S4` vs `S1`/`S2`, `N=6` blocks) | **`NO_DEMONSTRATED_ADVANTAGE`**: `0/6` vs `0/6` verified repairs (`mean_graph_effect=0.0`, `McNemar p=None`), `graph-sequential` higher applicability (`13/23=56.52%` vs `9/23=39.13%`), limited by 7B floor effect and small `N=6` sample size. |
| **HYP-B** *(CP3+)* | Early joint performance feedback improves bounded autonomous repair search relative to strong sequential feedback. | CP5 (`S2`/`S4` vs `S1`/`S3`, `N=6` blocks) | **`NO_DEMONSTRATED_ADVANTAGE`**: `0/6` vs `0/6` verified repairs (`mean_feedback_effect=0.0`, `McNemar p=None`), conditional efficiency `pair_count=0`, limited by 7B floor effect and small `N=6` sample size. |
| **HYP-C / HYP-003** | Combined graph-guided joint MergeFlow workflow outperforms generic bounded coding-agent baselines. | CP5 Primary (`S4` vs `S1`, `N=6` blocks) | **`NO_DEMONSTRATED_ADVANTAGE`**: Primary `S4 vs S1`: `0` S4 wins, `0` S1 wins, `0` both ok, `6` both fail (`absolute_rate_diff=0.0`, `McNemar p=None`, `family_bootstrap_ci=[0.0, 0.0]`, `mean_interaction=0.0`); `2` Phase B dev repairs on `MF-001` (`RECEIPT_VALID`) do not qualify under §104 (`LIVE_REPAIR_FAILED`). |

---

## Pending Decisions (Require Developer Input Later)

1. **Software License (`PENDING-001`):** No `license` field is set in `pyproject.toml`; awaiting explicit developer choice (e.g., MIT, Apache-2.0, or proprietary).
2. **Git Identity & Publication Approval (`PENDING-002`):** Official remote `origin` (`https://github.com/Mithran-07/Merge-Flow-AI.git`) is configured and verified empty/reachable. Repository-local Git `user.name` and `user.email` (e.g., GitHub-provided noreply email) remain unset pending developer input, after which the CP0 commit and any future push require explicit developer execution/approval.
3. **Ingestion of Preliminary Research Documents (`PENDING-003`):** Eight referenced preliminary documents (`RES-01`–`RES-08`) remain unavailable locally; their absence is explicitly recorded and **does not block technical progression into CP1** because experimental requirements are captured in `docs/MASTER_SPECIFICATION.md` and `docs/ARCHITECTURE.md`.
