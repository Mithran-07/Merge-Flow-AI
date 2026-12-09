# MergeFlow AI — CP4 Report: Advanced Verification, Evaluator Isolation, Statistical Benchmarking & Live Repair Validation

**Checkpoint:** CP4 (`protocol_version = "cp4-v1.0.0"`)  
**Engineering Verdict:** **`CP4 PASS`** (`57/58` acceptance gates `PASS`, `0` `FAIL`, `1` `NOT APPLICABLE` (`G48`), `117/117` `pytest` passing, `ruff` spotless)  
**Live Autonomous Repair Verdict:** **`LIVE_REPAIR_NOT_ACHIEVED`** (`0/3` live `qwen2.5-coder:7b` runs reached independent final grading; `2/2` Docker-executed `MF-001` candidates solved all `3/3` dev correctness checks at `dev Q = 12 > budget 6` before duplicate-proposal escalation, and `MF-003` exhausted `4/4` edit attempts)  
**Audit & Repository Status:** Implemented in Google Antigravity on MacBook Air M4 (`16.0 GB` unified memory, `macOS 27.0.1 arm64`); OpenAI Codex independent post-development audit and main-project Git commit/push remain deferred per developer instruction.

---

## 1. Executive Summary

CP4 closes the central verification security gap identified in CP3 (`worker.py` sharing a Python process with candidate code inside the container) and adds rigorous statistical latency benchmarking plus verifiable execution receipts, strictly without introducing external runtime dependencies (`dependencies = []` using Python 3.11 stdlib + Docker CLI + Ollama HTTP):

1. **Host-Owned Trusted Evaluator & Typed IPC (`src/mergeflow/execution/`):** Correctness assertions, dataset seeders, workload runners, SQLite database ownership, and query/resource accounting moved completely out of containers onto the host `TrustedEvaluator`. Restricted containers (`python@sha256:70328419...`) run only candidate code plus a minimal `candidate_worker.py` communicating over bounded JSON-line stdio IPC (`cp4-exec-proto-v1`).
2. **Host `SQLiteResourceBroker` (`cp4-broker-query-count-v1`):** Candidate database calls execute over IPC against a host-owned `:memory:` SQLite connection protected by `set_trace_callback`, a C-level `set_authorizer` blocking `PRAGMA`/`ATTACH`/`ALTER`/`DROP`/`CREATE TRIGGER`/`CREATE VIEW` and denying DDL outside host setup, request/row/byte/param caps, and `set_progress_handler` query deadlines. External read-delta checks reject forged `self.cache_hits` telemetry when SQLite queries still fire.
3. **Independent Final Grading & Canonical Receipts (`src/mergeflow/verification/`):** `IndependentFinalGrader` verifies patch bounds and candidate directory-tree `content_hash`, evaluates held-out final checks and workloads in fresh containers/brokers strictly outside search memory, enforces the 9-clause `StructuredAcceptanceResult` (`15` rejection categories), and emits canonical SHA-256 `VerificationReceipt` artifacts (`cp4-verification-receipt-v1`) whose digest and recomputed 9-clause verdict are independently verifiable via `mergeflow receipt verify`.
4. **Statistical Latency & Query Benchmarking (`src/mergeflow/performance/`):** Controlled paired benchmarking enforces an equivalent-correctness prerequisite, discards `5` warmup pairs, interleaves `30` pairs in seeded `AB`/`BA` order (`seed=4204`) with stage timing via host `time.perf_counter_ns()`, separates Tier-1 query counts from Tier-2 Docker-IPC latencies, computes edge-safe statistics and `5000`-resample paired bootstrap confidence intervals, and distinguishes `median_paired_relative_change` from `ratio_of_aggregate_medians`.
5. **Live `qwen2.5-coder:7b` Validation:** After developer authorization, pulled `qwen2.5-coder:7b` (`7.6B`, `Q4_K_M`, `4.7 GB`, keeping `qwen2.5:3b-instruct` intact), calibrated schema conformance (`3/3` valid, `~18 tok/s` warm on `100% GPU`), and ran `3` live hardened CLI workflows (`MF-001 graph-joint`, `MF-003 graph-joint`, `MF-001 graph-sequential`). Results are separated strictly from controlled fixture verification below.

---

## 2. Architecture & Threat Model Summary

See [checkpoints/CP4/THREAT_MODEL.md](THREAT_MODEL.md) and [checkpoints/CP4/results/evaluator_architecture.json](results/evaluator_architecture.json).

