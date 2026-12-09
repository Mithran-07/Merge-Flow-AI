# MergeFlow AI — CP4 Threat Model & Trust Boundaries

**Checkpoint:** CP4 — Advanced Verification, Evaluator Isolation, Statistical Performance Benchmarking and Live Repair Validation  
**Status:** Active Execution Threat Model (Honest Bounded Scope — Not Universal Adversarial Sandboxing)

---

## 1. Explicit Trust Classification

### Untrusted Inputs & Execution Subjects
All of the following are treated strictly as untrusted data or unverified execution subjects:
1. LLM responses (both raw text and schema-validated JSON).
2. Generated structured source edits (`StructuredFileEdit`) and unified diffs.
3. Candidate repository source files (`XY` merged + patched source inside `/workspace`).
4. Candidate function return values, instance attributes, stdout, and stderr.
5. Inter-process JSON protocol messages emitted by `candidate_worker.py` (`RESOURCE_REQUEST`, `APPLICATION_RESULT`, `APPLICATION_ERROR`, etc.).
6. Candidate-reported claims (self-reported cache hits without external verification, timings, query counts, or status flags).
7. Candidate-raised exceptions and tracebacks.
8. Analyzed repository comments, docstrings, and markdown files.

### Trusted Host Components
All of the following execute outside the candidate container on the host controller boundary:
1. `BoundedAgentController` and frozen protocol/manifest definitions (`cp4-exec-proto-v1`, `cp4-broker-query-count-v1`).
2. `TrustedEvaluator` (host-side correctness assertions, persistent DB state queries, diagnostic checks, workload driver, monotonic `time.perf_counter_ns()` timing).
3. `SQLiteResourceBroker` (exclusive owner of the in-memory `sqlite3.Connection`, SQLite C-level authorizer, progress deadline handler, and `set_trace_callback` query counter).
4. `AcceptanceGate` (`evaluate_structured_acceptance`) and `IndependentFinalGrader`.
5. `VerificationReceipt` serializer and `verify_receipt` independent integrity checker.

---

## 2. Process, Filesystem, and IPC Trust Boundaries

| Boundary | CP3 Baseline (Shared Process) | CP4 Hardened Architecture |
|---|---|---|
| **Evaluator & Assertions** | `worker.py` + `phase_spec.py` shared Python process inside Docker with candidate modules | `TrustedEvaluator` owns all checks, assertions, workloads, and expected outputs **outside** the container |
| **SQLite Connection & Counter** | Candidate received `GuardedSQLiteConnection(raw_conn)` wrapping real `sqlite3.Connection` in same process | Real `sqlite3.Connection` lives **exclusively on host** inside `SQLiteResourceBroker`; container receives only JSON-RPC `BrokerProxyConnection` |
| **Container Mounts** | `/workspace:ro` + `/eval_harness:ro` (included `phase_spec.py` dev/final check code) | `/workspace:ro` (patched candidate source only) + `/worker_runtime:ro` (`candidate_worker.py` only — **zero** test checks, expectations, specs, or evaluator source) |
| **Inter-Process Channel** | Single-shot stdin nonce + stdout final JSON envelope | Strict versioned JSON-lines (`cp4-exec-proto-v1`, `allow_nan=False`) over attached `stdin`/`stdout` with private fd-duplicated protocol pipe inside worker so `print()` writes to `stderr` |
| **Correctness & Performance Acceptance** | Nonce verified stdout JSON envelope from in-container `worker.py` | External host assertions over returned values **and** host DB state + external broker `QueryCounter` statement counts; self-reported success messages rejected |

---

## 3. Enforced Resource, Communication & Execution Controls

- **Container Runtime:** `--rm --init -i --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges:true --user=65534:65534 --cpus=1.0 --memory=256m --pids-limit=64 --tmpfs=/tmp:rw,noexec,nosuid,size=64m`, allowlisted env (`PYTHONUNBUFFERED`, `PYTHONDONTWRITEBYTECODE`, `PYTHONHASHSEED`), no Docker socket, no `.git`, no host secret files, immutable image digest, `allow_host_fallback=False`.
- **Protocol Limits (`ProtocolLimits`):** max single frame `65,536` B, max cumulative bytes `2,097,152` B, max evaluator operations `256`, max resource requests `128`, per-op timeout `10.0s`, overall experiment deadline `30.0s`, capped `stderr` draining (`65,536` B), strict `(run_id, request_id, seq)` matching, duplicate & out-of-sequence frame rejection.
- **SQLite Broker Protections:** C-level `conn.set_authorizer` denying `ATTACH`, `DETACH`, `PRAGMA`, `DROP_TABLE`, `ALTER_TABLE`, `CREATE_TRIGGER`, `CREATE_VIEW`, `CREATE_VTABLE`, and denying schema DDL outside `"setup"` phase; `set_progress_handler` deadline; bounded SQL bytes (`8192`), params (`64`), `executemany` rows (`256`), result rows (`500`), result bytes (`65,536`); candidate cannot call `begin_phase` or `reset_counters`.

---

## 4. Explicitly Declared Residual Limitations

CP4 makes **no** claim of universal adversarial hardening or formal security completeness. Specifically:

1. **Docker Runtime & Host Kernel:** Container isolation relies on Docker Desktop (`linuxkit` VM) and the Linux/macOS kernel; kernel/container runtime zero-days or hypervisor vulnerabilities remain outside scope.
2. **Shared Hardware & Local DoS:** Passively cooled Apple Silicon M4 (`16 GB` RAM) shares CPU, memory bandwidth, and thermal envelope across host OS, Docker Desktop, and Ollama inference.
3. **Alternate Non-DB Compute Paths:** `SQLiteResourceBroker` accounts accurately for operations traversing the designated brokered SQLite database connection (`cp4-broker-query-count-v1`). Arbitrary non-DB Python computation (e.g., pure-memory loops or synthetic cache-counter increments) is bounded by container CPU/memory/timeout limits and tested behaviorally, with CPU-bound cost reflected in Tier-2 latency benchmarks rather than SQL query counts. On `MF-001`, cache effectiveness (`mf001_cache_hits`) is verified externally via both `store.cache_hits >= 1` and zero SQLite read delta on repeated lookup.
4. **Native Extensions & Unsupported SQLite Features:** Pure-stdlib synthetic fixtures do not exercise custom C-extension loading (`enable_load_extension` disabled), SQL triggers, virtual tables, multi-connection locking, or nested cursors kept open concurrently across interleaving writes (unsupported operations are explicitly rejected and logged).
5. **Synthetic Fixture Scope & Overfitting:** Passing `MF-001`–`MF-006` held-out final checks establishes correctness and efficiency only within the declared scenario contracts, not across arbitrary real-world repositories.
6. **Unsigned Digest Receipts:** `VerificationReceipt` uses canonical SHA-256 digests to detect accidental corruption or partial tampering; an attacker with write access to both artifacts and receipt files can recompute unkeyed digests cleanly (cryptographic signing keys remain out of CP4 scope).
