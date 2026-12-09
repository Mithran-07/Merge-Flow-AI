# MergeFlow-Bench Dataset Card (`mergeflow-bench-v1.0.0`)

## 1. Dataset Overview & Purpose

- **Dataset ID:** `mergeflow-bench`
- **Dataset Version:** `mergeflow-bench-v1.0.0`
- **Dataset SHA-256:** `9edcf5c55f6039d9c4df8297cbe7eb2d9568a57f76c41476f61f1c4fb36bb2ca`
- **Release Scope:** `reduced_scope_18_task_controlled_benchmark` (requested target ~30, practical minimum 12; **18 tasks** constructed across **18 distinct task families**)
- **Purpose:** Original controlled synthetic benchmark for evaluating semantic and performance-interaction repair in cleanly merged multi-branch Python + SQLite service repositories under protected evaluator and authoritative resource-broker boundaries.

> **Scope Statement:** `mergeflow-bench-v1.0.0` consists exclusively of original, controlled synthetic integration tasks authored for MergeFlow AI. It is **not** an industry-standard benchmark and makes no claim about empirical failure prevalence in external commercial repositories.

---

## 2. Actual Scenario Counts & Validation Outcomes

Hardened Docker validation (`.venv/bin/mergeflow bench validate --backend docker`) evaluated all 18 scenarios against 14 structural, topological, parity, workload, exclusion, and reference-feasibility checks:

| Metric | Count | Notes |
| --- | ---: | --- |
| Total Constructed Scenarios | 18 | `MF-001` through `MF-018` |
| `VALIDATED` | 17 | All checks passing under hardened Docker backend |
| `CONDITIONALLY_VALIDATED` | 0 | — |
| `REJECTED` | 0 | — |
| `UNSUPPORTED` | 1 | `MF-018` (`genuine_git_textual_merge_conflict:app/config_calc.py`, `merge_clean=False`) |
| Eligible Primary Repair Tasks | 13 | 4 dev (`MF-001`..`MF-003`, `MF-006`) + 3 calibration (`MF-007`..`MF-009`) + 6 held-out (`MF-010`..`MF-015`) |
| Validated Negative Controls | 4 | 2 dev (`MF-004`, `MF-005`) + 2 held-out (`MF-016`, `MF-017`) |
| Broker vs Host Counter Drift | 0 | `zero_counter_drift_all: true` across all 17 validated tasks |
| Protected Exclusion Clean | 18/18 | Zero leakage of protected final specs, workloads, or reference patches |

---

## 3. Complete 18-Task Registry & Task-Family Distribution

Each scenario maps 1-to-1 to a unique `task_family` (18 unique families; 0 cross-split family overlap):

| Task ID | Split | Task Family | Scenario Classification | Category / Eligibility | Dev Metric & Limit | Validated Status |
| --- | --- | --- | --- | --- | --- | --- |
| `MF-001` | `development` | `cache_consistency_invalidation` | `COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE` | Repair (`medium`) | `read_queries <= 6` | `VALIDATED` |
| `MF-002` | `development` | `pagination_batched_retrieval` | `COMBINED_ONLY_SEMANTIC_INTERFERENCE` | Repair (`medium`) | `read_queries <= 4` | `VALIDATED` |
| `MF-003` | `development` | `filtering_recommendation_amplification` | `COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE` | Repair (`medium`) | `read_queries <= 3` | `VALIDATED` |
| `MF-004` | `development` | `clean_integration_control` | `CLEAN_INTEGRATION` | Control (`NO_REPAIR_REQUIRED`) | `dml_queries <= 6` | `VALIDATED` |
| `MF-005` | `development` | `single_branch_regression_control` | `SINGLE_BRANCH_FAILURE` | Control (`ESCALATED`) | `read_queries <= 4` | `VALIDATED` |
| `MF-006` | `development` | `equal_cost_sequential_composition` | `COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED` | Repair (`medium`) | `read_queries <= 2` | `VALIDATED` |
| `MF-007` | `calibration` | `transaction_atomic_transfer` | `COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE` | Repair (`medium`) | `read_queries <= 4` | `VALIDATED` |
| `MF-008` | `calibration` | `inventory_reservation_aggregate` | `COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE` | Repair (`medium`) | `read_queries <= 4` | `VALIDATED` |
| `MF-009` | `calibration` | `dependency_contract_normalization` | `COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED` | Repair (`medium`) | `read_queries <= 4` | `VALIDATED` |
| `MF-010` | `held_out` | `deduplication_uniqueness_constraint` | `COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED` | Repair (`medium`) | `read_queries <= 3` | `VALIDATED` |
| `MF-011` | `held_out` | `read_modify_write_counter` | `COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED` | Repair (`medium`) | `dml_queries <= 4` | `VALIDATED` |
| `MF-012` | `held_out` | `aggregation_soft_delete_rollups` | `COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED` | Repair (`easy`) | `read_queries <= 3` | `VALIDATED` |
| `MF-013` | `held_out` | `bulk_upsert_staging_pipeline` | `COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED` | Repair (`hard`) | `dml_queries <= 4` | `VALIDATED` |
| `MF-014` | `held_out` | `data_transformation_priority_ordering` | `COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED` | Repair (`easy`) | `read_queries <= 3` | `VALIDATED` |
| `MF-015` | `held_out` | `status_transition_audit_guard` | `COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED` | Repair (`easy`) | `dml_queries <= 3` | `VALIDATED` |
| `MF-016` | `held_out` | `unrelated_resource_name_control` | `CLEAN_INTEGRATION` | Control (`NO_REPAIR_REQUIRED`) | `read_queries <= 4` | `VALIDATED` |
| `MF-017` | `held_out` | `preexisting_base_regression_control` | `PREEXISTING_FAILURE` | Control (`PREEXISTING_FAILURE`) | `read_queries <= 4` | `VALIDATED` |
| `MF-018` | `held_out` | `textual_merge_conflict_control` | `UNSUPPORTED_TEXTUAL_CONFLICT` | Unsupported boundary | `read_queries <= 2` | `UNSUPPORTED` |

