# Research Document Inventory

**Last Inspected:** 2026-12-02 (CP0 Finalization re-check)  
**Workspace Inspected:** Repository root (`.`)

## Inventory Summary

During CP0 workspace inspection—and confirmed again during CP0 Finalization re-inspection—**none** of the eight preliminary research documents listed in the CP0 brief were present in the local workspace. Per project integrity rules:

- Missing documents have **not** been fabricated or reconstructed from memory.
- Consolidated documentation in `docs/MASTER_SPECIFICATION.md`, `docs/ARCHITECTURE.md`, and `docs/DECISION_LOG.md` is explicitly labeled as derived from the **supplied CP0 project brief** (`BRIEF-CP0`) rather than direct inspection of those external files.
- **CP1 Progression Note:** Missing local preliminary research files do **not** prevent technical progression into CP1, because the required experimental design, four-revision comparison protocol, and verification constraints are explicitly captured in `docs/MASTER_SPECIFICATION.md` and `docs/ARCHITECTURE.md`.
- If the developer adds original research documents to `docs/research/` later, they must be preserved verbatim (never rewritten), hashed with SHA-256, and registered in the table below.

## Source Inventory Table

| Source ID | Original Filename | Research Author / Platform | Document Type | Date | Relative File Path | Accessibility | SHA-256 File Hash | Brief Description | Incorporated into Consolidated Spec |
|---|---|---|---|---|---|---|---|---|---|
| `BRIEF-CP0` | *(Supplied CP0 initialization prompt)* | Project Maintainer / User Brief | Structured project brief | 2026-12-02 | `docs/MASTER_SPECIFICATION.md` *(synthesized)* | Accessible (supplied in CP0 session) | `N/A (inline prompt)` | Consolidated direction, problem statement, motivating example, established decisions, research limitations, and CP0–CP7 structure. | Yes (primary basis during CP0) |
| `RES-01` | `MergeFlow_AI_Research_Report(1).md` | Unverified (file missing locally) | Markdown research report | Unknown | `docs/research/MergeFlow_AI_Research_Report(1).md` *(expected)* | **Unavailable (missing from workspace)** | `N/A` | Referenced preliminary MergeFlow AI research report; contents not directly verified in CP0. | No (pending local file availability) |
| `RES-02` | `MergeFlow_AI_Master_Document.md` | Unverified (file missing locally) | Markdown master specification | Unknown | `docs/research/MergeFlow_AI_Master_Document.md` *(expected)* | **Unavailable (missing from workspace)** | `N/A` | Referenced master project document; contents not directly verified in CP0. | No (pending local file availability) |
| `RES-03` | `MergeFlow_AI_Master_Research_Handover.md` | Unverified (file missing locally) | Markdown research handover | Unknown | `docs/research/MergeFlow_AI_Master_Research_Handover.md` *(expected)* | **Unavailable (missing from workspace)** | `N/A` | Referenced master research handover; contents not directly verified in CP0. | No (pending local file availability) |
| `RES-04` | `Gemini Deep Research report` *(exact filename unknown)* | Google Gemini Deep Research *(attributed by CP0 brief)* | Research report | Unknown | `N/A (not in workspace)` | **Unavailable (missing from workspace)** | `N/A` | Referenced preliminary research investigation #1 recommending conditional GO for scoped MergeFlow AI. | Partially via `BRIEF-CP0` summary only |
| `RES-05` | `Claude independent verification report` *(exact filename unknown)* | Anthropic Claude *(attributed by CP0 brief)* | Independent technical verification | Unknown | `N/A (not in workspace)` | **Unavailable (missing from workspace)** | `N/A` | Referenced preliminary investigation #2 recommending conditional GO for scoped MergeFlow AI. | Partially via `BRIEF-CP0` summary only |
| `RES-06` | `Pasted text(20261126-081049).txt` | Unverified (file missing locally; possibly ChatGPT technical research export) | Plain-text notes / transcript | 2026-11-26 *(inferred from filename timestamp only)* | `docs/research/Pasted text(20261126-081049).txt` *(expected)* | **Unavailable (missing from workspace)** | `N/A` | Referenced raw research text file; contents not inspected in CP0. | No (pending local file availability) |
| `RES-07` | `Pasted text(20261126-090548).txt` | Unverified (file missing locally; possibly ChatGPT technical research export) | Plain-text notes / transcript | 2026-11-26 *(inferred from filename timestamp only)* | `docs/research/Pasted text(20261126-090548).txt` *(expected)* | **Unavailable (missing from workspace)** | `N/A` | Referenced raw research text file; contents not inspected in CP0. | No (pending local file availability) |
| `RES-08` | `Agentic AI Project Discovery Five Candidates and the MergeMind Blueprint.pdf` | Unverified (file missing locally) | PDF discovery report | Unknown | `docs/research/Agentic AI Project Discovery Five Candidates and the MergeMind Blueprint.pdf` *(expected)* | **Unavailable (missing from workspace)** | `N/A` | Referenced early project discovery PDF comparing five candidates and the MergeMind blueprint (prior project naming/concept). | No (pending local file availability) |

## Note on Preliminary Research Direction (From `BRIEF-CP0`)

Per `BRIEF-CP0`, three preliminary investigations (Gemini Deep Research, Claude independent verification, and ChatGPT independent technical research) all recommended a **conditional GO** for a scoped version of MergeFlow AI while rejecting immediate implementation of an earlier large eight-tier multi-agent design. Because the primary files (`RES-01` through `RES-08`) are absent from this workspace, any specific empirical citations, PerfAgent licensing details, or literature comparisons contained in those external reports remain **unverified directly** in CP0.

## Adding Research Documents Later

When original research files are placed into `docs/research/`:

1. Do **not** modify or rewrite the original file contents.
2. Compute the SHA-256 hash (`shasum -a 256 <file>`).
3. Update this index with the exact filename, author/platform, date, relative path, SHA-256 digest, and incorporation status.
4. Reconcile any newly revealed claims or discrepancies explicitly in `docs/MASTER_SPECIFICATION.md` and `docs/DECISION_LOG.md`.
