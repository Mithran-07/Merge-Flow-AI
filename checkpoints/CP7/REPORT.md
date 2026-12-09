# MergeFlow AI — Checkpoint 7 (CP7) Release Engineering & Audit-Readiness Report

- **Release Candidate Version:** `v0.1.0-rc.1` (Python `0.1.0rc1`, Frontend `0.1.0-rc.1`)
- **CP7 Engineering Verdict:** `CP7 PASS — READY FOR INDEPENDENT AUDIT`
- **Independent Audit Status:** `PENDING_CODEX_AUDIT`
- **License Status:** `PENDING_DEVELOPER_DECISION`
- **Publication Status:** `NOT_PUBLISHED`
- **Platform Tested:** macOS `27.0.1` (`arm64`, MacBook Air M4 16 GB), Python `3.11.15`, Node `v24.22.1`, npm `11.19.1`, Docker `29.6.1`, Ollama `0.40.19` (`qwen2.5-coder:7b` `dae161e27b0e`, `qwen2.5:3b-instruct` `357c53fb659c`)

---

## 1. Executive Summary

CP7 finalizes **MergeFlow AI** (`MergeFlow-Core`, `MergeFlow-Bench`, and `MergeFlow Studio`) into a cleanly packaged, clean-install-verified, documented, security-scanned local release candidate (`v0.1.0-rc.1`) ready for independent audit by **OpenAI Codex**.

In strict accordance with repository rules and developer directives:
- No Git `user.name` or `user.email` was configured, `HEAD` remains unborn (`0` commits, `0` tags), and nothing was pushed or published.
- No license file or SPDX classifier was assigned (`PENDING_DEVELOPER_DECISION`, see `docs/LICENSE_OPTIONS.md`).
- OpenAI Codex's independent audit was prepared (`docs/AUDIT_HANDOVER.md`, `docs/CODEX_FINAL_AUDIT_PROMPT.md`) and **left unexecuted** (`PENDING_CODEX_AUDIT`).
- All `673` historical evidence files across `checkpoints/CP0`–`checkpoints/CP6` remain byte-for-byte unchanged (`0` drifts, `0` missing), including negative held-out results (`0/24`, `LIVE_REPAIR_FAILED`, `NO_DEMONSTRATED_ADVANTAGE` on `HYP-A`–`HYP-C`).

---

## 2. Pre-CP7 Snapshot, Baseline & Gate Reconciliation

1. **Recoverable Snapshot:** `tmp/cp7_pre_snapshot/` + `checkpoints/CP7/pre_cp7_source_manifest.json` (`273` active files + `673` CP0–CP6 historical files, `snapshot_recoverability_verified = true`).
2. **Baseline Regression:** `checkpoints/CP7/results/cp6_regression.json` captured the initial CP6 baseline cleanly (`183 passed` pytest, `219` Ruff files, `6` Vitest, `2` Playwright E2E, `13` PNGs, live Studio `MF-001` run `MF-001_graph-joint_studio_558382d6` `22/22` events `BUDGET_EXHAUSTED`).
3. **CP6 Gate Reconciliation:** `checkpoints/CP7/results/cp6_gate_reconciliation.json` audited `13` operational capabilities: cancellation/PID reaping, watchdog timeout, interrupted-job recovery, SSE `Last-Event-ID` dedup, loopback Host/Origin/CSRF/session auth, traversal/symlink rejection, sanitized artifact download, protected spec exclusion, live Ollama+Docker run, and browser reload persistence (`VERIFIED`); Studio benchmark dry-run vs execution separation (`INTENTIONALLY_UNSUPPORTED` in Studio UI); separate frontend asset build (`IMPLEMENTED_SEPARATE_BUILD`); and `protected_specs.py` co-location (`DEVELOPER_APPROVAL_REQUIRED`).

---

## 3. Packaging & Clean-Install Reproducibility

- **Versioning & Profiles:** `pyproject.toml` (`0.1.0rc1`, `[project].dependencies = []`, `[studio]` and `[dev]` optional groups, license omitted), `src/mergeflow/__init__.py` (`__version__ = "0.1.0rc1"`, `CURRENT_CHECKPOINT = "CP7"`), `apps/studio-web/package.json` (`0.1.0-rc.1`).
- **Python Build (`checkpoints/CP7/results/python_packaging.json`):**
  - Wheel: `dist/mergeflow-0.1.0rc1-py3-none-any.whl` (`478,258` B, `142` files, `sha256: eae8184ccda018e6175be981240c4281ded178761ee06e4608a47b419c2c7a0e`, `0` forbidden leaks; `frontend_dist_included = false`).
  - Sdist: `dist/mergeflow-0.1.0rc1.tar.gz` (`496,913` B, `218` files, `sha256: 99956c5948983c89f31fe450afe101e8404d87dfa81ca917e011faad17655dfb`, `0` forbidden leaks).
