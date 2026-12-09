# Motion & 3D Engineering Strategy

## 1. Motion Architecture (`motion/react` + CSS Tokens)
- **Single Framework:** Use `LazyMotion` + `domAnimation` + `m.*` at root (`~5 KB` initial hydration footprint) combined with lightweight GPU-friendly CSS `@keyframes` transitions. Zero overlapping GSAP/Spring frameworks.
- **Duration & Easing Tokens:**
  - Micro-interactions (hover, active pills, switch toggles): `140ms` `cubic-bezier(0.22, 1, 0.36, 1)`
  - Overlay & Command Palette (`Cmd/Ctrl + K`): `180ms` snappy scale/fade
  - Page / Panel Transitions: `240ms` staggered entry capped at fast delays (`<= 40ms` per item) so high-density data is never blocked
  - Spring Preset: `{ stiffness: 380, damping: 32, mass: 0.9 }`
- **Reduced Motion & User Intensity:** Binds both `useReducedMotion()` (`@media (prefers-reduced-motion: reduce)`) AND explicit Studio settings (`motionIntensity: "full" | "subtle" | "reduced"`, `enable3D: boolean`, `visualQuality: "high" | "balanced"`). Reduced mode removes all spatial transforms and particle travel immediately.

## 2. Three.js / WebGL Engineering Rules (MacBook Air M4 Budget)
- **Route & Chunk Isolation:** All Three.js / R3F components are loaded exclusively via `React.lazy()` only when `enable3D` is active, WebGL is available, and reduced motion is off — keeping non-3D routes completely free of WebGL runtime overhead.
- **GPU Discipline:**
  - `dpr={quality === "high" ? [1, 2] : [1, 1.25]}`
  - Procedural `THREE.InstancedMesh` + `THREE.BufferGeometry` lines (`< 120` instanced particles in Nexus, `< 15` draw calls total)
  - No heavy multi-pass bloom composers that heat the M4 GPU during concurrent Docker/Ollama work
  - Explicit `document.visibilityState === "hidden"` pause + explicit `webglcontextlost` / `webglcontextrestored` listeners switching automatically to interactive procedural SVG fallback
  - Explicit unmount disposal for custom geometries/materials.
