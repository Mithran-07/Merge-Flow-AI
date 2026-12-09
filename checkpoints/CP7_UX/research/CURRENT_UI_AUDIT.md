# MergeFlow Studio — Pre-Redesign UI/UX Audit (`CP7-UX Baseline`)

**Inspected Live URL:** `http://127.0.0.1:8420` (`v0.1.0-rc.1`, CP6 SPA, lazy-split build `js=894,757 B`, `css=82,981 B`, `101` assets)
**Baseline Screenshots:** `checkpoints/CP7_UX/screenshots/before/` (`13` PNGs across all 10 routes, Dark & Light themes, `1920x1080`, `1440x900`, `390x844`)
**Baseline Metrics:** [baseline_metrics.json](../results/baseline_metrics.json)

---

## 1. Executive Summary of Observed Visual & UX Deficiencies

While CP6/CP7 verified functional API integration and `0` console errors, visual inspection of every route reveals **material aesthetic, hierarchy, layout, and developer-ergonomic deficiencies** that explain developer dissatisfaction:

1. **Generic CRUD Admin Identity:** The UI uses flat `#0a0d12` / `#11161f` cards with a single `#22d3ee` accent and a `10px` cyan dot beside `"MergeFlow Studio"` (`01_overview_dark_1440.png`). Nothing visually conveys *reconciling two diverging Git branches through AST dependencies, bounded agents, and independent verification*.
2. **Severe Multi-Thousand-Pixel Split-Column Imbalance (`Agent Runs` & `Verification` & `Evidence`):**
   - `04_agents_dark_1440.png`: Left column renders all `58` agent runs vertically in an unpaginated table while the right-hand inspector (`BOUNDED RESOURCE BUDGET` + `Execution Event Timeline`) occupies only the top ~15%, leaving **>85% empty black void on the right side** as the user scrolls.
   - `07_verification_dark_1440.png`: Same structural defect across `65` verification records; narrow table columns clip status pills (`VERIFIED_FOR_S...`, `PREEXISTING_FAI...`, `NO_FEASIBLE_CAND...`).
   - `09_evidence_dark_1440.png`: Same uncontained vertical dump across `102` sanitized artifacts; provenance pills clip (`● Mock Te`, `● Historica`).
3. **Duplicated Blocker Diagnostics:** On Overview (`01_overview_dark_1440.png`) and Settings (`10_settings_dark_1440.png`), raw OS socket error strings (`Docker daemon is not running (failed to connect...`) print inside component status rows **and** repeat verbatim in a large coral summary box immediately below.
4. **Underwhelming & Cluttered Graph UX (`03_intelligence_dark_1440.png`):**
   - All 8 entity types look nearly identical (dark boxes with thin 1.5px outlines and raw enum prefixes `CACHE:`, `FILE:`, `SHARED_STATE:`, `REVISION:`).
   - Branch X vs. Branch Y provenance is invisible in node colors/shapes.
   - A large opaque dark `<MiniMap />` covers bottom-right graph nodes; edge labels (`DEFINES`, `CHANGES`, `WRITES`) crowd central crossings; no 3D spatial exploration or accessible flat matrix toggle exists.
5. **Unbalanced Data Charts & Mobile Label Collisions:**
   - `01_overview_dark_1440.png` CP5 Held-Out chart uses near-identical cyan shades with zero clear legend and drops two X-axis ticks (`diff-sequential`, `graph-sequential`) at `390x844` (`13_overview_mobile_390.png`), while mobile `Recent Activity` rows squeeze badge text across 3 wrapped lines (`MF-001_graph-joint_studio_...`).
6. **Zero Signature 3D / Motion Language & No Global Command Palette:** Static instant transitions only; no keyboard `Cmd/Ctrl+K` navigation across 58 runs, 18 benchmark tasks, 6 analyses, and 7 receipts.

---

## 2. Workspace-by-Workspace Audit Table

| Workspace | Inspected Screenshot | Key Strength Preserved | Primary Redesign Opportunity |
|---|---|---|---|
| **Overview** | `01_overview_dark_1440.png`, `12_overview_light_1440.png`, `13_overview_mobile_390.png` | Honest `0/24` held-out framing + runtime pills | Replace KPI grid + error wall with **MergeFlow Nexus 3D** split hero, condensed telemetry drawer, crisp editorial metrics, and legend-backed charts |
| **Repositories** | `02_repositories_dark_1440.png` | Accurate `B/X/Y/XY` SHAs & `MF-018` read-only guard | Color-code `Branch X` (Azure) vs `Branch Y` (Violet) diff pills, visual B→X/Y→XY converge diagram, cleaner catalog cards |
| **Change Intelligence** | `03_intelligence_dark_1440.png` | Real CP2 symbols, anchors & `B/X/Y/XY` code viewer | Custom typed nodes, `2D Flow` / `3D Spatial` / `Table` switcher, branch-tinted edges, fixed inspector drawer heights |
| **Agent Runs** | `04_agents_dark_1440.png` | Bounded launcher, live SSE timeline & meters | Fixed-height scrollable master-detail workbench; `Investigator` (Cyan) vs `Reconciler` (Violet) stage tracks; collapsible span rows; unclipped pills |
| **Repairs & Diffs** | `05_repairs_dark_1440.png` | Candidate lineage graph + `Full Patch` / `Incremental Diff` | Elevated syntax-diff workbench, custom evolutionary lineage nodes, comparative metric pills (`read_queries` vs budget) |
| **Performance** | `06_performance_dark_1440.png` | Clear `12→5`, `10→4`, `21→2` pairing & bootstrap CIs | Visual paired latency + CI range visualization, prominent `CONTROLLED_REFERENCE_RUN` framing, compact scrollable raw samples |
| **Verification** | `07_verification_dark_1440.png` | 9-clause concept & local SQLite human review | **Verification Chamber** interactive gate stepper + 3D/SVG prism seal reflecting actual verdict (`VERIFIED_FOR_SCOPE` vs failed), split-height list |
| **MergeFlow-Bench** | `08_benchmarks_heldout.png` | Honest `0/24` scorecard, dry-run planner, `MF-018` excluded | Task-family & failure-taxonomy charts, sticky `0/24` floor-effect disclosure, filterable catalog |
| **Evidence & Receipts** | `09_evidence_dark_1440.png` | Live SHA-256 `Verify Receipt` & sanitized download | Technical attestation cards for receipts + fixed-height artifact catalog with instant side preview |
| **Settings & Runtime** | `10_settings_dark_1440.png` | Safe read-only isolation posture & job cancellation | Organized settings tabs + new **Motion & 3D Quality** controls (`full/subtle/reduced`, `3D toggle`, `quality`) |
