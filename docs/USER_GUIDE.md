# MergeFlow Studio — User Guide

**MergeFlow Studio** (`v0.1.0-rc.3`, **Warm Minimalism**) is organized into ten clean workspaces designed to keep historical evidence, controlled baselines, static analysis, mock runs, and live local model runs visibly separate. Press **`Cmd+K`** (`Ctrl+K`) anywhere to search runs, tasks, receipts, or jump between pages.

## Reading Provenance Badges

Every run, benchmark card, and table row displays a `ProvenanceLabel`:

- **`Historical Live-Model Run`**: Imported immutable CP3–CP5 `qwen2.5-coder:7b` / `qwen2.5:3b-instruct` artifact from `checkpoints/`.
- **`New Live-Model Run`**: Fresh agent execution run inside Studio via local Ollama + hardened Docker.
- **`Controlled Reference Run`**: Human-authored CP4 reference comparison pair (`MF-001`–`MF-003`).
- **`Mock Test Run`**: Deterministic offline test double (`mock-deterministic-v1`); not AI inference.
- **`Static Analysis Result`**: Read-only Git/AST/Graph output from `ChangeIntelligenceEngine`.
- **`Historical Benchmark Result`**: Ingested CP5 `MergeFlow-Bench` campaign and hypothesis scorecards.

## Ten Workspaces

1. **Overview (`/`):** Calm warm-cream landing workspace (*"Better code, together."*), concise 2D integration workflow illustration, primary actions (`New analysis`, `Run agent`, `Explore benchmarks`), scientific status banner (`Held-Out 0/24 — NO_DEMONSTRATED_ADVANTAGE` paired with `2` historical `MF-001` dev successes), runtime readiness, CP5 strategy chart, and recent activity.
2. **Repositories (`/repositories`):** Lists the 18 controlled benchmark scenarios (`CONTROLLED_BENCHMARK`) plus user-registered `AUTHORIZED_LOCAL_REPO` Git directories. Local repos support read-only CP2 static analysis only; `MF-018` is marked `UNSUPPORTED` (`merge_clean=False`).
3. **Intelligence (`/intelligence`):** Interactive **2D Flow** (`@xyflow/react`) and **Accessible Table** modes for the CP2 Change-Impact Graph styled cleanly in sage, muted lavender, cream, and terracotta, paired with node inspector, `heuristic_priority_score (non-probabilistic)` candidate list, AST symbol summary, and safe revision source viewer (`B`/`X`/`Y`/`XY`).
4. **Agent Runs (`/agents`):** Clear bounded execution workspace showing `Investigator` / `Joint Reconciler` roles, filterable history, resource budget meters, and bounded launcher. Live Ollama runs remain blocked with explicit `host fallback disabled` disclosure when Docker/Ollama fail readiness checks. Active runs display SSE timelines (`useEventStream`) and confirmation-gated `Cancel Run`.
5. **Repairs (`/repairs`):** Interactive `@xyflow/react` candidate lineage graph, validation/correctness/cost cards, and unified vs incremental patch diffs.
6. **Performance (`/performance`):** Controlled CP4 interleaved AB/BA benchmark pairs (`12→5`, `10→4`, `21→2`), query-reduction charts, Bootstrap 95% CIs, and 30 raw paired timing samples per scenario.
7. **Verification (`/verification`):** Straightforward gate inspection workspace uniting acceptance conditions, query costs, and local human review marker sign-off (`Save Human Review Marker`, persisted in `.mergeflow_studio/studio.db`; does not mutate Git).
8. **Benchmarks (`/benchmarks`):** Complete 18-task registry (with protected final assertions excluded), CP5 `26/26` held-out campaign scorecard (`0/24` verified repairs, `2/2` control accuracy), and planning-only Dry-Run Campaign Planner (`EXECUTED=0`, excludes `MF-018`).
9. **Evidence (`/evidence`):** Canonical SHA-256 verification receipts with live **Verify Receipt** (`RECEIPT_VALID`) cryptography check, plus searchable catalog of path-sanitized artifacts and safe downloads.
10. **Settings (`/settings`):** Persisted Warm Cream (default) / optional Warm Stone Dark theme selector, default strategy/model/density preferences, subtle transition toggle, immutable runtime & security posture diagnostics, and subprocess job controls.
