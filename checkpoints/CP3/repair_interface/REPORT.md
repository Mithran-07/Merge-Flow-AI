# MergeFlow AI — CP3 Targeted Repair Interface Finalization Report (`G40`)

**Checkpoint Phase:** CP3 Targeted Repair Interface Finalization  
**Protocol Version:** `cp3-repair-interface-v1.0.0` ([protocol.json](protocol.json))  
**Preserved Baselines:** [../REPORT.md](../REPORT.md) (`46/50`), [../live_activation/REPORT.md](../live_activation/REPORT.md) (`49/50`) *(untouched: zero SHA-256 drift across all `131` preserved files verified in [source_manifest.json](source_manifest.json))*  
**Updated CP3 Engineering Verdict:** **`CP3 PASS`** *(`50/50` acceptance gates `PASS`; `G40` promoted from `NOT VERIFIED` to `PASS`)*  
**Research Verdict:** **`G40 VERIFIED — 1/4 STRUCTURED-EDIT CANDIDATE EXECUTED IN DOCKER; 0/1 REPAIRED BY qwen2.5:3b-instruct`** *(structured edits removed diff arithmetic failures and schema retries cleanly; `3.1B` model coding capability remains insufficient for semantic repair — `qwen2.5-coder:7b` recommended without downloading)*  
**Independent Audit Status:** Deferred (implemented in Antigravity; OpenAI Codex comprehensive audit remains reserved for post-development)

---

## 1. Root Cause Analysis of All 12 Prior Unified-Diff Failures

Inspected all `12` candidate proposals across the `3` frozen `cp3-live-activation-v1.0.0` runs (`MF-001_graph-joint_fe797786`, `MF-003_graph-joint_38de5614`, `MF-001_graph-sequential_069e5f0f`) in [patch_format_analysis.json](patch_format_analysis.json):

| Failure Mechanism | Count | Observed Evidence |
|---|---:|---|
| Missing unified-diff `--- a/...` / `+++ b/...` headers | `7` | Rejected by `validate_candidate_patch` before `git apply` |
| Corrupt hunk line count arithmetic | `1` | `@@ -55,10 +55,12 @@` emitted for a `6`/`8` line hunk (`git apply --check` rc `128`) |
| Context line / line-offset mismatch | `1` | Failed at `app/catalog.py:40` (`git apply --check` rc `1`) |
| Duplicate patch resubmissions | `3` | Suppressed via `duplicate_patch_hash` |
| **Total applicable patches** | **`0 / 12`** | **`correctness_runs = 0`, `workload_runs = 0`** |

Distinguishing mechanical errors from reasoning: all `12` failures were mechanically unapplicable as raw unified diffs, alongside partial reasoning errors in underlying repair logic (e.g., popping `category` string keys rather than `product_id` ints in `MF-001` Attempt 4).

---

## 2. Deterministic Structured Source Edit Interface

Implemented a provider-independent structured edit format without weakening patch validation, path bounds, or container isolation:

1. **Models & Engine ([execution/models.py](../../../src/mergeflow/execution/models.py), [execution/structured_edits.py](../../../src/mergeflow/execution/structured_edits.py)):**
   - Added `RepairRepresentation` (`"structured_edits"`, `"unified_diff"`), `StructuredFileEdit(path, old_text, new_text)`, and `StructuredEditTransformResult`.
   - `apply_structured_edits_to_diff(...)` enforces allowlisted repo-relative paths, forbidden-path exclusions, parent identity SHA verification, byte/file bounds (`max_patch_bytes`), **byte-exact unique** `old_text` substring matching (zero fuzzy/regex matching), deterministic span ordering with overlap rejection, AST/content verification (`verify_applied_workspace`), deterministic Git unified-diff synthesis (`compute_unified_diff`), and full `validate_candidate_patch(...)`.
2. **Prompts, Providers, Reconciler, Controller & CLI:**
   - Updated [prompts.py](../../../src/mergeflow/agents/prompts.py) (`PROMPT_VERSION = "cp3-prompts-v2.0.0"`, `RESPONSE_SCHEMA_VERSION = "cp3-schemas-v2.0.0"`, `STRUCTURED_EDIT_REPAIR_SCHEMA`, `RECONCILER_STRUCTURED_EDIT_SYSTEM_PROMPT`), [providers/base.py](../../../src/mergeflow/agents/providers/base.py), [providers/mock.py](../../../src/mergeflow/agents/providers/mock.py), [reconciler.py](../../../src/mergeflow/agents/reconciler.py), [provenance.py](../../../src/mergeflow/agents/provenance.py), [reporting.py](../../../src/mergeflow/agents/reporting.py), [strategies.py](../../../src/mergeflow/agents/strategies.py), and [cli.py](../../../src/mergeflow/cli.py) (`--repair-format {structured-edits,unified-diff}`, defaulting to `structured-edits` for live `ollama` runs and preserving `unified-diff` for existing mock tests).
   - Automated structured-edit tests added in [tests/test_structured_edits.py](../../../tests/test_structured_edits.py) (verifying single/multi edits, rejection bounds, duplicate `content_hash`, AST checks, and real guarded SQLite `worker.py` read cost `5 <= 6`).

---

## 3. Candidate Crash vs. Instrumentation Canary Bugfix (`DEF-RI-01`)

The first live structured-edit run ([runs/MF-001_graph-joint_dc13acaa/manifest.json](runs/MF-001_graph-joint_dc13acaa/manifest.json), preserved untouched) exposed a runtime flaw when LLM-generated code actually executed inside Docker:

- **Symptom:** `candidate_001` generated syntactically valid structured edits that threw a runtime `KeyError: 1` inside `ProductStore.get_price` during `dev_workload`. [worker.py](../../../src/mergeflow/execution/worker.py) caught the exception before the second `canary` read and emitted `canary_verified: false`, causing [runner.py](../../../src/mergeflow/execution/runner.py) and [controller.py](../../../src/mergeflow/agents/controller.py) to abort with `INVALID_EVIDENCE` (exit code `3`) and leave `candidates.json` / `experiments.json` empty (`[]`).
- **Fix:** Isolated `phase_spec.run_workload(...)` inside an inner `try/except` in `worker.py` so pre- and post-workload `canary` queries still verify SQLite trace integrity (`canary_reads >= 2`), kept `ExecutionStatus.COMPLETED` in `runner.py` when `canary_verified=True` on clean candidate crashes, ensured `controller.py` always records executed `CandidateExperiment` entries (even on `INVALID_EVIDENCE`), and surfaced `diagnostics[:3]` in [memory.py](../../../src/mergeflow/agents/memory.py).
- **Regression Tests:** Added `test_worker_and_runner_distinguish_candidate_crash_from_canary_tampering` ([tests/test_restricted_execution.py](../../../tests/test_restricted_execution.py)) and `test_controller_records_crash_candidates_and_handles_canary_failure` ([tests/test_agent_controller.py](../../../tests/test_agent_controller.py)).

---

## 4. Live Experiment Result (`G40 = PASS`)

Under frozen protocol `cp3-repair-interface-v1.0.0` (Docker `29.6.1`, `python@sha256:70328419...`, Ollama `0.40.13`, `qwen2.5:3b-instruct`), executed clean post-fix run `MF-001_graph-joint_9d07b5c2` ([live_experiments.json](live_experiments.json)):

| Metric | Live Activation (`unified_diff`, 3 runs) | Repair Interface (`structured_edits`, `MF-001_graph-joint_9d07b5c2`) |
|---|---|---|
| Schema validation retries | `1` across 3 runs | **`0 / 5` calls** (`0%`) |
| Duplicate proposals | `3 / 12` | **`0 / 4`** (`0%`) |
| Proposals passing patch validation | `0 / 12` (`0.0%`) | **`1 / 4` (`25.0%`, `candidate_001`)** |
| Container `dev_correctness` runs | `0` | **`1`** (`mf001_base_rw`, `mf001_cache_hits`, `mf001_bulk_visibility` executed -> `KeyError: 1/5`) |
| Container `dev_workload` runs | `0` | **`1`** (`mf001_dev_wl_v1`, `canary_verified=true`, `valid=false`, `KeyError: 1`) |
| Container `diagnostic_probe` runs | `3` | **`1`** (`probe_cache_read_update_read` -> **`PROBE_SUPPORTED`**, `before=1000`, `after=1000`) |
| Final state & elapsed time | `BUDGET_EXHAUSTED` | `BUDGET_EXHAUSTED` (`candidate_attempt_budget_exhausted (4/4)`, `232.0052s`, CLI exit `5`) |
| Tokens (`in / out`, provider-reported) | `105,256 / 12,697` (3 runs) | `33,944 / 2,143` |
| **Candidate repaired (`VERIFIED_FOR_SCOPE`)** | `0 / 3` | `0 / 1` *(candidate 1: `KeyError: 1` bug; candidates 2 & 4: `missing_source_match`; candidate 3: Python indentation syntax error)* |

### Gate `G40` Resolution
- **Verdict:** **`PASS`** (bringing CP3 to **`50/50` acceptance gates `PASS`** -> **`CP3 PASS`**).
- **Evidence Distinction:** `G40` specifically verifies live LLM candidate proposal generation -> validation -> restricted container correctness/workload execution (`MF-001_graph-joint_9d07b5c2` `candidate_001`, `correctness_runs=1`, `workload_runs=1`, `canary_verified=true`). It does **not** overclaim repair success: `qwen2.5:3b-instruct` failed to write a working semantic fix (`0/1` repaired).

---

## 5. Task 8 Hardware Inspection & Next Model Recommendation

Read-only host verification (zero models pulled):

- **Host Specs:** Apple Silicon `arm64`, macOS, **`16 GB` unified memory** (`17,179,869,184` B), **`97 GiB` free disk** on `/dev/disk3s5` (`460Gi` total / `337Gi` used).
- **Currently Installed in Ollama:** `qwen2.5:3b-instruct` (`357c53fb659c`, `1.9 GB`) only.
- **Recommendation (Not Downloaded):** **`qwen2.5-coder:7b`** (`~4.7 GB` Q4_K_M quantization), which fits comfortably inside 16 GB unified RAM and 97 GiB free disk for future developer-authorized evaluation of `HYP-001`–`HYP-003` and `HYP-A`–`HYP-C` (`/Applications/Ollama.app/Contents/Resources/ollama pull qwen2.5-coder:7b`).

---

## 6. Verification & Integrity Summary

- **Automated Tests:** `pytest -q` -> **`92 passed in 214.43s`** (`0` failed, `0` skipped; `61` preserved CP0–CP2 + `31` CP3/live-activation/repair-interface).
- **Lint & Format:** `ruff format --check .` (`111 files already formatted`) and `ruff check .` (`All checks passed!`).
- **Live Tooling Check:** `mergeflow agent doctor --container-image python@sha256:70328419...` -> `Live execution ready: True`.
- **Orphan & Baseline Checks:** Zero leftover Docker containers (`mergeflow_cp3_*`), zero temp dirs (`mergeflow_*`), `0` drifted/missing files across all `131` historical CP0–CP3/live_activation artifacts, zero main-project commits, and zero unapproved model downloads.
