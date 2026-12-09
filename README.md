<p align="center">
  <img src="docs/media/mergeflow-hero-banner.png" alt="MergeFlow AI — Better code, together." width="100%" />
</p>

<h1 align="center">MergeFlow AI</h1>
<p align="center">
  <strong>Autonomous Multi-Agent Semantic Integration and Performance Reconciliation Engine</strong>
</p>

<p align="center">
  <em>"Better code, together."</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Release%20Candidate-v0.1.0--rc.3-344b3c?style=for-the-badge" alt="Release Candidate: v0.1.0-rc.3" />
  <img src="https://img.shields.io/badge/Scope-Local--First%20Research%20Prototype-51476b?style=for-the-badge" alt="Scope: Local-First Research Prototype" />
  <img src="https://img.shields.io/badge/Python%20Tests-186%20Passed-255c3a?style=for-the-badge" alt="Python Tests: 186 Passed" />
  <img src="https://img.shields.io/badge/UI%20Tests-11%20Passed-255c3a?style=for-the-badge" alt="UI Tests: 11 Passed" />
  <img src="https://img.shields.io/badge/Browser%20E2E-2%20Specs%20Passed-255c3a?style=for-the-badge" alt="Browser E2E: 2 Specs Passed" />
  <img src="https://img.shields.io/badge/Personal%20Acceptance-0%2F10%20Pending-8a5316?style=for-the-badge" alt="Personal Acceptance: 0/10 Pending" />
  <img src="https://img.shields.io/badge/License-MIT-255c3a?style=for-the-badge" alt="License: MIT" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11.15-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.11.15" />
  <img src="https://img.shields.io/badge/FastAPI-0.165.2-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI 0.165.2" />
  <img src="https://img.shields.io/badge/Pydantic-2.14.4-e92063?style=flat-square&logo=pydantic&logoColor=white" alt="Pydantic 2.14.4" />
  <img src="https://img.shields.io/badge/React-18.3.1-61dafb?style=flat-square&logo=react&logoColor=black" alt="React 18.3.1" />
  <img src="https://img.shields.io/badge/TypeScript-5.6.3-3178c6?style=flat-square&logo=typescript&logoColor=white" alt="TypeScript 5.6.3" />
  <img src="https://img.shields.io/badge/Vite-7.3.8-646cff?style=flat-square&logo=vite&logoColor=white" alt="Vite 7.3.8" />
  <img src="https://img.shields.io/badge/SQLite-3.53.4-003b57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite 3.53.4" />
  <img src="https://img.shields.io/badge/Docker-29.10.1-2496ed?style=flat-square&logo=docker&logoColor=white" alt="Docker 29.10.1" />
  <img src="https://img.shields.io/badge/Ollama-qwen2.5--coder%3A7b-292c27?style=flat-square" alt="Ollama qwen2.5-coder:7b" />
  <img src="https://img.shields.io/badge/Git-2.54.0-f05032?style=flat-square&logo=git&logoColor=white" alt="Git 2.54.0" />
</p>

<p align="center">
  <a href="#video-showcase">Video Showcase</a> ·
  <a href="#why-mergeflow-ai">Why MergeFlow</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#studio">Studio</a> ·
  <a href="#agent-runtime">Agent Runtime</a> ·
  <a href="#security">Security</a> ·
  <a href="#benchmarks">Benchmarks</a> ·
  <a href="#verification">Verification</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#limitations">Limitations</a> ·
  <a href="#licensing">Licensing</a>
</p>

---

> [!IMPORTANT]
> **Project Scope & Engineering Honesty Notice**
> - **Research Prototype Status:** MergeFlow AI (`v0.1.0-rc.3`) is a **local-first engineering research prototype**, not an enterprise-ready, production-certified, or universally reliable autonomous merge agent.
> - **Execution & Analysis Boundaries:** Static change analysis supports the declared Python scope. Generated candidate execution is restricted to supported synthetic `MergeFlow-Bench` scenarios; arbitrary local repositories (`AUTHORIZED_LOCAL_REPO`) are supported for read-only static analysis only, not automated repair.
> - **Isolation & Verification Scope:** Independent verification is scoped strictly to declared evaluation requirements. Docker restrictions (`--network=none`, `--read-only`, `--cap-drop=ALL`, `65534:65534`) harden candidate runs within a single-developer threat model, but do not establish absolute sandbox security.
> - **Empirical Repair Outcomes:** Two historical autonomous development successes occurred on one familiar task family (`MF-001` under `qwen2.5-coder:7b`). The frozen held-out evaluation produced **`0 / 24` verified repairs** (`0/6` across all four strategies) with **`NO_DEMONSTRATED_ADVANTAGE`**.
> - **Licensing & Benchmark Policy:** Source code and project-created visual assets in this public snapshot are licensed under [MIT](LICENSE) (see [NOTICE](NOTICE) and [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md)). `MergeFlow-Bench` (`v1.0.0`) is published as an **open historical research benchmark** ([`docs/BENCHMARK_PUBLICATION_POLICY.md`](docs/BENCHMARK_PUBLICATION_POLICY.md)); once public, its tasks cannot be treated as fresh unseen held-out tasks in future evaluations.
> - **Audit & Acceptance Provenance:** The original independent OpenAI Codex audit covered `v0.1.0-rc.2` (`84 PASS`, `14 FAIL`, `2 NOT VERIFIED` → `AUDIT_PASS_WITH_REQUIRED_CORRECTIONS`). Targeted `v0.1.0-rc.3` corrections were **first-party verified** by Antigravity (`186` Python tests, `11` frontend tests, `2` Playwright E2E specs); independent post-correction Codex re-verification was **waived by the developer**. Personal operator acceptance remains **`0 / 10 PENDING`** ([`docs/FINAL_PERSONAL_ACCEPTANCE.md`](docs/FINAL_PERSONAL_ACCEPTANCE.md)).

