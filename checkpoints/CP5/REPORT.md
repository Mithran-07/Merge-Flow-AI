# MergeFlow AI — Checkpoint 5 (CP5) Engineering & Scientific Report

## 1. Executive Summary & Verdicts

CP5 implemented AST-guided immutable source-anchor editing, progressive context budgeting, mechanism-level repair memory with candidate lineage and workload resource feedback, the 18-task **MergeFlow-Bench (`mergeflow-bench-v1.0.0`)** benchmark with protected final evaluation exports, and a frozen resumable four-arm experimental campaign (`S1`–`S4`) executed through the mandatory CP4 hardened Docker + `TrustedEvaluator` + `SQLiteResourceBroker` stack.

### Separate CP5 Verdicts (§103–§105)

| Verdict Dimension | Assigned Verdict | Direct Basis |
| --- | --- | --- |
| **Engineering Checkpoint Verdict (§103)** | **`CP5 PASS`** | AST-guided editing, refined controller, 18-task validated dataset (17 `VALIDATED`, 1 `UNSUPPORTED`), protected exports, resumable campaign runner, 4 matched arms, paired/factorial statistics, verification receipts, and 11/11 reproducibility checks operate within declared reduced scope and passed all executed engineering gates. |
| **Autonomous Repair Verdict (§104)** | **`LIVE_REPAIR_FAILED`** | Live `qwen2.5-coder:7b` achieved **2** verified original repairs on development scenario `MF-001` (`RECEIPT_VALID`), but achieved **`0/4`** on unseen calibration (`MF-007`–`MF-009`) and **`0/24`** verified repairs across all four strategies on the frozen unseen held-out split (`MF-010`–`MF-015`). Under §104, dev-only successes do not qualify for `LIVE_REPAIR_VERIFIED`. |
| **Research Hypothesis `HYP-A` (§105)** | **`NO_DEMONSTRATED_ADVANTAGE`** | Graph-informed diagnosis (`S3`/`S4`) vs diff-only (`S1`/`S2`) over 6 held-out blocks: `0/6` vs `0/6` verified (`mean_graph_effect=0.0`, `mcnemar_exact.p_value=None`). While `graph-sequential` yielded the highest applicable edit rate (`13/23 = 56.52%`), final verified success was zero across all arms. |
| **Research Hypothesis `HYP-B` (§105)** | **`NO_DEMONSTRATED_ADVANTAGE`** | Joint resource-feedback timing (`S2`/`S4`) vs sequential (`S1`/`S3`) over 6 held-out blocks: `0/6` vs `0/6` verified (`mean_feedback_effect=0.0`, `mcnemar_exact.p_value=None`). Early workload feedback coincided with fewer model calls in `graph-joint` (`mean=3.33`) but did not produce verified held-out repairs. |
| **Research Hypothesis `HYP-C` (§105)** | **`NO_DEMONSTRATED_ADVANTAGE`** | Primary predeclared contrast `S4 (graph-joint)` vs `S1 (diff-sequential)` over 6 matched held-out blocks: `0` S4 wins, `0` S1 wins, `0` both ok, `6` both fail (`absolute_rate_diff=0.0`, `family_bootstrap_ci=[0.0, 0.0]`, `mean_interaction=0.0`). |

---

## 2. CP0–CP4 Baseline Preservation & Historical Failure Analysis

### 2.1 Recoverable Snapshot & Regression Baseline (`checkpoints/CP5/results/cp4_regression.json`)

- **Pre-CP5 Snapshot & Manifest:** Saved to `tmp/cp5_pre_snapshot` with SHA-256 inventory in `checkpoints/CP5/source_manifest.json` tracking **135** active files and **202** historical evidence files (`CP0`: 2, `CP1`: 9, `CP2`: 28, `CP3`: 112, `CP4`: 51).
- **Regression Run (Phase A):** `117 passed, 0 failed, 0 skipped` (`219.78s`), `ruff check` (`All checks passed!`), `ruff format --check` (`139 files already formatted`), Docker `29.6.1`, Ollama `0.40.13`, and CP4 controlled receipt `checkpoints/CP4/receipts/controlled/mf001_c5_receipt.json` verified `RECEIPT_VALID`.
- **Historical Preservation Verification (Step 6):** All **202** files across `checkpoints/CP0/`–`checkpoints/CP4/` preserved with **0 SHA-256 drift**.

