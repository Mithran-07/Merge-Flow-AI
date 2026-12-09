# MergeFlow AI CP5 Research Limitations (`RESEARCH_LIMITATIONS.md`)

This document discloses all methodological, experimental, infrastructure, and statistical limitations of CP5 (`MergeFlow-Bench` and the refined AST-guided autonomous repair evaluation). Engineering test passage proves bounded system behavior under deterministic fixtures—**not** autonomous repair capability or superiority on general software engineering tasks.

---

## 1. Benchmark & Scope Limitations

1. **Small Synthetic Repository Scope:** `mergeflow-bench-v1.0.0` contains **18 tasks total** (**13** repair-eligible, **4** negative controls, **1** unsupported textual-conflict control), with **6** held-out primary repair tasks (`MF-010`–`MF-015`). Each scenario edits one small Python stdlib production module interacting with a local SQLite database, rather than multi-package repositories, external ORMs, network services, or concurrent runtimes.
2. **Task Authoring by the Implementation Environment:** Although development (`MF-001`–`MF-006`), calibration (`MF-007`–`MF-009`), and held-out (`MF-010`–`MF-018`) scenarios belong to 18 distinct `task_family` strings (`zero_family_overlap: true`), all new tasks were authored within the CP5 workspace. Splits therefore establish **runtime-agent-held-out** and **development-separated** isolation—not independent external blind authoring.
3. **Existing Development-Task Familiarity:** `MF-001`–`MF-006` existed in CP1–CP4 prior to CP5. Only unseen `MF-007`–`MF-009` (calibration) and `MF-010`–`MF-018` (held-out) represent post-CP4 families. Dev-only successes on `MF-001` are explicitly excluded from held-out numerator claims (§104).
4. **Potential Correlated Task Variants:** All scenarios follow a shared architectural idiom (deterministic 4-revision Git history + SQLite helper service module + query budget constraints), which limits structural diversity relative to unconstrained open-source repositories.
5. **Restricted SQLite & Clean-Merge Compatibility:** Authoritative resource metering currently supports only SQLite read/DML counts via `SQLiteResourceBroker`. Scenarios requiring non-SQLite stores, external services, or genuine Git textual conflict resolution (`MF-018`, `app/config_calc.py`, `merge_clean=False`) are unsupported and explicitly excluded.

---

## 2. Live Agent, Model & Hardware Constraints

6. **Local 7B Model Floor Effect (`qwen2.5-coder:7b`):** Across the frozen held-out campaign (`cp5-held-out-v1.0.0`), the local quantized `qwen2.5-coder:7b` model achieved **`0/24`** verified held-out repairs across all four strategies (`S1`–`S4`) and **`0/4`** on calibration (`MF-007`–`MF-009`), despite passing **13/13** reference feasibility checks. Functional semantic reasoning errors (`FUNCTIONAL_REPAIR_FAILURE`: `14/24` earliest, `18/24` contributing) and invalid AST edits / stagnation (`INVALID_SOURCE_EDIT`: `10/24` contributing; `DUPLICATE_PROPOSAL_EXHAUSTION`: `8/24` contributing) dominated execution.
7. **Inference Nondeterminism & Stagnation Escalation:** While base inference uses `seed=42, temperature=0.0`, the bounded controller intentionally escalates consecutive stagnation events to `temperature=0.2` with a shifted seed, making failed retry trajectories sensitive to sampling jitter and exact context ordering.
8. **Hardware & Wall-Clock Runtime Constraints:** Experiments ran strictly sequentially on a 16 GB Apple MacBook Air (M4) running Docker Desktop `29.6.1` and Ollama `0.40.19`. Two host-sleep interruptions temporarily stopped Docker/Ollama during the initial run pass (requiring resumable `__retry1` execution on runs `16`–`26`), and 2 held-out `graph-joint` runs terminated with `PROVIDER_FAILURE` (`MF-011_graph-joint` 180s Ollama request timeout; `MF-014_graph-joint` Ollama connection drop at `05:37:20Z`). Several other runs (`MF-010_diff-sequential`, `MF-011` `S1`–`S3`, `MF-013` `S1`–`S4`) exhausted the 450s wall-clock deadline before consuming all model calls.

---

## 3. Statistical & Experimental Limitations

9. **Small Sample Size & Zero-Success Floor:** With **6** complete matched held-out blocks (`N = 6 < 8`) and `0/6` successes in every strategy (`S1`–`S4`), `absolute_rate_diff = 0.0`, all McNemar exact two-sided p-values are `None` (0 discordant pairs), and the conditional efficiency pair count is `0`. A zero-floor outcome provides **no evidence to distinguish strategies**—it represents `NO_DEMONSTRATED_ADVANTAGE` at 7B capacity rather than equivalence or proof of no effect under stronger models.
10. **Absence of Independent Industrial Evaluation:** No external third-party codebases, pull requests, or multi-model frontier comparisons were executed in CP5.
11. **Reduced Benchmark Size:** Constructed **18** tasks (6 held-out repair blocks) instead of the nominal ~30 upper target; practical minimum of 12 tasks was exceeded, and the reduced scope is documented transparently rather than padded with near-duplicate variants.

---

## 4. Governance & Threat-Model Residual Limitations

12. **Deferred OpenAI Codex Audit & Deferred Git Commit/Push:** Independent multi-agent audit by OpenAI Codex remains deferred until overall development completion, and main-project Git identity / initial commit / remote push / licensing remain deferred.
13. **Residual Sandbox & Receipt Threat Model:** Hardened candidate execution isolates code in `--network none --read-only` Docker containers (`python@sha256:70328419...`) with host-owned evaluation and SQLite proxying; however, containers still share the macOS/Linux VM kernel rather than hardware-isolated microVMs, and unsigned SHA-256 verification receipts establish **internal consistency**, not cryptographic non-repudiation or PKI signatures.
