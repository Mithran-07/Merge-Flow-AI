# MergeFlow AI: An Evidence-Driven Agentic Architecture for Semantic Integration and Performance-Aware Software Repair

**Document Type:** Consolidated Technical & Experimental Research Report (`v0.1.0-rc.3`)  
**Repository State:** `FINAL-CORRECTIONS` Local Release Candidate *(scientific `0/24` held-out & `2/2` dev results preserved verbatim from CP5; OpenAI Codex independent re-verification pending)*  
**Primary Execution Hardware:** Apple MacBook Air M4 (`macOS 27.0.1`, `arm64`, 16 GB unified memory), Docker Desktop `29.10.1`, Ollama `0.40.19` (`qwen2.5-coder:7b` and `qwen2.5:3b-instruct`)

---

## 1. Abstract

Textually clean Git merges frequently conceal semantic behavioral incompatibilities and cross-branch SQL/cache performance regressions that unit tests written independently on each branch fail to catch. **MergeFlow AI** investigates an evidence-driven architecture combining (i) immutable Git + Python AST + SQLite/cache Change-Impact Graph localization (`MergeFlow-Core`), (ii) bounded multi-role autonomous investigation and AST-guided repair (`BoundedAgentController`), (iii) host-owned container-isolated verification (`TrustedEvaluator` + `SQLiteResourceBroker`), and (iv) a controlled 18-task benchmark suite (`MergeFlow-Bench`) surfaced through an interactive full-stack engineering workbench (`MergeFlow Studio`). Across CP1–CP6 experiments, deterministic graph retrieval achieved `0.7273` micro-precision and `1.0000` recall/top-1 accuracy across 12 small fixtures (vs `0.4545` precision / `0.6250` recall for diff-only context), and controlled human-authored candidate pairs demonstrated `-16.16%` (`12→5` queries), `-45.15%` (`10→4`), and `-81.03%` (`21→2`) median latency/query reductions. In live autonomous runs using local `qwen2.5-coder:7b`, two Phase B development runs on `MF-001` produced `VERIFIED_FOR_SCOPE` repairs with valid verification receipts (`dev Q=5/6`, `final Q=10/10`), yet all **24** frozen held-out repair runs across 4 matched strategies (`S1`–`S4`) ended with **`0/24`** verified final repairs (`LIVE_REPAIR_FAILED`), yielding **`NO_DEMONSTRATED_ADVANTAGE`** for hypotheses `HYP-A`, `HYP-B`, and `HYP-C` at 7B local capacity.

## 2. Problem Statement

When Branch `X` adds an optimization or state caching layer and Branch `Y` adds a bulk write or transformation workflow, `git merge` often succeeds with zero textual conflicts (`merge_clean = True`). Yet the composed revision `XY` fails combined semantic requirements (stale caches, violated constraints) or exhibits non-additive performance amplification ($I(X, Y) > 0$). Conventional repair loops either optimize performance after fixing correctness blindly—missing tight resource budgets—or run untrusted model-generated patches alongside grading logic.

## 3. Motivation

A credible agentic integration system requires three safeguards:
1. Causal grounding across both branches (`B`, `X`, `Y`, `XY`) before proposing edits.
2. Joint visibility into correctness and database/cache workload cost during candidate search.
3. Strict filesystem, process, and IPC separation between untrusted candidate code and authoritative evaluators/counters.

## 4. Research Questions

- **RQ1 (`HYP-A`):** Does cross-branch Change-Impact Graph context improve autonomous integration repair over diff-only context?
- **RQ2 (`HYP-B`):** Does early joint correctness + SQLite resource feedback improve search relative to sequential repair-then-optimize?
- **RQ3 (`HYP-C` / `HYP-003`):** Does combined graph-guided joint search (`S4: graph-joint`) outperform matched generic coding-agent baselines (`S1: diff-sequential`) under equal budgets?
- **RQ4 (Engineering):** Can LLM-generated candidates be executed and metered deterministically with host-owned grading and tamper-evident receipts on local workstation hardware?

## 5. Relevant Prior Work & Source Provenance

