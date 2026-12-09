# Accessibility (WCAG 2.2 AA Guidance) & Performance Strategy

## 1. Accessibility Commitments (First-Party Implementation Goals)
- **Contrast (`SC 1.4.3`, `1.4.11`):** High-contrast text (`>= 4.5:1`) in both Dark Observatory (`#EEF2FF` on `#0B1120` = `14.5:1`) and Light Daylight Porcelain (`#0F172A` on `#FFFFFF` = `17.7:1`), plus `>= 3:1` borders, icons, and chart graphics.
- **Focus Visibility (`SC 2.4.7`, `2.4.11`, `2.4.13`):** High-visibility `2px` offset cyan/blue focus rings never hidden behind sticky headers (`scroll-margin-top`).
- **Non-Color Status & Chart Alternatives (`SC 1.4.1`, `1.1.1`):** Semantic status badges always pair color with explicit icons and status text; `Change Intelligence` provides an interactive **Accessible Table** view mode alongside `2D Flow` and `3D Spatial`; performance charts pair visual bars/whiskers with structured sample tables.
- **Zero WebGL / Motion Lock-In:** Every workflow succeeds with WebGL disabled or `prefers-reduced-motion: reduce`.

## 2. Performance Targets & Budgets
- **Initial Non-3D Entry Chunk:** Keep initial app boot responsive (`<= 280 KB` gzipped core bundle), isolating `@react-three/*` + `three` strictly into deferred dynamic chunks downloaded only when rendering a 3D scene.
- **Viewport Stability:** Zero horizontal overflow across `1920x1080`, `1440x900`, `1280x800`, `1024x768`, `768x1024`, and `390x844`.
- **Thermal / Concurrent Inference Harmony:** Pause WebGL loops on inactive browser tabs or when `enable3D` is toggled off in Runtime Settings.