### 2.2 Historical Live Failure Analysis (`checkpoints/CP5/results/historical_failure_analysis.json`)

Inspection of CP3 (`live_activation` + `repair_interface`) and CP4 live hardened runs (**0** prior verified original repairs) established five concrete bottlenecks targeted in CP5:
- `response_schema_failure` (9), `source_anchor_failure` (8), `patch_synthesis_failure` (8), `duplicate_proposal` (7), `budget_exhaustion` (5), `performance_repair_failure` (2), `insufficient_exploration` (2), `syntax_failure` (1), `functional_repair_failure` (1), `invalid_measurement` (1), `infrastructure_failure` (1), `unresolved_interaction` (1).
- Root causes: fragile verbatim `old_text` copying in `structured_edits` (causing `4/4` `missing_source_match` on CP4 `MF-003`), corrupt/headerless unified diffs under `qwen2.5:3b-instruct`, missing candidate parent lineage after `MF-001` `CAND-001` (`3/3` dev correctness at `Q=12 > 6`), greedy repeat duplicates (`CAND-002`/`CAND-003`), and redundant ~5.1k–7.0k input-token prompts.

---

## 3. CP5 Technical Architecture & Agent Refinements

### 3.1 AST-Guided Editing & Immutable Source Anchors
- **`src/mergeflow/execution/source_anchors.py` & `src/mergeflow/execution/ast_edits.py`:** Parses Python modules via stdlib `ast` into immutable content-addressed `SourceAnchor` records keyed by qualified symbol path (`anchor_id`, `path`, `symbol`, `kind`, `start_line`, `end_line`, `source_sha256`, `indent_level`). Supports both full 64-char SHA-256 and exact `>=12`-char unambiguous prefix verification (`cp5-prompts-v1.1.0`), rejecting missing anchors, stale hashes, ambiguous prefixes, `no_op_ast_edit` identical copies, overlapping line spans, syntax errors, and unauthorized paths before deterministically synthesizing unified diffs validated by `patch_validator.py`. Supported operations include `replace_function`, `replace_method`, `replace_class`, `replace_statement`, `insert_before_symbol`, and `insert_after_symbol`.
- **Legacy Compatibility Preserved:** `structured_edits.py` and `unified_diff` validation remain intact alongside `ast-guided-v1`.

### 3.2 Agent Refinement, Progressive Context, Memory & Search
- **`src/mergeflow/agents/context_manager.py`:** Enforces a strict `12000`-character prompt ceiling (`max_source_chars=4800`, `max_anchor_catalog_chars=1800`, `max_diff_chars=1800`, `max_graph_chars=1600`, `max_history_chars=1400`, `max_perf_chars=1200`), deterministic Stage-1 redaction, truncation metadata reporting, parent-aware symbol extraction, and callable-first anchor catalogs.
- **`src/mergeflow/agents/memory.py`, `diversity.py`, `provenance.py`, `repair_planner.py`, `performance_feedback.py`:** Tracks mechanism-level repair memory (`AttemptMemoryEntry`), canonical `patch_hash` and `resulting_content_hash` deduplication, candidate lineage (`parent_candidate_id`, `lineage_depth`), structured SQLite workload feedback (`read_queries` / `dml_queries`), and adaptive `BoundedRepairPlanner` transitions (targeted parent refinement when `dev_correctness` passes over query budget; escalation to `temperature=0.2` + shifted seed on stagnation=1 and fallback from stuck parent refinement on stagnation>=2 under `cp5-prompts-v1.2.0`).
- **Controller (`src/mergeflow/agents/controller.py`):** Routes candidate execution exclusively through hardened CP4 Docker containers, `TrustedEvaluator`, and `SQLiteResourceBroker` with short-circuit handling for clean controls (`NO_REPAIR_REQUIRED`), single-branch controls (`SINGLE_BRANCH_FAILURE`), pre-existing failures (`PREEXISTING_FAILURE`), and non-clean textual conflicts (`UNSUPPORTED_TEXTUAL_CONFLICT`).

