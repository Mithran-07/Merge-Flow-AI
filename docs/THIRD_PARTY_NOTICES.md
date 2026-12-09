# MergeFlow AI — Third-Party Notices & License Attribution

**MergeFlow AI** original source code, documentation, benchmark definitions, and project-created visual assets in this public snapshot are licensed under the **[MIT License](../LICENSE)** (`Copyright (c) 2026 Mithran A`), as summarized in [`NOTICE`](../NOTICE). External dependencies, bundled fonts, local-only media tooling, container images, and model weights retain their own separate licenses and terms:

## 1. Python Dependencies (`MergeFlow-Core` vs. Optional `[studio]` & `[dev]`)

- **MergeFlow-Core (`src/mergeflow/`):** Zero third-party PyPI runtime dependencies (`[project].dependencies = []` in `pyproject.toml`); uses Python `>=3.11` standard library only.
- **Optional `[studio]` & `[dev]` (`requirements/full.lock.txt`, `29` packages):**
  - `fastapi`, `starlette`, `pydantic`, `pydantic-core`, `typing-extensions`, `anyio`, `sniffio`, `idna`, `httpx`, `httpcore`, `h11`, `click`, `pytest`, `ruff`, `pluggy`, `iniconfig`, `packaging` — permissive open-source licenses (MIT / BSD / Apache-2.0 / PSF).
  - `uvicorn`, `watchfiles`, `websockets`, `python-dotenv` — BSD / MIT.
  - `certifi` — MPL-2.0 (distributed unmodified as a package dependency).

## 2. Frontend Dependencies (`apps/studio-web/package.json`)

- **UI & Visualization:** `react`, `react-dom`, `react-router-dom`, `@tanstack/react-query`, `@xyflow/react`, `recharts`, `lucide-react`, `tailwindcss` — MIT.
- **Bundled Offline Typography:** `@fontsource/inter`, `@fontsource/jetbrains-mono` — **SIL Open Font License 1.1 (`OFL-1.1`)** (text files MIT). Bundled locally with zero external CDN requests.
- **Dev & Test Tooling:** `vite`, `vitest`, `@vitejs/plugin-react`, `@playwright/test`, `eslint`, `typescript` (`Apache-2.0`), `jsdom` (`MIT`), `@testing-library/*` (`MIT`).

## 3. Showcase Media Tooling (`media/mergeflow-showcase/`)

- **Remotion (`remotion@4.0.549`, `@remotion/cli`, `@remotion/paths`):** Governed by the **Remotion License (Non-OSI Source-Available)** — free for individuals and qualifying entities; commercial company use above Remotion thresholds requires a Remotion Company License (`media/mergeflow-showcase/node_modules/remotion/LICENSE.md`). **Not covered by MIT or Apache-2.0.**
- **Audio & Design Assets:** `MergeFlow_Showcase_Score.wav` is an original deterministic NumPy + FFmpeg synthesis (`compose_score.py`); Figma design assets (`BNU1ccnFaqGzB7AwQ7H0fo`) and screenshots are original MergeFlow AI assets. See [`media/mergeflow-showcase/production/ASSET_LICENSES.md`](../media/mergeflow-showcase/production/ASSET_LICENSES.md).

## 4. External Runtimes & Model Weights (Not Redistributed)

- **Docker Base Image (`python:3.11-slim@sha256:70328419...`):** Subject to Python PSF / Debian upstream container image terms; pulled locally by the user and **not** bundled inside this repository.
- **Local LLM Weights (`qwen2.5-coder:7b`, `qwen2.5:3b-instruct` via Ollama):** Subject to upstream Qwen / Ollama model license terms; **no model weights are redistributed** in this repository.
- **Benchmark Materials:** Controlled synthetic integration tasks under `benchmarks/` and `src/mergeflow/bench/` are original MergeFlow-authored synthetic Python/SQLite scenarios (`mergeflow-bench-v1.0.0`).
