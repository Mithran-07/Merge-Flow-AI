# MergeFlow AI — Consolidated Release Security Model (`CP7`)

This specification consolidates trust boundaries across `MergeFlow-Core` (`CP4` threat model), `MergeFlow Studio` (`CP6` local security model), and `CP7` release-hygiene controls.

## 1. Local-First Studio Boundary (`src/mergeflow/studio/`)

- **Loopback Binding Only:** Refuses non-loopback hosts unless overridden explicitly (`allow_non_loopback=False` default).
- **Host & Origin Guards:** Rejects non-loopback `Host` headers (`403 INVALID_HOST_HEADER`) and cross-site `Origin` headers on `POST`/`PATCH`/`PUT`/`DELETE` (`403 INVALID_ORIGIN`).
- **Session & CSRF Protection:** `GET /api/v1/session` sets an opaque random in-memory session cookie `mf_studio_session` (`HttpOnly; SameSite=Strict; Max-Age=28800`) and companion `mf_studio_csrf` cookie with an 8-hour default server TTL (`MERGEFLOW_STUDIO_SESSION_TTL_SECONDS`, expired sessions pruned automatically); mutating requests validate `X-MergeFlow-Token` via `hmac.compare_digest` and SSE event streams require a valid, unexpired `mf_studio_session`.
- **Authorized Path & Repo Isolation:** Local repos must resolve cleanly inside `allowed_repository_roots` (blocking `..` and symlink escapes with `400`/`403`); source reads reject `.env`, `.git/`, `secret`, `credential`, `.pem`, `.key`, `protected_specs`; error messages and downloads pass `sanitize_text_for_client`.
- **Execution Mode Separation:** `AUTHORIZED_LOCAL_REPO` repos never trigger LLM repair execution; only validated `CONTROLLED_BENCHMARK` tasks can invoke hardened worker containers.

## 2. Untrusted Candidate Execution Boundary (`src/mergeflow/execution/`)

- **Host-Owned Evaluation Plane:** `TrustedEvaluator`, `SQLiteResourceBroker`, `IndependentFinalGrader`, correctness assertions, dataset seeders, and `set_trace_callback` counters remain exclusively on the host.
- **Hardened Container Plane:** Candidate modules run inside `--rm --init -i --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges:true --user=65534:65534 --cpus=1.0 --memory=256m --pids-limit=64` containers (`python@sha256:70328419...`), with `/workspace:ro` + `/worker_runtime:ro` only — zero `.git`, Docker socket, specs, or credentials. `allow_host_fallback = False` is strictly enforced.
- **IPC & SQL Broker Protections:** Bounded JSON-lines stdio (`cp4-exec-proto-v1`, `allow_nan=False`, max `65,536` B frame / `2 MiB` session, `fd=1` redirected to `stderr`), C-level SQLite `set_authorizer` denying `PRAGMA`/`ATTACH`/`ALTER`/`DROP`/`CREATE TRIGGER`, and `set_progress_handler` query deadlines.
- **Job Scoped Cleanup:** Studio tags containers with `mergeflow_studio_job_id=<id>` so cancellation/shutdown terminates worker groups, reaps PIDs, and removes only Studio-owned containers (`0` orphans observed).

## 3. Explicitly Disclosed Residual Limitations

MergeFlow AI **does not claim**:
1. Adversarial multi-tenant kernel sandboxing (relies on Docker Desktop Linux VM isolation).
2. Enterprise multi-user RBAC or safe public internet hosting (single-developer loopback instance only).
3. Universal resistance against indirect prompt injection inside analyzed source text.
4. Cryptographic non-repudiation (receipts use unkeyed canonical SHA-256 digests checking internal consistency, not hardware-backed asymmetric signatures).
