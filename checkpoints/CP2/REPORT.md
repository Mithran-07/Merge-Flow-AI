# MergeFlow AI — CP2 Handover Report

**Checkpoint:** CP2 — Shared Change Intelligence and Cross-Branch Dependency Analysis Engine  
**Date:** 2026-12-02  
**Protocol Version:** `cp2-intel-v1.0.0` ([analysis_protocol.json](analysis_protocol.json))  
**Engineering Checkpoint Verdict:** **`CP2 PASS`** (40/40 gates passed)  
**Research Evaluation Verdict:** **`PROMISING`** *(scoped to 12 controlled dev and unit fixtures; autonomous CP3 repair improvement untested)*  
**Independent Audit Status:** Deferred (Antigravity implementation with self-verification; OpenAI Codex comprehensive audit remains reserved for post-development)

---

## 1. Executive Summary

CP2 implemented the read-only, deterministic **Change Intelligence & Shared Change-Impact Graph Engine** (`src/mergeflow/intelligence/`) using exclusively Python 3.11 standard-library components (`dependencies = []`) and immutable Git object reads. Every historical CP0 and CP1 module, test, protocol, and evidence artifact was preserved untouched (verified via SHA-256 comparison against [source_manifest.json](source_manifest.json)). All **61/61** automated tests (`40` existing + `21` new across `9` CP2 test files), Ruff lint/format checks (`70` files), CLI verification commands, reproducibility checks (`2/2` exact scenario-digest match), and public repository hygiene scans passed cleanly.

---

## 2. CP1 Regression & Bounded Integrity Self-Review

### 2.1 CP1 Regression Verification ([results/cp1_regression.json](results/cp1_regression.json))
- **Pre-edit baseline:** `pytest -q` -> **40 passed**; `ruff check .` -> `All checks passed!`; `ruff format --check .` -> `46 files already formatted`.
- **Isolated Pilot Reproduction (`tmp/cp2_cp1_repro`):** `protocol_sha256` = `206c7e6299647f2cc9ba0d4c4f173d6c5dc085031cb71401f4fed23ade0465fd`, matching all **6/6** frozen `checkpoints/CP1/` artifacts (`Joint 4/4` vs `Sequential 1/4`, `deterministic_match = true`). No `checkpoints/CP1/` file was overwritten (`0` SHA-256 drift).

### 2.2 Bounded Research Integrity Self-Review ([results/cp1_robustness.json](results/cp1_robustness.json))
*Supplementary post-CP1 diagnostic review (does not alter frozen CP1 protocol or substitute for eventual OpenAI Codex audit):*

1. **Candidate Information Leakage Audit:** `CandidateStaticMetadata` exposes zero expected correctness, cost, or outcome labels. However, manual `refines_candidate_id` edges (`C5 -> C2` in `MF-001`, `MF-002`, `MF-003`) and `strategy_family` tags provide structural navigation cues.
2. **Sequential Baseline Fairness Audit:** `StrongSequentialPolicy` and `JointFeedbackPolicy` share identical `PolicyEnvironment`, `PRIMARY_BUDGET` (`4c/8u`), and `run_independent_final_evaluation`. However, because Stage 1 only runs workloads on functionally correct candidates, Stage 2 cannot discover that fast-but-incorrect `C2` satisfies query budgets and thus misses Tier-4 `C5 -> C2` refinement under tight budgets.
3. **Seeded Permutation & Refinement Ablations (`10` seeds `101..110`, `40` trials/condition on `MF-001`, `MF-002`, `MF-003`, `MF-006`):**
   - **Experiment A (Original metadata, random candidate order):** Joint **`24/40` (`0.600`)** vs Sequential **`23/40` (`0.575`)**. When permutations place dev-passing held-out traps (`C7` or `C6`) early, both policies greedily select them on dev checks and fail final verification.
   - **Experiment B (Frozen order, metadata ablation):** Stripping `refines_candidate_id` + `related_candidate_ids` yields Joint **`4/4`** vs Sequential **`2/4`**; additionally anonymizing `strategy_family` drops **both** policies to **`1/4`** (`MF-006` only).
   - **Experiment C (Random order + ablated metadata):** Strip links: Joint `25/40` (`0.625`) vs Sequential `24/40` (`0.600`); strip links + family: Joint `23/40` (`0.575`) vs Sequential `23/40` (`0.575`).
