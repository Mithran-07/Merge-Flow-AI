# MergeFlow Studio — Local Security Model (`CP6`)

## Threat Boundaries & Implemented Controls

1. **Loopback Binding Only by Default:** `StudioConfig` refuses non-loopback `host` values unless explicitly overridden (`allow_non_loopback=True`).
2. **Host & Origin Filtering:** Middleware rejects non-loopback `Host` headers (`403 INVALID_HOST_HEADER`) and cross-site `Origin` headers on state-changing requests (`403 INVALID_ORIGIN`).
3. **Session Cookie + CSRF Protection:** `GET /api/v1/session` sets an `HttpOnly; SameSite=Strict` signed session cookie (`mf_studio_session`); all mutating routes require `X-MergeFlow-Token` verified via constant-time `hmac.compare_digest`.
4. **No Protected Test/Reference Exposure:** Protected final specs, hidden tests, held-out final checks, and reference repairs are never served via `/api/v1/benchmarks/*`, `/analyses/*`, or `/evidence/*`.
5. **Strict Repository Mode Separation:** Arbitrary local Git repositories registered under `AUTHORIZED_LOCAL_REPO` only allow read-only CP2 `ChangeIntelligenceEngine` analysis (`400 UNSUPPORTED_REPOSITORY_MODE` on agent launch). Unsupported textual conflict tasks (`MF-018`) are rejected (`400 UNSUPPORTED_SCENARIO`) and automatically excluded from campaign plans.
6. **Mandatory Hardened Container Execution:** `allow_host_fallback` remains `False`. Missing Docker/Ollama readiness blocks live Ollama runs (`503 EXECUTION_UNAVAILABLE`). Worker containers carry `mergeflow_studio_job_id` so job cancellation/shutdown reaps subprocesses and deletes owned containers cleanly.
7. **Traversal & Path Sanitization:** `validate_allowed_repo_path` rejects `..` segments and symlink escapes outside `allowed_repository_roots` (`403`/`400`), `validate_safe_repo_relative_path` blocks `.env`, `.git/`, `protected_specs`, secrets/keys (`400 INVALID_SOURCE_PATH`), and `sanitize_text_for_client` / `sanitize_payload` scrub local home/temp directories from API errors and downloaded artifacts.

Verified in `tests/test_studio_security.py` and `checkpoints/CP6/results/security_audit.json`.
