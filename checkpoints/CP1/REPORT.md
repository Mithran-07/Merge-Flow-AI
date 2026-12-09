# MergeFlow AI — CP1 Handover Report

**Checkpoint:** CP1 — Deterministic Integration Engine and Proof-of-Value Experiment  
**Date:** 2026-12-02  
**Protocol Version:** `cp1-v1.0.0` (`sha256: 206c7e6299647f2cc9ba0d4c4f173d6c5dc085031cb71401f4fed23ade0465fd`)  
**Engineering Checkpoint Verdict:** **CP1 PASS**  
**Research Continuation Verdict:** **CONTINUE** *(provisional under fixed-pool deterministic pilot assumptions)*

---

## 1. Executive Summary

CP1 implemented the deterministic integration engine for **MergeFlow AI** (`src/mergeflow/`) using only Python 3.11 standard-library runtime modules (`dependencies = []`), preserved the CP0 foundation and virtual environment, and executed the six-scenario proof-of-value experiment under the frozen `cp1-v1.0.0` protocol.

All **40/40** automated tests (`pytest`), Ruff lint/formatting checks (`44 files`), CLI verification commands, and repeated reproducibility runs (`2/2` deterministic signature match) passed. Across the four applicable repair tasks (`MF-001`, `MF-002`, `MF-003`, `MF-006`) under the frozen primary budget (`4` candidates, `8` total units), **Policy D (`policy_d_joint_feedback`)** verified **`4/4` (`1.00`)** against held-out final evaluation while **Baseline C (`baseline_c_strong_sequential`)** verified **`1/4` (`0.25`)** (`3` Joint success wins, `0` Sequential success wins, `1` tie on `MF-006` where Sequential won charged-unit efficiency `4` vs `6` units). Both non-repair controls (`MF-004`, `MF-005`) classified accurately and were excluded from repair-win denominators.

---

## 2. Actual Implementation Architecture

Implemented as a standard-library Python modular monolith extending `src/mergeflow/`:

- **Domain & Errors:** [models.py](../../src/mergeflow/models.py) (`StrEnum` classifications, immutable dataclasses, `serialize_value`) and [errors.py](../../src/mergeflow/errors.py).
- **Git Fixture & Workspace Management:** [git.py](../../src/mergeflow/repository/git.py) (subprocess-array Git runner with timeouts, disposable path guard, synthetic identity scoped to disposable repos) and [workspace.py](../../src/mergeflow/repository/workspace.py) (`SyntheticRepoBuilder`, `RepositoryManager`, `git worktree` snapshots, path-validated `git apply`).
- **Four-Revision & SQLite Evaluation:** [query_counter.py](../../src/mergeflow/evaluation/query_counter.py) (`set_trace_callback` instrumentation with phase boundaries), [correctness.py](../../src/mergeflow/evaluation/correctness.py) (ephemeral `importlib` snapshot loader, explicit applicable/inapplicable/missing test handling), [revisions.py](../../src/mergeflow/evaluation/revisions.py) (`FourRevisionEvaluator`), and [interference.py](../../src/mergeflow/evaluation/interference.py) (`classify_semantic_interference`, `compute_performance_contrast`, `analyze_interference`).
- **Verification & Independent Final Evaluation:** [gate.py](../../src/mergeflow/verification/gate.py) (`evaluate_eligibility`, `CandidateEvaluator`, `run_independent_final_evaluation`).
- **Search Policies & Accounting:** [candidates.py](../../src/mergeflow/search/candidates.py), [budget.py](../../src/mergeflow/search/budget.py), [base.py](../../src/mergeflow/search/base.py), [baselines.py](../../src/mergeflow/search/baselines.py) (Baselines A, B, C), and [joint.py](../../src/mergeflow/search/joint.py) (Policy D).
- **Scenarios, Protocol, Runner, Evidence, CLI:** [scenarios.py](../../src/mergeflow/pilot/scenarios.py), [protocol.py](../../src/mergeflow/pilot/protocol.py), [runner.py](../../src/mergeflow/pilot/runner.py), [reporting.py](../../src/mergeflow/evidence/reporting.py), and [cli.py](../../src/mergeflow/cli.py).

---

## 3. Four-Revision Measurements (`B`, `X`, `Y`, `XY`)

All measurements come from live SQLite `set_trace_callback` execution on fresh disposable snapshots:

| Scenario | Metric | `Q(B)` | `Q(X)` | `Q(Y)` | `Q(XY)` | `I(X,Y)` | Additive Expected | Budget (`Qmax`) | Excess (`Q(XY)-Qmax`) | Semantic Classification |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `MF-001` | `read_queries` | 37 | 5 | 32 | 0 | 0 | 0 | 6 | -6 | `combined_only_semantic_interference` |
| `MF-002` | `read_queries` | 2 | 2 | 4 | 4 | 0 | 4 | 4 | 0 | `combined_only_semantic_interference` |
| `MF-003` | `read_queries` | 1 | 1 | 7 | 21 | +14 | 7 | 3 | +18 | `combined_only_semantic_interference` |
| `MF-004` | `dml_queries` | 1 | 2 | 3 | 4 | 0 | 4 | 6 | -2 | `no_conflict_detected` |
| `MF-005` | `read_queries` | 1 | 1 | 2 | 2 | 0 | 2 | 4 | -2 | `branch_x_failure` |
| `MF-006` | `read_queries` | 0 | 1 | 1 | 2 | 0 | 2 | 2 | 0 | `combination_requirement_failure_unattributed` |

*(Note: In `MF-001`, `Q(XY) = 0` reflects stale cached reads hiding updates, violating `mf001_bulk_visibility`. In `MF-003`, `I(X,Y) = +14` and `Q(XY) = 21 > 3` reflect query amplification alongside stock-filter violation.)*

---

## 4. Full-Pool Candidate Reference Outcomes

| Scenario | Pool Size | Dev Correct | Within Dev Budget | Dev Eligible | Final Verified | Feasible Candidate IDs | Held-Out Trap Candidate(s) |
|---|---:|---:|---:|---:|---:|---|---|
| `MF-001` | 7 | 4 | 5 | 3 | 2 | `MF-001-C5`, `MF-001-C6` | `MF-001-C7` (dev pass `Q=5`, final `HELD_OUT_FAILED`) |
| `MF-002` | 6 | 4 | 4 | 2 | 1 | `MF-002-C5` | `MF-002-C6` (dev pass `Q=2`, final `HELD_OUT_FAILED`) |
| `MF-003` | 6 | 4 | 4 | 2 | 1 | `MF-003-C5` | `MF-003-C6` (dev pass `Q=2`, final `HELD_OUT_FAILED`) |
| `MF-006` | 6 | 4 | 6 | 4 | 4 | `MF-006-C3`, `MF-006-C4`, `MF-006-C5`, `MF-006-C6` | None (all 4 valid repairs execute `Q=2`) |

---

## 5. Matched Policy Comparison & Budget Sensitivity

### Primary Budget (`standard_4c_8u`: 4 candidates, 8 total units)

| Scenario | Applicable | Baseline A (`XY`) | Baseline B (`FirstCorrect`) | Baseline C (`StrongSequential`) | Policy D (`JointFeedback`) | Success Outcome | Efficiency Tie-Break |
|---|---|---|---|---|---|---|---|
| `MF-001` | Yes | `NO_FEASIBLE` | `C1` -> fail (`2u`) | Exhausted at `C1,C2,C3,C4` (`5u`) | `C5` -> `VERIFIED_FOR_SCOPE` (`6u`) | **Joint win** | N/A |
| `MF-002` | Yes | `NO_FEASIBLE` | `C1` -> fail (`2u`) | Exhausted at `C1,C2,C3,C4` (`6u`) | `C5` -> `VERIFIED_FOR_SCOPE` (`6u`) | **Joint win** | N/A |
| `MF-003` | Yes | `NO_FEASIBLE` | `C1` -> fail (`2u`) | Exhausted at `C1,C4,C2,C3` (`6u`) | `C5` -> `VERIFIED_FOR_SCOPE` (`8u`) | **Joint win** | N/A |
| `MF-004` | No (control) | `NO_REPAIR_REQUIRED` | `NO_REPAIR_REQUIRED` (`0u`) | `NO_REPAIR_REQUIRED` (`0u`) | `NO_REPAIR_REQUIRED` (`0u`) | N/A | N/A |
| `MF-005` | No (control) | `NO_FEASIBLE` | `SINGLE_BRANCH_FAILURE` (`0u`) | `SINGLE_BRANCH_FAILURE` (`0u`) | `SINGLE_BRANCH_FAILURE` (`0u`) | N/A | N/A |
| `MF-006` | Yes (control) | `NO_FEASIBLE` | `C3` -> `VERIFIED` (`4u`) | `C3` -> `VERIFIED` (`4u`) | `C3` -> `VERIFIED` (`6u`) | **Tie** | **Sequential win** (`4u` vs `6u`) |

