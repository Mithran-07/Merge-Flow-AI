# MergeFlow-Bench

> **CP5 Status (`mergeflow-bench-v1.0.0`, Reduced-Scope 18-Task Controlled Benchmark):** Constructed **18 tasks across 18 distinct task families** (`dataset_sha256`: `9edcf5c55f6039d9c4df8297cbe7eb2d9568a57f76c41476f61f1c4fb36bb2ca`): **6** preserved development tasks (`MF-001`–`MF-006`), **3** calibration tasks (`MF-007`–`MF-009`), and **9** held-out tasks (`MF-010`–`MF-018`). Hardened Docker QA validated **17/18** tasks (`13` repair-eligible with `13/13` positive + `2/2` negative reference checks passing and `0` broker/host counter drift, `4` validated controls) and marked **`MF-018`** `UNSUPPORTED` (`genuine_git_textual_merge_conflict:app/config_calc.py`). See [`benchmarks/mergeflow_bench/README.md`](mergeflow_bench/README.md), [`../checkpoints/CP5/DATASET_CARD.md`](../checkpoints/CP5/DATASET_CARD.md), and [`../checkpoints/CP5/REPORT.md`](../checkpoints/CP5/REPORT.md). Historical CP1–CP4 artifacts remain preserved untouched.

## Implemented CP1 Controlled Integration Scenarios (`MF-001`–`MF-006`)

- `MF-001`: Product Price Cache and Bulk Price Updates (`read_queries`)
- `MF-002`: Pagination Ordering and Batched Detail Retrieval (`read_queries`)
- `MF-003`: Filtering and Recommendation Query Amplification (`read_queries`)
- `MF-004`: Clean Integration Control (`dml_queries`, negative control)
- `MF-005`: Single-Branch Regression Control (`read_queries`, single-branch failure control)
- `MF-006`: Equal-Cost Repair Control (`read_queries`, equal-cost repair control)

See [../checkpoints/CP1/PROTOCOL.md](../checkpoints/CP1/PROTOCOL.md) and [../checkpoints/CP1/REPORT.md](../checkpoints/CP1/REPORT.md) for the frozen CP1 protocol and experimental results, plus [../checkpoints/CP2/results/cp1_robustness.json](../checkpoints/CP2/results/cp1_robustness.json) for CP2's bounded research integrity self-review (candidate-order sensitivity & refinement-metadata ablations).

## CP2 Supplementary Unit/Component Static Fixtures (`SA-001`–`SA-006`)

*Unit/component test fixtures only (kept strictly external to analyzer inputs):*

- `SA-001`: Cross-file SQL read-write overlap (`warehouse_stock` in two modules)
- `SA-002`: Identical attribute names in unrelated classes (`AlphaService._cache` vs `BetaService._cache`, negative control)
- `SA-003`: Cross-file imported & aliased function call (`compute_surcharge as calc_fee`)
- `SA-004`: Direct cross-file caller-callee signature/contract change (`validate_order` -> `submit_order`)
- `SA-005`: Dynamic f-string table SQL + `getattr` dynamic dispatch (unresolved diagnostic test)
- `SA-006`: Deliberately unrelated separate-module changes (negative control)

See [../checkpoints/CP2/PROTOCOL.md](../checkpoints/CP2/PROTOCOL.md) and [../checkpoints/CP2/REPORT.md](../checkpoints/CP2/REPORT.md) for CP2's diff-only comparison and 4-level graph ablation results.

## CP5 MergeFlow-Bench Expansion (`MF-001`–`MF-018`, `mergeflow-bench-v1.0.0`)

Constructed an original, controlled synthetic 18-task integration suite (reduced scope vs nominal ~30 target, exceeding the 12-task practical minimum with zero near-duplicate family copies):

- **Development Split (`MF-001`–`MF-006`):** Preserved 4 repair + 2 control scenarios retained solely for refinement and editing-interface experiments.
- **Calibration Split (`MF-007`–`MF-009`):** `transaction_atomic_transfer`, `inventory_reservation_aggregate`, `dependency_contract_normalization` (used before held-out freeze to calibrate token limits, broker proxy wiring, and deadlines).
- **Held-Out Split (`MF-010`–`MF-018`):** 6 unseen repair tasks (`deduplication_uniqueness_constraint`, `read_modify_write_counter`, `aggregation_soft_delete_rollups`, `bulk_upsert_staging_pipeline`, `data_transformation_priority_ordering`, `status_transition_audit_guard`), 2 validated negative controls (`MF-016` clean integration, `MF-017` pre-existing defect), and 1 `UNSUPPORTED` textual-conflict control (`MF-018`, excluded from clean-merge repair campaigns).
- **Sanitized Materialized Dataset (`benchmarks/mergeflow_bench/`):** Excludes protected final specs, unseen final workloads, hidden budgets, and reference repairs (`protected_exclusion_all_clean: true`). Live 26-run `qwen2.5-coder:7b` campaign (`cp5-held-out-v1.0.0`) scored `2/2` on controls and `0/24` on held-out repairs (`NO_DEMONSTRATED_ADVANTAGE` across `S1`–`S4`).

## Evaluation Integrity Principles

- **Independent Requirements:** Correctness assertions and query budgets are defined independently of candidate repair generation and static analyzers.
- **No Scenario-ID or Outcome Leakage:** Static Change Intelligence receives only immutable Git commit references and source code—never scenario identifiers or benchmark outcomes.
- **Held-Out Separation:** Independent held-out evaluation tests and grading harnesses require **filesystem, process, and tool-access separation** from candidate agents (`CP3`/`CP4` mandatory hardening prerequisite before LLM code execution).
- **Explicit Applicability Semantics:** Four-revision evaluation (`B`, `X`, `Y`, `XY`) distinguishes **applicable (passed)**, **applicable (failed)**, **inapplicable**, and **missing** tests—never treating inapplicable or missing checks as passing.
- **Honest Reporting:** Failures, equal-cost efficiency losses (`MF-006`), permutation sensitivity (`cp1_robustness.json`), unresolved static dependencies (`SA-005`), and development-stage annotation bias limits are reported verbatim.
