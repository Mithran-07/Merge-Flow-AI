# Frontend Technology Evaluation (React 18 Compatibility Verified)

| Dependency | Evaluated Role | Verified React 18 Compatibility | License | Selected / Decision |
|---|---|---|---|---|
| **Three.js (`three`, `@types/three`)** | Procedural 3D WebGL geometry, lines, instanced particles | Framework-agnostic ES module (`0.170.x` / `0.187.x`) | MIT | **Selected** (strictly lazy-loaded in 3D chunks) |
| **`@react-three/fiber@^8.18.0`** | Declarative React 18 renderer for Three.js | `react: >=18 <19` (`v9` rejected: React 19 only) | MIT | **Selected** (locked to `^8.18.0`) |
| **`@react-three/drei@^9.122.0`** | `OrbitControls`, `Line`, helpers | `react: ^18`, `@react-three/fiber: ^8` (`v10` rejected: React 19 only) | MIT | **Selected** (locked to `^9.122.0`) |
| **`motion` (`motion/react` `^15` / `LazyMotion`)** | Unified layout transitions, modals, staggered cards | `react: ^18.0.0 \|\| ^19.0.0`, `~5 KB` via `LazyMotion` + `domAnimation` | MIT | **Selected** (single primary motion library; no GSAP/React Spring overlap) |
| **`@fontsource/space-grotesk`** | Geometric technical display typeface | Pure CSS/WOFF2 font bundle | OFL-1.1 | **Selected** (self-hosted offline alongside `@fontsource/inter` & `@fontsource/jetbrains-mono`) |
| **`@xyflow/react`, `recharts`, `lucide-react`, `@tanstack/react-query`** | 2D DAGs, statistical charts, crisp icons, typed server state | Already installed & proven in `package.json` | MIT / Apache-2.0 | **Preserved** (re-styled with custom typed nodes and accessible palette) |