---

<a id="why-mergeflow-ai"></a>
## Why MergeFlow AI?

Standard version control detects **textual Git merge conflicts**, yet many integration failures happen when `git merge` succeeds cleanly (`merge_clean = True`):

1. **Textual Conflict:** Two branches edit overlapping lines; Git stops before producing a merged tree.
2. **Semantic Integration Failure:** **Branch X** adds an in-memory price cache (`ProductStore._price_cache`) inside `app/store.py` to accelerate reads, while **Branch Y** adds a bulk SQL update (`apply_bulk_adjustment`) writing directly to SQLite. Both branches merge cleanly at the text level—yet `get_price()` now returns stale cached prices after bulk updates.
3. **Performance Regression via Naive Repair:** Clearing the entire cache (`MF-001-C1`) restores functional correctness, yet forces full SQL re-reads across untouched categories (`12` dev queries vs. a `6`-query budget). A selective category-scoped repair (`MF-001-C5`) satisfies both functional correctness and the query budget (`5 <= 6`).

<p align="center">
  <img src="docs/media/diagrams/02-semantic-merge-interaction.png" alt="MF-001 Semantic Merge Interaction and Selective vs Naive Repair" width="100%" />
</p>

*(Note: `MF-001` illustrates the motivating integration problem and controlled repair trade-off; it does not establish general autonomous repair reliability across unseen task families.)*

### Ten Core Engineering Mechanisms

| Mechanism | Engineering Purpose | Source Boundary |
|---|---|---|
| **1. Four-State Git Revision Analysis** | Inspects isolated `B`, `X`, `Y`, and `XY` snapshots cleanly, distinguishing applicable, inapplicable, missing, and failed checks. | [`repository/git.py`](src/mergeflow/repository/git.py) · [`evaluation/revisions.py`](src/mergeflow/evaluation/revisions.py) |
| **2. AST-Based Change Intelligence** | Extracts Python AST symbols, SHA-256 fingerprints, imports, calls, and SQL/cache interactions without executing untrusted repo code. | [`intelligence/ast_analyzer.py`](src/mergeflow/intelligence/ast_analyzer.py) · [`intelligence/resource_analyzer.py`](src/mergeflow/intelligence/resource_analyzer.py) |
| **3. Revision-Aware Dependency Graphs** | Builds a cycle-safe (`max_hops=4`) Shared Change-Impact Graph and deterministic `cp2-heuristic-rank-v1` interaction hypotheses. | [`intelligence/graph.py`](src/mergeflow/intelligence/graph.py) · [`intelligence/ranking.py`](src/mergeflow/intelligence/ranking.py) |
| **4. Bounded Investigator & Reconciler Roles** | Enforces a 16-state controller coordinating logical Investigator and Joint Reconciler roles under matched `12k` context budgets. | [`agents/controller.py`](src/mergeflow/agents/controller.py) · [`agents/context_manager.py`](src/mergeflow/agents/context_manager.py) |
| **5. Structured Candidate Editing** | Validates immutable `>=12`-char `SourceAnchor` digests, rejects no-ops, syntax errors, forbidden paths, and bare `/dev/null` headers. | [`execution/source_anchors.py`](src/mergeflow/execution/source_anchors.py) · [`execution/patch_validator.py`](src/mergeflow/execution/patch_validator.py) |
| **6. Restricted Candidate Execution** | Runs candidates inside `--network=none --read-only --cap-drop=ALL --user=65534:65534` Docker containers with `allow_host_fallback=False`. | [`execution/container_runner.py`](src/mergeflow/execution/container_runner.py) · [`execution/policy.py`](src/mergeflow/execution/policy.py) |
| **7. Host-Owned Trusted Evaluation** | Keeps correctness assertions, dataset seeders, and workload orchestration strictly on the host outside worker containers. | [`execution/trusted_evaluator.py`](src/mergeflow/execution/trusted_evaluator.py) · [`execution/protocol.py`](src/mergeflow/execution/protocol.py) |
| **8. Authoritative SQLite Resource Measurement** | Enforces host `:memory:` SQLite with `set_trace_callback`, C-level `set_authorizer`, `set_progress_handler`, and external cache-hit verification. | [`execution/resource_broker.py`](src/mergeflow/execution/resource_broker.py) |
| **9. Independent Final Grading** | Reconstructs candidates outside search memory, checks `content_hash`, and evaluates 9 `AcceptanceConditions` across protected specs. | [`verification/independent_grader.py`](src/mergeflow/verification/independent_grader.py) · [`verification/acceptance.py`](src/mergeflow/verification/acceptance.py) |
| **10. Scope-Limited Verification Receipts** | Emits canonical SHA-256 `cp4-verification-receipt-v1` receipts verified offline by `verify_receipt` (consistency check, not asymmetric signature). | [`verification/receipts.py`](src/mergeflow/verification/receipts.py) |

