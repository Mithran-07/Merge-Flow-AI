# MergeFlow AI — CP7 Release Candidate Checklist (`v0.1.0-rc.1`)

- **Verdict:** `CP7 PASS — READY FOR INDEPENDENT AUDIT`
- **Release Candidate Version:** `v0.1.0-rc.1` (Python `0.1.0rc1`, npm `0.1.0-rc.1`)
- **Audit Status:** `PENDING_CODEX_AUDIT`
- **License Status:** `PENDING_DEVELOPER_DECISION`
- **Publication Status:** `NOT_PUBLISHED`

## Release-Readiness Checklist

- [x] **Pre-CP7 recoverable snapshot & SHA-256 manifest created:** `tmp/cp7_pre_snapshot/` + `checkpoints/CP7/pre_cp7_source_manifest.json` (`273` active files, `673` CP0–CP6 historical files).
- [x] **CP6 acceptance gates reconciled (`G01`–`G72`):** `checkpoints/CP7/results/cp6_gate_reconciliation.json`.
- [x] **Consistent RC versioning applied across code, frontend, and docs:** `0.1.0rc1` / `0.1.0-rc.1`, `CURRENT_CHECKPOINT = "CP7"`.
- [x] **Core stdlib profile (`dependencies = []`) preserved separately from `[studio]` and `[dev]`:** Verified via outside-repo wheel install (`import fastapi` fails in core venv).
- [x] **Platform-labeled lockfiles generated (`macOS 27.0.1 arm64 / Python 3.11.15`):** `requirements/{core.txt, studio.lock.txt, dev.lock.txt, full.lock.txt, README.md}`.
- [x] **PEP 517 Python wheel & sdist built and inspected:** `dist/mergeflow-0.1.0rc1-py3-none-any.whl` (`478,258` B, `142` files, `0` leaks) & `dist/mergeflow-0.1.0rc1.tar.gz` (`496,913` B, `218` files, `0` leaks).
- [x] **Frontend lazy code-splitting build verified offline (`npm ci`, `lint`, `typecheck`, `test`, `build`):** `17` JS chunks (`index` vendor `629.23 kB` / `183.73 kB` gzipped), `0` external URLs.
- [x] **Isolated clean-install verification passed outside repo:** Python wheel core CLI (`rc=0`), full smoke/security (`10 passed`), frontend `npm ci` + build (`rc=0`), loopback Studio `--simulate-unavailable` (`health`, `55` historical runs, `MF-001` CP2 `24` nodes, `RECEIPT_VALID`, `SIGTERM`).
- [x] **Documentation & curated screenshot suite complete:** `README.md` + `docs/` 18 deliverables + `9` curated PNGs (`docs/assets/screenshots/`).
- [x] **Security, secret, dependency, license & publication audits recorded:** `0` real secrets & `0` personal paths across `970` scanned files; `8` `npm audit` findings & `pip-audit = NOT_RUN` disclosed; `PROTECTED_RESEARCH` evaluator co-location flagged in `publication_inventory.json`.
- [x] **Draft local CI workflow created:** `.github/workflows/ci.yml` (`REMOTE_CI_NOT_RUN`).
- [x] **Final regression & browser verification passed after RC edits:** `183 passed` pytest (`380.83s`), `ruff` `234` files, Vitest `6/6`, Playwright `2/2` E2E specs (`8.93s`) with `MERGEFLOW_E2E_SCREENSHOT_DIR` isolation, `13/13` CLI commands, `4/4` receipts `RECEIPT_VALID`.
- [x] **Zero historical artifact drift confirmed:** `673/673` CP0–CP6 files match `pre_cp7_source_manifest.json` (`0` drifts, `0` missing).
- [x] **Frozen RC manifests & Codex audit package written:** `release_candidate_manifest.json` (`1,001` files, digest `672db597...`), `evidence_manifest.json`, `docs/AUDIT_HANDOVER.md`, `docs/CODEX_FINAL_AUDIT_PROMPT.md`.
- [ ] **OpenAI Codex independent audit executed:** **DEFERRED** (`PENDING_CODEX_AUDIT`).
- [ ] **Software license selected by developer:** **DEFERRED** (`PENDING_DEVELOPER_DECISION`, `docs/LICENSE_OPTIONS.md`).
- [ ] **Git author identity configured / initial commit / push / tag / release:** **DEFERRED** (`HEAD` unborn, `NOT_PUBLISHED`).