---

## 4. Development Evaluation & Editing-Interface Comparison (`MF-001`–`MF-006`)

Under frozen development protocol (`checkpoints/CP5/development_protocol.json`, `qwen2.5-coder:7b` `dae161e27b0e...`, hardened Docker backend `python@sha256:70328419...`, `seed=42`, `wall_clock=360s`):

### 4.1 Phase B Development Progression

| Batch / Interface | Prompt / Format | Repair Runs | Verified (`RECEIPT_VALID`) | Applicable Proposals | Dev Correctness | Controls | Notable Observations |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `cp5_phase_b_v1.0.0` | `cp5-prompts-v1.0.0` / `ast-guided-v1` | 4 | **1/4 (`MF-001`)** | 4/9 (`44.44%`) | 1 (`MF-001`) | 2/2 | **`MF-001_graph-joint_231914a4` verified** (`dev Q=5/6`, `final Q=10/10`, receipt `rcpt-MF-001_graph-joint_231914a4-XY_try1`); `MF-002` hit 2x `expected_source_sha256_mismatch`; `MF-003` hit 120s timeout (~17k prompt). |
| `cp5_phase_b_v1.1.0` | `cp5-prompts-v1.1.0` / `ast-guided-v1` | 4 | 0/4 | 2/15 (`13.33%`) | 1 (`MF-001`) | 2/2 | Eliminated 120s timeout and SHA mismatches (0 anchor mismatches); `MF-001` passed dev correctness (`3/3` at `Q>6`) then looped `no_op_ast_edit` x3; `MF-002` & `MF-006` looped `no_op_ast_edit`. |
| `cp5_phase_b_structured` | `cp3-prompts-v2.0.0` / `structured_edits` | 2 (`MF-001`, `MF-003`) | **1/2 (`MF-001`)** | 1/5 (`20.00%`) | 1 (`MF-001`) | — | **`MF-001_graph-joint_50618226` verified** (`dev Q=5/6`, `final Q=10/10`, receipt `rcpt-MF-001_graph-joint_50618226-new_candidate`); `MF-003` failed `4/4` with `missing_source_match:app/catalog.py`. |

- **Development Readiness Decision (`checkpoints/CP5/results/agent_refinement.json`):** **`PROCEED_PRIMARY_BLOCK`** (**2** original LLM repairs on `MF-001` achieved `VERIFIED_FOR_SCOPE` with `RECEIPT_VALID` receipts).
- **Pre-Freeze Stagnation Update (`cp5-prompts-v1.2.0`):** Added explicit anti-`no_op_ast_edit` prompt instruction, `consecutive_stagnation` tracking, temperature/seed stagnation escape (`0.2`), and fallback from stuck refinement before freezing calibration/held-out protocols. Historical Phase B artifacts remain untouched.

---

## 5. MergeFlow-Bench Construction, Splits & Validation

- **Dataset Identity:** `mergeflow-bench` / `mergeflow-bench-v1.0.0` (`dataset_sha256`: `9edcf5c55f6039d9c4df8297cbe7eb2d9568a57f76c41476f61f1c4fb36bb2ca`).
- **Task Count & Splits (`checkpoints/CP5/results/split_validation.json`):** **18** total tasks across **18** unique families (`zero_family_overlap: true`):
  - **Development (`6`):** `MF-001`–`MF-006` (4 repair, 2 controls).
  - **Calibration (`3`):** `MF-007`–`MF-009` (3 unseen repair families).
  - **Held-Out (`9`):** `MF-010`–`MF-015` (6 unseen repair families), `MF-016`–`MF-017` (2 negative controls), `MF-018` (1 `UNSUPPORTED` textual-conflict boundary control).