---

<a id="video-showcase"></a>
## Video Showcase

| Part 01 — Full Technical Showcase (V2) | Part 01 — Portfolio Teaser (V2) |
| :---: | :---: |
| <img src="docs/media/mergeflow-part1-thumbnail.png" alt="MergeFlow AI Part 01 Full Technical Showcase V2 Thumbnail" width="100%" /> | <img src="docs/media/mergeflow-teaser-thumbnail.png" alt="MergeFlow AI Part 01 V2 Portfolio Teaser Thumbnail" width="100%" /> |
| **Status:** **Rendered locally — public video upload pending.** (`05:20 · 1080p · 30 fps`) | **Status:** **Rendered locally — public video upload pending.** (`00:36 · 1080p · 30 fps`) |
| Covers semantic merge failures, Change Intelligence, bounded agent repair, Docker trust boundaries, Studio walkthrough & honest `0/24` held-out findings. | Highlights the `MF-001` cache conflict, Warm Minimalism Studio graph & verification receipts. |

> **Full Media Provenance:** See [`docs/SHOWCASE_SERIES.md`](docs/SHOWCASE_SERIES.md) for chapter timestamps (`00:00`–`04:56`), SHA-256 checksums, original algorithmic score details (`MergeFlow_Showcase_Score.wav`), and claim boundaries. V1 exports remain archived locally.

---

<a id="architecture"></a>
## System Architecture

MergeFlow AI separates **local developer presentation (`MergeFlow Studio`)** and **static localization (`MergeFlow-Core`)** from **untrusted container execution** and **host-owned independent grading**.

<p align="center">
  <img src="docs/media/diagrams/01-system-architecture.png" alt="MergeFlow AI Integrated System Architecture" width="100%" />
</p>

```mermaid
flowchart LR
  UI["MergeFlow Studio SPA (React 18 · Warm Minimalism)"] -->|CSRF + 8h Opaque Session| API["FastAPI Loopback Control Plane (127.0.0.1:8420)"]
  API -->|CP2 Static Analysis| CI["Change Intelligence (Git B/X/Y/XY + AST + Resource Graph)"]
  API -->|Controlled Task Only| CTRL["Bounded 16-State Controller (18 Tools · Ollama / Mock)"]
  CTRL -->|ast-guided-v1 Patch| VAL["Patch Validator + Host Workspace"]
  VAL -->|"/workspace:ro + stdio IPC"| DKR["Restricted Docker Worker (--network=none --read-only)"]
  DKR <-->|cp4-exec-proto-v1| TE["Host TrustedEvaluator + SQLiteResourceBroker"]
  TE -->|Eligible Candidate| GR["IndependentFinalGrader (9 Acceptance Clauses)"]
  GR --> RCPT["Canonical SHA-256 Receipt + SQLite WAL Store"]
```

<details>
<summary><strong>Click to expand all 7 Subsystem Architecture Diagrams (PNG)</strong></summary>

#### 1. Read-Only Change Intelligence Pipeline
![Change Intelligence Engine](docs/media/diagrams/03-change-intelligence-engine.png)

#### 2. Bounded Agent Investigation & Refinement
![Bounded Agent Runtime](docs/media/diagrams/04-agent-investigation-repair.png)

#### 3. Execution Trust Boundary (Docker vs. Host Broker)
![Execution Trust Boundary](docs/media/diagrams/05-execution-trust-boundary.png)

#### 4. Independent Final Grading & Receipts
![Independent Verification](docs/media/diagrams/06-independent-verification.png)

#### 5. MergeFlow-Bench Methodology & Empirical Outcomes
![Benchmark Methodology](docs/media/diagrams/07-benchmark-methodology.png)

#### 6. MergeFlow Studio Control Plane & Data Flow
![Studio Data Flow](docs/media/diagrams/08-studio-data-flow.png)

</details>

<details>
<summary><strong>Click to expand Mermaid Sequence & Workflow Diagrams</strong></summary>