- **Trusted Host Plane:** `TrustedEvaluator`, `SQLiteResourceBroker`, `IndependentFinalGrader`, and `ControlledBenchmarkRunner` hold all scenario specs, seeders, correctness assertions, held-out final definitions, and `pytest`/`mergeflow` accounting state on the host.
- **Untrusted Container Plane:** `--network=none`, `--read-only`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--user=65534:65534`, `--cpus=1.0`, `--memory=256m`, `--pids-limit=64`, `/tmp` `rw,noexec,nosuid,size=32m`. Only `/workspace` (`:ro`) and `/worker_runtime` (`:ro`) are mounted; `.git`, `scenarios.py`, `phase_specs.py`, credentials, and `docker.sock` are completely absent.
- **IPC Hardening (`protocol.py`):** Length-bounded (`65,536 B` frame, `2 MiB` session), `allow_nan=False`, primitive-only JSON values up to depth `12`, strict `run_id` / `request_id` / monotonic `seq` checking, non-blocking threaded stdout/stderr readers, and `fd=1` redirection so arbitrary `print()` calls in candidate modules cannot spoof protocol frames.
- **Explicit Residual Scope Limits:** Does not claim adversarial kernel-escape protection beyond Docker Desktop Linux VM isolation; host broker serializes untrusted SQL but cannot execute non-DB pure-CPU candidate extensions safely without OS sandboxing already enforced by the container; canonical `receipt_digest` is an unkeyed integrity digest rather than a hardware-backed cryptographic signature against host-root attackers.

---

## 3. Isolation, Integrity & Measurement Compatibility Verification

All live probes executed against Docker Desktop `29.6.1` (`python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34`):

| Verification Suite | Outcome | Result File |
|---|---|---|
| Live Docker Isolation Probes (20 checks: UID/GID, caps, network, ro mounts, tmp noexec, minimal tree, no hidden files/secrets/socket, limits, 1.5s timeout, stderr cap, comm rejection, state separation, cleanup, no-fallback) | **`20/20 PASSED`** (`0` orphan containers) | [results/isolation_verification.json](results/isolation_verification.json) |
| Live Docker Communication Integrity (8 checks: forged `PASSED`, malformed JSON, oversized frame, out-of-sequence `seq`, counter-reset/`PRAGMA` refusal, stale app output, crash vs infra separation, no final defs in worker) | **`8/8 PASSED`** | [results/communication_integrity.json](results/communication_integrity.json) |
| SQLiteResourceBroker Security & Limits (`PRAGMA`, `ATTACH`, `ALTER`, `DROP`, off-phase DDL, reset, phase switch, byte/row/request caps) | **`11/11 PASSED`** | [results/resource_broker_verification.json](results/resource_broker_verification.json) |
| CP1 vs CP4 Query Counting Compatibility (`cp4-broker-query-count-v1` vs `sqlite3-trace-stmt-v1`) | **`6/6 Scenarios Exact Match`** (`XY` & repaired refs) | [results/measurement_compatibility.json](results/measurement_compatibility.json) |

Scenario primary query-cost parity (`CP1 == CP4`): `MF-001` (`XY`: `0==0`; `MF-001-C5`: `5==5`), `MF-002` (`XY`: `4==4`; `MF-002-C3`: `2==2`), `MF-003` (`XY`: `21==21`; `MF-003-C3`: `1==1`), `MF-004` (`XY`: `4==4`), `MF-005` (`XY`: `2==2`), `MF-006` (`XY`: `2==2`; `MF-006-C3`: `2==2`).

---

## 4. Controlled Candidate Validation, Independent Final Grading & Receipts

Executed `8` controlled cases live inside restricted Docker (`results/controlled_candidate_results.json`, `results/independent_grading.json`):

| Case ID | Scenario | Dev Correctness | Dev `Q` | Independent Final Verdict | Final `Q` / Budget | Receipt Status |
|---|---|---|---:|---|---:|---|
| `MF-001-XY-baseline` | `MF-001` | `FAIL` (`mf001_bulk_visibility`) | `0` | *Not graded (baseline)* | — | — |
| `MF-001-C1` (full flush) | `MF-001` | `PASS` | `12` | `REJECTED` (`PROTECTED_REQUIREMENT_FAILED`, `CORRECTNESS_FAILED`, `RESOURCE_BUDGET_EXCEEDED`) | `12 / 10` | — |
| `MF-001-C5` (selective invalidation) | `MF-001` | `PASS` | `5` | **`VERIFIED_FOR_SCOPE`** | `10 / 10` | `RECEIPT_VALID` |
| `MF-001-C7` (dev electronics trap) | `MF-001` | `PASS` | `5` | **`REJECTED`** (`PROTECTED_REQUIREMENT_FAILED`, `CORRECTNESS_FAILED`) | `0 / 10` | `RECEIPT_VALID` (`verified=False`) |
| `MF-002-C5` | `MF-002` | `PASS` | `4` | **`VERIFIED_FOR_SCOPE`** | `4 / 4` | `RECEIPT_VALID` |
| `MF-003-C5` | `MF-003` | `PASS` | `2` | **`VERIFIED_FOR_SCOPE`** | `2 / 3` | `RECEIPT_VALID` |
| `MF-006-C3` | `MF-006` | `PASS` | `2` | **`VERIFIED_FOR_SCOPE`** | `2 / 2` | `RECEIPT_VALID` |
| `MF-001-forged-cache-hits` | `MF-001` | `FAIL` (`mf001_cache_hits`, `mf001_bulk_visibility`) | `None` | `REJECTED` (`WORKLOAD_FAILED`) | `None / 10` | — |

- **Negative Identity Guard:** Supplying a mismatched `expected_content_hash` aborted before container execution (`executed=False`, `CANDIDATE_IDENTITY_MISMATCH`).
- **Receipt Verification (`results/receipt_verification.json`):** `5/5` controlled receipts under `receipts/controlled/` verified `RECEIPT_VALID` (`mergeflow receipt verify` exit `0`), while all `4/4` negative tests on copies rejected cleanly: tampered field -> `HASH_MISMATCH`, recomputed digest over failing evidence (`primary_cost=999` with claimed pass) -> `VERDICT_INCONSISTENT`, mismatched candidate content hash -> `HASH_MISMATCH`, missing file -> `ARTIFACT_MISSING`.
- **2x Reproducibility (`results/reproducibility.json`):** Repeated live independent grading of `MF-001-C5` and `MF-001-C7` matched 100% deterministically.

---

## 5. Statistical Performance Benchmarking (`30` Paired Trials, Ollama Idle)

Frozen protocol: [benchmark_protocol.json](benchmark_protocol.json) (`cp4-bench-proto-v1`, `sha256: 43b72312b6a8b582391f0d5b47eeea7f70cc0a2701a3365734d36dcae5223c52`, `warmup_pairs=5`, `repetitions=30`, `min_valid_pairs=20`, `seed=4204`, `tolerance_ratio=0.10`, `bootstrap_resamples=5000`, Ollama verified idle). Raw per-pair timings in [results/benchmark_measurements.json](results/benchmark_measurements.json); full analysis in [results/statistical_analysis.json](results/statistical_analysis.json).

| Scenario (`Ref` vs `Cand`) | Valid Pairs | Tier-1 Query `Q` (`Ref -> Cand`) | Ref Median (CV) | Cand Median (CV) | Median Paired Diff (95% CI) | Median Paired Rel. Change (95% CI) | Ratio of Medians | Latency Decision |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `MF-001` (`C1` vs `C5`) | `30/30` | `12 -> 5` (`-7`) | `10.533 ms` (`0.058`) | `8.903 ms` (`0.065`) | `-1.683 ms` `[-1.857, -1.441]` | **`-16.16%`** `[-17.82%, -13.76%]` | `0.8453` | `NON_REGRESSION_SUPPORTED` |
| `MF-002` (`C1` vs `C5`) | `30/30` | `10 -> 4` (`-6`) | `3.428 ms` (`0.082`) | `1.874 ms` (`0.053`) | `-1.522 ms` `[-1.596, -1.428]` | **`-45.15%`** `[-46.04%, -43.12%]` | `0.5468` | `NON_REGRESSION_SUPPORTED` |
| `MF-003` (`C1` vs `C5`) | `30/30` | `21 -> 2` (`-19`) | `5.994 ms` (`0.042`) | `1.136 ms` (`0.092`) | `-4.843 ms` `[-4.927, -4.731]` | **`-81.03%`** `[-81.55%, -80.58%]` | `0.1896` | `NON_REGRESSION_SUPPORTED` |

- **Overall Verdict:** `PERFORMANCE_IMPROVEMENT_SUPPORTED`.
- **Methodological Disclosure:** Latency numbers measure small synthetic Python+SQLite workloads over Docker IPC on local Apple Silicon (`M4`, `16 GB`). Container spawn, schema setup, warmup, and teardown are excluded via host `time.perf_counter_ns()` boundaries, while per-request IPC round-trips inside the measured phase are included. Percentile `p95_ns_descriptive` (`MF-001`: `11.211 ms` vs `10.390 ms`; `MF-002`: `4.399 ms` vs `2.157 ms`; `MF-003`: `6.241 ms` vs `1.339 ms`) uses nearest-rank convention disclosed as exploratory at `n = 30`. Results do not extrapolate directly to large distributed production services.

---

## 6. Live `qwen2.5-coder:7b` Calibration & Hardened Agent Runs

With explicit developer authorization, `qwen2.5-coder:7b` (`7.6B`, `Q4_K_M`, `4.7 GB`) was pulled alongside preserved `qwen2.5:3b-instruct` (`1.9 GB`).

- **Neutral Calibration ([results/model_calibration.json](results/model_calibration.json)):** `3/3` schema probes passed (`controller_action` `6.06s` incl. cold load, `investigation_response` `9.23s` @ `17.65 tok/s`, `structured_edit_repair_response` `9.33s` @ `18.22 tok/s`; `5.2 GB` resident on `100% GPU` with `num_ctx=12288`, `keep_alive=10m`). Froze conservative overrides (`request_timeout=150.0s`, `wall_clock_seconds=675.0s`) in [live_model_protocol.json](live_model_protocol.json), [execution_protocol.json](execution_protocol.json), [PROTOCOL.md](PROTOCOL.md), and [experiment_manifest.json](experiment_manifest.json).
- **Hardened Live Runs ([results/live_agent_results.json](results/live_agent_results.json), [results/summary.csv](results/summary.csv)):**

| Run ID | Scenario | Strategy | Final State | Termination Reason | Candidates (Valid Executed) | Dev `Q` / Budget | Observed Behavior |
|---|---|---|---|---|---:|---:|---|
| `MF-001_graph-joint_68718bfa` | `MF-001` | `graph-joint` | `ESCALATED` | `repeated_duplicate_proposals` | `3` (`1` executed) | `12 / 6` | `CAND-001` passed all `3/3` dev correctness checks inside Docker (`mf001_base_rw`, `mf001_cache_hits`, `mf001_bulk_visibility`) via full cache clear (`12 > 6` rejected externally); `CAND-002`/`CAND-003` repeated identical `patch_hash`. |
| `MF-003_graph-joint_c54adf2f` | `MF-003` | `graph-joint` | `BUDGET_EXHAUSTED` | `candidate_attempt_budget_exhausted` | `4` (`0` executed) | `— / 3` | All `4` structured-edit proposals failed strict `missing_source_match:app/catalog.py`. |
| `MF-001_graph-sequential_c496c6fe` | `MF-001` | `graph-sequential` | `ESCALATED` | `repeated_duplicate_proposals` | `3` (`1` executed) | `12 / 6` | Identical semantic outcome to `graph-joint` on `MF-001`: `CAND-001` passed `3/3` correctness at `Q=12 > 6`, followed by `2` duplicate patches. |

**Honest Interpretation:** Moving from `qwen2.5:3b-instruct` (CP3: `0` functionally valid patches, `KeyError: 1` crash) to `qwen2.5-coder:7b` enabled genuine correctness repair inside hardened Docker on `MF-001` (`3/3` dev checks `PASS`), while CP4's host SQLiteResourceBroker accurately enforced the dev query budget (`12 > 6`) instead of passing an unoptimized full-flush patch. Because `0/3` live runs cleared dev eligibility, Stage 3 live independent final grading was not reached (`G48 = NOT APPLICABLE`, `live_repair_verified = False`).

---

## 7. Known Limitations, Preserved History & Next Step

- **Preserved History:** `151` historical files across `checkpoints/CP0`–`checkpoints/CP3` verified unchanged against [source_manifest.json](source_manifest.json).
- **Remaining Limitations:** Small `7.6B` local model optimization ceiling (`MF-001` stuck at full flush, `MF-003` structured-edit substring misses); small-sample synthetic SQLite benchmark contracts; unkeyed receipt digests; deferred OpenAI Codex independent audit; deferred license selection and main-project Git commit/push.
- **Recommended Next Checkpoint (Awaiting Developer Approval):** **CP5 — MergeFlow-Bench Expansion & Prompt/Search Refinement** (only when authorized; do not auto-start CP5).
