# MergeFlow Studio — UI Design System (`CP6`)

## 1. Visual Identity & Theme System

- **Default Mode:** Obsidian Dark (`--bg-canvas: #0a0d12`, `--bg-surface: #11161f`, `--bg-elevated: #171e2b`, `--border-subtle: #1f293a`, `--text-primary: #e8eef8`, `--accent-primary: #22d3ee`).
- **Secondary Mode:** Crisp Light (`html.light`, `--bg-canvas: #f4f7fb`, `--bg-surface: #ffffff`, `--accent-primary: #0284c7`), toggled live in the header and persisted via `PATCH /api/v1/settings`.
- **Typography:** Offline bundled `@fontsource/inter` (UI prose) and `@fontsource/jetbrains-mono` (commit SHAs, diffs, SQLite metrics, file paths, SSE payloads, tabular KPIs). Zero external font CDN calls.

## 2. Provenance & Verification Visual Grammar

Every run, chart, and table row explicitly renders a `ProvenanceLabel` pill (`HISTORICAL_LIVE_MODEL_RUN`, `NEW_LIVE_MODEL_RUN`, `CONTROLLED_REFERENCE_RUN`, `MOCK_TEST_RUN`, `STATIC_ANALYSIS_RESULT`, `HISTORICAL_BENCHMARK_RESULT`) and distinct semantic `EvidenceBadge` states so historical evidence, controlled baselines, mock runs, and live runs are never conflated.

## 3. Navigation, Responsiveness & Accessibility

- **10 Connected Routes:** Overview (`/`), Repositories (`/repositories`), Change Intelligence (`/intelligence`), Agent Runs (`/agents`), Repairs & Diffs (`/repairs`), Performance (`/performance`), Verification (`/verification`), MergeFlow-Bench (`/benchmarks`), Evidence & Receipts (`/evidence`), Settings & Runtime (`/settings`).
- **Responsive Verification:** Verified at `1440x900`, `1280x800`, `1024x768`, `768x1024`, and `390x844` mobile drawer mode with `document.documentElement.scrollWidth <= window.innerWidth`.
- **Accessibility:** Landmark regions (`<nav aria-label="Primary Navigation">`, `<header>`, `<main>`), keyboard-navigable table rows and modal `Escape` handling, high-contrast `:focus-visible` outlines, and `@media (prefers-reduced-motion: reduce)`.
