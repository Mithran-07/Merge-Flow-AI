# MergeFlow AI — Engineering & Verification Evidence Ledger (`v0.1.0-rc.3`)

This ledger consolidates experimental observations, security verification, and audit provenance across **MergeFlow-Core**, **MergeFlow-Bench**, and **MergeFlow Studio** (`0.1.0rc3`, checkpoint `FINAL-CORRECTIONS`).

> **Verification Authority Distinction:**
> - **Independent Codex Audit (`v0.1.0-rc.2`):** Covered `100` gates (`84 PASS`, `14 FAIL` across `F-001`–`F-014`, `2 NOT VERIFIED` for live Docker probes `F-012A` & `pip-audit` `F-012B`), verdict **`AUDIT_PASS_WITH_REQUIRED_CORRECTIONS`**.
> - **Targeted Corrections & Verification (`v0.1.0-rc.3`):** Implemented and **`FIRST_PARTY_VERIFIED`** by Antigravity. Independent post-correction Codex re-verification was **waived by the developer**.

---

## 1. Empirical Evaluation Ledger (Historical Baseline Preserved)

| Stage | Scope & Configuration | Measured Outcome | Scope Caveats |
|---|---|---|---|
| **CP1 Pilot Robustness** | Fixed vs. randomized candidate pools (`checkpoints/CP2/results/cp1_robustness.json`) | Fixed-order `4/4 vs 1/4` collapsed to `24/40 vs 23/40` randomized, and `1/4 vs 1/4` anonymized | Demonstrated sensitivity to candidate ordering and author refinement hints; not proof of LLM repair advantage. |
| **CP2 Change Intelligence** | `12` synthetic Python + SQLite fixtures (`checkpoints/CP2/results/graph_ablation.json`) | Graph-assisted **`72.73%` precision / `100%` recall** vs Diff-only **`45.45%` precision / `62.5%` recall** | Evaluated on controlled synthetic fixtures; `cp2-heuristic-rank-v1` scores are non-probabilistic. |
| **CP4 Controlled Reference Performance** | Human-authored naive vs. efficient implementations across `30` seeded `AB`/`BA` Docker IPC pairs per scenario (`seed=4204`) | `MF-001`: `12→5` queries (**`16.16%`** latency reduction); `MF-002`: `10→4` (**`45.15%`**); `MF-003`: `21→2` (**`81.03%`**) | Controlled reference baselines measuring human-authored repairs, **not** autonomous LLM discoveries. |
| **CP5 Phase B Development** | `qwen2.5-coder:7b` + `ast-guided-v1` + `cp5-prompts-v1.2.0` on familiar `MF-001` | **`2` verified repairs** (`dev Q=5/6`, `final Q=10/10`, `RECEIPT_VALID`); Calibration `MF-007`–`MF-009`: **`0/4`** | Excluded from held-out numerator; single familiar task family only. |
| **CP5 Held-Out Matched Campaign** | `24` frozen runs (`MF-010`–`MF-015` x `S1`–`S4`) + `2` controls under `qwen2.5-coder:7b` | **`0/24` verified repairs** (`0/6` each in `Diff-Sequential`, `Diff-Joint`, `Graph-Sequential`, `Graph-Joint`); **`2/2`** held-out controls accurate | **`LIVE_REPAIR_FAILED`** & **`NO_DEMONSTRATED_ADVANTAGE`** across `HYP-A`/`HYP-B`/`HYP-C`; all-zero outcomes do not prove strategy equivalence (`7B` floor effect). |
| **CP6 Studio Live Demo** | Bounded `MF-001` Ollama `qwen2.5-coder:7b` run (`MF-001_graph-joint_studio_558382d6`) | Completed `BUDGET_EXHAUSTED` (`229.1s`, `3` model calls, `22/22` SSE/persisted events, unverified) | Validates end-to-end hardened Studio job/SSE/Docker execution pipeline. |

---

## 2. `v0.1.0-rc.3` First-Party Verification Summary (`FINAL-CORRECTIONS`)

| Verification Gate | Command / Scope | Observed Result |
|---|---|---|
| **Full Python Suite** | `.venv/bin/python -m pytest -q` | **PASS (`186 passed, 0 failed, 0 skipped`)** |
| **Python Format & Lint** | `ruff format --check .` & `ruff check .` | **PASS (`274 files already formatted`, `0` lint issues)** |
| **Frontend Lint & Typecheck** | `npm run lint && npm run typecheck` (`apps/studio-web`) | **PASS (`0` ESLint/TS errors)** |
| **Frontend Vitest Suite** | `npm run test` (`apps/studio-web`, Vitest `5.1.2`) | **PASS (`11 / 11` across `2` test files)** |
| **Playwright Browser E2E** | `npx playwright test` (isolated Studio `18437`/`18438`) | **PASS (`2 / 2` E2E specs, `12` screenshots)** |
| **Live Docker Security & Grader (`F-012A`)** | Docker `29.10.1` (`python:3.11-slim@sha256:70328419...`), `use_subprocess_transport=False` | **PASS** (`uid/gid=65534`, `EROFS`, `EACCES` noexec, `ENETUNREACH`, `CapDrop=ALL`, `no-new-privileges`, `4` grader cases, `0` leftover containers) |
| **Dependency Vulnerability Audits** | `npm audit --json` & `pip-audit 2.10.1` (`requirements/full.lock.txt`) | **PASS (`0` npm advisories; `0` Python advisories across 28 third-party packages)** |
| **Receipts, Leakage & Clean Installs** | `verify_receipt`, `build_sanitized_task_export`, isolated Core & Studio venvs | **PASS (`7/7` receipts valid, `3/3` tampers rejected, `18/18` leakage-clean, Clean Core & Locked Studio port `18439` passed)** |

See [`docs/RESEARCH_REPORT.md`](RESEARCH_REPORT.md) and [`docs/RESEARCH_LIMITATIONS.md`](RESEARCH_LIMITATIONS.md) for complete methodology details and threats to validity.
