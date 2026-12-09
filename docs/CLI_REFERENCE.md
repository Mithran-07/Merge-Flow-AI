# MergeFlow AI — CLI Reference (`mergeflow`)

Verified directly against `src/mergeflow/cli.py` (`mergeflow 0.1.0rc3`).

## Global & Environment Commands

- `mergeflow --help` — Show CLI help tree.
- `mergeflow --version` — Print installed package version (`mergeflow 0.1.0rc3`).
- `mergeflow status [--json]` — Show project name, version (`0.1.0rc3`), current checkpoint (`FINAL-CORRECTIONS`), and initialization status.
- `mergeflow doctor [--json]` — Read-only host check (`python_version >= 3.11`, OS, arch, `git`, `sqlite`, `.venv`).

## CP1 Integration & Deterministic Search (`scenarios`, `evaluate`, `compare`, `pilot`)

- `mergeflow scenarios list [--json]` — List core integration scenarios (`MF-001`–`MF-006`).
- `mergeflow evaluate --scenario <id> [--candidate <cid>] [--json]` — Run deterministic four-revision (`B`, `X`, `Y`, `XY`) evaluation.
- `mergeflow compare --scenario <id> [--json]` — Run matched policy comparison on fixed scenario pool.
- `mergeflow pilot run [--budget ...] [--output-dir ...] [--reproducibility-runs N] [--json]` — Execute CP1 deterministic pilot comparison.

## CP2 Static Intelligence (`analyze`)

- `mergeflow analyze --repo <path> --base <ref> --branch-x <ref> --branch-y <ref> [--combined <ref>] [--ablation ...] [--json]` — Immutable read-only Git + Python AST + Change-Impact Graph analysis (`SA-001`–`SA-006` / local repos; zero code execution).

## CP3 Bounded Agent (`agent`)

- `mergeflow agent doctor [--json]` — Check CP3–CP4 evaluator readiness, Docker, Ollama providers, and CP4 receipts (`11` checks).
- `mergeflow agent providers [--json]` — Inspect available `mock` and `ollama` providers plus installed local models.
- `mergeflow agent run --scenario <id> --strategy <S> --provider {mock,ollama} [--model <m>] [--execution-backend {hardened,legacy-cp3}] [--repair-representation {ast-guided-v1,structured_edits,unified_diff}] ...` — Execute single bounded autonomous repair run.

## CP4 Hardened Execution, Receipts & Statistical Benchmarking

- `mergeflow execution doctor [--container-image <img>] [--json]` — Verify hardened Docker runtime image & non-fallback execution prerequisites.
- `mergeflow execution verify-isolation [--include-communication] [--include-compatibility] [--json]` — Execute live Docker isolation, IPC, and query-parity probes.
- `mergeflow verification evaluate --scenario <id> --controlled-candidate <cid> [--output-receipt <path>]` — Run `IndependentFinalGrader` and write canonical SHA-256 receipt.
- `mergeflow receipt verify --receipt <path> [--json]` — Independently verify canonical receipt digest and 9-clause acceptance verdict consistency.
- `mergeflow benchmark run --scenario <id> [--warmups 5] [--repetitions 30] [--seed 4204] [--json]` — Run interleaved AB/BA latency & query benchmark.

## CP5 MergeFlow-Bench (`bench`)

- `mergeflow bench list [--split ...] [--json]` — List 18 `mergeflow-bench-v1.0.0` tasks.
- `mergeflow bench inspect --task <id> [--json]` — Inspect agent-safe public task export (protected specs stripped).
- `mergeflow bench validate --task <id> [--backend {docker,subprocess}] [--json]` — Run 14-check QA validation.
- `mergeflow bench plan --split <split> [--tasks ...] [--json]` — Generate frozen SHA-256 campaign protocol without running models.
- `mergeflow bench run --protocol <json> --campaign-dir <dir> [--max-runs N] [--mock]` — Execute resumable campaign.
- `mergeflow bench resume --campaign-dir <dir> [...]` — Resume interrupted campaign cleanly without re-running completed entries.
- `mergeflow bench analyze --campaign-dir <dir> [--json]` & `mergeflow bench report --campaign-dir <dir>` — Compute statistics and Markdown scorecard.

## CP6 MergeFlow Studio (`studio`)

- `mergeflow studio ingest [--json]` — Run idempotent read-only CP2–CP5 historical evidence ingestion into `.mergeflow_studio/studio.db`.
- `mergeflow studio status [--json]` — Report Studio runtime capabilities and filesystem/receipt consistency.
- `mergeflow studio start [--host 127.0.0.1] [--port 8420] [--dev] [--simulate-unavailable]` — Launch loopback-only FastAPI + static SPA server.
