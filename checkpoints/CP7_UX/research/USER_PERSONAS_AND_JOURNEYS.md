# Provisional Design Personas & Critical User Journeys

*Note: Provisional design personas per CP7-UX §14, not derived from human usability interviews.*

| Persona | Primary Goal | Critical Studio Journey | Primary Friction Fixed in CP7-UX |
|---|---|---|---|
| **Persona A — Software Engineer** | Understand branch interference, inspect source across `B/X/Y/XY`, evaluate candidate diffs | `Repositories` → `MF-001` (`X` vs `Y` branch colors) → `Change Intelligence` (`2D`/`3D`/`Table` graph) → `Repairs & Diffs` | Typed colored nodes, visible `X` vs `Y` branch tags, clean syntax diffing |
| **Persona B — AI Systems Engineer** | Configure bounded local runs, monitor real SSE events, diagnose why `BUDGET_EXHAUSTED` / `INVALID_SOURCE_EDIT` occurred | `Agent Runs` → `Launch Agent Run` / SSE Event Timeline → `Investigator` / `Reconciler` bands → `Settings & Runtime` | Fixed-height scrollable workbench (no 10k-px empty void), non-clipped status pills, collapsible span logs |
| **Persona C — Researcher** | Inspect MergeFlow-Bench splits, strategy matrices, bootstrap CIs, failure modes & held-out ceilings | `Overview` → `MergeFlow-Bench` (`0/24` scorecard) → `Performance` (`MF-001..MF-003`) → `Verification` | Explicit `NO_DEMONSTRATED_ADVANTAGE` framing, CI uncertainty visuals, provenance isolation |
| **Persona D — Portfolio / Technical Reviewer** | Grasp MergeFlow's purpose in <30 seconds, inspect architecture, verify SHA-256 receipts live | `Overview` (**MergeFlow Nexus 3D** + hero) → `Cmd+K` Command Palette → `Verification Chamber` → `Evidence & Receipts` (`Verify Receipt`) | Memorable visual identity, instant keyboard traversal, zero external font/telemetry dependencies |
