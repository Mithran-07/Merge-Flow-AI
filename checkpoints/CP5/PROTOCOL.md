# MergeFlow AI — CP5 Held-Out Experimental Protocol (`cp5-held-out-v1.0.0`)

**Status:** Frozen before held-out execution (`2026-12-03T03:40:56Z`)  
**Protocol File:** `checkpoints/CP5/held_out_protocol.json` (mirrored at `benchmarks/mergeflow_bench/protocols/held_out_protocol.json`)  
**Protocol SHA-256:** `c9f1de52dca8e36fab0b538f9c524d6dff39a2c9f677adcdd8a19e30101dbf21`  
**Dataset Identity:** `mergeflow-bench` / `mergeflow-bench-v1.0.0`  
**Dataset SHA-256:** `9edcf5c55f6039d9c4df8297cbe7eb2d9568a57f76c41476f61f1c4fb36bb2ca`  
**Experiment Manifest:** `checkpoints/CP5/experiment_manifest.json`  
**Dry Campaign Plan:** `checkpoints/CP5/results/campaign_plan.json`

---

## 1. Research Hypotheses and Primary/Secondary Outcomes

This protocol evaluates the four matched factorial workflow strategies (`S1`–`S4`) under identical model weights, AST-guided editing interface, context budgets, controller execution loop, hardened Docker execution backend, host-side SQLite resource broker, and independent final verification receipts:

| Strategy Code | Strategy ID | Context Provided | Feedback Timing | Role |
|---|---|---|---|---|
| `S1` | `diff-sequential` | Git branch diffs + authorized sources + AST anchors (no graph) | Sequential Stage 1 correctness-first; Stage 2 workload feedback after correctness passes | Baseline diff-only sequential agent |
| `S2` | `diff-joint` | Git branch diffs + authorized sources + AST anchors (no graph) | Early joint correctness + workload feedback from attempt 1 | Diff + joint-feedback ablation |
| `S3` | `graph-sequential` | Shared Change-Impact Graph + diffs + sources + AST anchors | Sequential Stage 1 correctness-first; Stage 2 workload feedback after correctness passes | Graph + sequential ablation |
| `S4` | `graph-joint` | Shared Change-Impact Graph + diffs + sources + AST anchors | Early joint correctness + workload feedback from attempt 1 | Full proposed MergeFlow agent |

### Hypotheses Under Test
- **HYP-A (Graph Context Usefulness):** `graph-assisted` source context improves bounded integration repair or fault localization (`S3 vs S1`, `S4 vs S2`, and factorial graph contrast) relative to `diff-only` context.
- **HYP-B (Joint Correctness + Performance Feedback):** `joint` feedback improves resource-bounded integration outcomes (`S2 vs S1`, `S4 vs S3`, and factorial feedback contrast) relative to strong sequential correctness-then-optimization search, without artificially crippling sequential refinement.
- **HYP-C (Combined Agent vs Diff-Sequential Baseline):** The primary paired hypothesis tests whether `S4 (graph-joint)` outperforms `S1 (diff-sequential)` on **independent final verified repair success** (`VERIFIED_FOR_SCOPE` backed by a `RECEIPT_VALID` independent receipt) across held-out unseen task families.

### Outcomes and Denominators
- **Primary Endpoint:** Binary per-run `VERIFIED_FOR_SCOPE` adjudicated by the host-side `IndependentFinalGrader` against protected final tests and final resource budgets, confirmed via cryptographic SHA-256 verification receipt (`RECEIPT_VALID`).
- **Secondary Endpoints:** Development correctness pass rate, development joint eligibility rate, applicable AST-edit rate, candidate execution rate, correctness/workload/diagnostic run counts, model calls, charged experiment units, reported input/output tokens, wall-clock duration, and valid final workload cost.
- **Strict Denominator Discipline:** Every scheduled repair-eligible run remains in the primary `all_scheduled` denominator (`24` repair runs = 6 tasks × 4 strategies). Model timeouts, malformed JSON, duplicate proposals, invalid edits, and budget exhaustions count as agent failures (`FAILED_AGENT`), never exclusions. Infrastructure interruptions/failures are classified separately (`FAILED_INFRASTRUCTURE` / `INTERRUPTED`). Negative controls (`MF-016`, `MF-017`) and unsupported textual merge conflicts (`MF-018`) are isolated completely from the repair denominator and reported separately.

---

## 2. Dataset Split Separation and Honest Blindness Framing

`mergeflow-bench-v1.0.0` contains **18 tasks across 18 strictly distinct task families** (0 cross-split family overlap verified in `checkpoints/CP5/results/split_validation.json`):