- **Hardened Docker QA (`checkpoints/CP5/results/dataset_validation.json`):** `17 VALIDATED`, `0 CONDITIONALLY_VALIDATED`, `0 REJECTED`, `1 UNSUPPORTED` (`MF-018`). All `13` repair-eligible tasks passed reference positive patches (`pos_ok=True`) and rejected `2/2` negative patches; all `17` validated tasks had `broker_q == host_q` (`zero_counter_drift_all: true`) and clean protected exclusions (`protected_exclusion_all_clean: true`). See [DATASET_CARD.md](DATASET_CARD.md) for the full 18-task registry.

---

## 6. Calibration Phase & Pre-Freeze Fixes (`MF-007`–`MF-009`)

Frozen calibration protocol `cp5-calibration-v1.0.0` (`sha256`: `715200bdc06046fab83af4d8fae534a7e9c27291f95b853697b4462f897e640f`) executed 4 sequential runs prior to freezing the held-out protocol:

| Run ID | Task | Strategy | Outcome | Term Reason | Applicable | Dev Corr | Verified | Calls | Units | Wall (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: | ---: | ---: |
| `cal_01_MF-007_diff-sequential` | `MF-007` | `diff-sequential` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | 4/4 | True | False | 5 | 6 | 181.861 |
| `cal_02_MF-007_graph-joint` | `MF-007` | `graph-joint` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 1/1 | False | False | 5 | 2 | 433.623 |
| `cal_03_MF-008_graph-joint` | `MF-008` | `graph-joint` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 1/3 | False | False | 4 | 2 | 238.410 |
| `cal_04_MF-009_graph-joint` | `MF-009` | `graph-joint` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | 1/4 | True | False | 5 | 2 | 270.448 |

**Calibration Summary:** `verified=0/4`, `dev_correctness=2/4`, `applicable_edit_rate=7/12 (58.33%)`, mean wall-clock `281.09s` (max `433.62s`, total `1124.34s`). Three strictly generic pre-freeze fixes were applied uniformly before freezing `cp5-held-out-v1.0.0`:
1. **`CAL-FIX-1`:** Implemented `BrokerProxyConnection.__enter__` / `__exit__` in `src/mergeflow/execution/candidate_worker.py` so `with broker_conn:` ledger calls execute cleanly inside Docker containers.
2. **`CAL-FIX-2`:** Propagated protocol `max_output_tokens=1800` through `src/mergeflow/agents/strategies.py` and `src/mergeflow/bench/runner.py` (fixing hardcoded 1200 truncation).
3. **`CAL-PARAM-3`:** Set held-out `run_deadline_seconds=450.0` (from `420.0`) within `campaign_deadline_seconds=14400.0` and `max_cumulative_charged_units=320`.

---

## 7. Frozen Held-Out Experimental Campaign (`cp5-held-out-v1.0.0`)

### 7.1 Frozen Protocol & Campaign Execution
- **Protocol ID / SHA-256:** `cp5-held-out-v1.0.0` / `c9f1de52dca8e36fab0b538f9c524d6dff39a2c9f677adcdd8a19e30101dbf21`.
- **Arms:** `S1 (diff-sequential)`, `S2 (diff-joint)`, `S3 (graph-sequential)`, `S4 (graph-joint)` sharing identical `qwen2.5-coder:7b`, `ast-guided-v1`, `cp5-prompts-v1.2.0`, 18 tool definitions, `12k` context budget (`num_ctx=12288`), `candidate_budget=4`, `model_call_budget=12`, `total_charged_unit_budget=12`, `request_timeout_seconds=180.0`, `run_deadline_seconds=450.0`, and `query_budget_only` final acceptance.
- **Schedule & Completion (`checkpoints/CP5/results/campaign_status.json`):** `26/26` scheduled runs completed (`24` repair runs across `6` complete matched blocks + `2` controls; `MF-018` excluded `UNSUPPORTED`). Cumulative wall-clock: **`8395.341s`**, cumulative charged units: **`60` / `320`**, `infra_blocked_runs=0`, `protocol_invalid_runs=0`. Runs `16`–`20` and `21`–`26` were resumed via `__retry1` after host sleep stopped Docker, preserving original attempt records untouched; a trailing `mergeflow bench resume` executed `0` additional runs.

### 7.2 Strategy Summary (`checkpoints/CP5/results/strategy_results.json` & `resource_efficiency.json`)

| Strategy | Factor (Context, Feedback) | Completed | Verified (`S/N`) | Dev Corr | Dev Joint | Applicable Edits | Charged Units | Model Calls | Mean Wall (s) | Mean Tokens (In / Out) |
| --- | --- | ---: | --- | ---: | ---: | --- | ---: | ---: | ---: | --- |
| `diff-sequential` (`S1`) | Diff, Sequential | 6/6 | **0/6 (0.0%)** | 2 | 0 | 9/23 (`39.13%`) | 12 (`2.00`) | 29 (`4.83`) | 394.44 | 18157.7 / 2542.5 |
| `diff-joint` (`S2`) | Diff, Joint | 6/6 | **0/6 (0.0%)** | 2 | 0 | 9/22 (`40.91%`) | 18 (`3.00`) | 28 (`4.67`) | 299.10 | 18028.7 / 2475.5 |
| `graph-sequential` (`S3`) | Graph, Sequential | 6/6 | **0/6 (0.0%)** | 1 | 0 | **13/23 (`56.52%`)** | 16 (`2.67`) | 30 (`5.00`) | 412.23 | 21862.8 / 3448.8 |
| `graph-joint` (`S4`) | Graph, Joint | 6/6 | **0/6 (0.0%)** | 0 | 0 | 7/15 (`46.67%`) | 14 (`2.33`) | 20 (`3.33`) | **261.03** | **17468.8 / 2356.2** |
| **Controls** (`MF-016`, `MF-017`) | Graph, Joint | **2/2** | N/A | N/A | N/A | 0/0 | 0 | 0 | 0.536 | 0 / 0 |

### 7.3 Per-Run Held-Out Outcomes (`checkpoints/CP5/results/summary.csv`)

| Run ID | Block | Task | Strategy | Outcome | Term Reason | Applicable | Dev Corr | Calls / Units | Wall (s) | Earliest Failure |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| `MF-010_diff-sequential_c9f1de52` | 4 | `MF-010` | `S1` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 2/4 | **True** | 5 / 4 | 496.541 | `PERFORMANCE_BUDGET_EXCEEDED` |
| `MF-010_diff-joint_c9f1de52` | 4 | `MF-010` | `S2` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | 2/4 | **True** | 5 / 4 | 293.759 | `PERFORMANCE_BUDGET_EXCEEDED` |
| `MF-010_graph-sequential_c9f1de52` | 4 | `MF-010` | `S3` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | 3/4 | False | 5 / 3 | 305.098 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-010_graph-joint_c9f1de52` | 4 | `MF-010` | `S4` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 1/4 | False | 5 / 2 | 311.800 | `PATCH_VALIDATION_FAILURE` |
| `MF-011_diff-sequential_c9f1de52` | 2 | `MF-011` | `S1` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 0/4 | False | 5 / 0 | 487.258 | `INVALID_SOURCE_EDIT` |
| `MF-011_diff-joint_c9f1de52` | 2 | `MF-011` | `S2` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 0/4 | False | 5 / 0 | 497.651 | `INVALID_SOURCE_EDIT` |
| `MF-011_graph-sequential_c9f1de52` | 2 | `MF-011` | `S3` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 0/3 | False | 4 / 0 | 494.315 | `INVALID_SOURCE_EDIT` |
| `MF-011_graph-joint_c9f1de52` | 2 | `MF-011` | `S4` | `INFRASTRUCTURE_ERROR` | `provider_unavailable` | 0/0 | False | 0 / 0 | 181.806 | `PROVIDER_FAILURE` |
| `MF-012_diff-sequential_c9f1de52` | 5 | `MF-012` | `S1` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 1/4 | False | 5 / 1 | 192.265 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-012_diff-joint_c9f1de52` | 5 | `MF-012` | `S2` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 1/3 | False | 4 / 2 | 169.817 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-012_graph-sequential_c9f1de52` | 5 | `MF-012` | `S3` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | 3/4 | **True** | 5 / 6 | 299.720 | `PERFORMANCE_BUDGET_EXCEEDED` |
| `MF-012_graph-joint_c9f1de52` | 5 | `MF-012` | `S4` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 1/3 | False | 4 / 2 | 202.891 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-013_diff-sequential_c9f1de52` | 1 | `MF-013` | `S1` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 2/4 | **True** | 5 / 3 | 459.325 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-013_diff-joint_c9f1de52` | 1 | `MF-013` | `S2` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 3/4 | **True** | 5 / 6 | 471.286 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-013_graph-sequential_c9f1de52` | 1 | `MF-013` | `S3` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 3/4 | False | 5 / 3 | 524.562 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-013_graph-joint_c9f1de52` | 1 | `MF-013` | `S4` | `BUDGET_EXHAUSTED` | `wall_clock_deadline` | 3/4 | False | 5 / 6 | 547.855 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-014_diff-sequential_c9f1de52` | 3 | `MF-014` | `S1` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 1/3 | False | 4 / 1 | 335.699 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-014_diff-joint_c9f1de52` | 3 | `MF-014` | `S2` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 1/3 | False | 4 / 2 | 179.936 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-014_graph-sequential_c9f1de52` | 3 | `MF-014` | `S3` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | 1/4 | False | 6 / 1 | 411.732 | `INVALID_SOURCE_EDIT` |
| `MF-014_graph-joint_c9f1de52` | 3 | `MF-014` | `S4` | `INFRASTRUCTURE_ERROR` | `provider_unavailable` | 0/0 | False | 1 / 0 | 64.556 | `PROVIDER_FAILURE` |
| `MF-015_diff-sequential_c9f1de52` | 0 | `MF-015` | `S1` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | 3/4 | False | 5 / 3 | 395.582 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-015_diff-joint_c9f1de52` | 0 | `MF-015` | `S2` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 2/4 | False | 5 / 4 | 182.153 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-015_graph-sequential_c9f1de52` | 0 | `MF-015` | `S3` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | 3/4 | False | 5 / 3 | 437.935 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-015_graph-joint_c9f1de52` | 0 | `MF-015` | `S4` | `NO_FEASIBLE_CANDIDATE_FOUND` | `repeated_duplicate_proposals` | 2/4 | False | 5 / 4 | 257.280 | `FUNCTIONAL_REPAIR_FAILURE` |
| `MF-016_graph-joint_c9f1de52__retry1` | 6 | `MF-016` | Control | `NO_REPAIR_REQUIRED` (`COMPLETED`) | `no_repair_required` | 0/0 | False | 0 / 0 | 0.544 | None (`dev Q=2`) |
| `MF-017_graph-joint_c9f1de52__retry1` | 7 | `MF-017` | Control | `PREEXISTING_FAILURE` (`COMPLETED`) | `preexisting_failure` | 0/0 | False | 0 / 0 | 0.528 | None (`dev Q=1`) |

---

## 8. Statistical Analysis, Failure Taxonomy & Receipts

- **Paired & Factorial Effects (`statistical_analysis.json`, `paired_comparisons.json`, `factorial_analysis.json`):**
  - Primary `S4 vs S1`: `matched_pairs=6`, `a_wins=0`, `b_wins=0`, `both_succeed=0`, `both_fail=6`, `absolute_rate_diff=0.0`, `mcnemar_exact.p_value=None` (`undefined_zero_discordant=True`), `family_bootstrap_ci=[0.0, 0.0]` (`resamples=2000`, `seed=202605`, `small_sample_caution=True`).
  - Secondary `S3 vs S1` and `S4 vs S3`: identical `0/6` ties, `holm_adjusted_p_value=None`.
  - Complete 6-block factorial contrasts: `mean_graph_effect=0.0`, `mean_feedback_effect=0.0`, `mean_interaction=0.0`.
  - Conditional efficiency (`S1 vs S4`): `pair_count=0` (with explicit `selection_bias_disclosure`).
- **Failure Taxonomy (`failure_analysis.json`, 24 unsuccessful repair runs):**
  - **Earliest Failures:** `FUNCTIONAL_REPAIR_FAILURE=14`, `INVALID_SOURCE_EDIT=4`, `PERFORMANCE_BUDGET_EXCEEDED=3`, `PROVIDER_FAILURE=2`, `PATCH_VALIDATION_FAILURE=1`.
  - **All Contributing Factors:** `FUNCTIONAL_REPAIR_FAILURE=18`, `BUDGET_EXHAUSTED=14`, `PATCH_VALIDATION_FAILURE=13`, `INVALID_SOURCE_EDIT=10`, `DUPLICATE_PROPOSAL_EXHAUSTION=8`, `PERFORMANCE_BUDGET_EXCEEDED=5`, `PROVIDER_FAILURE=2`.
  - **Representative Trajectories:** Correct-but-expensive (`MF-013_diff-sequential_c9f1de52`), invalid edit/anchor (`MF-015_graph-sequential_c9f1de52`), repeated duplicate (`MF-015_diff-joint_c9f1de52`), clean control (`MF-016_graph-joint_c9f1de52__retry1`), graph-assisted (`MF-015_graph-joint_c9f1de52`), diff-only (`MF-015_diff-sequential_c9f1de52`).
- **Verification Receipts (`receipt_verification.json`, `checkpoints/CP5/receipts/INDEX.json`):**
  - Held-out campaign: `0/0` receipts emitted (since `0/24` held-out runs reached `VERIFIED_FOR_SCOPE`).
  - Phase B development: `2/2` receipts (`rcpt-MF-001_graph-joint_231914a4-XY_try1`, `rcpt-MF-001_graph-joint_50618226-new_candidate`) independently verified `RECEIPT_VALID`.

---

## 9. Reproducibility & Verification Summary

- **Reproducibility Suite (`checkpoints/CP5/results/reproducibility.json`):** `11/11` deterministic checks passed (`match=True`) across 2x independent runs excluding volatile timestamps/temp paths/durations: `source_anchor_identity`, `ast_transformation`, `candidate_content_hash`, `task_export`, `dataset_manifest`, `git_fixture_initialization`, `correctness_results`, `authoritative_resource_counts`, `campaign_scheduling`, `statistical_calculations`, and `receipt_verification`.
- **Automated Tests & Code Quality:** Final full suite passed **`170 passed, 0 failed, 0 skipped` in `308.75s` (`0:05:08`)** (`pytest -q`), with `ruff check .` (`All checks passed!`) and `ruff format --check .` (`173 files already formatted`). Zero new runtime dependencies added (`dependencies = []`).
- **Final Verification Matrix:** CLI integration checks (`10/10` exit code `0`), frozen protocol SHA-256 checks (`4/4` `verify_protocol_hash == True`), `0` personal path leaks, `0` SHA-256 drift across all `202` CP0–CP4 files, `0` leftover `mergeflow` Docker containers, unborn Git `HEAD`, and all `75/75` acceptance gates `G01`–`G75` (`75 PASS`, `0 FAIL`) are recorded in [`verification.json`](verification.json).
- **Boundary Confirmations:** Zero CP6 implementation started; no main-project Git commit, push, or global config change performed; OpenAI Codex independent audit remains deferred.
