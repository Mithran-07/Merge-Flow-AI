# Software License Options (`PENDING_DEVELOPER_DECISION`)

No `LICENSE` file has been created and no `license` field is declared in `pyproject.toml`. Selection remains strictly **`PENDING_DEVELOPER_DECISION`**. *(Note: This summary outlines engineering considerations and is not legal advice.)*

## Distinct Component Scopes
1. **Original MergeFlow Source Code (`src/mergeflow/`, `tests/`, `apps/studio-web/src/`, `docs/`):** Authored for MergeFlow AI; eligible for permissive licensing (**MIT** or **Apache-2.0**) or retaining copyright ("All rights reserved") pending developer choice.
2. **Third-Party Python & npm Dependencies:** Governed individually by their upstream licenses (predominantly MIT, BSD-3-Clause, Apache-2.0, ISC; scanned under `audit/FINAL_CORRECTIONS/results/`). Note: Docker base image (`python:3.11-slim`) and local Ollama weights (`qwen2.5-coder:7b`, `qwen2.5:3b-instruct` stored outside the repo under `~/.ollama/models`) carry separate upstream distribution/weight terms and are **never** bundled in packages or Git commits.
3. **Showcase Media Production (`media/mergeflow-showcase/`):** Original Remotion/TypeScript source, Figma exports, and DSP WAV score are authored for MergeFlow AI, **however** the video renderer depends on `remotion@4.0.549`, `@remotion/cli@4.0.549`, and `@remotion/paths@4.0.549`, governed by the **non-OSI source-available Remotion License** (`Free` for individuals, non-profits, and <=3-employee companies; `Company License` required for larger for-profit entities). Finished MP4 outputs belong to the creator under Remotion's permitted output terms; third-party inclusion of Remotion scripts does not alter the developer's right to license original `MergeFlow-Core`/`Studio` code under MIT or Apache-2.0, provided the distinction is clearly disclosed.
4. **Bundled Typography (`@fontsource/inter`, `@fontsource/jetbrains-mono`, `@fontsource/space-grotesk`):** Distributed under SIL Open Font License `1.1` (`OFL-1.1`) alongside MIT package metadata; permits local bundling inside Vite/Remotion outputs while reserving font names.
5. **Protected Benchmark & Historical Artifacts (`src/mergeflow/bench/`, `src/mergeflow/pilot/`, `checkpoints/`):** Carry open-benchmark unblinding policy considerations detailed alongside `audit/FINAL_CORRECTIONS/DEVELOPER_DECISIONS.md`.

## Root Project License Options
| Option | Permissions | Attribution / Notices | Patent Provisions | Scope Compatibility |
|---|---|---|---|---|
| **Option A — MIT License** *(Recommended for simplicity)* | Broad permissive reuse, modification, commercial use | Retain copyright + MIT notice | None explicit | Clean for core + Studio; disclose Remotion & `OFL-1.1` cleanly in notices |
| **Option B — Apache License 2.0** *(Recommended for enterprise/patent clarity)* | Broad permissive reuse + explicit distribution terms | Retain copyright, `LICENSE`, `NOTICE`, and state modifications | Explicit patent grant + retaliation clause | Strong engineering default; clarify non-OSI Remotion scope for `media/` |
| **Option C — Private / Retain Rights Pending Decision** | All rights reserved (`UNLICENSED`) | Explicit copyright notice without grant | None | Required if benchmark assets remain unreleased until post-audit review |

## Media Showcase Publication Options
- **Media Option A (Recommended):** Publish finished approved MP4 showcase videos via **GitHub Release assets** (keeping `~133 MB` `.mp4` / `92 MB` `.wav` binaries out of Git object history) while retaining the Remotion production workspace either privately or with explicit Remotion License notices.
- **Media Option B:** Publish both application code and editable `media/mergeflow-showcase/` source with clear `Remotion License` + `OFL-1.1` third-party notices (excluding `node_modules/` and binary `.mp4`/`.wav` objects from Git).
- **Media Option C:** Publish only application code (`src/`, `apps/studio-web/`, `docs/`) + finished MP4 portfolio links externally (portfolio site / YouTube), keeping `media/mergeflow-showcase/` private.