Per [`docs/research/RESEARCH_INDEX.md`](research/RESEARCH_INDEX.md), eight external/preliminary synthesis documents (`RES-01`–`RES-08`, including prior `Gemini Deep Research`, `Claude` verification, `ChatGPT` exports, and the `MergeMind` blueprint) referenced in the initial CP0 prompt (`BRIEF-CP0`) were **unavailable** in the local workspace and have not been reconstructed from memory. `BRIEF-CP0` noted tentative `mini-swe-agent` and `PerfAgent` concepts, whose external licensing and empirical baselines could not be directly verified locally; consequently, MergeFlow AI implemented a pure Python stdlib modular monolith (`dependencies = []`) evaluated exclusively against its own matched internal baselines (`S1`–`S4`).

## 6. System Architecture

The workspace separates:
- **`MergeFlow-Core` (`src/mergeflow/`):** `repository/`, `evaluation/`, `intelligence/`, `execution/`, `agents/`, `verification/`, `performance/`, `bench/`, `evidence/`, `pilot/`. Pure Python `>= 3.11` stdlib.
- **`MergeFlow Studio` (`src/mergeflow/studio/`, `apps/studio-web/`):** Loopback FastAPI REST/SSE service + React 18 TypeScript SPA over SQLite WAL metadata persistence.

## 7. Deterministic Integration Methodology

`FourRevisionEvaluator` constructs fresh disposable Git snapshots for `B`, `X`, `Y`, and `XY` inside isolated temporary directories, tracking applicable (passed/failed), inapplicable (feature absent in that revision), and missing checks without equating missing/inapplicable tests with passing. SQLite statement execution is instrumented via host `sqlite3.Connection.set_trace_callback` across strict `setup` / `warmup` / `measured` / `verify` phases, computing contrast $I(X,Y) = Q(XY) - Q(X) - Q(Y) + Q(B)$ over comparable workloads.

## 8. Change Intelligence Methodology

`ChangeIntelligenceEngine` (`src/mergeflow/intelligence/`) inspects immutable Git tree diffs (`-z`, `-U0`, `git cat-file blob`) and parses Python modules purely with stdlib `ast.parse`—never executing analyzed code. Nodes (`REVISION`, `BRANCH_CHANGE`, `FILE`, `MODULE`, `SYMBOL`, `SQL_RESOURCE`, `SHARED_STATE`, `CACHE_RESOURCE`, `UNRESOLVED_RESOURCE`) and directed provenance edges form a `ChangeImpactGraph` scanned with cycle-safe BFS (`max_hops=4`) and ranked via frozen deterministic heuristic scorer `cp2-heuristic-rank-v1` (clamped `[0.0, 1.0]`, explicitly non-probabilistic). Static hypotheses start at `STATIC_SUSPECTED` and advance to `PROBE_SUPPORTED` / `PROBE_REJECTED` only after runtime diagnostic execution (`ADR-024`).

## 9. Agentic Repair Methodology

`BoundedAgentController` executes a deterministic 16-state machine across two **logical** prompt roles (**Investigator** and **Joint Reconciler** executed within one bounded controller loop, never inflated as independent multi-agent swarms) using 18 typed tools (`tools.py`), a `12,000`-character `ContextBudgetSpec`, mechanism-level `AttemptMemoryEntry` deduplication (`patch_hash` + `resulting_content_hash`), `parent_candidate_id` refinement lineage, `ast-guided-v1` immutable `SourceAnchor` symbol edits (`>=12`-char SHA-256 verification, no-op/overlap/syntax checks), and stagnation escalation (`temperature=0.2` after consecutive stagnant retries).

## 10. Execution & Evaluator Trust Boundaries

As formalized in [`checkpoints/CP4/THREAT_MODEL.md`](../checkpoints/CP4/THREAT_MODEL.md) and [`SECURITY_MODEL.md`](SECURITY_MODEL.md): candidate containers run `python@sha256:70328419...` with `--network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges:true --user=65534:65534 --cpus=1.0 --memory=256m --pids-limit=64`. All assertions, workloads, seeders, and `:memory:` SQLite databases stay on the host inside `TrustedEvaluator` and `SQLiteResourceBroker` (`BrokerProxyConnection` RPC over length-bounded stdio JSON-lines `cp4-exec-proto-v1`, `allow_host_fallback=False`).

## 11. Resource Measurement Methodology

Candidate database calls execute on host SQLite guarded by C-level `set_authorizer` (blocking `PRAGMA`, `ATTACH`, `ALTER`, `DROP`, off-phase DDL) and `set_progress_handler` deadlines. On `MF-001`, cache effectiveness requires both application cache hit reporting and `reads_delta == 0` externally.