- **Development Split (`MF-001`–`MF-006`, 6 tasks):** 4 repair tasks (`MF-001`, `MF-002`, `MF-003`, `MF-006`) + 2 controls (`MF-004` clean control, `MF-005` single-branch defect). Used exclusively for prompt/AST-edit refinement and Phase B readiness gating. Excluded from held-out comparisons.
- **Calibration Split (`MF-007`–`MF-009`, 3 tasks):** Unseen task families used solely to calibrate timeouts, output token limits, stagnation escape, and host/worker DB proxy compatibility prior to freezing held-out evaluation.
- **Held-Out Split (`MF-010`–`MF-018`, 9 tasks):**
  - **Primary Repair Block (`6` unseen families × `4` strategies = `24` runs):**
    - `MF-010` (`deduplication_uniqueness_constraint`)
    - `MF-011` (`rate_limiter_quota_enforcement`)
    - `MF-012` (`aggregation_soft_delete_rollups`)
    - `MF-013` (`bulk_upsert_staging_pipeline`)
    - `MF-014` (`data_transformation_priority_ordering`)
    - `MF-015` (`partial_index_filter_normalization`)
  - **Held-Out Controls (`2` runs under `graph-joint`):**
    - `MF-016` (`unrelated_resource_name_control` — clean same-name disjoint `_cache` negative control)
    - `MF-017` (`preexisting_base_regression_control` — failing base bug control)
  - **Unsupported Scope Control (`0` agent runs; verified by Docker QA):**
    - `MF-018` (`textual_merge_conflict_control` — genuine Git textual conflict `merge_clean=False`, explicitly classified `UNSUPPORTED`)

**Honest Blindness Disclosure:** Both system implementation and `MergeFlow-Bench` tasks were authored within this local development workspace. Accordingly, the held-out split represents **runtime-agent-held-out** and **development-separated** generalization (`0` task/family overlap with runtime agent memory, fresh per-run model sessions, sanitized task exports omitting final tests/workloads/reference repairs), not an externally authored third-party blind benchmark. Independent audit review is reserved for OpenAI Codex after CP5 completion.

---

## 3. Readiness Stopping Rule and Calibration Adjustments

### Phase B Readiness Gate (`checkpoints/CP5/results/agent_refinement.json`)
- **Rule:** Proceed to the primary held-out matched block only if development validation yields `>= 1` original LLM-generated candidate repair achieving `VERIFIED_FOR_SCOPE` with a valid independent receipt; otherwise execute a reduced 2-task diagnostic block and report floor effects.
- **Observed Result (`PROCEED_PRIMARY_BLOCK`):** Two independent LLM repairs succeeded on `MF-001` (`dev Q=5/6`, `final Q=10/10`, `RECEIPT_VALID`), alongside `2/2` control accuracy on `MF-004`/`MF-005`.

### Calibration Execution (`cp5-calibration-v1.0.0`, `SHA-256: 715200bdc06046fab83af4d8fae534a7e9c27291f95b853697b4462f897e640f`)
- Executed 4 live sequential runs (`cal_01 MF-007 diff-sequential`, `cal_02 MF-007 graph-joint`, `cal_03 MF-008 graph-joint`, `cal_04 MF-009 graph-joint`) under `cp5-prompts-v1.2.0`:
  - `applicable_edit_rate = 7/12 (0.5833)`, `dev_correctness_count = 2/4`, `verified_count = 0/4`.
  - `mean_wall_clock_seconds = 281.09s`, `max = 433.62s`, projected 24–26 run campaign `~112–122 minutes` (within the 4-hour local compute limit).
- **Generic Pre-Freeze Adjustments Approved Before Held-Out Protocol Freeze:**
  1. `CAL-FIX-1`: Added standard `sqlite3.Connection`-compatible `__enter__` / `__exit__` methods on `BrokerProxyConnection` (`src/mergeflow/execution/candidate_worker.py`), routing commit/rollback through `SQLiteResourceBroker` after 3/4 calibration runs failed with `TypeError` when the model used idiomatic `with self.conn:`. Re-verified via regression tests + Docker QA on `MF-007` (`drift=0`).
  2. `CAL-FIX-2`: Plumbed `max_output_tokens` from `FrozenCampaignProtocol.generation_settings` through `ResumableCampaignRunner` and `run_agent_scenario` into `AgentConfiguration` (`1800` tokens vs hardcoded `1200`), addressing `cal_02` JSON truncations uniformly across all strategies.
  3. `CAL-PARAM-3`: Increased per-run deadline from `420.0s` to `450.0s` based on `cal_02` (`433.62s`), while selecting the full `6`-task held-out block + `2` controls (`26` runs total).

---

## 4. All 32 Frozen Experimental Factors (§72)

