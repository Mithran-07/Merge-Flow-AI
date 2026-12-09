# MergeFlow AI — Showcase Video Series (`Part 01 V2` & `Portfolio Teaser V2`)

> **Publication Status:** **Rendered locally — public video upload pending.** All original V1/V2 `.mp4` videos, `.wav` audio, and the editable Remotion production workspace (`media/mergeflow-showcase/`) are preserved locally outside the public Git snapshot. Only cleared thumbnails (`docs/media/`), architecture diagrams, and Studio screenshots are included in the public repository. No external video URLs are active yet.

---

## 1. Showcase Deliverables

### Part 01 — Full Technical Showcase (V2, Figma-Assisted)
- **Local Export:** `media/mergeflow-showcase/exports/MergeFlow_AI_Part_01_V2_Full_Technical_Showcase_1080p.mp4`
- **Thumbnail:** [`docs/media/mergeflow-part1-thumbnail.png`](media/mergeflow-part1-thumbnail.png)
- **Technical Specs:** `1920×1080` (`1080p`), `30 fps`, `320.000s` (`05:20`), `47,032,435 B` (`~44.9 MiB`), SHA-256 recorded in `media/mergeflow-showcase/production/v2_checksums.sha256`
- **Status:** Rendered locally — public video upload pending

### Part 01 — Portfolio Teaser (V2)
- **Local Export:** `media/mergeflow-showcase/exports/MergeFlow_AI_Part_01_V2_Teaser_1080p.mp4`
- **Thumbnail:** [`docs/media/mergeflow-teaser-thumbnail.png`](media/mergeflow-teaser-thumbnail.png)
- **Technical Specs:** `1920×1080` (`1080p`), `30 fps`, `36.011s` (`~00:36`), `6,745,200 B` (`~6.4 MiB`), SHA-256 recorded in `media/mergeflow-showcase/production/v2_checksums.sha256`
- **Status:** Rendered locally — public video upload pending

*(Original V1 renders — `Full_Technical_Showcase_1080p.mp4`, `Preview_720p.mp4`, and `Teaser_1080p.mp4` — remain preserved locally with SHA-256 verification in `media/mergeflow-showcase/production/v1_checksums.sha256`.)*

---

## 2. Chapter Timestamps (`Part 01 Full Technical Showcase`)

- **`00:00`** — Chapter 01: Opening & Product Purpose
- **`00:15`** — Chapter 02: The Hidden Semantic Merge Problem
- **`00:55`** — Chapter 03: Introducing MergeFlow AI
- **`01:15`** — Chapter 04: System Architecture & Change Intelligence
- **`02:05`** — Chapter 05: Bounded Autonomous Agentic AI
- **`02:55`** — Chapter 06: Restricted Execution & Independent Verification
- **`03:35`** — Chapter 07: MergeFlow Studio Live Walkthrough
- **`04:20`** — Chapter 08: Experimental Results & Honest Held-Out Findings
- **`04:56`** — Chapter 09: Technology Stack, Philosophy & Closing

---

## 3. Music & Tooling Provenance

- **Original Soundtrack (`MergeFlow_Showcase_Score.wav`):** Synthesized deterministically in Python (`NumPy` + two-pass `FFmpeg` EBU R128 loudness normalization) via `media/mergeflow-showcase/production/compose_score.py` (`48 kHz`, Stereo `24-bit` PCM, `320.000s`, `75.0 BPM`, D Major / B Minor9, `0%` voiceover/vocals).
- **Remotion Licensing Note:** Video compositions were rendered with `remotion@4.0.549`, governed by the non-OSI Source-Available **Remotion License** (`docs/THIRD_PARTY_NOTICES.md`, `media/mergeflow-showcase/production/ASSET_LICENSES.md`).

---

## 4. Technical Claim Limitations

All Studio UI walkthrough scenes and metrics shown in the showcase reflect real local runs and artifacts under honest scope boundaries:
- Historical `2` verified Phase B autonomous repairs occurred on the familiar development task `MF-001` (`qwen2.5-coder:7b`, `RECEIPT_VALID`).
- Frozen held-out autonomous evaluation across `MF-010`–`MF-015` x `S1`–`S4` (`24` runs) produced **`0/24` verified repairs** (`LIVE_REPAIR_FAILED`, `NO_DEMONSTRATED_ADVANTAGE` across `HYP-A`/`HYP-B`/`HYP-C`).
- Controlled latency/query reductions (`MF-001` `12→5`, `MF-002` `10→4`, `MF-003` `21→2`) compare human-authored reference implementations, not autonomous LLM discoveries.
