# CP7-UX Motion & Preferences System

- **Runtime Provider:** `apps/studio-web/src/design-system/MotionAndVisualContext.tsx` wrapping the SPA in `Motion` (`motion/react` `LazyMotion` with `domAnimation`).
- **Standardized Easing:** `MOTION_EASING = [0.22, 1, 0.36, 1]` (crisp decelerating cubic-bezier suited to engineering inspection rather than bouncy consumer transitions).
- **Persistent User Preferences (`localStorage` key `mergeflow_ux_prefs_v1`):**
  - `motionIntensity`: `"full"` | `"subtle"` | `"reduced"`
  - `enable3D`: `boolean`
  - `visualQuality`: `"high"` | `"balanced"`
- **OS & Accessibility Precedence:**
  - `effectiveReducedMotion = Boolean(useReducedMotion()) || prefs.motionIntensity === "reduced"`
  - `canRender3D = prefs.enable3D && webglSupported && !effectiveReducedMotion`
  - When `effectiveReducedMotion` is active (tested explicitly in `checkpoints/CP7_UX/screenshots/after/18_overview_reduced_svg_fallback.png`), R3F WebGL canvases cleanly yield to crisp static/reduced-motion 2D SVG views (`MergeFlowNexusFallback` / `VerificationSeal`) with zero console errors.
- **Recharts Stability:** Disabled entrance bar clip animations (`isAnimationActive={false}`) on `OverviewPage`, `BenchmarksPage`, and `PerformancePage` so bars render at immediate full height across rapid route switches, resize events, and headless Playwright captures.
