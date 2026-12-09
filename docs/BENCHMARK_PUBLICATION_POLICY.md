# MergeFlow-Bench — Open Historical Research Benchmark Policy

- **Status:** **APPROVED (`OPEN HISTORICAL BENCHMARK`)**
- **Dataset Identity:** `mergeflow-bench-v1.0.0` (`18` tasks across `18` unique families: `6` development, `3` calibration, `9` held-out including `MF-018` textual conflict boundary)

## 1. Publication Decision
MergeFlow AI publishes its original synthetic benchmark specifications and reference repairs (`src/mergeflow/bench/`, `src/mergeflow/pilot/scenarios.py`, `benchmarks/mergeflow_bench/`) openly as an **open historical research benchmark**.

## 2. Scientific & Methodological Disclosures
1. **Frozen Experimental Protocol:** Labels such as `held_out` (`MF-010`–`MF-018`), `calibration` (`MF-007`–`MF-009`), and `development` (`MF-001`–`MF-006`) describe the frozen experimental protocol executed during local evaluation (`CP5`), where `qwen2.5-coder:7b` achieved **`2` verified dev repairs (`MF-001`)**, **`0/4` calibration**, **`2/2` held-out controls accurate**, and **`0/24` held-out verified repairs (`NO_DEMONSTRATED_ADVANTAGE` across `HYP-A`–`HYP-C`)**.
2. **No Future Blind Unseen Claims:** Once publicly disclosed, these tasks cannot be treated as fresh unseen held-out evaluations in future research or external model benchmarks. Future blind evaluation requires authoring new, private tasks outside this public snapshot.
3. **Runtime Evaluator Protection Remains Enforced:** Publishing the source repository does **not** weaken runtime isolation. `SanitizedTaskExport`, `AgentToolRegistry`, Docker worker bind mounts (`/workspace:ro`, `/worker_runtime:ro`), and `Studio` artifact endpoints continue to strip `protected_specs.py` and reference repairs (`18/18` tasks verified leakage-clean).
4. **Historical Observations Preserved:** All original experimental logs, `0/24` held-out repair counts, and `NO_DEMONSTRATED_ADVANTAGE` verdicts remain unchanged.
