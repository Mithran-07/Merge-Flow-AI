# MergeFlow Studio — API v1 Contract (`CP6`)

All API endpoints are mounted under `/api/v1` and served on loopback (`127.0.0.1`). Mutating methods (`POST`, `PATCH`, `PUT`, `DELETE`) require valid loopback `Host`, matching `Origin` (or absent for non-browser CLI), valid `mf_studio_session` cookie, and matching `X-MergeFlow-Token` CSRF header.

| Group | Method & Path | Purpose & Status Codes |
|---|---|---|
| Session & Health | `GET /session` | Issues `mf_studio_session` cookie (`HttpOnly; SameSite=Strict`) + CSRF token (`200`) |
| Health & Runtime | `GET /health`, `GET /readiness?refresh=bool`, `GET /runtime/models`, `GET /runtime/capabilities` | Liveness, Docker + Ollama + SQLite readiness (`200`), installed models |
| Overview | `GET /overview`, `GET /overview/activity?limit=20` | Provenance-split metrics, CP5 `0/24` held-out & `NO_DEMONSTRATED_ADVANTAGE` status (`200`) |
| Repositories | `GET /repositories`, `POST /repositories`, `GET /repositories/{id}/refs`, `POST /repositories/{id}/analyses` | List benchmark & authorized local Git repos; register local repo (`201`/`403`/`400`); start CP2 analysis job (`202`) |
| Intelligence | `GET /analyses`, `GET /analyses/{id}/{graph,interactions,changes,source}` | Read CP2 Change-Impact Graph, heuristic interactions, changed symbols, and path-validated revision source (`200`/`400`/`404`) |
| Agent Runs & SSE | `GET /agent-runs`, `POST /agent-runs`, `GET /agent-runs/{id}`, `GET /agent-runs/{id}/events`, `GET /agent-runs/{id}/events/history`, `POST /agent-runs/{id}/cancel`, `GET /agent-runs/{id}/hypotheses`, `GET /agent-runs/{id}/candidates` | Bounded launch (`202`, `409` capacity, `503` unavailable, `400` local repo / `MF-018`), live SSE stream (`Last-Event-ID`/`after_seq`), cooperative cancellation (`200`) |
| Repairs & Lineage | `GET /agent-runs/{id}/candidates/{cid}`, `GET /agent-runs/{id}/candidates/{cid}/diff`, `GET /agent-runs/{id}/lineage` | Candidate diffs, validation/correctness/workload details, refinement graph (`200`) |
| Performance | `GET /performance/comparisons`, `GET /performance/comparisons/{cid}`, `GET /performance/comparisons/{cid}/samples` | CP4 controlled paired benchmarks (`MF-001` `12->5`, `MF-002` `10->4`, `MF-003` `21->2`) + bootstrap CIs + AB/BA pairs (`200`) |
| Verification | `GET /verification/results`, `GET /verification/results/{vid}`, `POST /verification/results/{vid}/review` | Structured verification matrix + local persisted human review markers (`200`) |
| Benchmarks | `GET /benchmarks/{dataset,tasks,tasks/{id},campaigns,campaigns/{id}/{results,statistics}}`, `POST /benchmarks/plans`, `POST /benchmarks/campaigns` | Public MergeFlow-Bench catalog (protected specs stripped), CP5 held-out scorecard, dry-run protocol planner (`MF-018` auto-excluded, `200`) |
| Evidence & Receipts | `GET /evidence`, `GET /evidence/receipts`, `POST /evidence/receipts/{rid}/verify`, `GET /evidence/artifacts/{aid}`, `GET /evidence/artifacts/{aid}/download` | Searchable artifact catalog, canonical SHA-256 `verify_receipt` verification, path-sanitized downloads (`200`) |
| Jobs & Settings | `GET /jobs`, `POST /jobs/controlled-test`, `GET /jobs/{jid}/{events,events/history}`, `POST /jobs/{jid}/cancel`, `GET /settings`, `PATCH /settings` | Subprocess job monitor/cancellation + persisted UI preferences (`200`/`202`) |