4. **Protocol Hash Scope Gap:** `protocol_sha256` hashes fixture sources, candidate diffs/metadata, IDs, budgets, and convention descriptors—it does **not** hash the Python implementation code of scenario check/workload runners or policy modules.
5. **Workload Comparability Note:** `MF-001` `Q(XY)=0` reflects stale cached reads bypassing database queries while failing correctness (`mf001_bulk_visibility`), whereas `MF-003` `Q(XY)=21` (`I(X,Y)=+14`) reflects genuine nested-loop query amplification. Functional validity remains strictly isolated from raw query cost.

---

## 3. Actual Architecture & Implemented Modules (`src/mergeflow/intelligence/`)

| Module | Responsibility |
|---|---|
| `models.py` | Immutable dataclasses (`FileChange`, `DiffHunk`, `SymbolDefinition`, `SymbolChange`, `ImportDependency`, `CallDependency`, `SharedStateAccess`, `ResourceAccess`, `CacheAccess`, `GraphNode`, `GraphEdge`, `InteractionCandidate`, `InvestigationHypothesis`, `InvestigationContext`, `AnalysisDiagnostic`, `ChangeIntelligenceReport`) and explicit `StrEnum`s |
| `diff_analyzer.py` | Read-only immutable Git inspection (`git rev-parse`, `ls-tree -z`, `diff --raw -z -M -C`, `numstat -z`, `-U0`, `cat-file blob`) with NUL/spaced-path, binary, decode, and `512 KiB` size guards |
| `ast_analyzer.py` | Pure `ast.parse` extraction (no execution/imports) of nested/async definitions, canonical AST + body fingerprints, intra-procedural var-from-call dataflow links, and parse diagnostics |
| `symbol_index.py` | Dotted qualified indexing and leaf-level Git-hunk-to-AST localization (`added`, `removed`, `modified`, `formatting_only`, `potentially_renamed`, module edits) without enclosing `ClassDef` inflation |
| `dependency_analyzer.py` | Local/aliased/relative/external/unresolved import & call resolution (`getattr` explicitly unresolved; DB/literal container calls handled safely) plus strictly scoped shared state |
| `resource_analyzer.py` | Conservative SQLite SQL subset (`SELECT`/`JOIN`/`INSERT`/`UPDATE`/`DELETE`/`REPLACE`, comments, f-string partial extraction, unresolved dynamic SQL, literal DB scoping) + cache ops |
| `graph.py` | Revision-aware stdlib directed typed `ChangeImpactGraph` preserving `B`/`X`/`Y`/`XY` and `removed_in_branches` edges, cycle-safe bounded BFS (`max_hops=4`), JSON serialization |
| `ranking.py` | Frozen `cp2-heuristic-rank-v1` scoring formula clamped to `[0.0, 1.0]` with uncertainty penalties and zero scenario/outcome features |
| `interaction_detector.py` | Consolidated cross-branch interaction detection (`cache_consistency`, `db_read_write`, `db_write_write`, `shared_db_resource`, `shared_mutable_state`, `caller_callee`, `import_dependency`, `shared_data_transformation`, `indirect_dependency`), templates, unexecuted diagnostic probes |
| `context_builder.py` | Provider-independent `cp2-investigation-context-v1` builder enforcing count & UTF-8 byte caps, `.env`/secret/hidden-eval filtering, and `UNTRUSTED_REPOSITORY_SOURCE_DATA` isolation |
| `engine.py` | `ChangeIntelligenceEngine` orchestrating pure repository analysis and optional post-hoc CP1 dev runtime reconciliation (`analyze_scenario`) |
| `evaluation.py` | Development-stage CP1 annotations, 6 supplementary fixtures (`SA-001`–`SA-006`), diff-only comparison, 4-level graph ablation, CP1 self-review, reproducibility & evidence writers |

---

## 4. Measured Graph Statistics, Detected Interactions & Evaluation Results

### 4.1 Graph & Investigation Context Sizes and Timings ([results/intelligence_evaluation.json](results/intelligence_evaluation.json))