### Sensitivity Sweep (`tight_3c_6u` and `expanded_5c_10u`)

- **`tight_3c_6u` (`3` candidates, `6` units):** Joint verifies **`3/4` (`0.75`)** (`MF-001-C5` `6u`, `MF-002-C5` `6u`, `MF-003` `BUDGET_EXHAUSTED` `6u`, `MF-006-C3` `6u`); Sequential verifies **`1/4` (`0.25`)** (`MF-006-C3` at `4u`). Joint achieves `2` success wins (`MF-001`, `MF-002`) and `2` ties (`MF-003` both fail; `MF-006` both pass with Sequential winning efficiency `4u` vs `6u`).
- **`expanded_5c_10u` (`5` candidates, `10` units):** Both Joint and Sequential verify **`4/4` (`1.00`)** (`4` success ties). Joint wins charged-unit efficiency on `MF-001` (`6u` vs `7u`) and `MF-002` (`6u` vs `8u`), ties on `MF-003` (`8u` vs `8u`), and **loses efficiency to Sequential on `MF-006` (`6u` vs `4u`)**.

---

## 6. Verification Results & Reproducibility

- **Automated Tests:** `.venv/bin/python -m pytest -q` -> **40 passed** (`0 failed`, `0 skipped`, exit `0`).
- **Lint & Formatting:** `.venv/bin/python -m ruff check .` -> `All checks passed!` (exit `0`); `.venv/bin/python -m ruff format --check .` -> `46 files already formatted` (exit `0`).
- **CLI Commands Executed (all exit `0`):** `--help`, `doctor`, `scenarios list`, `evaluate --scenario MF-001`, `compare --scenario MF-001`, `pilot run`, `pilot run --output-dir checkpoints/CP1 --reproducibility-runs 2`.
- **Reproducibility (`reproducibility.json`):** `2` full repeated runs produced **exact match (`deterministic_match = true`)** on all Git commit SHAs, test pass/fail/inapplicable lists, query counts, policy sequences, selections, units charged, and final outcomes (excluding `elapsed_seconds`, wall-clock timestamps, and temporary directory paths).

---

## 7. Acceptance Gates G01–G30

