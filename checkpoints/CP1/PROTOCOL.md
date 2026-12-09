# MergeFlow AI — CP1 Frozen Experimental Protocol

**Protocol Version:** `cp1-v1.0.0`  
**Protocol Manifest SHA-256:** `206c7e6299647f2cc9ba0d4c4f173d6c5dc085031cb71401f4fed23ade0465fd`  
**Machine-Readable Manifest:** [protocol.json](protocol.json) (mirrored at [benchmarks/protocols/cp1_protocol.json](../../benchmarks/protocols/cp1_protocol.json))  
**Status:** Frozen prior to measured policy comparison

---

## 1. Experimental Scope & Integrity Rules

1. **Two-branch scope:** Every scenario constructs real Git commits (`B`, `X`, `Y`, `XY`) inside a fresh disposable temporary repository using an explicitly designated synthetic author (`MergeFlow Synthetic Fixture <synthetic-fixture@mergeflow.invalid>`).
2. **No main-workspace mutation:** All synthetic Git and patch operations run in isolated temporary directories; main workspace mutation is blocked by `assert_disposable_fixture_path`.
3. **No oracle leakage:** Search policies receive `CandidateStaticMetadata` only (`candidate_id`, `scenario_id`, `starting_revision`, `strategy_family`, `operation_kind`, `hypothesis`, `modified_files`, `patch_hash`, `refines_candidate_id`, `related_candidate_ids`). Hidden expected outcomes, query costs, and held-out final checks are inaccessible during search.
4. **Equal execution engine:** All compared search policies use the exact same `CandidateEvaluator`, `PolicyEnvironment`, `BudgetTracker`, `evaluate_eligibility`, and `run_independent_final_evaluation` implementations.

---

## 2. SQLite Query Instrumentation Convention

- **Convention ID:** `sqlite3-trace-stmt-v1`
- **Mechanism:** `sqlite3.Connection.set_trace_callback` bound on fresh per-run `:memory:` SQLite connections.
- **Counted Operations:**
  - `read_queries`: `SELECT`, plus read-only `WITH` CTE statements (`reads`).
  - `dml_queries`: `SELECT`, `WITH`, `INSERT`/`REPLACE`, `UPDATE`, `DELETE` (`reads + writes`).
  - **Excluded from primary cost:** Transaction control (`BEGIN`, `COMMIT`, `END`, `ROLLBACK`, `SAVEPOINT`, `RELEASE`) and DDL/configuration (`CREATE`, `DROP`, `ALTER`, `PRAGMA`, `VACUUM`, `ANALYZE`).
- **Phase Isolation:** `setup` and `warmup` phases are isolated from the `measured` phase so schema creation, data seeding, and cache warmup never inflate `primary_cost`.
- **Known Measurement Boundaries & Limitations:**
  - Runtime constraint errors (`IntegrityError`) are traced prior to raising.
  - Prepare-time SQL syntax errors (`OperationalError`) are not traced by SQLite.
  - SQLite `SQLITE_TRACE_STMT` traces top-level statements, not nested trigger bodies; CP1 scenarios intentionally avoid SQL triggers.
  - Query counts are reproducible when workload, seeded data, runtime/SQLite configuration, initialization state, and instrumentation are controlled.

---

## 3. Six Controlled Benchmark Scenarios

| Scenario ID | Title | Primary Metric | Dev Query Budget | Final Query Budget | Candidate Pool Size | Control / Expected Classification |
|---|---|---|---:|---:|---:|---|
| `MF-001` | Product Price Cache and Bulk Price Updates | `read_queries` | `6` | `10` | `7` | Repair task (`combined_only_semantic_interference`) |
| `MF-002` | Pagination Ordering and Batched Detail Retrieval | `read_queries` | `4` | `4` | `6` | Repair task (`combined_only_semantic_interference`) |
| `MF-003` | Filtering and Recommendation Query Amplification | `read_queries` | `3` | `3` | `6` | Repair task (`combined_only_semantic_interference`) |
| `MF-004` | Clean Integration Control | `dml_queries` | `6` | `6` | `0` | Negative control (`no_conflict_detected` / `NO_REPAIR_REQUIRED`) |
| `MF-005` | Single-Branch Regression Control | `read_queries` | `4` | `4` | `0` | Control (`branch_x_failure` / `SINGLE_BRANCH_FAILURE`) |
| `MF-006` | Equal-Cost Repair Control | `read_queries` | `2` | `2` | `6` | Equal-cost control (`combination_requirement_failure_unattributed`) |

### Test Applicability Rules
- Every scenario specifies explicit `revision_required_tests` and `revision_inapplicable_tests` per revision role (`B`, `X`, `Y`, `XY`).
- Inapplicable tests are explicitly recorded as `inapplicable` (neither passed nor failed).
- Missing required tests invalidate evidence (`INVALID_OR_INCOMPLETE_EVIDENCE` / `INVALID_EVIDENCE`) and never pass.

---

## 4. Frozen Candidate Pools & Static Ordering

Candidates are presented to policies in canonical ID order (`C1`..`Cn`) with static relationship metadata (`strategy_family`, `operation_kind`, `refines_candidate_id`, `related_candidate_ids`). Full patch hashes and diffs are frozen in [protocol.json](protocol.json).