| Fixture | Nodes | Edges | Removed Edges | Graph JSON (B) | Context JSON (B) | Truncated | Total Time (ms) | Unresolved Items |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| `MF-001` | 24 | 35 | 3 | 80,191 | 16,233 | `true` | 228.944 | 0 |
| `MF-002` | 19 | 19 | 0 | 43,594 | 12,528 | `false` | 143.350 | 0 |
| `MF-003` | 19 | 20 | 0 | 47,758 | 13,587 | `false` | 164.023 | 0 |
| `MF-004` | 20 | 21 | 0 | 44,525 | 8,079 | `false` | 161.215 | 0 |
| `MF-005` | 17 | 16 | 0 | 35,322 | 9,681 | `false` | 145.289 | 0 |
| `MF-006` | 20 | 21 | 1 | 44,893 | 16,137 | `false` | 153.596 | 0 |
| `SA-001` | 14 | 12 | 0 | 25,138 | 8,669 | `false` | 186.497 | 0 |
| `SA-002` | 20 | 16 | 0 | 34,940 | 5,851 | `false` | 182.895 | 0 |
| `SA-003` | 12 | 10 | 0 | 17,679 | 7,761 | `false` | 170.699 | 0 |
| `SA-004` | 12 | 10 | 0 | 18,607 | 7,625 | `false` | 193.792 | 0 |
| `SA-005` | 14 | 11 | 0 | 22,330 | 5,716 | `false` | 151.650 | 3 |
| `SA-006` | 12 | 8 | 1 | 12,834 | 4,615 | `false` | 184.598 | 0 |

*(Note: Full runtime breakdown across Git diff, AST/symbol, dependency/resource, graph build, ranking, and context build stages is recorded per fixture in `intelligence_evaluation.json`. Note also graph JSON context size reflects local synthetic fixtures; scalability to large industrial repos is unmeasured.)*

### 4.2 Full-Graph Interaction Candidates vs CP1 Runtime Reconciliation ([results/interaction_rankings.json](results/interaction_rankings.json))

- **`MF-001` (`combined_only_semantic_interference`):** `INT-001` [`0.9500`, `cache_consistency` -> `runtime_confirmed_failure`] `ProductStore.get_price <-> ProductStore.apply_bulk_adjustment` via `_price_cache <-> sql_table:products`; `INT-002` [`0.8600`, `db_write_write` -> `runtime_confirmed_failure`] `update_price <-> apply_bulk_adjustment`; `INT-003` [`0.6000`, `indirect_dependency` -> `inconclusive_hypothesis`] `__init__ <-> apply_bulk_adjustment`.
- **`MF-002` (`combined_only_semantic_interference`):** `INT-001` [`0.6800`, `shared_data_transformation` -> `runtime_confirmed_failure`] `OrdersService._fetch_page <-> OrdersService._attach_items` via `OrdersService.list_orders_page`.
- **`MF-003` (`combined_only_semantic_interference`):** `INT-001` [`0.7900`, `shared_data_transformation` -> `runtime_confirmed_failure`] `CatalogService._query_products <-> CatalogService._attach_recommendations` via `CatalogService.search_products` (with loop-nested SQL detection).
- **`MF-004` (`no_conflict_detected`):** **0** interactions retrieved statically (correctly keeps disjoint `users` vs `audit_log` separate).
- **`MF-005` (`branch_x_failure`):** `INT-001` [`0.6100`, `shared_db_resource` -> `runtime_rejected_hypothesis`] `available_qty <-> list_warehouses` (read-read overlap on `sql_table:stock`; CP1 runtime confirms single-branch `X` defect).
- **`MF-006` (`combination_requirement_failure_unattributed`):** `INT-001` [`0.6800`, `shared_data_transformation` -> `runtime_confirmed_failure`] `_compute_discount_amount <-> _add_tax` via `calculate_total`; `INT-002` [`0.5600`, `indirect_dependency` -> `inconclusive_hypothesis`] `_compute_discount_amount <-> _get_tax_rate_pct`.
- **Supplementary Fixtures (`SA-001`–`SA-006`, static only):** `SA-001` `db_read_write` (`0.8600`), `SA-002` `0` interactions (unconflated `_cache` attrs), `SA-003` `caller_callee` (`0.6800`), `SA-004` `caller_callee` (`0.6800`), `SA-005` `0` interactions with `3` unresolved diagnostics (`getattr` + dynamic SQL), `SA-006` `0` interactions.

