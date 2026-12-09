# CP7-UX 3D WebGL Architecture & Fallback Strategy

## 1. Compatibility & Code-Splitting Architecture
- **React 18 Pinning:** `apps/studio-web/package.json` pins React 18-compatible versions: `three@^0.170.0`, `@react-three/fiber@^8.18.0`, `@react-three/drei@^9.122.0` (`@types/three@^0.170.0`), preventing React 19 peer dependency conflicts.
- **Strict Lazy Isolation:** All Three.js / R3F modules are imported dynamically behind `React.lazy()`:
  - `MergeFlowNexusCanvas.tsx` (`5.10 kB` + shared `react-three-fiber.esm` `823.79 kB` + `OrbitControls` `35.67 kB`)
  - `SpatialGraphCanvas.tsx` (`11.18 kB`)
  - `VerificationSealCanvas.tsx` (`1.12 kB`)
  Routes that do not activate a 3D canvas (e.g., `Repositories`, `Agents`, `Repairs`, `Performance`, `Benchmarks`, `Evidence`, `Settings`) never download or parse WebGL chunks (`core_non_3d_js_bytes = 1,062,892 B` across non-3D chunks vs `lazy_3d_js_bytes = 876,862 B`).

## 2. Three Purposeful 3D Experiences
1. **`MergeFlowNexus` (`src/experiences/mergeflow-nexus/`):**
   - Visualizes `Branch X` (Azure `#387BFF`) and `Branch Y` (Violet `#8B5CF6`) curving through `Shared Dependency Prism` (`#22D3EE`) and conflict halo (`#FBBF24`) into the `TrustedEvaluator` verification prism (`CP1 -> CP2 -> CP3/CP5 -> CP4`).
   - Uses a single pooled `THREE.InstancedMesh` (`count = 42`) for packet trajectories (`SignalParticles`), `dpr={[1, 1.75]}`, geometry/material cleanup on unmount, Play/Pause & Camera Reset controls, and explicit **`Illustrative Showcase`** pilling.
2. **`SpatialGraphView` (`src/experiences/spatial-graph/`):**
   - Renders real backend CP2 Change-Impact Graph nodes (`Branch X`, `Branch Y`, `SQL_RESOURCE`, `CACHE_RESOURCE`, `SHARED_STATE`, unresolved/resolved edges) stratified vertically by AST/semantic layer.
   - Displays `<Html>` node inspection badges cleanly **on hover or selection only** to prevent overlapping text labels, synchronizes clicks with `Graph Node Inspector`, and coexists with `@xyflow/react` (`2D Flow`) and `Accessible Table`.
3. **`VerificationSeal` (`src/experiences/verification/`):**
   - Displays an octahedron-in-icosahedron geometric seal inside **The Verification Chamber**, colored and spun strictly from real verification verdict states (`#34D399` for `VERIFIED_FOR_SCOPE`, `#FB7185` for failures, `#FBBF24` for warnings).

## 3. Resilience, WebGL Loss Handling & jsdom Guard
- `detectWebGLSupport()` avoids triggering dummy canvas warnings under jsdom (`Vitest`) and falls back gracefully when WebGL is absent.
- Every `<Canvas>` registers a `webglcontextlost` listener (`e.preventDefault(); onContextLost()`) and wraps inside `WebGLErrorBoundary.tsx` so GPU driver/context loss seamlessly switches to interactive 2D SVG fallbacks without crashing React.
- Observed Headless Chromium metrics (`checkpoints/CP7_UX/results/rendering_metrics.json`): `webgl_active_on_overview = true`, `sample_frames = 54`, `avg_frame_ms = 16.67`, `estimated_fps = 60`.
