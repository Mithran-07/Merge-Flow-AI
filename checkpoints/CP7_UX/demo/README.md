# CP7-UX MergeFlow Studio Interactive Demo & Walkthrough

> **Note on Video Capture Tooling:** Headless Chromium's bundled `ffmpeg` helper is not installed in the offline Playwright browser cache (`~/Library/Caches/ms-playwright/ffmpeg-*/ffmpeg-mac`), so an MP4/WebM screen recording was not auto-encoded. Instead, this folder provides a deterministic Playwright walkthrough script plus the complete 18 high-resolution PNG captures under `checkpoints/CP7_UX/screenshots/after/`.

## Quick Live Demo (MacBook Air M4 / macOS)

1. Start MergeFlow Studio on loopback:
   ```bash
   .venv/bin/mergeflow studio ingest --json
   .venv/bin/mergeflow studio start --host 127.0.0.1 --port 8420
   ```
2. Open `http://127.0.0.1:8420` in Chrome/Safari/Arc.
3. Optional automated verification walkthrough:
   ```bash
   STUDIO_URL=http://127.0.0.1:8420 node checkpoints/CP7_UX/demo/walkthrough_script.mjs
   ```

## Curated Showcase Sequence (`checkpoints/CP7_UX/screenshots/after/`)

1. **`01_overview_dark_1440.png`** — Prism Nexus Observatory Hero (live WebGL 3D `MergeFlow Nexus` + `Illustrative Showcase` label + honest `Held-Out 0/24` framing).
2. **`04_intelligence_2d.png` -> `05_intelligence_3d.png`** — Change Intelligence `@xyflow/react` 2D Flow -> R3F `SpatialGraphCanvas` with hover AST inspection and `B/X/Y/XY` source viewer.
3. **`06_agents_mission_control.png` -> `07_agent_timeline_focus.png`** — Agent Runs Mission Control (logical `Investigator` / `Joint Reconciler` roles, bounded budget gauges, honest Docker/Ollama blocker disclosure, and chronological trace timeline).
4. **`08_repairs_diff_lineage.png`** — Candidate Refinement Lineage graph + AST-guided incremental vs unified patch comparison.
5. **`10_performance_lab.png`** — CP4 `30/30` paired AB/BA latency & SQLite query reduction charts (`12->5`, `10->4`, `21->2`, `CONTROLLED_REFERENCE_RUN`).
6. **`11_verification_chamber.png`** — The Verification Chamber (WebGL `VerificationSealCanvas` + 9-clause acceptance condition matrix + SQLite-persisted Human Review Sign-off).
7. **`12_benchmarks_heldout.png`** — `MergeFlow-Bench` 18-task scorecard (`0/24` held-out honest reporting) + Planning-Only Frozen Protocol Generator (`EXECUTED=0`).
8. **`13_evidence_receipts.png`** — Live SHA-256 `RECEIPT_VALID` verification & sanitized artifact explorer.
9. **`16_overview_light_1440.png` / `17_mobile_overview_390.png` / `18_overview_reduced_svg_fallback.png`** — Porcelain Light mode, `390x844` mobile layout (`0px` overflow), and `prefers-reduced-motion` SVG convergence fallback.