#### B / X / Y / XY Integration & Localization Workflow
```mermaid
flowchart TD
  B["Base Revision (B)"] --> X["Branch X (e.g. _price_cache)"]
  B --> Y["Branch Y (e.g. apply_bulk_adjustment)"]
  X --> XY["Merged Revision (XY, merge_clean=True)"]
  Y --> XY
  XY --> DIFF["Immutable Git Diff + AST Symbol Diff"]
  DIFF --> GRAPH["Revision-Aware Change-Impact Graph (max_hops=4)"]
  GRAPH --> RANK["cp2-heuristic-rank-v1 Hypotheses + Context"]
```

#### Agent Investigation & Candidate Refinement Loop
```mermaid
stateDiagram-v2
  [*] --> INITIALIZING
  INITIALIZING --> CONTEXT_READY
  CONTEXT_READY --> INVESTIGATING: 18-tool read & diagnostic probes
  INVESTIGATING --> HYPOTHESIS_FORMED
  HYPOTHESIS_FORMED --> PROPOSING_REPAIR: ast-guided-v1 anchor edit
  PROPOSING_REPAIR --> VALIDATING_PATCH: syntax, allowlist, /dev/null checks
  VALIDATING_PATCH --> RUNNING_DEVELOPMENT_EXPERIMENT: Docker + Host Broker
  RUNNING_DEVELOPMENT_EXPERIMENT --> REVIEWING_FEEDBACK
  REVIEWING_FEEDBACK --> PROPOSING_REPAIR: failure & budget remains
  REVIEWING_FEEDBACK --> DEVELOPMENT_ELIGIBLE: dev correctness + budget pass
  DEVELOPMENT_ELIGIBLE --> FINAL_EVALUATION: single-shot (no retry)
  FINAL_EVALUATION --> VERIFIED_FOR_SCOPE
  REVIEWING_FEEDBACK --> BUDGET_EXHAUSTED
```

#### Trusted Evaluator & SQLite Resource Broker Interaction
```mermaid
sequenceDiagram
  autonumber
  participant Host as Host TrustedEvaluator
  participant Broker as Host SQLiteResourceBroker (:memory:)
  participant Worker as Docker Worker (65534:65534, --network=none)

  Host->>Worker: Launch /worker_runtime/candidate_worker.py:ro + /workspace:ro
  Host->>Broker: Seed scenario DB + enable set_trace_callback & set_authorizer
  Host->>Worker: JSON-line request (cp4-exec-proto-v1, <= 65,536 B)
  Worker->>Host: Resource op request (SQL query over stdio)
  Host->>Broker: Authorizer check + execute + count queries & deadlines
  Broker-->>Host: Bounded rows + trace telemetry
  Host-->>Worker: Typed query response
  Worker-->>Host: Operation completion (stdout fd=1 redirected cleanly)
```

#### Independent Final-Grading Sequence
```mermaid
sequenceDiagram
  autonumber
  participant Ctrl as Bounded Controller
  participant Grader as IndependentFinalGrader
  participant Eval as Fresh Docker + Broker

  Ctrl->>Grader: Eligible candidate (patch_diff, patch_hash, expected_content_hash)
  Grader->>Grader: Reconstruct XY + patch cleanly outside search memory
  Grader->>Grader: Assert content_hash == expected_content_hash
  Grader->>Eval: Execute protected final assertions & unseen workload
  Eval-->>Grader: Correctness + authoritative SQLite query cost
  Grader->>Grader: Check all 9 AcceptanceConditions -> write SHA-256 receipt
```

#### Benchmark Strategy Comparison (`2x2` Factorial)
```mermaid
flowchart LR
  TASK["MergeFlow-Bench Task"] --> S1["S1: Diff-Sequential (No Graph, Sequential)"]
  TASK --> S2["S2: Diff-Joint (No Graph, Joint Feedback)"]
  TASK --> S3["S3: Graph-Sequential (Graph, Sequential)"]
  TASK --> S4["S4: Graph-Joint (Graph + Joint Feedback)"]
  S1 & S2 & S3 & S4 --> STATS["Exact McNemar + Holm-Bonferroni + Block Bootstrap"]
```

</details>

---

<a id="studio"></a>
## MergeFlow Studio (`Warm Minimalism` UI)