| Gate | Status | Evidence |
|---|---|---|
| G01 | **PASS** | CP0 files preserved; local pre-CP1 SHA-256 backup created in `tmp/cp0_backup/manifest.json`. |
| G02 | **PASS** | All 8 tests in `tests/test_smoke.py` retained and passing (`CP1` checkpoint string update documented in ADR-018). |
| G03 | **PASS** | Real disposable Git repositories built via `git init`, `git commit`, `git checkout`, `git merge` (`tests/test_repository.py`). |
| G04 | **PASS** | Full commit SHAs and merge-base ancestry validated across all 6 scenarios (`results/revision_results.json`). |
| G05 | **PASS** | `test_textual_conflict_detected_without_resolution` confirms `UNSUPPORTED_TEXTUAL_CONFLICT` with `merge --abort`. |
| G06 | **PASS** | `FourRevisionEvaluator` runs `B`, `X`, `Y`, `XY` on fresh snapshots with explicit inapplicable/missing tracking. |
| G07 | **PASS** | 5 tests in `tests/test_query_counter.py` verify 0/1/many reads, DML, phases, resets, and error semantics. |
| G08 | **PASS** | Fresh `:memory:` SQLite DBs + fresh detached `git worktree` snapshots used per revision and candidate. |
| G09 | **PASS** | All 7 semantic interference classifications tested in `tests/test_interference.py` and exercised in pilot. |
| G10 | **PASS** | `I(X,Y)`, additive expected cost, budget excess, incomparable, and missing cases verified (`test_interference.py`). |
| G11 | **PASS** | All 6 original distinct scenarios (`MF-001`–`MF-006`) execute end-to-end (`results/policy_comparison.json`). |
| G12 | **PASS** | All 25 reviewed candidate patches are genuine Python source transformations converted to unified diffs. |
| G13 | **PASS** | `validate_patch_targets` and `test_patch_validation_and_application_failures` block traversal and disallowed files. |
| G14 | **PASS** | `StrongSequentialPolicy` Stage 1 + Stage 2 optimization implemented and verified (`baselines.py`, `test_search.py`). |
| G15 | **PASS** | `JointFeedbackPolicy` early performance-guided search implemented and verified (`joint.py`, `test_search.py`). |
| G16 | **PASS** | Matched `BudgetTracker` enforces equal `max_candidates`, `correctness_runs`, `workload_runs`, and `total_units`. |
| G17 | **PASS** | `CandidateStaticMetadata` strips all outcome fields; `PolicyEnvironment` isolates histories and omits final checks. |
| G18 | **PASS** | Shared `evaluate_eligibility` and `CandidateEvaluator` applied uniformly across all policies. |
| G19 | **PASS** | `run_independent_final_evaluation` verifies held-out checks/workloads and catches `MF-001-C7`, `MF-002-C6`, `MF-003-C6`. |
| G20 | **PASS** | `MF-004` (`NO_REPAIR_REQUIRED`), `MF-005` (`SINGLE_BRANCH_FAILURE`), `MF-006` (equal-cost tie / Seq efficiency win) verified. |
| G21 | **PASS** | `FullPoolReference` evaluated across all repair scenarios (`results/candidate_results.json`). |
| G22 | **PASS** | Full 6-scenario comparison executed across primary and 2 sensitivity budgets (`results/policy_comparison.json`). |
| G23 | **PASS** | `reproducibility.json` confirms exact match across 2 repeated pilot runs. |
| G24 | **PASS** | All CLI subcommands (`scenarios list`, `evaluate`, `compare`, `pilot run`) execute real evaluations and exit `0`. |
| G25 | **PASS** | 40/40 automated tests pass across all 7 test files (`0` failed, `0` skipped). |
| G26 | **PASS** | `ruff check .` and `ruff format --check .` pass cleanly across 46 files. |
| G27 | **PASS** | `protocol.json`, `revision_results.json`, `candidate_results.json`, `policy_comparison.json`, `summary.csv`, `reproducibility.json`, `verification.json` created. |
| G28 | **PASS** | Sensitivity trade-offs, equal-cost efficiency loss (`MF-006`), `3/6` `MF-003` budget exhaustion, and fixed-pool limits disclosed. |
| G29 | **PASS** | Zero LLM SDKs, LangGraph, `mini-swe-agent`, AST/NetworkX graph, FastAPI, React, or cloud deployment added. |
| G30 | **PASS** | Main project Git commit and GitHub push remain deferred; `git status` clean of commits/pushes. |

---

## 8. Known Limitations & Scientific Disclaimers

1. **Controlled Fixed Candidate Pools:** CP1 operates over curated, reviewed finite candidate pools (`6`–`7` patches per repair task), not open-ended LLM patch synthesis; fixed-pool success does not prove an LLM-driven joint agent will outperform general-purpose coding agents.
2. **Budget Sensitivity:** While Joint leads `3–0` in success under `standard_4c_8u`, under `expanded_5c_10u` Sequential achieves equal `4/4` success (`4` ties), and on `MF-006` (equal-cost repairs) Sequential consumes fewer units (`4` vs `6`).
3. **Instrumentation Scope:** `sqlite3.set_trace_callback` does not trace nested trigger sub-statements or prepare-time syntax errors; CP1 fixtures avoid triggers.
4. **CP1 Security Boundary:** Separation between dev search and held-out final checks in CP1 is a controlled experimental convention over trusted synthetic fixtures; filesystem, process, and tool-access isolation remains a mandatory prerequisite before running LLM-generated code in CP3.
5. **No Latency Claims:** CP1 reports deterministic SQLite query counts only under controlled conditions; no wall-clock latency claims are made.
6. **Main Project Git State:** Main project repository remains intentionally uncommitted (`No commits yet`) with `origin` unpushed per developer instructions.

---

## 9. Verdicts & Next Step

- **Engineering Checkpoint Verdict:** **`CP1 PASS`** (30/30 engineering gates satisfied).
- **Research Continuation Verdict:** **`CONTINUE`** (provisional empirical support from 3 verified success wins out of 4 applicable tasks under `standard_4c_8u` with all negative and equal-cost controls accurate).

**Stop Rule:** CP1 is complete and awaiting independent review and explicit developer authorization before starting **CP2 — Change Intelligence Engine**.