- **`MF-001` (`app/store.py`):** `C1` (`cache_full_flush`), `C2` (`cache_selective_invalidation`, partial 1st-ID bug), `C3` (`cache_ttl_only`), `C4` (`cache_removal`), `C5` (`cache_selective_invalidation`, `refines=MF-001-C2`), `C6` (`cache_versioning`), `C7` (`cache_partial_hardcode`, dev-only category).
- **`MF-002` (`app/orders.py`):** `C1` (`per_order_query`), `C2` (`batched_hydration`, drops zero-item orders), `C3` (`sql_join_rewrite`, `INNER JOIN`), `C4` (`two_pass_verify`), `C5` (`batched_hydration`, `refines=MF-002-C2`), `C6` (`sql_join_rewrite`, `refines=MF-002-C3`, bounded `LIMIT 9`).
- **`MF-003` (`app/catalog.py`):** `C1` (`loop_filter_fix`), `C2` (`batched_prefetch`, missing stock filter), `C3` (`drop_recs_shortcut`), `C4` (`loop_filter_fix`, `refines=MF-003-C1`), `C5` (`batched_prefetch`, `refines=MF-003-C2`), `C6` (`batched_prefetch`, `refines=MF-003-C2`, global `LIMIT 9`).
- **`MF-004` / `MF-005`:** Empty candidate pools (`0` candidates; repair not applicable).
- **`MF-006` (`app/checkout.py`):** `C1` (`formula_adjustment`), `C2` (`conditional_bypass`), `C3` (`post_discount_tax`), `C4` (`explicit_taxable_base`), `C5` (`combined_multiplier`), `C6` (`inline_pipeline`).

---

## 5. Frozen Experiment Budgets & Resource Accounting

- **Unit Cost Convention:** `1` unit per development correctness suite execution (`correctness_unit_cost = 1`); `1` unit per development workload execution (`workload_unit_cost = 1`). Early workload probes are never free.
- **Primary Budget (`standard_4c_8u`):** `max_candidates = 4`, `max_correctness_runs = 4`, `max_workload_runs = 4`, `max_total_units = 8`.
- **Sensitivity Sweep Budgets:**
  - `tight_3c_6u`: `3` candidates, `3` correctness runs, `3` workload runs, `6` total units.
  - `standard_4c_8u`: `4` candidates, `4` correctness runs, `4` workload runs, `8` total units.
  - `expanded_5c_10u`: `5` candidates, `5` correctness runs, `5` workload runs, `10` total units.

---

## 6. Search Policies Compared

1. **Baseline A (`baseline_a_ordinary_gate`):** Evaluates merged `XY` against dev checks and `dev_query_budget` without proposing repairs.
2. **Baseline B (`baseline_b_first_correct`):** Scans candidates in frozen order checking correctness (`1` unit each), runs workload (`1` unit) on the first functionally correct candidate, and stops (diagnostic baseline).
3. **Baseline C (`baseline_c_strong_sequential`):**
   - *Stage 1 (Correctness-first):* Scans unevaluated candidates in frozen order (`1` unit correctness each) until finding a functionally correct candidate $c^*$, then measures $c^*$'s workload (`1` unit). If $c^*$ satisfies the dev gate, stops and selects $c^*$.
   - *Stage 2 (Performance optimization):* Using **all remaining budget** (no arbitrary 50/50 split), revisits remaining candidates prioritizing explicit `optimize`/`refines` children of $c^*$, then unexplored strategy families, checking correctness (`1` unit) and, when correct, workload (`1` unit), stopping upon first eligible repair or budget exhaustion.
4. **Proposed Policy D (`policy_d_joint_feedback`):**
   - Evaluates both correctness and workload early (`2` units per candidate) within the shared budget.
   - Scores unevaluated candidates deterministically using observed dev evidence + static candidate graph:
     - Tier 4: `refines_candidate_id` points to a fast-but-incorrect candidate (`valid_workload` and `Q <= dev_query_budget`).
     - Tier 3: same `strategy_family` or `related_candidate_ids` to a fast-but-incorrect candidate (excluding known over-budget families).
     - Tier 2: `optimize` refinement of a correct-but-expensive candidate.
     - Tier 1: unexplored families not observed over budget or failing both.
     - Tier 0: remaining candidates in frozen initial order.
   - Stops immediately upon finding the first dev-eligible candidate or exhausting budget.

---

## 7. Acceptance Gate & Continuation Decision Rule

- **Joint Acceptance Rule (`evaluate_eligibility`):**
  `eligible = valid_execution AND required_correctness_checks_pass AND measured_query_cost <= frozen_query_budget AND protected_requirements_preserved`
- **Independent Final Evaluation:** Reconstructs `XY + selected_patch` in a fresh disposable snapshot, verifies `patch_hash` and `allowed_patch_paths`, and runs held-out `final_checks` and `final_workload` against `final_query_budget`. Policies cannot retry after receiving final results.
- **Frozen Continuation Rule (`evaluate_continuation_decision`):**
  - Requires `MF-004` (`no_conflict_detected`), `MF-005` (`branch_x_failure`), and `MF-006` (equal-cost feasible pool) controls to pass.
  - Requires fair matched comparison and valid final verification across all applicable repair tasks (`MF-001`, `MF-002`, `MF-003`, `MF-006`).
  - `CONTINUE` if Joint achieves `>= 2` verified success wins over Strong Sequential (or matches/exceeds success with `>= 2` charged-unit efficiency wins); `REVISE` on single/marginal win; `STOP_SPECIALIZED_SEARCH` if no advantage; `INCONCLUSIVE` if controls or fairness checks fail.
