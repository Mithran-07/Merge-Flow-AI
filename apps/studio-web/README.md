# MergeFlow Studio Web (`apps/studio-web`)

React + TypeScript + Vite single-page developer application for **MergeFlow Studio** (**Evidence-driven AI integration engineering**).

## Architecture

- **Framework & Language:** React `18.3`, TypeScript `5.9` (`strict: true`, `@typescript-eslint/no-explicit-any: error`), Vite `5.4`, Tailwind CSS v4.
- **State & Visualization:** `@tanstack/react-query`, `react-router-dom` (10 routes), `@xyflow/react` (Change-Impact Graph & candidate refinement lineage graphs), `recharts` (benchmark/performance charts), `lucide-react`, and bundled offline `@fontsource/inter` + `@fontsource/jetbrains-mono`.
- **Loopback Security:** Same-origin session cookie (`mf_studio_session`) paired with `X-MergeFlow-Token` CSRF header on every mutating `POST`/`PATCH`/`DELETE` call (`src/api/client.ts`), plus native `EventSource` SSE streaming (`src/hooks/useEventStream.ts`).

## Scripts

```bash
cd apps/studio-web
npm install          # Install frontend dependencies
npm run dev          # Start Vite dev server (proxies /api to 127.0.0.1:8420)
npm run build        # Typecheck + build production dist/ bundle (served by mergeflow studio start)
npm run lint         # ESLint static check
npm run typecheck    # Strict TypeScript check
npm run test         # Vitest + React Testing Library unit/component tests
npm run test:e2e     # Playwright headless E2E suite against live Studio servers
```

## Provenance & Scientific Discipline

The UI enforces explicit `ProvenanceLabel` distinction across `HISTORICAL_LIVE_MODEL_RUN`, `NEW_LIVE_MODEL_RUN`, `CONTROLLED_REFERENCE_RUN`, `MOCK_TEST_RUN`, `STATIC_ANALYSIS_RESULT`, and `HISTORICAL_BENCHMARK_RESULT`, and preserves honest reporting of the CP5 held-out baseline (`0/24` verified repairs, `NO_DEMONSTRATED_ADVANTAGE`, `2` historical `MF-001` dev repairs).
