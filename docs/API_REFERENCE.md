# MergeFlow Studio — API v1 Reference

Base prefix: `/api/v1` (loopback `127.0.0.1:8420` only). Interactive schema available locally at `/api/v1/docs` when Studio is running.

## Authentication & Request Safety

- **Session Bootstrap (`GET /api/v1/session`, Read-Only):** Sets an opaque random in-memory session cookie `mf_studio_session` (`HttpOnly; SameSite=Strict; Max-Age=28800`, 8-hour default server TTL configurable via `MERGEFLOW_STUDIO_SESSION_TTL_SECONDS`) and companion `mf_studio_csrf` cookie, and returns `csrf_token`. Never commit or publish captured cookies/tokens.
- **Mutating Requests (`POST`, `PATCH`, `PUT`, `DELETE`):** Must supply valid loopback `Host`, valid matching `Origin` (or omitted for CLI calls), valid `mf_studio_session` cookie, and matching `X-MergeFlow-Token` header verified via constant-time `hmac.compare_digest`.
- **Error Envelope (`ErrorEnvelope`):** Structured `{ "error": { "code", "message", "request_id", "details" } }` with host user/temp paths redacted.

## Endpoint Matrix

| Group | Endpoint | Method | Access | Behavior & Constraints |
|---|---|---|---|---|
| Session | `/api/v1/session` | `GET` | Read | Issues loopback session cookie + CSRF token (`200`). |
| Health / Runtime | `/api/v1/health` | `GET` | Read | App metadata, active checkpoint (`FINAL-CORRECTIONS`), uptime (`200`). |
| Health / Runtime | `/api/v1/readiness?refresh=bool` | `GET` | Read | Live check for Docker, Ollama, worker, SQLite (`200`). |
| Health / Runtime | `/api/v1/runtime/models` | `GET` | Read | Lists local installed Ollama models; auto-pull disabled (`200`). |
| Health / Runtime | `/api/v1/runtime/capabilities` | `GET` | Read | Python version, hardened image, job caps, limitations (`200`). |
| Overview | `/api/v1/overview`, `/api/v1/overview/activity` | `GET` | Read | KPI totals, `0/24` held-out status, strategy comparison, recent activity (`200`). |
| Repositories | `/api/v1/repositories` | `GET` | Read | Lists benchmark repos (`CONTROLLED_BENCHMARK`) & registered local repos (`AUTHORIZED_LOCAL_REPO`). |
| Repositories | `/api/v1/repositories` | `POST` | State | Registers local Git repo strictly under `allowed_repository_roots` (`201`, `403`, `400`). |
| Repositories | `/api/v1/repositories/{id}/refs` | `GET` | Read | Resolves `B`, `X`, `Y`, `XY` commit SHAs cleanly (`200`). |
| Repositories | `/api/v1/repositories/{id}/analyses` | `POST` | State | Launches CP2 read-only static analysis worker (`202`). |
| Intelligence | `/api/v1/analyses/{id}/{graph,interactions,changes,source}` | `GET` | Read | Serves CP2 graph, heuristic interactions, changed symbols, and path-validated source (`200`/`400 INVALID_SOURCE_PATH`/`404`). |
| Agents & SSE | `/api/v1/agent-runs` | `GET` | Read | Lists ingested & Studio agent runs filterable by provenance/strategy (`200`). |
| Agents & SSE | `/api/v1/agent-runs` | `POST` | State | Launches bounded `ollama` or `mock` run (`202`). Refuses `AUTHORIZED_LOCAL_REPO` (`400`), `MF-018` (`400`), full queue (`409`), unready runtime (`503`). |
| Agents & SSE | `/api/v1/agent-runs/{id}/events` | `GET` | Stream | SSE stream supporting `after_seq` & `Last-Event-ID` replay deduplication (`200`). |
| Agents & SSE | `/api/v1/agent-runs/{id}/cancel` | `POST` | State | Writes `cancel.sentinel`, triggers cooperative stop, PID reap & container cleanup (`200`). |
| Repairs | `/api/v1/agent-runs/{id}/candidates/{cid}{,/diff}`, `/lineage` | `GET` | Read | Candidate patches, unified/incremental diffs, and lineage graph (`200`). |
| Performance | `/api/v1/performance/comparisons/{id}{,/samples}` | `GET` | Read | CP4 paired stats, Bootstrap 95% CIs, and 30 AB/BA sample rows (`200`). |
| Verification | `/api/v1/verification/results` | `GET` | Read | Structured verification verdicts & conditions (`200`). |
| Verification | `/api/v1/verification/results/{id}/review` | `POST` | State | Stores local human review sign-off in SQLite (`200`). Never mutates Git. |
| Benchmarks | `/api/v1/benchmarks/{dataset,tasks,campaigns*}` | `GET` | Read | Dataset summary, 18 public tasks (protected assertions stripped), CP5 scorecard (`200`). |
| Benchmarks | `/api/v1/benchmarks/plans` | `POST` | Compute | Dry-run SHA-256 protocol generator (`executed_runs=0`, auto-excludes `MF-018`, `200`). |
| Benchmarks | `/api/v1/benchmarks/campaigns` | `POST` | Blocked | Intentionally unsupported via web UI; directs heavy multi-hour campaigns to CLI `mergeflow bench run`. |
| Evidence | `/api/v1/evidence`, `/api/v1/evidence/receipts` | `GET` | Read | Artifact catalog and receipts (`200`). |
| Evidence | `/api/v1/evidence/receipts/{id}/verify` | `POST` | Read+Audit | Invokes core `verify_receipt`, records timestamp (`200`). |
| Evidence | `/api/v1/evidence/artifacts/{id}/download` | `GET` | Read | Streams path-sanitized artifact download (`200`/`403`/`404`). |
| Jobs / Settings | `/api/v1/jobs*`, `/api/v1/settings` | `GET`/`POST`/`PATCH` | Read/State | Subprocess job listing, controlled test job (`POST /jobs/controlled-test`), cancellation, and persisted UI settings. |
