# MergeFlow-Bench Guide (`mergeflow-bench-v1.0.0`)

- **Dataset Identity:** `mergeflow-bench-v1.0.0` (`dataset_sha256: 9edcf5c55f6039d9c4df8297cbe7eb2d9568a57f76c41476f61f1c4fb36bb2ca`).
- **Structure (`18` Tasks, `18` Unique Families, `0` Family Overlap):**
  - **Development (`6`):** `MF-001`–`MF-006` (`4` repair + `2` controls).
  - **Calibration (`3`):** `MF-007`–`MF-009` (`3` unseen repair families).
  - **Held-Out (`9`):** `MF-010`–`MF-015` (`6` unseen primary repair blocks), `MF-016`–`MF-017` (`2` controls), `MF-018` (`UNSUPPORTED` genuine Git textual conflict boundary).
- **Protected Final Separation:** Public sanitized exports (`benchmarks/mergeflow_bench/task_specs/` and `/api/v1/benchmarks/tasks`) strip protected final assertions, unseen final workloads, budgets, and reference repairs (`task_export.py`). Protected specs and reference patches reside inside `src/mergeflow/bench/protected_specs.py`, `src/mergeflow/bench/tasks_extra.py`, and `src/mergeflow/pilot/scenarios.py` exclusively for host-side `TrustedEvaluator` and reference feasibility checks (see `checkpoints/CP7/publication_inventory.json` for pre-publication separation choices).

## Core Benchmark Workflows

```bash
# List & inspect sanitized public specs
.venv/bin/mergeflow bench list --json
.venv/bin/mergeflow bench inspect --task MF-010 --json

# Run 14-check QA validation inside hardened Docker
.venv/bin/mergeflow bench validate --task MF-010 --backend docker --json

# Freeze deterministic campaign plan without running inference
.venv/bin/mergeflow bench plan --split held-out --tasks MF-010,MF-018 --json

# Execute / resume frozen campaign (CLI-supported path for multi-hour campaigns)
.venv/bin/mergeflow bench run --protocol <protocol.json> --campaign-dir <dir>
.venv/bin/mergeflow bench resume --campaign-dir <dir>

# Statistical analysis & Markdown scorecard + receipt verification
.venv/bin/mergeflow bench analyze --campaign-dir checkpoints/CP5/runs/held_out_campaign --json
.venv/bin/mergeflow receipt verify --receipt checkpoints/CP5/runs/dev_phase_b_v1/MF-001_graph-joint_231914a4/receipt.json --json
```

> **Studio vs CLI Boundary:** MergeFlow Studio exposes dry-run protocol planning (`POST /api/v1/benchmarks/plans`, `executed_runs=0`), task inspection, and held-out analytics; multi-hour full campaign execution remains supported exclusively via `mergeflow bench run` / `resume`.
