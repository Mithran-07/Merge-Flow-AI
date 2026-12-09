# MergeFlow AI — Portfolio Demonstration Guide

## 1. Offline-Reliable 14-Step Studio Walkthrough (Works Even Without Ollama/Docker)

1. Start Studio: `.venv/bin/mergeflow studio start` → open `http://127.0.0.1:8420`.
2. Inspect the top status pills (**Live Ready**, **Docker Ready**, **Ollama Ready**), try the **`Cmd+K` / `Ctrl+K` Search Command Palette**, review the quiet 2D integration workflow illustration alongside **`Better code, together.`**, and examine the scientific banner showing `Held-Out 0/24 — NO_DEMONSTRATED_ADVANTAGE` alongside `2` historical `MF-001` dev successes.
3. Open **Repositories** → click `bench:MF-001` (*Product Price Cache and Bulk Price Updates*) → inspect `B`/`X`/`Y`/`XY` commit SHAs and changed `app/store.py`.
4. Click **Run CP2 Change Intelligence** to execute live deterministic Git/AST analysis.
5. In **Intelligence**, explore the `@xyflow/react` 24-node **2D Flow** graph styled in sage/terracotta/lavender/cream and confirm the **Accessible Table** view both bridge `ProductStore.get_price` (`X` cache) and `apply_bulk_adjustment` (`Y` SQLite `UPDATE products`).
6. Inspect ranked `heuristic_priority_score (non-probabilistic)` candidate `INT-001` (`cache_consistency`) and switch revisions (`B`/`X`/`Y`/`XY`) in the source viewer.
7. Open **Agent Runs** and select historical verified run `MF-001_graph-joint_50618226` (or inspect `MF-001_graph-joint_studio_558382d6` for the CP6 live `BUDGET_EXHAUSTED` SSE trace).
8. Inspect the 22-event chronological timeline, `Bounded Resource Budget` meters, and `PROBE_SUPPORTED` hypothesis card.
9. Click **Inspect Repairs & Diffs** → explore the Candidate Refinement Lineage graph (`Merged Revision (XY)` → `new_candidate`).
10. Inspect the unified diff showing selective cache maintenance (`dev read_queries=5/6`, `final=10/10`).
11. Open **Performance** to review CP4 `30/30` interleaved AB/BA reference benchmarks (`MF-001` `12→5`, `MF-002` `10→4`, `MF-003` `21→2`), noting cleanly that these are `CONTROLLED_REFERENCE_RUN` baselines rather than autonomous AI wins.
12. Open **Verification** → review acceptance conditions, dev/final query costs, and save a local human review marker.
13. Open **Evidence & Receipts** → click **Verify Receipt** on `rcpt-MF-001_graph-joint_231914a4-XY_try1` to observe live `RECEIPT_VALID` SHA-256 recomputation.
14. Open **MergeFlow-Bench** → review the `18`-task catalog (`MF-018` excluded `UNSUPPORTED`), generate a dry-run frozen protocol plan (`EXECUTED=0`), and present the honest `0/24` held-out findings transparently.

*(Automated scripted replay of this flow is available in `checkpoints/CP7_UX/demo/walkthrough_script.mjs`.)*

## 2. Optional Bounded Live Inference Demo

If Docker Desktop (`python:3.11-slim`) and Ollama (`qwen2.5-coder:7b`) are running:
- In **Agent Runs** → **Launch Agent Run**, choose `MF-001`, `ollama`, `qwen2.5-coder:7b`, `graph-joint`, `ast-guided-v1`, `max_candidates=2`, `max_model_calls=6`, `wall_clock_seconds=240`.
- Live outcomes are non-deterministic with local 7B inference: the model may produce an invalid AST edit, break functional tests, exhaust budget (`BUDGET_EXHAUSTED`, as observed in `MF-001_graph-joint_studio_558382d6`), or verify a scoped fix.

## 3. Presentation Scripts

- **3-Minute Executive Walkthrough:** Steps 1–2 (problem + honest empirical framing) → Steps 3–6 (clean-merge bug localized in `app/store.py` via Change-Impact Graph) → Steps 9–13 (candidate diff, query cost `5/6`, external Docker/SQLite broker verification, `RECEIPT_VALID` receipt, and why `0/24` held-out exposes small-model ceilings).
- **5-Minute Technical Architecture Deep-Dive:** Adds §11 host-owned `TrustedEvaluator` vs `--network=none` container boundary, `SQLiteResourceBroker` `set_authorizer` anti-forgery, `ast-guided-v1` anchor hashing, and SSE `Last-Event-ID` streaming with OS PID reaping on cancellation.