All captures below were taken from a live isolated `v0.1.0-rc.3` (`0.1.0rc3`) Studio instance on `127.0.0.1:18440` with a disposable SQLite database, bundled offline Inter + JetBrains Mono fonts, and zero external CDN requests. Historical `CP4`/`CP5` runs and `CP4` controlled reference pairs are explicitly tagged by provenance badges.

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/01-overview.png" alt="MergeFlow Studio Overview Workspace" />
      <br /><b>Overview Workspace (<code>/</code>)</b><br />
      <sub>Warm cream canvas showing honest <code>0/24</code> held-out status, runtime readiness, and recent activity.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/03-intelligence.png" alt="Change Intelligence 2D Flow Graph" />
      <br /><b>Change Intelligence (<code>/intelligence</code>)</b><br />
      <sub>Interactive <code>@xyflow/react</code> 2D Change-Impact Graph, node inspector, and Accessible Table mode.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/04-agent-runs.png" alt="Bounded Agent Runs Workspace" />
      <br /><b>Agent Runs (<code>/agents</code>)</b><br />
      <sub>Bounded launcher, provenance-tagged history, resource budget meters, and SSE event timelines.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/05-repairs.png" alt="Repairs and Candidate Lineage Workspace" />
      <br /><b>Repairs &amp; Diffs (<code>/repairs</code>)</b><br />
      <sub>Candidate refinement lineage graph, query-cost telemetry, and unified patch diffs.</sub>
    </td>
  </tr>
</table>

<details>
<summary><strong>Explore all remaining Studio views: Repositories, Performance, Verification, Benchmarks, Evidence, Settings &amp; Mobile (390 px)</strong></summary>

<br />

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/02-repositories.png" alt="Repositories Workspace" />
      <br /><b>Repositories (<code>/repositories</code>)</b><br />
      <sub>18 controlled benchmark scenarios (<code>MF-018</code> marked <code>UNSUPPORTED</code>) plus read-only local Git repos.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/06-performance.png" alt="Performance Benchmarks Workspace" />
      <br /><b>Performance (<code>/performance</code>)</b><br />
      <sub>Controlled CP4 AB/BA reference pairs (<code>MF-001</code>–<code>MF-003</code>) with bootstrap 95% CIs.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/07-verification.png" alt="Verification Workspace" />
      <br /><b>Verification (<code>/verification</code>)</b><br />
      <sub>9-clause acceptance condition inspection and SQLite-persisted local human review markers.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/08-benchmarks.png" alt="MergeFlow-Bench Workspace" />
      <br /><b>MergeFlow-Bench (<code>/benchmarks</code>)</b><br />
      <sub>Sanitized 18-task registry, <code>0/24</code> held-out scorecard, and dry-run campaign planner.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/09-evidence.png" alt="Evidence and Receipts Workspace" />
      <br /><b>Evidence &amp; Receipts (<code>/evidence</code>)</b><br />
      <sub>Live offline SHA-256 receipt verification (<code>RECEIPT_VALID</code>) and sanitized artifact catalog.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/media/screenshots/10-settings.png" alt="Settings and Runtime Diagnostics" />
      <br /><b>Settings &amp; Runtime (<code>/settings</code>)</b><br />
      <sub>Warm Cream / optional Warm Stone preferences, capability diagnostics, and job controls.</sub>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <img src="docs/media/screenshots/11-mobile-overview.png" alt="390px Responsive Mobile Overview" width="380" />
      <br /><b>Responsive Mobile Layout (<code>390 px</code>)</b><br />
      <sub>Clean single-column navigation and readable metrics on narrow viewports.</sub>
    </td>
  </tr>
</table>

</details>

---

<a id="agent-runtime"></a>
## Bounded Agent Runtime & Model Providers

### Logical Roles & Protocol Ceilings
MergeFlow's `BoundedAgentController` (`src/mergeflow/agents/controller.py`) executes **`Investigator`** and **`Joint Reconciler`** as **two logical roles inside one bounded controller**—not independent multi-agent network services.

- **18-Tool Registry (`src/mergeflow/agents/tools.py`):** Restricts inspection to `SanitizedTaskExport` (blocking `scenarios.py`, `.env*`, `checkpoints/*`, and protected final specs), gates graph tools (`inspect_related_symbols`, `inspect_resource_access`) to `graph-*` arms, and tracks `propose_patch`, `run_correctness`, `measure_queries`, `read_experiment_history`, `get_remaining_budget`, and `escalate`.
- **Context & Search Ceilings (`context_manager.py`, `models.py`):** Default `cp3_matched_default` / progressive `12,000`-character prompt budget (`4,800` source, `1,800` anchors, `1,800` diff, `1,600` graph, `1,400` history, `1,200` perf); bounded candidate attempts, model calls, diagnostic probes, and charged correctness/workload evaluations; candidate deduplication on both `patch_hash` and `content_hash`; parent-aware lineage + stagnation fallback (`temp=0.2`); and single-shot `FINAL_EVALUATION` without retries.
- **Model Providers (`src/mergeflow/agents/providers/`):**
  - `OllamaProvider` — Loopback `http://127.0.0.1:11434/api/chat` JSON mode (tested locally with `qwen2.5-coder:7b` and `qwen2.5:3b-instruct`; auto-pull disabled).
  - `MockModelProvider` — Deterministic offline test double (`mock-deterministic-v1`, `is_mock=True`) for CI and Studio mock runs.

---

<a id="security"></a>
## Security & Verification Architecture