## 12. Statistical Benchmarking Methodology

Controlled latency comparisons (`src/mergeflow/performance/`) require verified equivalent functional correctness first, discard `5` warmup pairs, execute `30` interleaved `AB`/`BA` repetitions (`seed=4204`) timed via host `time.perf_counter_ns()`, and compute `5000`-resample paired bootstrap confidence intervals (`median_paired_relative_change` distinct from `ratio_of_aggregate_medians`). Multi-strategy held-out campaigns (`bench/statistics.py`) compute exact two-sided McNemar tests, Holm-Bonferroni corrections, equal-weight 6-block factorial contrasts, and block-bootstrap intervals.

## 13. MergeFlow-Bench Construction

`mergeflow-bench-v1.0.0` (`dataset_sha256: 9edcf5c55f6039d9c4df8297cbe7eb2d9568a57f76c41476f61f1c4fb36bb2ca`) spans **18** synthetic Python + SQLite tasks across **18 unique families** (`zero_family_overlap: true`), validated under hardened Docker (`17 VALIDATED`, `13/13` positive + `2/2` negative reference checks, `0` counter drift, `1 UNSUPPORTED` `MF-018` textual conflict). See [`checkpoints/CP5/DATASET_CARD.md`](../checkpoints/CP5/DATASET_CARD.md).

## 14. Experimental Strategies

Matched `2×2` factorial arms sharing equal budgets (`max_candidates=4`, `max_model_calls=12`, `max_total_units=12`, `run_deadline_seconds=450.0`):
- `S1`: `diff-sequential` (Diff context, Stage-1 correctness before Stage-2 performance)
- `S2`: `diff-joint` (Diff context, immediate joint correctness + SQLite cost feedback)
- `S3`: `graph-sequential` (CP2 Change-Impact Graph context, Sequential feedback)
- `S4`: `graph-joint` (CP2 Change-Impact Graph context, Joint feedback)

## 15. Development, Calibration & Held-Out Separation

`MF-001`–`MF-006` (`6` dev), `MF-007`–`MF-009` (`3` calibration, where `CAL-FIX-1/2` and `CAL-PARAM-3` were frozen prior to held-out runs), and `MF-010`–`MF-018` (`6` held-out primary tasks + `2` controls + `1` unsupported conflict). Public exports exclude protected final specs (`protected_exclusion_all_clean: true`).

## 16. CP1 Results & Robustness Limitations

On the fixed 25-candidate pool (`MF-001`–`MF-003`, `MF-006`), fixed-order `Joint` verified **`4/4`** vs `Sequential` **`1/4`** (`checkpoints/CP1/REPORT.md`). However, CP2's self-review (`checkpoints/CP2/results/cp1_robustness.json`, `10` seeds `101..110`) proved: (a) randomizing candidate order narrowed outcomes to `24/40` (`0.600`) vs `23/40` (`0.575`) due to dev-passing held-out traps (`C7`/`C6`), and (b) stripping manual `refines_candidate_id` + `strategy_family` tags collapsed **both** to **`1/4`** (fixed order) and **`23/40` vs `23/40`** (randomized). The initial fixed-order CP1 gap therefore did not establish general live superiority.

## 17. CP2 Graph Ablation Results

Across all `12` fixtures (`MF-001`–`MF-006` + `SA-001`–`SA-006`, `checkpoints/CP2/results/graph_ablation.json`):

| Ablation | Precision | Recall | Top-1 Hit | Irrelevant Candidates | Mean Runtime (ms) |
|---|---:|---:|---:|---:|---:|
| `diff_only` | `0.4545` | `0.6250` | `0.5000` | 6 | `171.51` |
| `diff_ast` | `0.4545` | `0.6250` | `0.5000` | 6 | `175.72` |
| `ast_calls_imports` | `1.0000` | `0.6250` | `0.6250` | 0 | `178.61` |
| **`full_graph`** | **`0.7273`** | **`1.0000`** | **`1.0000`** | **3** | **`172.21`** |

Dynamic reflection/SQL (`SA-005`) emitted `3` unresolved diagnostics cleanly instead of false confidence.

## 18. CP3 Implementation Experiments

