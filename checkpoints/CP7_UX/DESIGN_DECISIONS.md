# CP7-UX Design Decisions — MergeFlow Studio ("Prism Nexus Observatory")

## 1. Strategic Critique of the Prior UI
Inspection of the 13 CP6/CP7 baseline screenshots (`checkpoints/CP7_UX/screenshots/before/`) established in `checkpoints/CP7_UX/research/CURRENT_UI_AUDIT.md` showed that although backend security and functionality worked cleanly, the visual experience felt like an unbranded template:
- Generic dark/light card framing without a product mark, visual metaphor, or clear architectural hierarchy.
- Full-height left-column tables on `Agent Runs`, `Verification`, and `Evidence & Receipts` stretching down to ~`10,000px` while leaving 80%+ empty vertical space under the right-hand inspector pane.
- Overflow-clipped provenance/status badges in cramped narrow columns.
- Duplicate Docker unavailability strings repeated verbatim in overview diagnostic cards.
- Visually dense 2D Change-Impact Graph canvas overlays lacking a clean 3D architectural perspective or keyboard-accessible tabular mode.
- Missing keyboard quick-navigation command palette (`Cmd+K` / `Ctrl+K`) and explicit visual-preference accessibility toggles.

## 2. Concept Evaluation & Final Selection
Three original concepts were authored and scored (`checkpoints/CP7_UX/concepts/`):
1. **Concept A — Prism Nexus Observatory (`9.42` weighted score, SELECTED):** Convergent semantic prism geometry uniting `Branch X` Azure (`#387BFF`) and `Branch Y` Violet (`#8B5CF6`) into `Prism Cyan` (`#22D3EE`) inside Obsidian Dark (`#050814`–`#111A2E`) and Porcelain Light (`#F4F7FC`–`#FFFFFF`), paired with bounded split-pane layouts, `Cmd/Ctrl+K` Command Palette, lazy WebGL 3D scenes with 2D/SVG fallbacks, and strict scientific provenance labeling.
2. **Concept B — Chronograph Lattice (`7.95`):** Editorial monospace-led vertical execution timeline — strong readability, weaker multi-branch spatial differentiation.
3. **Concept C — Kinetic Containment Chamber (`8.10`):** Heavy sci-fi HUD wireframe aesthetic — risked exaggerating local 7B capabilities (`0/24` held-out) and introducing accessibility/contrast hazards.

## 3. Core Engineering & Design Decisions (ADR-049 & ADR-050)
- **Strict Separation of Showcase vs. Scientific Reality:** `MergeFlowNexus` on the Overview workspace is labeled **`Illustrative Showcase`** with an adjacent button (`Bind Real Analysis`) transitioning straight to the deterministic CP2 Change-Impact Graph. The `0/24` held-out floor effect (`NO_DEMONSTRATED_ADVANTAGE`) and `LIVE_REPAIR_FAILED` caveat remain front-and-center.
- **Logical vs. Physical Agent Accuracy:** The Agents Mission Control page presents `Investigator` and `Joint Reconciler` explicitly as **two logical roles inside one bounded controller** (`ADR-043`), never implying independent distributed daemons.
- **Contained Split-Pane Geometry:** Data tables use sticky headers and bounded scrollable panes (`maxHeight`), keeping inspection inspectors alongside list items and eliminating multi-thousand-pixel blank vertical columns.
- **Graceful Degradation First:** WebGL capability probes, `WebGLErrorBoundary`, `prefers-reduced-motion`, and user `3D On / 2D SVG View` toggles ensure zero crashes or blank views on WebGL-less or low-power environments.