| Boundary Layer | Enforced Control & Scope |
|---|---|
| **Repository & Path Isolation** | Local repos must resolve inside `allowed_repository_roots` (blocking `..` and symlink escapes with `400`/`403`); source readers block `.env`, `.git/`, `secret`, `credential`, `.pem`, `.key`, and `protected_specs`; `AUTHORIZED_LOCAL_REPO` forbids live repair execution. |
| **Patch & AST Pre-Validation** | Rejects binary diffs, symlinks, file mode changes, bare `--- /dev/null` and `+++ /dev/null` headers outside hunk bodies (`patch_validator.py`), unauthorized paths, oversized diffs, and Python syntax errors before container launch. |
| **Docker Worker Isolation** | Hardened `docker run --rm --init -i --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges:true --user=65534:65534 --cpus=1.0 --memory=256m --pids-limit=64 --tmpfs=/tmp:rw,noexec,nosuid,size=64m` mounting `/workspace:ro` + `/worker_runtime:ro` only (`allow_host_fallback=False`). Relies on Docker Desktop Linux VM isolation; does not claim kernel-level multi-tenant hardening. |
| **Host-Owned Evaluator & Broker** | `TrustedEvaluator` and `SQLiteResourceBroker` run on the host over `cp4-exec-proto-v1` JSON-line stdio (`65,536 B` frame cap). C-level `set_authorizer` blocks `PRAGMA`/`ATTACH`/`ALTER`/`DROP`/`TRIGGER`; `set_trace_callback` + `set_progress_handler` enforce external query counting & deadlines. |
| **Protected Grading & Receipts** | `IndependentFinalGrader` reconstructs candidates outside search memory, verifies `content_hash`, checks 9 `AcceptanceConditions`, and writes canonical SHA-256 receipts (`verify_receipt` validates digests & verdict consistency; receipts are unsigned consistency hashes, not asymmetric signatures). |
| **Loopback Studio & Session TTL** | Loopback `127.0.0.1` bind default; `Host` & `Origin` validation; opaque random `HttpOnly; SameSite=Strict` `mf_studio_session` cookie with **8-hour (`28800s`) default server TTL** (`MERGEFLOW_STUDIO_SESSION_TTL_SECONDS`) + automatic expired-session pruning; `X-MergeFlow-Token` verified via `hmac.compare_digest`; SSE stream session checks; and path-sanitized error/artifact responses. |

See [`docs/SECURITY_MODEL.md`](docs/SECURITY_MODEL.md) and [`checkpoints/CP4/THREAT_MODEL.md`](checkpoints/CP4/THREAT_MODEL.md).

---

<a id="benchmarks"></a>
## Research & Evaluation Results

All quantitative metrics below distinguish controlled synthetic baselines from autonomous held-out inference:

- **CP1 Deterministic Pilot & Order Sensitivity:** An initial fixed-order `4/4` vs `1/4` pool advantage narrowed to `24/40` vs `23/40` under randomized ordering and collapsed to `1/4 vs 1/4` when author refinement hints were anonymized (`checkpoints/CP2/results/cp1_robustness.json`).
- **CP2 Change Intelligence (`12` Synthetic Fixtures):**

| Metric | Diff-Only | Graph-Assisted |
|---|---:|---:|
| **Precision** | `45.45%` | **`72.73%`** |
| **Recall** | `62.50%` | **`100.00%`** |

- **CP4 Controlled Reference Performance (`30` Seeded `AB`/`BA` Docker IPC Pairs per Scenario):** Human-authored reference implementations (not autonomous LLM repairs):

| Scenario | Reference Queries | Efficient Reference Queries | Measured Latency Reduction |
|---|---:|---:|---:|
| **MF-001** | `12` | `5` | **`16.16%`** |
| **MF-002** | `10` | `4` | **`45.15%`** |
| **MF-003** | `21` | `2` | **`81.03%`** |

- **CP5 Autonomous Repair Evaluation (`qwen2.5-coder:7b`, `ast-guided-v1`):**
  - **Development (`MF-001`):** **`2` verified repairs** (`RECEIPT_VALID`, `dev Q=5/6`, `final Q=10/10`), excluded from held-out scoring.
  - **Calibration (`MF-007`–`MF-009`):** **`0 / 4`** verified repairs.
  - **Held-Out Negative Controls:** **`2 / 2`** correctly classified (`100%`).
  - **Held-Out Matched Campaign (`24` Runs across `MF-010`–`MF-015`):**

| Strategy | Verified Repairs |
|---|---:|
| **Diff-Sequential (`S1`)** | `0 / 6` |
| **Diff-Joint (`S2`)** | `0 / 6` |
| **Graph-Sequential (`S3`)** | `0 / 6` |
| **Graph-Joint (`S4`)** | `0 / 6` |

> **Hypothesis Verdict:** **`NO_DEMONSTRATED_ADVANTAGE`** across `HYP-A`, `HYP-B`, and `HYP-C` (`family_bootstrap_ci = [0.0, 0.0]`). All-zero outcomes reflect a 7B local inference floor effect rather than proof of strategy equivalence. Full ledger: [`docs/ENGINEERING_EVIDENCE.md`](docs/ENGINEERING_EVIDENCE.md) · [`docs/RESEARCH_REPORT.md`](docs/RESEARCH_REPORT.md).