Under `qwen2.5:3b-instruct`, early raw unified-diff generation suffered malformed patches and `KeyError: 1` telemetry crashes before schema/prompt normalization produced valid tool-driven diagnostic execution (`checkpoints/CP3/live_activation/`, `checkpoints/CP3/repair_interface/`), while `MockModelProvider` verified deterministic state/budget enforcement across `S1`–`S4`. Across CP3→CP5, prompts, editing formats, models (`3B` → `7B`), and evaluation containers changed together, so improvements cannot be isolated strictly to parameter count.

## 19. CP4 Verification & Controlled Performance Experiments

- **Isolation & Parity (`cp4`):** `20/20` Docker probes, `8/8` IPC integrity tests, `11/11` broker checks, `6/6` CP1==CP4 query-count parity, `5/5` controlled receipts `RECEIPT_VALID`, `4/4` tamper tests rejected (`checkpoints/CP4/REPORT.md`).
- **Controlled Latency Benchmarks (`30/30` paired trials per scenario, Ollama idle, `checkpoints/CP4/results/statistical_analysis.json`):**

| Scenario (`Ref -> Cand`) | Query `Q` | Ref Median (ms) | Cand Median (ms) | Median Paired Rel. Change (95% CI) | Ratio of Medians |
|---|---:|---:|---:|---:|---:|
| `MF-001` (`C1` vs `C5`) | `12 -> 5` | `10.533` | `8.903` | **`-16.16%`** `[-17.82%, -13.76%]` | `0.8453` |
| `MF-002` (`C1` vs `C5`) | `10 -> 4` | `3.428` | `1.874` | **`-45.15%`** `[-46.04%, -43.12%]` | `0.5468` |
| `MF-003` (`C1` vs `C5`) | `21 -> 2` | `5.994` | `1.136` | **`-81.03%`** `[-81.55%, -80.58%]` | `0.1896` |

- **CP4 Live `qwen2.5-coder:7b` Runs:** Solved dev correctness (`3/3`) on `MF-001` (`2/2` runs) at `dev Q = 12 > 6` before duplicate escalation; `0/3` cleared dev eligibility (`G48 NOT APPLICABLE`).

## 20. CP5 Autonomous Development Results

Introducing `ast-guided-v1` + 12k progressive context yielded **2 verified original LLM repairs on `MF-001`**: `MF-001_graph-joint_231914a4` (`ast-guided-v1`, receipt `rcpt-MF-001_graph-joint_231914a4-XY_try1`) and `MF-001_graph-joint_50618226` (`structured_edits`, receipt `rcpt-MF-001_graph-joint_50618226-new_candidate`), both achieving `dev Q=5/6`, `final Q=10/10`, and `RECEIPT_VALID`. Both occurred on the familiar `MF-001` dev task (`0/4` verified on calibration `MF-007`–`MF-009`).

## 21. CP5 Held-Out Matched Results (`cp5-held-out-v1.0.0`)

Across `26/26` completed runs (`checkpoints/CP5/REPORT.md`, `8395.34s`, `60/320` units):

| Strategy | Completed | Verified Repairs | Dev Correctness | Applicable Edits | Mean Calls | Mean Wall (s) |
|---|---:|---:|---:|---:|---:|---:|
| `S1` (`diff-sequential`) | `6/6` | **0/6 (0.0%)** | 2 | `9/23 (39.13%)` | `4.83` | `394.44` |
| `S2` (`diff-joint`) | `6/6` | **0/6 (0.0%)** | 2 | `9/22 (40.91%)` | `4.67` | `299.10` |
| `S3` (`graph-sequential`) | `6/6` | **0/6 (0.0%)** | 1 | **`13/23 (56.52%)`** | `5.00` | `412.23` |
| `S4` (`graph-joint`) | `6/6` | **0/6 (0.0%)** | 0 | `7/15 (46.67%)` | **`3.33`** | **`261.03`** |
| Held-Out Controls (`MF-016`, `MF-017`) | `2/2` | `100%` accurate | N/A | N/A | 0 | `0.54` |

Additionally, Studio live integration (`CP6`, `MF-001_graph-joint_studio_558382d6`) executed end-to-end inside hardened Docker cleanly (`COMPLETED` job, `22/22` SSE/persisted events, `229.1s`, `3` calls, `2` candidates, `BUDGET_EXHAUSTED`, `verified_for_scope=false`).

## 22. Failure Analysis

