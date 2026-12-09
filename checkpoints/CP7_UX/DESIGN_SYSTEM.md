# CP7-UX Design System — Prism Nexus Observatory

## 1. Brand Identity
- **Bespoke Emblem:** `apps/studio-web/public/mergeflow-mark.svg` and inline theme-aware `MergeFlowMark` (`src/components/brand/MergeFlowMark.tsx`). Depicts convergent dual-branch trajectories (`Branch X` and `Branch Y`) intersecting a central dependency diamond prism (`Prism Cyan`) exiting through an emerald verification gate.
- **Display & UI Typography (Zero-CDN Offline Self-Hosted):**
  - Headings / Display: **`Space Grotesk`** (`@fontsource/space-grotesk`, OFL-1.1)
  - Body / UI Controls: **`Inter`** (`@fontsource/inter`, OFL-1.1)
  - Hashes / Diffs / SHAs / Timestamps: **`JetBrains Mono`** (`@fontsource/jetbrains-mono`, OFL-1.1)

## 2. Color System (`apps/studio-web/src/styles/tokens.css`)

| Token Group | Obsidian Dark (Default) | Porcelain Light | Semantic Usage |
|---|---|---|---|
| Background Base (`--bg-canvas`) | `#050814` | `#F4F7FC` | Main observatory canvas |
| Surface Elevated (`--bg-surface`) | `#0B1120` | `#FFFFFF` | Cards, navigation rail, inspectors |
| Surface Inset (`--bg-inset`) | `#111A2E` | `#EAF0FA` | Code viewers, nested tables, pills |
| Branch X Identity (`--branch-x`) | `#387BFF` | `#2563EB` | First branch nodes, traces, diffs |
| Branch Y Identity (`--branch-y`) | `#8B5CF6` | `#7C3AED` | Second branch nodes, traces, diffs |
| Nexus Primary (`--accent-primary`) | `#22D3EE` | `#0891B2` | Shared XY prism focus, active controls |
| Verified / Pass (`--status-pass`) | `#34D399` | `#059669` | `VERIFIED_FOR_SCOPE`, `RECEIPT_VALID`, `READY` |
| Warn / Held-Out (`--status-warn`) | `#FBBF24` | `#D97706` | `0/24` held-out cautions, shared SQL hotspots |
| Failed / Blocked (`--status-fail`) | `#FB7185` | `#DC2626` | `BUDGET_EXHAUSTED`, `Docker/Ollama Unavailable` |

## 3. Navigation & Shared Primitives
- **Shell (`AppShell.tsx`):** Persistent collapsible navigation rail (`264px` / `76px` collapsed, responsive drawer below desktop widths), grouped into `Observatory`, `Autonomous Engine`, and `Assurance & Bench`, plus a `44px`+ status top bar displaying runtime readiness pills, live active-job indicator, theme switch, 3D scene quick toggle, and **`Cmd/Ctrl+K` Command Palette** (`CommandPalette.tsx`).
- **Six-Category Provenance Grammar (`ProvenanceLabel.tsx`):** Strictly differentiates `Historical Live-Model Run`, `New Live-Model Run`, `Controlled Reference Run`, `Mock Test Run`, `Static Analysis Result`, and `Historical Benchmark Result`.
- **Bounded Data Table (`DataTable.tsx`) & Trace Timeline (`EventTimeline.tsx`):** Bounded scroll container with sticky column headers, non-wrapping badges, and `Investigator` / `Joint Reconciler` / `TrustedEvaluator` span filtering.
