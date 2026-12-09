# MergeFlow AI — CP3 Agentic & Restricted Execution Protocol

**Protocol Version:** `cp3-v1.0.0`  
**Experiment Manifest:** [experiment_manifest.json](experiment_manifest.json) (`15` provenance categories bound with SHA-256)  
**Pre-CP3 Snapshot Manifest:** [source_manifest.json](source_manifest.json) (`108` files hashed)  
**Preserved Predecessors:** [../CP1/PROTOCOL.md](../CP1/PROTOCOL.md) (`cp1-v1.0.0`) & [../CP2/PROTOCOL.md](../CP2/PROTOCOL.md) (`cp2-intel-v1.0.0`)

---

## 1. Scientific Integrity & Epistemic Separation Rules

1. **Hypothesis Confirmation Semantics (`ADR-024`):**
   - Static Change Intelligence starts at `STATIC_SUSPECTED` (`InteractionStatus.POTENTIAL_INTERACTION`).
   - Scenario-level combined check failures mark hypotheses `SCENARIO_FAILURE_OBSERVED` — never `PROBE_SUPPORTED` or verified.
   - Clean or single-branch scenario outcomes mark cross-branch hypotheses `INCONCLUSIVE` — never disproving additional unprobed mechanisms.
   - Only a relevant executed diagnostic probe directly testing a mechanism promotes it to `PROBE_SUPPORTED` or `PROBE_REJECTED`.
2. **Curated Candidate Pool & Held-Out Exclusion:**
   - CP3 agents receive `SanitizedTaskExport` only: immutable `B`/`X`/`Y`/`XY` commit SHAs, authorized production files, `B->X`/`B->Y` diffs, visible dev check descriptions (without grading runner code), dev workload descriptions, and frozen dev query budgets.
   - Curated `scenario.candidates` (CP1 patches, candidate IDs, `refines_candidate_id`, `strategy_family`, full-pool outcomes), `final_checks`, `final_workload`, `final_query_budget`, `expected_classification`, `scenarios.py`, `.env*`, and `checkpoints/*` are strictly excluded from model prompts, context objects, and tool paths.
3. **15-Category Experiment Provenance (`experiment_manifest.json`):**
   - SHA-256 binds scenario sources, commit SHAs, dev checks/workloads, final checks/workloads (stored solely under evaluator-only `protected_final_manifest`), budgets, instrumentation, controller code, policies, prompts, model config, tool schemas, execution config, and provider identity.
   - *Explicit Disclaimer:* Hashing establishes artifact identity and supports reproducibility audits; hashing alone does not provide runtime isolation or prevent leakage.
4. **Mock Test Double Boundary:**
   - `MockModelProvider` (`mock`) + `MockCandidateExecutionRunner` are strictly deterministic engineering test doubles validating controller state transitions, budgets, tool gating, deduplication, and final-gate failure paths.
   - Mock runs are tagged `is_mock: true` and are **never** counted as live LLM research evidence.

---

## 2. Restricted Execution Policy & Threat Model (`src/mergeflow/execution/`)

- **Mandatory Isolation Prerequisites (`ExecutionPolicy`):**
  - Ephemeral container backend (`docker run --rm --init`) using configured image `python:3.11-slim`.
  - Enforced flags: `--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--user=65534:65534` (non-root), `--cpus=1.0`, `--memory=256m`, `--pids-limit=64`, `--tmpfs=/tmp:rw,noexec,nosuid,size=64m`, `--workdir=/workspace`.
  - Clean two-mount separation: `<candidate_workspace>:/workspace:ro` (NO `.git`, NO host home, NO Docker socket, NO secrets) and `<single_phase_harness>:/eval_harness:ro` (containing `worker.py`, `task.json`, and **only** the single requested phase in `phase_spec.py` so dev containers never contain held-out final checks on disk).
  - **Prohibition on Unrestricted Fallback (`allow_host_fallback = False`):** If Docker daemon is stopped or the configured image is absent locally, `RestrictedCandidateExecutionRunner` and live `BoundedAgentController` refuse execution (`EXECUTION_UNAVAILABLE`), never importing/running generated candidate code on the host Python interpreter.
- **Evaluator-Controlled SQLite Instrumentation (`worker.py`):**
  - Wraps `sqlite3.Connection` in `GuardedSQLiteConnection`, raising `PermissionError` if candidate code attempts `set_trace_callback`, `set_authorizer`, `set_progress_handler`, or extension loading.
  - Executes two `SELECT 1` canary queries in a separate `"canary"` phase before & after measured workload execution; missing canary reads invalidate the measurement as `INVALID_EVIDENCE`.
- **Remaining Security & Threat-Model Limitations:**
  - Measurements assume the constrained pilot application contract where DB operations go through the evaluator-injected `conn`; `worker.py` shares the container Python process with imported candidate code, so arbitrary raw `sqlite3.connect` calls inside candidate modules remain out of contract (caught only for behavioral impact or non-canary bypass attempts). Container isolation relies on Docker VM and host kernel boundaries and does not claim adversarial zero-day hardening. Live container runs remain `NOT VERIFIED` on this machine until Docker Desktop daemon and `python:3.11-slim` are started/pulled manually.

---

## 3. Matched Budgets & Experimental Strategies (`S1`–`S4`)

- **Frozen `DEFAULT_MATCHED_BUDGET` (`cp3_matched_default`):**
  - `max_candidates = 4`, `max_model_calls = 12`, `max_validation_retries = 4`, `max_correctness_runs = 4`, `max_workload_runs = 4`, `max_total_units = 8` (`correctness_unit_cost = 1`, `workload_unit_cost = 1`), `max_diagnostic_runs = 2`, `max_tool_calls = 24`, `max_duplicate_proposals = 2`, `max_wall_clock_seconds = 120.0`.
- **Matched 2x2 Factorial Configurations:**
  - `S1` (`diff-sequential`): Git diff + authorized source context (`inspect_*` tools blocked); Stage 1 skips `run_dev_workload` on functionally failing candidates and hides cost until Stage 2.
  - `S2` (`diff-joint`): Diff-only source context (`inspect_*` tools blocked); runs dev correctness and workload early (`2` units).
  - `S3` (`graph-sequential`): Diff + CP2 `InvestigationContext` + `inspect_*` graph tools; Stage 1 correctness-first workload gating.
  - `S4` (`graph-joint`): Diff + CP2 `InvestigationContext` + `inspect_*` graph tools + early joint correctness/query feedback.
- **Single-Shot Independent Final Gate:**
  `verified_for_scope = valid_execution AND all_required_final_checks_pass AND protected_requirements_preserved AND valid_final_workload_measurement AND measured_final_cost <= frozen_final_budget`. Search terminates strictly prior to `FINAL_EVALUATION`, with **zero** transitions back to repair search after failure.