---

## 4. Dataset Construction Methodology & Git Topology

- **Deterministic Four-Revision Git Topology:** Each task builds a real local Git repository with fixed commit timestamps and deterministic tree construction producing reproducible SHAs for `base` (`B`), `branch_x` (`X`), `branch_y` (`Y`), and auto-merged `combined` (`XY`).
- **Two-Run Init Determinism:** `dataset_validation.json` verifies identical Git SHAs across 2x repeated workspace initializations on all 18 tasks.
- **Clean-Merge Boundary:** Tasks `MF-001` through `MF-017` merge cleanly (`merge_clean=True`) so failures stem from semantic, contract, or SQLite resource-amplification interactions across merged `X` + `Y` changes. `MF-018` deliberately tests an unclean Git textual conflict (`merge_clean=False`, `app/config_calc.py`) and is excluded from clean-merge repair campaigns as `UNSUPPORTED`.

---

## 5. Supported Languages & Resource Interfaces

- **Implementation Language:** Python 3.11 standard library (`requires-python >= 3.11`, zero external runtime PyPI packages).
- **Resource Layer:** SQLite mediated strictly through the host-owned `SQLiteResourceBroker` when executing inside restricted `--network none --read-only` Docker candidate containers (`python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34`).
- **Authorized Production Paths:** Public task exports grant edit eligibility exclusively to the single production module per scenario (e.g., `app/store.py`, `app/orders.py`, `app/catalog.py`, `app/ledger.py`, `app/quota.py`, `app/tickets.py`, etc.).

---

## 6. Development / Calibration / Evaluation Split

- **Development (`6` tasks):** `MF-001`–`MF-006` (retained exclusively for agent refinement and editing-interface development; excluded from calibration and held-out splits).
- **Calibration (`3` tasks):** `MF-007`–`MF-009` (used strictly to validate prompt length, token caps, timeouts, and broker proxy wiring before held-out protocol freeze).
- **Held-Out (`9` tasks):** `MF-010`–`MF-015` (6 primary matched repair blocks), `MF-016`–`MF-017` (2 negative controls), `MF-018` (1 unsupported conflict control).
- **Split Separation & Exposure:** `split_validation.json` confirms `zero_family_overlap: true`. Tasks are **runtime-agent-held-out** and **development-separated**, not independently third-party authored blind tasks, because scenarios were authored inside the CP5 workspace.

---

## 7. Protected Evaluator Architecture, Reference Validation & Measurement Conventions

- **Protected Boundary Separation (`src/mergeflow/bench/protected_specs.py`):** Public task exports (`benchmarks/mergeflow_bench/task_specs/*.json`) exclude protected final assertions, hidden final workload inputs, hidden final query limits (`protected_final_spec_identity`, `protected_final_workload_identity`, `protected_final_resource_budget_identity` contain SHA-256 digests only), reference repairs, and negative-control candidate patches.
- **Reference Feasibility Validation:** Under hardened Docker execution, all 13 repair-eligible scenarios (`MF-001`..`MF-003`, `MF-006`..`MF-015`) passed their reference positive candidate (`pos_ok=True`) and rejected 2/2 negative control patches (`neg_rejected=2/2`), confirming both solvability and non-trivial evaluation gates.
- **Authoritative Resource Measurement:** `SQLiteResourceBroker` counts every executed `read_queries` and `dml_queries` statement outside the container under `cp4-broker-query-count-v1` parity (`max_counter_drift=0` across all 17 validated tasks). Final verification enforces `query_budget_only` against the fresh unseen `final_workload`.

---

## 8. Limitations, Biases & Appropriate vs. Inappropriate Uses

- **Known Limitations & Biases:** Small synthetic Python+SQLite single-file scope; task creation by the same engineering environment that built the agent controller; local 7B inference quantization/capacity constraints (`qwen2.5-coder:7b`); single-author architectural patterns across newly added families (`MF-007`–`MF-015`).
- **Appropriate Uses:** Regression testing of semantic merge diagnosis, AST-guided patch synthesis verification, evaluator isolation checks, brokered SQLite resource-budget auditing, and controlled matched-arm comparisons under identical local model/hardware constraints.
- **Inappropriate Uses:** Claims of general real-world SE repair capability, extrapolation to multi-language production monorepos, comparative claims across unmatched cloud frontier models without re-freezing protocols, or treating reduced `N=6` held-out blocks as statistically powered proof of null or positive effects.