---

<a id="verification"></a>
## Audit & Verification Status

### First-Party Verification (`v0.1.0-rc.3`, `FINAL-CORRECTIONS`)

| Gate | Command / Procedure | Result |
|---|---|---|
| **Python Test Suite** | `.venv/bin/python -m pytest -q` | **PASS (`186` passed, `0` failed, `0` skipped)** |
| **Frontend Unit Tests** | `npm run test` (`apps/studio-web`, Vitest `5.1.2`) | **PASS (`11` passed across `2` files)** |
| **Browser E2E Suite** | `npx playwright test` (isolated Studio `18437`/`18438`) | **PASS (`2` E2E specs passed, `12` captures)** |
| **Python Lint & Format** | `ruff format --check .` & `ruff check .` | **PASS (`274` files formatted, `0` lint errors)** |
| **Dependency Security** | `npm audit --json` & `pip-audit 2.10.1` (`requirements/full.lock.txt`) | **PASS (`0` npm advisories; `0` Python advisories across `28` packages)** |
| **Live Docker Probes (`F-012A`)** | Docker `29.10.1` inspect, negative container probes & `TrustedEvaluator` | **PASS (`0` leftover containers, `4/4` grader cases)** |
| **Receipts & Leakage** | `verify_receipt` & `build_sanitized_task_export` | **PASS (`7/7` valid receipts, `3/3` tampers rejected, `18/18` tasks clean)** |
| **Clean Outside-Repo Installs** | Clean Core (`--no-deps`) & Locked Studio (`studio.lock.txt`, port `18439`) | **PASS (`mergeflow 0.1.0rc3`, `MF-001` static analysis `COMPLETED`)** |

### Audit & Acceptance Provenance
- **Independent Codex Audit (`v0.1.0-rc.2`):** **`84 PASS`**, **`14 FAIL`** (`F-001`–`F-014`), **`2 NOT VERIFIED`** (`F-012A`, `F-012B`), verdict **`AUDIT_PASS_WITH_REQUIRED_CORRECTIONS`**.
- **Post-Correction Re-Verification:** `v0.1.0-rc.3` corrections were **first-party verified** by Antigravity; independent post-correction Codex re-verification was **waived by the developer**.
- **Personal Operator Acceptance:** **`0 / 10 PENDING`** ([`docs/FINAL_PERSONAL_ACCEPTANCE.md`](docs/FINAL_PERSONAL_ACCEPTANCE.md)).

---

## Repository Structure

```text
Merge-Flow-AI/
├── README.md
├── LICENSE                         # MIT License (Copyright 2026 Mithran A)
├── NOTICE                          # Scope, external dependencies, models & local media notice
├── .gitignore
├── .github/workflows/ci.yml        # Locked dev CI + Vite frontend CI (local only)
├── pyproject.toml                  # 0.1.0rc3; MIT; zero core deps; [studio] & [dev] extras
├── requirements/                   # Clean macOS arm64 lockfiles (core, studio, dev, full)
├── src/mergeflow/                  # Pure-stdlib core engine, CLI, optional studio/ backend
│   ├── repository/                 # Immutable Git B/X/Y/XY workspace & diff helpers
│   ├── evaluation/                 # Four-revision semantic & query-cost evaluation
│   ├── intelligence/               # Python AST, SQL/cache analyzer & Change-Impact Graph
│   ├── agents/                     # 16-state controller, 18 tools, Ollama & Mock providers
│   ├── execution/                  # Patch validator, AST anchors, Docker runner & SQLite broker
│   ├── verification/               # IndependentFinalGrader, 9-clause gate & SHA-256 receipts
│   ├── performance/                # Paired AB/BA latency & bootstrap statistics
│   ├── pilot/ & bench/             # Scenario catalog & MergeFlow-Bench v1.0.0 engine
│   └── studio/                     # Optional FastAPI loopback API, SQLite WAL & SSE bus
├── apps/studio-web/                # Warm Minimalism React 18 + TypeScript + Vite 7 SPA
├── tests/                          # 186 automated Python tests
├── benchmarks/mergeflow_bench/     # Sanitized public task specs & frozen protocols
├── scripts/                        # studio-dev.sh & studio-build.sh
└── docs/                           # Architecture, Evidence, Security, Quickstart, Notices & Media
    ├── BENCHMARK_PUBLICATION_POLICY.md
    ├── ENGINEERING_EVIDENCE.md
    ├── FINAL_PERSONAL_ACCEPTANCE.md
    ├── SHOWCASE_SERIES.md
    ├── THIRD_PARTY_NOTICES.md
    └── media/                      # Hero banner, video thumbnails, 8 diagrams & 11 Studio captures
```