- **Platform Lockfiles (`checkpoints/CP7/results/dependency_resolution.json`):** `requirements/{core.txt, studio.lock.txt, dev.lock.txt, full.lock.txt, README.md}` explicitly scoped to `darwin-arm64 (macOS 27.0.1) / Python 3.11.15` (`42` packages resolved in dev+studio `.venv`).
- **Frontend Lazy Bundle (`checkpoints/CP7/results/frontend_packaging.json`):** Route-level `React.lazy()` + `<Suspense>` in `apps/studio-web/src/App.tsx`; built `17` JS chunks (`894,757` B JS total, largest chunk `index-CV9ywz9U.js` `629,242` B / `183.73 kB` gzipped), `82,981` B CSS, `83` local font files, `0` external URLs.
- **Clean-Install Validation (`checkpoints/CP7/results/clean_install_*.json`):**
  - Core wheel outside repo: `import fastapi` blocked (`core_profile_excludes_web_stack = true`); `mergeflow --version`, `--help`, `doctor`, `scenarios list` all exited `0`.
  - Clean full profile: `tests/test_smoke.py tests/test_studio_security.py` -> `10 passed, 1 warning in 10.65s`.
  - Isolated frontend: `npm ci`, `typecheck`, `vitest`, `build` all exited `0`.
  - Fresh Studio startup (`--simulate-unavailable`): `health: ok (CP7)`, `ready_for_live_execution: false`, `ready_for_static_analysis: true`, ingested `55` historical runs & `18` tasks, ran live `MF-001` CP2 (`24` graph nodes), verified historical receipt (`RECEIPT_VALID`), exited cleanly on `SIGTERM`.

---

## 4. Documentation, Screenshots, Security & Audits

- **Documentation Suite (`README.md` + `docs/`):** Complete 18-document technical, user, CLI, API, reproducibility, troubleshooting, security, benchmark, research report, research limitations, demo script, portfolio, license options, release notes, audit handover, and standalone Codex audit prompt set.
- **Curated Screenshots (`checkpoints/CP7/results/screenshot_review.json`):** `9` PNGs copied cleanly into `docs/assets/screenshots/` and `checkpoints/CP7/screenshots/` while keeping `checkpoints/CP6/screenshots/` untouched.
- **Security & Secret Hygiene (`checkpoints/CP7/results/{security_review,secret_scan}.json`):**
  - First-party self-review passed across Studio boundary, Docker execution boundary, and evidence boundary.
  - Scan of `970` active text files + CP7 results found `0` leaked secrets and `0` personal macOS paths after sanitizing 4 tool stdout path strings inside `cli_verification.json` and `final_regression.json` to `<REPO_ROOT>` / `<USER_HOME>`.
- **Dependencies, Advisories, License & Publication (`checkpoints/CP7/{dependency_inventory,license_review,publication_inventory}.json`, `dependency_audit.json`):**
  - `pip-audit`: marked `NOT_RUN` (tool not installed in `.venv`; core has `[]` dependencies).
  - `npm audit --json`: `8` advisories (`2` critical `vitest`/`tinypool`, `2` high `react-router`/`vite`, `4` moderate `@vitest/mocker`/`esbuild`/`react-router-dom`/`vite-node`), disclosed without breaking upgrades.
  - `publication_inventory.json`: explicitly flags co-location of reference fixes & final grading assertions inside `src/mergeflow/bench/{protected_specs.py, tasks_extra.py}` and `src/mergeflow/pilot/scenarios.py` (`PROTECTED_RESEARCH`) so Codex & the developer can decide publication packaging before any push.

---

## 5. Final Verification & Zero-Drift Manifests

- **Full Python Suite (`final_regression.json`):** `.venv/bin/python -m pytest -q` -> **`183 passed, 1 warning in 380.83s (0:06:20)`** (`0` failed, `0` skipped); `ruff format --check .` -> `234 files already formatted`; `ruff check .` -> `All checks passed!`.
- **Full Frontend & Browser Suite (`final_regression.json` & `browser_verification.json`):** `npm run lint` (`rc=0`), `npm run typecheck` (`rc=0`), `npm run test` (`6 passed`), `npm run build` (`1.34s`), `npx playwright test` against `0.1.0-rc.1` lazy Studio (`127.0.0.1:8425` / `8426`) -> **`2 passed, 0 skipped, 0 unexpected (8.93s)`** with `MERGEFLOW_E2E_SCREENSHOT_DIR` isolation preserving `checkpoints/CP6/screenshots/`.
- **CLI & Receipts (`cli_verification.json`, `receipt_verification.json`):** `13/13` CLI commands exited `0`; `4/4` verified CP4 & CP5 Phase B receipts returned `RECEIPT_VALID` (`held_out_receipts_count = 0`).
- **Historical Integrity (`historical_integrity.json`):** **`673/673` CP0–CP6 artifacts matched (`0` drifts, `0` missing).**
- **Frozen RC Manifest (`release_candidate_manifest.json`):** `1,001` files indexed; digest `672db5970193e657a3bbb31819be58349df8af454d68f18eddee956dbc560598`.
- **Final Git State (`git_state.json`):** `HEAD` unborn (`rc=128`), `commits_created = 0`, `tags_created = 0`, `pushed_to_remote = false`, `local_config_has_user_identity = false`.

---

## 6. Known Unresolved Items & Stop Rule

1. **`PENDING_CODEX_AUDIT`:** Independent Codex audit (`docs/CODEX_FINAL_AUDIT_PROMPT.md`) intentionally left unexecuted.
2. **`PENDING_DEVELOPER_DECISION`:** No `LICENSE` assigned yet (`docs/LICENSE_OPTIONS.md`).
3. **`NOT_PUBLISHED`:** No main commit, push, tag, or package publication executed.
4. **Scientific & Security Disclosures:** 7.6B held-out `0/24` floor effect, `pip-audit = NOT_RUN`, `8` `npm audit` findings, macOS `arm64` single-OS validation scope, unsigned SHA-256 receipts, Docker Desktop VM boundary, and `PROTECTED_RESEARCH` co-location conflict.

**STOP RULE APPLIED:** CP7 stops cleanly at `CP7 PASS — READY FOR INDEPENDENT AUDIT`.
