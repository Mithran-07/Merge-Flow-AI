# CP7-UX Performance & Bundle Report

## 1. Before vs. After Build Artifact Metrics (`checkpoints/CP7_UX/results/performance_comparison.json`)

| Metric | CP7 Baseline (`v0.1.0-rc.1`) | CP7-UX Redesign (`v0.1.0-rc.2`) | Delta / Notes |
|---|---|---|---|
| Total JS (`dist/assets/*.js`) | `894,757 B` | `1,939,754 B` | `+1,044,997 B` total (includes lazy Three.js/R3F/drei) |
| Non-3D Core + Route JS | `894,757 B` | `1,062,892 B` | Core + Motion + Cmd+K + UI shell (`~168 kB` net addition) |
| Lazy 3D Runtime JS (on-demand only) | `0 B` | `876,862 B` | `react-three-fiber.esm` (`823.79 kB`) + `OrbitControls` (`35.67 kB`) + 3 scene chunks |
| Total CSS (`dist/assets/*.css`) | `82,981 B` | `98,010 B` | `+15,029 B` (Prism Nexus tokens + glass/split utilities) |
| Font Assets (`.woff`/`.woff2`) | `1,178,144 B` | `1,384,244 B` | Added local `@fontsource/space-grotesk` (`+206,100 B`) |
| Dist Asset Files | `101` | `123` | Lazy code chunks + bundled Space Grotesk font weights |

## 2. Observed Route Load & Rendering Telemetry
- **Overview Load (`/`):** `946 ms` (down from `1,712 ms` baseline capture, reflecting lazy chunk scheduling).
- **Repositories (`/repositories`):** `1,456 ms` (`1,083,948 B` transferred — zero 3D runtime loaded).
- **Performance Lab (`/performance`):** `848 ms` (`1,088,948 B` transferred — zero 3D runtime loaded).
- **Evidence (`/evidence`):** `849 ms` (`1,173,951 B` transferred — zero 3D runtime loaded).
- **Overview WebGL Loop (`rendering_metrics.json`):** `54` sampled frames in Headless Chromium (`macOS arm64`), `16.67 ms` average frame interval (`60` estimated FPS).
- **GPU & Memory Safeguards:** Single pooled `InstancedMesh` (`42` particles) in `MergeFlowNexusCanvas`, clamped DPR (`[1, 1.5]` / `[1, 1.75]`), delta clamp (`Math.min(delta, 0.05)`), explicit `geo.dispose()` / `mat.dispose()` cleanup, and on-demand loading only when 3D view is enabled and WebGL is supported.