*(Note: Local `.venv/`, `**/node_modules/`, `audit/`, `.mergeflow_studio/`, `dist/`, `tmp/`, and the `media/mergeflow-showcase/` video/audio/Remotion workspace remain excluded from public source commits.)*

---

<a id="quick-start"></a>
## Local Installation & Quick Start

Verified on **macOS `27.0.1` (`arm64`, Apple Silicon M4, `16 GB` RAM)** with **Python `3.11.15`**, **Node `v24.22.1` (`npm 11.19.1`)**, **Git `2.54.0`**, and optional **Docker `29.10.1`** (`python:3.11-slim`) + **Ollama `0.40.21`** (`qwen2.5-coder:7b`). Cross-platform Linux/Windows support is not runtime-verified.

### 1. Install Python Environment
`MergeFlow-Core` requires **zero PyPI runtime dependencies**; `MergeFlow Studio` requires the optional `[studio]` dependencies.

```bash
python3.11 -m venv .venv

# Option A: Locked Studio + Dev profile (recommended on macOS arm64 / Python 3.11)
.venv/bin/python -m pip install -r requirements/full.lock.txt
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .

# Option B: Core CLI & deterministic integration engine only (zero third-party runtime deps)
# .venv/bin/python -m pip install --no-deps --no-build-isolation -e .
```

### 2. Build the Studio Frontend
```bash
cd apps/studio-web && npm ci && npm run build && cd ../..
# Equivalent helper: ./scripts/studio-build.sh
```

### 3. Run Deterministic Offline Checks (No Docker or Ollama Required)
```bash
.venv/bin/mergeflow doctor
.venv/bin/python -m pytest -q tests/test_smoke.py tests/test_studio_security.py tests/test_patch_validation.py
cd apps/studio-web && npm run lint && npm run typecheck && npm run test && cd ../..
```

### 4. Start MergeFlow Studio Locally (`http://127.0.0.1:8420`)
```bash
.venv/bin/mergeflow studio ingest
.venv/bin/mergeflow studio start
```
Open **`http://127.0.0.1:8420`** in your browser (`localhost` / `127.0.0.1` loopback only). Press `Ctrl+C` to stop cleanly.

*(Optional Live Execution: Start Docker Desktop with `docker pull python:3.11-slim` and start local Ollama with `ollama pull qwen2.5-coder:7b`; automatic model pulls and unrestricted host fallbacks are intentionally disabled.)*

---

<a id="limitations"></a>
<a id="licensing"></a>
## Limitations, Governance & Licensing

### Known Technical & Methodological Limitations
1. **7B Local Inference Floor:** `0/24` held-out verified repairs under `qwen2.5-coder:7b` (`NO_DEMONSTRATED_ADVANTAGE` on `HYP-A`–`HYP-C`).
2. **Synthetic Python Scope:** Static AST inspection targets declared Python/SQLite patterns; dynamic `getattr`/f-string SQL (`SA-005`) and textual conflicts (`MF-018`) are outside autonomous repair scope.
3. **Single-Developer Local Boundaries:** Loopback binding only, max `1` concurrent heavy job, `AUTHORIZED_LOCAL_REPO` limited to static analysis, Docker Desktop VM boundary, and unsigned SHA-256 receipts. See [`docs/RESEARCH_LIMITATIONS.md`](docs/RESEARCH_LIMITATIONS.md).

### Publication Policies & Licensing
- **Repository Source & Original Visuals:** **[MIT License](LICENSE)**, Copyright (c) 2026 Mithran A. See [`NOTICE`](NOTICE) and [`docs/THIRD_PARTY_NOTICES.md`](docs/THIRD_PARTY_NOTICES.md) for upstream Python (`[studio]`/`[dev]`), npm, bundled `@fontsource/*` (`OFL-1.1`), Docker (`python:3.11-slim`), and external Ollama weight notices (never redistributed).
- **Open Historical Benchmark Policy:** `MergeFlow-Bench v1.0.0` (`src/mergeflow/bench/`, `src/mergeflow/pilot/scenarios.py`, `benchmarks/mergeflow_bench/`) is published openly as a **historical research benchmark** ([`docs/BENCHMARK_PUBLICATION_POLICY.md`](docs/BENCHMARK_PUBLICATION_POLICY.md)). Runtime evaluator protections (`18/18` sanitized exports) remain enforced; published tasks cannot serve as fresh unseen evaluations in future studies.
- **Local-Only Video Policy:** All original V1/V2 `.mp4` videos, `.wav` soundtrack files, and editable Remotion production assets (`remotion@4.0.549`) remain strictly local outside this public snapshot. Only cleared thumbnails, diagrams, and Studio screenshots are published under `docs/media/` (`Rendered locally — public video upload pending.`).

---

<p align="center">
  Designed and engineered by <strong>Mithran A</strong> · MergeFlow AI (<code>v0.1.0-rc.3</code>)
</p>