### 4.3 Diff-Only Comparison & 4-Level Graph Ablation ([results/graph_ablation.json](results/graph_ablation.json))

*All configurations evaluated over the identical `(Branch X changed symbol, Branch Y changed symbol)` pair universe:*

| Ablation Level | Scope | Micro-Precision | Micro-Recall | Top-1 Hit | Top-3 Hit | Irrelevant Candidates | Mean Context (B) | Mean Runtime (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `diff_only` | All 12 fixtures | 0.4545 | 0.6250 | 0.5000 | 0.6250 | 6 | 7,034.92 | 171.511 |
| `diff_ast` | All 12 fixtures | 0.4545 | 0.6250 | 0.5000 | 0.6250 | 6 | 7,421.67 | 175.720 |
| `ast_calls_imports` | All 12 fixtures | 1.0000 | 0.6250 | 0.6250 | 0.6250 | 0 | 7,124.58 | 178.612 |
| **`full_graph`** | **All 12 fixtures** | **0.7273** | **1.0000** | **1.0000** | **1.0000** | **3** | **9,618.67** | **172.212** |
| `diff_only` | Supplementary 6 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 1 | 4,169.00 | 183.345 |
| `ast_calls_imports` | Supplementary 6 | 1.0000 | 0.6667 | 0.6667 | 0.6667 | 0 | 5,405.67 | 191.181 |
| **`full_graph`** | **Supplementary 6** | **1.0000** | **1.0000** | **1.0000** | **1.0000** | **0** | **6,529.83** | **178.355** |

*(Interpretation: Adding AST container grouping alone (`diff_ast`) gave zero retrieval gain when single classes dominate modified files; adding call/import/dataflow (`ast_calls_imports`) lifted precision to `1.0000` by removing same-class false positives (`MF-004`, `SA-005`) while catching cross-file calls (`SA-003`, `SA-004`) and dataflow pipelines (`MF-002`, `MF-003`, `MF-006`), at the cost of missing shared SQL/cache cases (`MF-001`, `MF-005`, `SA-001`); the full graph with SQL + cache resources achieved `1.0000` recall and `1.0000` top-1 across all 12 fixtures while reducing irrelevant candidates from `6` to `3` vs diff-only.)*

---

## 5. Verification, Reproducibility, Known Limitations & Verdicts

- **Automated Tests:** `.venv/bin/python -m pytest -q` -> **61 passed** (`0` failed, `0` skipped; `40` existing CP0/CP1 + `21` new CP2 tests across 9 modules).
- **Lint & Formatting:** `.venv/bin/python -m ruff check .` -> `All checks passed!`; `.venv/bin/python -m ruff format --check .` -> **70 files already formatted**.
- **Reproducibility (`results/reproducibility.json`):** `2` full repeated runs across all 6 CP1 scenarios matched identically (`deterministic_match = true`).
- **Known Limitations:** Static Python AST analysis does not resolve arbitrary runtime reflection, dynamic SQL tables (`SA-005`), complex inheritance/polymorphism, external library internals, ORMs, or cross-function object aliasing; SQLite DB context remains `unresolved_connection` unless literal `sqlite3.connect("file.db")` calls are present; `MF-001`–`MF-006` reference annotations are development-stage references rather than independent held-out suites; static interaction retrieval does not prove autonomous repair improvement without CP3+ trials; OpenAI Codex audit remains deferred; main-project Git commit and push remain deferred.
- **Engineering Checkpoint Verdict:** **`CP2 PASS`** (`40/40` gates `G01`–`G40` passed; see [verification.json](verification.json)).
- **Research Evaluation Verdict:** **`PROMISING`** (clear precision, top-1 ranking, and cross-file resource/call recall improvements over diff-only and partial-ablation baselines on all evaluated fixtures, pending independent CP5 held-out suites and CP3 autonomous repair trials).

**Stop Rule:** CP2 implementation and self-verification are complete. No CP3 modules were created; awaiting explicit developer authorization before starting CP3.
