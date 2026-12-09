# MergeFlow AI — Final Personal Acceptance Checklist (`v0.1.0-rc.3`)

This checklist defines the developer's manual end-to-end inspection of **MergeFlow Studio (`v0.1.0-rc.3` / `0.1.0rc3`, Warm Minimalism)** before public publication. Automated verification does not substitute for human operator sign-off; unperformed cases remain **`PENDING`**.

- **Current Personal Acceptance Status:** **`0 / 10 PENDING (NOT RUN)`**

| Case | Area | Manual Verification Action | Status |
|---|---|---|---|
| **A** | Startup & Readiness | Run `.venv/bin/mergeflow studio start`, open `http://127.0.0.1:8420`, verify Warm Cream UI (`v0.1.0-rc.3`) and accurate Docker/Ollama readiness indicators. | `PENDING` |
| **B** | Repository Selection | Open **Repositories**, inspect `bench:MF-001` (`B`/`X`/`Y`/`XY` refs) and verify `MF-018` (`UNSUPPORTED` textual conflict) + read-only local repo rules. | `PENDING` |
| **C** | Static Analysis | Trigger **Run CP2 Change Intelligence** on `bench:MF-001` and confirm clean completion without errors. | `PENDING` |
| **D** | Change-Impact Graph | In **Intelligence**, inspect the 2D Flow graph (`@xyflow/react`) and Accessible Table mode bridging `ProductStore.get_price` and `apply_bulk_adjustment`. | `PENDING` |
| **E** | Agent-Run History | Open **Agent Runs**, inspect `MF-001_graph-joint_50618226` and `MF-001_graph-joint_studio_558382d6` timelines, budgets, and provenance pills. | `PENDING` |
| **F** | Candidate Diff & Lineage | Open **Repairs & Diffs**, inspect refinement lineage graph and selective vs. naive cache-invalidation unified diffs. | `PENDING` |
| **G** | Verification Receipt Review | In **Verification** & **Evidence & Receipts**, inspect acceptance conditions and run **Verify Receipt** (`RECEIPT_VALID`). | `PENDING` |
| **H** | Benchmark Results | Open **MergeFlow-Bench**, verify `18`-task catalog, dry-run planner (`EXECUTED=0`), and `0/24` held-out honest disclosure. | `PENDING` |
| **I** | Desktop & Mobile Usability | Confirm readable typography, `Cmd+K` Command Palette, and zero horizontal overflow on desktop (`1440px`) and mobile (`390px`). | `PENDING` |
| **J** | Showcase Video Approval | Review V2 Full Technical Showcase (`05:20`) and V2 Portfolio Teaser (`00:36`) exports and approve hosting option prior to publication. | `PENDING` |
