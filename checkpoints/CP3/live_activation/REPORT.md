# MergeFlow AI — CP3 Live Activation & End-to-End Verification Report

**Checkpoint Continuation:** CP3 Live Activation & End-to-End Verification  
**Protocol Version:** `cp3-live-activation-v1.0.0` ([activation_protocol.json](activation_protocol.json))  
**Preserved Mock Baseline:** [../REPORT.md](../REPORT.md), [../verification.json](../verification.json) *(untouched, zero SHA-256 drift)*  
**Updated CP3 Engineering Verdict:** **`CP3 CONDITIONAL PASS`** *(`49/50` gates `PASS`; `G23`, `G39`, `G41` promoted to `PASS`; `1` gate `G40` remains `NOT VERIFIED`)*  
**Updated CP3 Research Verdict:** **`LIVE PILOT EXECUTED — 0/3 SCENARIOS REPAIRED BY `qwen2.5:3b-instruct`** *(all `12` live `3B` candidate proposals failed strict unified-diff header/hunk/`git apply` checks before container execution)*  
**Independent Audit Status:** Deferred (implemented in Antigravity; OpenAI Codex comprehensive audit remains reserved for post-development)

---

## 1. Activated Local Services & Resolved Artifacts

Recorded in [runtime_capabilities.json](runtime_capabilities.json):

| Runtime Component | Observed Live Status | Exact Verified Identity / Configuration |
|---|---|---|
| **Docker Desktop** | Running (`29.6.1`, Desktop `4.82.0`) | Context `desktop-linux`, storage `overlayfs` (`io.containerd.snapshotter.v1`), Cgroup v2 |
| **Execution Image** | Pulled `python:3.11-slim` cleanly | Immutable ref `python@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` (`arm64`, `linux`, `45,904,911` B, `Python 3.11.18`) |
| **Ollama Service** | Running (`0.40.13`, `127.0.0.1:11434`) | CLI binary inside `/Applications/Ollama.app/Contents/Resources/ollama`; no additional models pulled |
| **Live Model** | Available & active | `qwen2.5:3b-instruct` (`3.1B`, `Q4_K_M`, digest `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b`, context `32768`) |
| **CLI Doctor** | `Live execution ready: True` | `.venv/bin/mergeflow agent doctor --container-image python@sha256:...` green |

---

## 2. Live Restricted Container Isolation & Evaluation Integrity (`G23` — `PASS`)

Recorded in [isolation_probes.json](isolation_probes.json):

### 2.1 Empirical Blocking Defect Discovered & Fixed Before Live LLM Code Execution
- **Stdout-Forgery Defect (`DEF-LIVE-01`):** Executing a harmless adversarial candidate (`print(forged_json); sys.exit(0)`) against the pre-activation `ContainerExecutionRunner` + `worker.py` returned `ExecutionStatus.COMPLETED` with forged `primary_cost=1, canary_reads=2`. Additionally, correctness connections in `phase_specs.py` lacked `GuardedSQLiteConnection`, and `tempfile.mkdtemp()` created `0o700` temp trees (`DEF-LIVE-02`).
- **Targeted Fixes:**
  1. Added ephemeral stdin `result_nonce` generated per invocation in `ContainerExecutionRunner.run_phase(...)` (via `docker run -i`, never written to `/eval_harness/task.json`), verified via `hmac.compare_digest` (`src/mergeflow/execution/container_runner.py`).
  2. Redirected candidate `sys.stdout` to `sys.stderr` during `execute_task(...)` after closing stdin in [worker.py](../../../src/mergeflow/execution/worker.py), preventing `print()` pollution or `sys.exit(0)` forgery.
  3. Wrapped dev/final correctness `:memory:` SQLite connections in `GuardedSQLiteConnection` inside [phase_specs.py](../../../src/mergeflow/execution/phase_specs.py).
  4. Added `make_mount_tree_readable` (`0o755` dirs, `0o644` files) across [workspace.py](../../../src/mergeflow/execution/workspace.py), [container_runner.py](../../../src/mergeflow/execution/container_runner.py), and [runner.py](../../../src/mergeflow/execution/runner.py).
  5. Added unit/subprocess regression tests in [tests/test_restricted_execution.py](../../../tests/test_restricted_execution.py).

### 2.2 All 15 Live Container Restrictions & 6 Integrity Checks Verified
- **Process & Capabilities:** In-container `os.getuid() == 65534`, `os.getgid() == 65534`, `CapEff == 0000000000000000`, `NoNewPrivs == 1`; `docker inspect` confirmed `User="65534:65534"`, `CapDrop=["ALL"]`, `SecurityOpt=["no-new-privileges:true"]`.
- **Network Disabled:** `HostConfig.NetworkMode="none"`; external TCP (`1.1.1.1:53`) raised `OSError: [Errno 101] Network is unreachable` and loopback HTTP (`127.0.0.1:11434`) failed with `Connection refused`.
- **Read-Only Root & Non-Exec `/tmp`:** `ReadonlyRootfs=true`; writes to `/`, `/workspace`, `/eval_harness`, and `/eval_harness/worker.py` failed with `OSError`; `/tmp` mounted `tmpfs rw,nosuid,nodev,noexec,size=65536k` allowed file creation while script execution failed with `PermissionError`.
- **Mounts, Secrets, Docker Socket & Env Vars:** `HostConfig.Mounts` showed ONLY `/workspace` (`ro`) and `/eval_harness` (`ro`); `/var/run/docker.sock`, `/run/docker.sock`, `/workspace/.git`, `/workspace/.env`, and `/src` reported absent; `/root/.ssh/.aws/.docker` denied (`PermissionError`); injected dummy host tokens (`MERGEFLOW_PROBE_SECRET`, `OPENAI_API_KEY`, `GITHUB_TOKEN`) were absent (`false`) inside the container.
- **Resource Limits, Timeouts, Output Caps & Cleanup:** `NanoCpus=1000000000` (`cpu.max="100000 100000"`), `Memory=268435456` (`memory.max="268435456"`), `PidsLimit=64` (`pids.max="64"`); `timeout_seconds=2.0` killed sleep at `2.0895s` with `status="timeout"` and `0` leftover containers; `max_output_bytes=2048` truncated 25 KB spam cleanly (`2071` B with `... [output truncated]`); `0` leaked `mergeflow_*` temp directories; original repo SHA-256 hash preserved unchanged (`True`); `allow_host_fallback=True` and missing image tags both refused cleanly (`ExecutionUnavailableError`).
- **Evaluation Integrity Live Probes:**
  - Pre-fix forgery candidate re-tested live in Docker post-fix -> **rejected** (`status="invalid_evidence"`, `payload=null`).
  - `set_trace_callback(None)` probe in `dev_workload` -> **blocked**, `canary_verified=true` (`2` canary reads preserved).
  - `enable_load_extension(True)` probe in `dev_correctness` -> **blocked** (`PermissionError`, `execution_valid=false`).
  - Dev container `/eval_harness/phase_spec.py` contains zero `mf001_final_multi_category` or CP1 candidate pools; `FINAL_EVALUATION` has zero search-retry transitions.
- **Residual Shared-Process Disclosure:** Candidate code and measurement functions (`worker.py` / `phase_spec.py`) still share one Python interpreter inside the ephemeral container under the declared constrained synthetic-fixture threat model. This is **not** a hardened adversarial sandbox against Python frame-introspection or native C memory attacks (CP4/future hardening scope).

---

## 3. Live Model Connectivity & Protocol Freeze (`G39` — `PASS`)

Recorded in [model_connectivity.json](model_connectivity.json) and [activation_protocol.json](activation_protocol.json):

- **Minimal Connectivity Calibration (`qwen2.5:3b-instruct`):**
  - `minimal_investigation_response`: `validation_status=valid`, `latency_ms=7885.878`, `usage=1014 in / 189 out (1203 total, provider_reported)`.
  - `minimal_repair_response`: `validation_status=valid` (valid JSON object; non-applicable diff), `latency_ms=19888.296`, `usage=965 in / 811 out (1776 total, provider_reported)`.
- **Frozen Protocol Justification (`cp3-live-activation-v1.0.0`):** Because a ~1k-token calibration call took ~8–20s (and full graph/branch-diff prompts reach ~5.3k–7.3k tokens), the protocol calibrated `request_timeout_seconds=90.0` (from `45.0`) and `max_wall_clock_seconds=360.0` (from `120.0`) **prior to running repair experiments**, keeping all search caps (`max_candidates=4`, `max_model_calls=12`, `max_validation_retries=4`, `max_correctness_runs=4`, `max_workload_runs=4`, `max_total_units=8`, `max_diagnostic_runs=2`, `max_tool_calls=24`, `max_duplicate_proposals=2`) identical to `DEFAULT_MATCHED_BUDGET`.

---

## 4. End-to-End Live Agent Runs & Defects Resolved (`G41` — `PASS`, `G40` — `NOT VERIFIED`)

Recorded in [live_experiments.json](live_experiments.json) and `checkpoints/CP3/live_activation/runs/`:

### 4.1 Preserved Pre-Fix Diagnostic Runs (Live Failures Leading to Real Implementation Fixes)
| Preserved Run ID | Observed Symptom | Root Cause Diagnosed & Corrected | Regression Test Added |
|---|---|---|---|
| `MF-001_graph-joint_76aba79e` | `INVALID_EVIDENCE` (`5.71s`, `5` calls, `4` retries); emitted `{}` 5 times identically (`67ms` cached replays) | (1) `ollama.py` used `"format": "json"` rather than `"format": request.response_schema` (`DEF-LIVE-03`); (2) `controller.py` retried identical prompts with `seed=42` and no error feedback (`DEF-LIVE-04`) | `test_ollama_provider_with_local_test_http_server`, `test_controller_injects_validation_feedback_and_bumps_seed_on_retry` |
| `MF-001_graph-joint_432cba9e` | `INVALID_EVIDENCE` (`259.46s`, `7` calls, `4` retries); investigation passed (`8.50s`), `req-02` had `parent_ref_mismatch`, `req-03..07` hit 1200-token truncation; ALL calls stuck at `input_tokens=2050` | Ollama default `num_ctx=2048` silently truncated the ~5.2k-token prompt (`authorized_sources` and `experiment_history` dropped, `DEF-LIVE-05`); fixed via `options.num_ctx=12288` + generic `PROMPT_VERSION="cp3-prompts-v1.0.1"` field format clarity + EOF `\n` normalization (`DEF-LIVE-06`) | `test_ollama_provider_with_local_test_http_server` (`num_ctx=12288`), `test_prepare_candidate_workspace_normalizes_missing_trailing_newline` |
| `MF-001_graph-sequential_12c48bc2` | `EXECUTION_UNAVAILABLE` (`31.76s`) mid-run at diagnostic probe despite passing startup | Docker Desktop `29.6.1` (`io.containerd.snapshotter.v1`) intermittently failed `docker image inspect python@sha256:...` (`No such image`) even while `docker image ls` & `docker run` succeeded (`DEF-LIVE-07`); added strict `docker image ls --digests --no-trunc` fallback | `test_inspect_execution_capabilities_handles_image_ls_digest_fallback` |

### 4.2 Complete Frozen-Protocol Live Experiments (`cp3-live-activation-v1.0.0`, `qwen2.5:3b-instruct`)
| Run ID | Scenario & Strategy | Final State (`Termination`) | Elapsed (s) | Calls / Retries | Diag Probes (Container) | Candidate Proposals -> Container Runs | Tokens (`in / out`, reported) |
|---|---|---|---|---|---|---|---|
| `MF-001_graph-joint_fe797786` | `MF-001` (`graph-joint`) | `BUDGET_EXHAUSTED` (`candidate_attempt_budget_exhausted`) | `154.84` | `5 / 0` | `1` (`probe_cache_read_update_read` -> **`PROBE_SUPPORTED`**, `before=1000`, `after=1000`) | `4` -> `0` (`missing_unified_diff_file_headers` x2, `duplicate_patch_hash` x1, `git apply` corrupt hunk counts `@@ -55,10 +55,12 @@` x1) | `33,530 / 3,193` |
| `MF-003_graph-joint_38de5614` | `MF-003` (`graph-joint`) | `BUDGET_EXHAUSTED` (`candidate_attempt_budget_exhausted`) | `298.72` | `6 / 1` | `1` (`probe_rec_stock_filter_and_queries` -> **`INCONCLUSIVE`**, unimplemented probe safely handled) | `4` -> `0` (`git apply` mismatch at `app/catalog.py:40` x1, `duplicate_patch_hash` x1, `missing_unified_diff_file_headers` x2) | `39,619 / 5,917` |
| `MF-001_graph-sequential_069e5f0f` | `MF-001` (`graph-sequential`) | `BUDGET_EXHAUSTED` (`candidate_attempt_budget_exhausted`) | `169.91` | `5 / 0` | `1` (`probe_cache_read_update_read` -> **`PROBE_SUPPORTED`**, `before=1000`, `after=1000`) | `4` -> `0` (`missing_unified_diff_file_headers` x3, `duplicate_patch_hash` x1) | `32,107 / 3,587` |

**Key Scientific & Engineering Takeaways:**
1. **Investigation & Container Diagnostics Work End-to-End:** With `num_ctx=12288` and schema enforcement, `qwen2.5:3b-instruct` accurately localized `MF-001` (`ProductStore.get_price` / `apply_bulk_adjustment` / `_price_cache <-> sql_table:products`), invoked the approved container diagnostic probe, and observed `PROBE_SUPPORTED` (`before=1000, after=1000`) inside isolated Docker. On `MF-003`, missing probe execution cleanly resolved to `INCONCLUSIVE`, and a schema validation retry (`req-02 -> req-03`) recovered cleanly.
2. **Primary Model Bottleneck (`G40 = NOT VERIFIED`):** Across 12 repair attempts in live mode, the 3.1B `qwen2.5:3b-instruct` model reliably identified the semantic cache bug clinically in prose/hypotheses (and even drafted near-complete Python logic inside candidate patches), yet consistently failed exact git unified-diff formatting (`---`/`+++` headers or exact hunk line-count arithmetic). Maintaining strict patch validation boundaries (without relaxing `git apply` or synthesizing patches on the model's behalf) resulted in `0` candidates passing `VALIDATING_PATCH` to execute correctness/workload phases (`correctness_runs = 0`, `workload_runs = 0`).

---

## 5. Gate Resolution Summary & Final CP3 Status

- **Gates Promoted to `PASS`:** `G23` (15 container isolation checks + 6 evaluation integrity checks live in Docker), `G39` (live Ollama calibration & multi-turn inference), `G41` (3 full frozen-protocol live runs + 3 preserved pre-fix runs recorded with complete provenance).
- **Gate Remaining `NOT VERIFIED`:** `G40` (container execution of *synthetic* patches passed in `G23`, and live LLM-triggered *diagnostic* probes ran in Docker across `3/3` protocol runs, but `0` actual LLM-generated candidate patches passed `git apply` pre-execution validation using `qwen2.5:3b-instruct`).
- **Updated CP3 Verdict:** **`CP3 CONDITIONAL PASS` (`49/50` gates `PASS`, `1/50` `NOT VERIFIED` [`G40`])**.
- **Automated Quality Checks:** `87/87` pytest tests passing (`83` baseline + `4` live-activation regression tests, with offline determinism guard in `tests/test_agent_integration.py`), `ruff check .` (`0` errors), `ruff format --check .` (`107` files formatted), `0` SHA-256 drift across all `82` historical `CP0`–`CP3` files.
- **Readiness for CP4:** Engineering infrastructure is ready for **CP4 (Security & Evaluation Integrity Hardening)** after developer authorization (for true multi-process container boundary separation between candidate code and measurement harness), while empirical multi-strategy research comparisons (`S1`–`S4`) should evaluate a stronger coding model (e.g., 7B–14B coder model or authorized larger model) and/or AST-level whole-function edit output alongside strict unified diffs before CP5 benchmarking.

---

**Scope Compliance:** Zero CP4 features started; zero unrelated Docker images or additional Ollama models downloaded; zero main-project Git commits or pushes performed (`git rev-parse HEAD` confirms unborn branch; `origin` unpushed).
