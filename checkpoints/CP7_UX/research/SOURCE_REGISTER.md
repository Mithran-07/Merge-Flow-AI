# CP7-UX Research Source Register (Verified Accesses Only)

All references below were retrieved directly via `search_web` during CP7-UX preparation on `2026-12-05`. Note: web search returned grounded summaries with HTTP redirect URLs noted explicitly where present.

| ID | Topic / Category | Source Domain / Publisher | Verified Key Takeaway for MergeFlow Studio |
|---|---|---|---|
| `SRC-01` | 3D React 18 Compatibility | `pmnd.rs` (`@react-three/fiber`) | `@react-three/fiber` v8 (`8.18.0`) targets `react >=18 <19`; v9+ requires React 19. |
| `SRC-02` | 3D Helper Ecosystem | `pmnd.rs` / `github.com` (`@react-three/drei`) | `@react-three/drei` v9 (`9.122.0`) pairs with R3F v8 + React 18 (`v10+` requires React 19). |
| `SRC-03` | 3D GPU Performance | `threejs.org`, `pmnd.rs`, `hontran.dev`, `dev.to` | Cap `dpr={[1, 2]}`, use `InstancedMesh` / shared geometries, pause offscreen via `frameloop="demand"`/`invalidate()`, handle `webglcontextlost`/`webglcontextrestored`, dispose GPU buffers cleanly. |
| `SRC-04` | WebGL Network Graphs | `metadesignsolutions.com`, `vrmeup.com`, `threejsdemos.com` | Minimize draw calls (`InstancedMesh`), throttle pointer raycasting, keep layout math deterministic or offloaded cleanly. |
| `SRC-05` | Creative WebGL Aesthetics | `awwwards.com`, `framer.com` | Deep dark canvases + restrained luminous accents + custom noise/fresnel WebGL focal geometry + technical grotesque/monospace pairing (`Space Grotesk` + `JetBrains Mono`). |
| `SRC-06` | React Motion Architecture | `motion.dev`, `npmjs.com` (`motion/react`) | `motion` (`15.0.1`) supports React 18 (`^18.0.0`), provides `LazyMotion` + `domAnimation` + `m.*` (`~5 KB` footprint vs `~33 KB` full bundle) and `useReducedMotion()`. |
| `SRC-07` | Font Licensing & Bundling | `npmjs.com`, Fontsource (`@fontsource/space-grotesk`) | `@fontsource/space-grotesk` (`5.3.0`) is `OFL-1.1` licensed and self-hostable offline alongside `@fontsource/inter` and `@fontsource/jetbrains-mono`. |
| `SRC-08` | DevTool Design Systems | `muz.li`, `open-design.ai`, `getdesign.md`, `shadcn.io` (Linear / Vercel / Raycast patterns) | Communicate elevation through surface luminance stepping (near-black to layered slate) + hairline translucent borders + restrained chromatic CTA focus + keyboard-first `Cmd+K` command palettes. |
| `SRC-09` | Agent Observability UX | `langchain.com` (LangSmith), `arize.com` (Phoenix), `braintrust.dev` (Langfuse) | Split-pane span tree timeline + detail inspector, semantic span color-coding (LLM vs Tool vs Retrieval vs Verification), actor swimlanes (`Investigator` / `Reconciler`), experiment evaluation linkage. |
| `SRC-10` | Branch & Diff Visualization | `gitkraken.com` (+ Sentry / Datadog patterns cited in search) | Color-coded branch swimlanes (`Branch X` vs `Branch Y`), state-glyph commit nodes, clean line-stitched diffs, collapsible diff hunks, split-pane log/trace drawers. |
| `SRC-11` | WCAG 2.2 AA Accessibility | `wcag22aa.org`, `iaapaudit.com`, `aaardvarkaccessibility.com`, `getstark.co` | Minimum `4.5:1` text contrast, `3:1` UI graphics contrast, `2px` high-contrast focus outlines (`Focus Not Obscured`), non-color status indicators, chart data-table alternatives, single-pointer alternatives for drag views, `@media (prefers-reduced-motion: reduce)`. |
| `SRC-12` | React Bundle & Perf Hygiene | Local skill `react-best-practices` | Lazy-load heavy 3D/chart/graph routes (`bundle-dynamic-imports`), avoid barrel bloat, hoist shared config out of `useFrame`/render loops. |
