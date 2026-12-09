# CP7-UX Frontend Security & Supply-Chain Review

## 1. Preserved Studio Security Controls
- **Zero Backend Boundary Changes:** Loopback-only FastAPI bind (`127.0.0.1`), `Host`/`Origin` enforcement, `HttpOnly; SameSite=Strict` session cookies, `X-MergeFlow-Token` CSRF protection on mutations (`studio.test.tsx`), `allow_host_fallback=False`, `400 UNSUPPORTED_REPOSITORY_MODE` on local repos, and protected final-spec exclusion remain completely intact (`src/mergeflow/studio/` unmodified).
- **Strict Offline Font & Asset Self-Hosting:** Zero external CDNs (`fonts.googleapis.com`, `unpkg.com`, `cdn.jsdelivr.net`). `@fontsource/space-grotesk`, `@fontsource/inter`, `@fontsource/jetbrains-mono`, and `public/mergeflow-mark.svg` are 100% locally bundled.
- **No Arbitrary `dangerouslySetInnerHTML` or Script Injection:** Diff viewers, command palette items, SVG scenes, and `<Html>` hover pills in `SpatialGraphCanvas` rely exclusively on React-escaped JSX text nodes.
- **Bounded Client Persistence:** Only non-sensitive visual/UI settings (`mergeflow_theme`, `mergeflow_ux_prefs_v1`, `mergeflow_api_prefs_v1`) use `localStorage`; session CSRF/auth state stays server-controlled.

## 2. Dependency Audit Summary (`checkpoints/CP7_UX/results/dependency_audit.json`)
- **Command Run:** `cd apps/studio-web && npm audit --json`
- **Advisory Count:** `8` total advisories inherited/present in npm lockfile (`2` critical: `vitest`, `tinypool`; `2` high: `react-router`, `vite`; `4` moderate: `@vitest/mocker`, `esbuild`, `react-router-dom`, `vite-node`).
- **New CP7-UX Runtime Dependencies (`three`, `@react-three/fiber`, `@react-three/drei`, `motion`, `@fontsource/space-grotesk`):** **`0` reported advisories** (`runtime_dependency_advisories = []`).
- **Known Limitations:** `pip-audit` remains `NOT_RUN` (tool absent in offline `.venv`), and `npm audit` `vite`/`vitest`/`react-router-dom` advisories remain disclosed rather than overridden via major-version breaking upgrades (`vitest@5` / `react-router@7`).