Across the `24` held-out repair runs:
- Earliest/contributing causes (`checkpoints/CP5/results/failure_analysis.json`): `FUNCTIONAL_REPAIR_FAILURE` (14 earliest / 18 contributing), `INVALID_SOURCE_EDIT` (4 / 10), `PERFORMANCE_BUDGET_EXCEEDED` (3 / 5 on `MF-010`/`MF-013`), `DUPLICATE_PROPOSAL_EXHAUSTION` (8 contributing), and `PROVIDER_FAILURE` (`2` in `graph-joint`: `MF-011` 180s Ollama timeout, `MF-014` Ollama connection drop).
- `MF-010` solved dev correctness under both `diff-sequential` and `diff-joint` yet violated the `read_queries <= 3` performance constraint (`dev Q=4`).

## 23. Threats to Validity

- **Common Authorship:** All 18 synthetic scenarios were authored inside the same repository workspace as the solver (`RESEARCH_LIMITATIONS.md`).
- **7B Floor Effect:** At `0/6` across all four strategies (`N=6`), degenerate `McNemar p = None` and `[0, 0]` bootstrap CIs lack statistical power to confirm equivalence or separation.
- **Controlled Latency Scope:** CP4 `-16%` to `-81%` gains reflect human-authored reference pairs on small synthetic SQLite fixtures over local Docker IPC (`30` pairs), not autonomous agent discoveries or distributed workloads.

## 24. Limitations

Small `7.6B` local model reasoning ceiling, Python-only AST & SQLite broker scope, `MF-018` textual conflicts unsupported cleanly, single-machine thermal/Docker VM bounds, unsigned digest receipts, and pending independent OpenAI Codex audit. See [`RESEARCH_LIMITATIONS.md`](RESEARCH_LIMITATIONS.md).

## 25. Future Work

Post-audit next directions include cross-model comparison across larger reasoning/coding models (`32B+` or frontier endpoints under strict cost controls), independent blind benchmark authoring outside the development workspace, multi-file transactional AST refactoring, and keyed signing of verification receipts.

## 26. Conclusion

1. **`HYP-A` (`Graph vs Diff`):** **`NO_DEMONSTRATED_ADVANTAGE`** live held-out (`0/6` vs `0/6`), despite higher static localization accuracy (`0.7273 / 1.000`) and highest held-out applicability (`56.52%` in `S3`).
2. **`HYP-B` (`Joint vs Sequential`):** **`NO_DEMONSTRATED_ADVANTAGE`** live held-out (`0/6` vs `0/6`), despite CP1 fixed-pool wins (`4/4` vs `1/4`) that collapsed under metadata/order controls.
3. **`HYP-C` (`Combined S4 vs S1`):** **`NO_DEMONSTRATED_ADVANTAGE`** live held-out (`0/6` vs `0/6`, `absolute_rate_diff = 0.0`).
4. **Engineering Outcome:** Delivered a cohesive, reproducible, security-isolated, transparently instrumented local agentic integration platform verified across unit, integration, clean-install, and browser E2E suites.

## 27. References

- `BRIEF-CP0` (initial CP0 project synthesis); external `RES-01`–`RES-08` remain missing locally ([`docs/research/RESEARCH_INDEX.md`](research/RESEARCH_INDEX.md)).

## 28. Evidence Artifact Index

- `checkpoints/CP0/REPORT.md`, `verification.json`
- `checkpoints/CP1/REPORT.md`, `protocol.json`, `results/{policy_comparison,candidate_results,reproducibility}.json`
- `checkpoints/CP2/REPORT.md`, `results/{cp1_robustness,graph_ablation,intelligence_evaluation}.json`
- `checkpoints/CP3/REPORT.md`, `live_activation/REPORT.md`, `repair_interface/REPORT.md`
- `checkpoints/CP4/REPORT.md`, `THREAT_MODEL.md`, `results/{statistical_analysis,independent_grading,live_agent_results,receipt_verification}.json`
- `checkpoints/CP5/REPORT.md`, `DATASET_CARD.md`, `RESEARCH_LIMITATIONS.md`, `results/{campaign_status,statistical_analysis,failure_analysis}.json`
- `checkpoints/CP6/REPORT.md`, `verification.json`, `results/{e2e_tests,live_studio_demo,api_latency,db_query_metrics}.json`
- `checkpoints/CP7/REPORT.md`, `verification.json`, `results/`