1. **Dataset ID & Version:** `mergeflow-bench` / `mergeflow-bench-v1.0.0` (`dataset_sha256=9edcf5c55f6039d9c4df8297cbe7eb2d9568a57f76c41476f61f1c4fb36bb2ca`).
2. **Task Split Identity:** `held_out`.
3. **Selected Repair Task IDs (6):** `MF-010`, `MF-011`, `MF-012`, `MF-013`, `MF-014`, `MF-015`.
4. **Control Task IDs (2):** `MF-016`, `MF-017` (`MF-018` separately excluded as `UNSUPPORTED`).
5. **Task-Family Identities (8 unique):** 1:1 distinct families per task (`0` shared families).
6. **Model Identifier:** `qwen2.5-coder:7b`.
7. **Model Digest:** `dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364`.
8. **Provider & Version:** `ollama` `0.40.19` (`127.0.0.1:11434`).
9. **Generation Settings:** `temperature=0.0`, `max_output_tokens=1800`, `num_ctx=12288`, `keep_alive="10m"`, `structured_json_format=True` (with bounded planner stagnation escalation `temperature=0.2` applied identically across strategies).
10. **Context Limits (`ContextBudgetSpec`):** `max_prompt_chars=12000`, `max_source_chars=4800`, `max_anchor_catalog_chars=1800`, `max_diff_chars=1800`, `max_graph_chars=1600`, `max_history_chars=1400`, `max_perf_chars=1200`.
11. **Prompt Version:** `cp5-prompts-v1.2.0`.
12. **Response Schema Version:** `cp5-schemas-v1.0.0` (`response_schemas_sha256` bound inside protocol hash).
13. **Repair Representation:** `ast-guided-v1`.
14. **Search Strategy Versions:** `S1-diff-seq-v2`, `S2-diff-joint-v2`, `S3-graph-seq-v2`, `S4-graph-joint-v2`.
15. **Allowed Tools (18):** Identical progressive read-only inspection + controlled diagnostic/repair action tools (`list_editable_symbols`, `inspect_source_anchor`, `read_symbol_source`, `list_files`, `read_file_lines`, `inspect_diff`, `inspect_test_requirements`, `inspect_current_candidate`, `inspect_anchor_neighbors`, `inspect_graph`, `inspect_interactions`, `inspect_dependencies`, `inspect_shared_resources`, `request_diagnostic`, `propose_candidate`, `evaluate_candidate`, `measure_queries`, `recommend_candidate`).
16. **Candidate Budget (`max_candidates`):** `4`.
17. **Model Call Budget (`max_model_calls`):** `12`.
18. **Validation Retry Budget (`max_validation_retries`):** `3`.
19. **Correctness Run Budget (`max_correctness_runs`):** `4`.
20. **Workload Run Budget (`max_workload_runs`):** `4`.
21. **Diagnostic Budget (`max_diagnostic_runs`):** `2`.
22. **Tool Call Budget (`max_tool_calls`):** `16`.
23. **Total Charged-Unit Budget (`max_total_units`):** `12`.
24. **Request Timeout:** `180.0s`.
25. **Run Deadline:** `450.0s`.
26. **Campaign Caps:** `max_live_runs=26`, `max_cumulative_charged_units=320`, `campaign_deadline_seconds=14400.0` (4 hours), strict sequential execution.
27. **Execution Image Identity:** `python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` (Docker Engine `29.6.1`, `network_disabled=True`, `read_only_root_fs=True`, `drop_all_capabilities=True`, non-root `65534:65534`, `allow_host_fallback=False`).
28. **Trusted Evaluator Identity:** `cp4-trusted-evaluator-v1`.
29. **Resource Measurement Convention:** `cp4-broker-query-count-v1` (zero broker vs `QueryCounter` drift).
30. **Final Acceptance Policy:** `query_budget_only` (binary query-budget pass under `IndependentFinalGrader` + `RECEIPT_VALID`).
31. **Statistical Analysis Plan:** Exact two-sided McNemar binomial test for `S4 vs S1` primary comparison; Holm-Bonferroni step-down adjustment across secondary pairs (`S3 vs S1`, `S4 vs S2`, `S2 vs S1`, `S4 vs S3`); 2×2 matched factorial contrasts (`graph_effect`, `feedback_effect`, `interaction`); seeded family-level bootstrap 95% CI (`bootstrap_resamples=2000`, `bootstrap_seed=202605`); resource efficiency reported both unconditionally and over jointly successful pairs with explicit selection-bias disclosure.
32. **Exclusion & Retry Rules + Randomization Seeds + Source Bindings:**
    - `order_seed=202605`, `base_model_seed=42`, `bootstrap_seed=202605`.
    - Latin-square balanced task schedule order: `[MF-015, MF-013, MF-011, MF-014, MF-010, MF-012]` (each block rotates all 4 strategies evenly), followed by controls `MF-016` and `MF-017`.
    - Retry rule: `max_infra_retries_per_run=1` ONLY for `FAILED_INFRASTRUCTURE` / `INTERRUPTED`, preserving earlier attempt directories; never retry `COMPLETED` or `FAILED_AGENT`.
    - SHA-256 checksums of all 14 core agent/evaluator/verification files plus `execution/candidate_worker.py`, `agents/strategies.py`, and `bench/runner.py` are locked in `checkpoints/CP5/experiment_manifest.json`.

---

## 5. Strict Campaign Freeze Guarantee (§73)

Once Chunk 1 of `mergeflow bench run --protocol checkpoints/CP5/held_out_protocol.json` starts:
- Zero modifications to source files, prompts, context budgets, model weights, task definitions, hidden tests, or acceptance rules are permitted.
- Resumptions (`mergeflow bench resume`) enforce cryptographic matching of `protocol_sha256`, `dataset_sha256`, `model_identifier`, and `model_digest` and will abort on any mismatch.
- Regardless of empirical scores (even if null, flat, negative, or mixed), all 26 scheduled outcomes will be preserved verbatim, verified against receipts, and analyzed scientifically without post-hoc held-out tuning.
