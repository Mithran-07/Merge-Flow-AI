# AGENTS.md — Shared Instructions for Google Antigravity and OpenAI Codex

This file defines the mandatory operating rules for all AI coding agents (including Google Antigravity and OpenAI Codex) and human contributors working in the **MergeFlow AI** repository.

---

## 1. Project Continuity

Before beginning any task, read the following repository files in order:

1. `AGENTS.md` (this file)
2. `docs/MASTER_SPECIFICATION.md`
3. `docs/PROJECT_STATUS.md`
4. `docs/DECISION_LOG.md`
5. The current checkpoint requirements (e.g., `checkpoints/CP0/REPORT.md` or the active checkpoint prompt/plan)
6. Relevant existing source code and tests under `src/` and `tests/`

Rules:
- Explicitly confirm the current checkpoint before writing code or modifying configuration.
- Never assume a later checkpoint has been approved.
- Maintain all architectural decisions, implementation constraints, checkpoint evidence, and open blockers in shared repository files rather than relying on platform-specific conversation history.

---

## 2. Collaborative Development (Antigravity + Codex)

Google Antigravity and OpenAI Codex work collaboratively on this exact same local project folder.

- Inspect `git status` before making changes to detect concurrent or uncommitted work.
- Do not simultaneously modify files that another agent is actively editing.
- Preserve unrelated existing changes and existing documentation unless explicitly instructed to update them.
- Do not overwrite another agent's work.
- Use separate Git worktrees for independent parallel implementation **only** when explicitly authorized.

---

## 3. Scope Discipline

- Implement **only** the assigned checkpoint.
- Do not add unrelated features, speculative modules, or premature abstractions.
- Do not create unnecessary frameworks or install future checkpoint dependencies prematurely.
- Do not change established architectural decisions without recording an ADR update or new ADR entry with justification in `docs/DECISION_LOG.md`.
- Prefer the smallest, cleanest implementation that satisfies the checkpoint requirements.

---

## 4. Research Integrity

Always distinguish clearly between:

- **Proposed functionality** (planned in specs/roadmaps, not yet built)
- **Implemented functionality** (exists in `src/`)
- **Tested functionality** (covered by executed local tests)
- **Independently verified functionality** (validated against held-out checks or independent evaluation rules)
- **Author-reported research results** (claims from external papers/reports, clearly attributed)
- **Actual local experimental results** (measured directly in this repository)

Rules:
- Never invent test counts, benchmark results, performance improvements, citations, file hashes, or source inspections.
- Never fabricate missing research files; record missing sources explicitly in `docs/research/RESEARCH_INDEX.md`.
- Do not present planned capabilities as implemented features.

---

## 5. Engineering Standards

- Use clear, modular Python interfaces following the `src/` layout.
- Use explicit type hints where appropriate (`requires-python >= 3.11`).
- Prefer deterministic behavior for verification, measurement, and reporting.
- Preserve reproducibility (capture versions, seeds, commands, and exit codes).
- Write meaningful tests alongside every implementation change.
- Handle errors explicitly rather than silently swallowing failures.
- Record assumptions, compromises, and known limitations openly.
- Avoid unnecessary abstractions, duplicated logic, or dead code.

---

## 6. Verification Integrity

- A repair or coding agent must **never** modify its own acceptance requirements.
- Future independent evaluation tests, grading rules, and held-out workloads require **filesystem, process, and tool-access separation** from candidate-generating agents (Python module and import boundaries alone are insufficient).
- Candidate patches must never be permitted to modify evaluation infrastructure, query/latency counter instrumentation, or grading logic.
- Missing observations, skipped assertions, unexecuted checks, inapplicable checks, or missing required tests must **never** be treated as passing or successful verification; explicitly distinguish applicable, inapplicable, missing, and failed checks across `B`, `X`, `Y`, and `XY`.
- Passing tests provides bounded evidence under specific fixtures—not proof of general correctness.

---

## 7. Execution Boundaries

- Operate only within explicitly authorized repositories and workspaces.
- Never access production credentials or real customer data for controlled experiments.
- Never commit secrets, `.env` files, or private tokens.
- Never configure remotes, publish packages, push branches, or deploy to cloud infrastructure without explicit developer approval.
- Never alter global Git configuration (`user.name`, `user.email`, etc.) without explicit developer authorization.
- Essential restricted execution isolation is a **CP3 prerequisite** before running LLM-generated or untrusted candidate code (not deferred to CP4); CP1 may execute only original, reviewed synthetic fixtures. **Git worktrees alone are not security sandboxes**.

---

## 8. Checkpoint Reporting

For every completed or attempted checkpoint, record an evidence report (`checkpoints/<CP>/REPORT.md` and `checkpoints/<CP>/verification.json`) and provide a handover containing:

1. Objective
2. Actual implementation
3. Files created
4. Files modified
5. Commands executed
6. Test results
7. Verification evidence
8. Known limitations
9. Architectural decisions
10. Remaining work
11. Recommended next checkpoint

**Stop Rule:** Stop immediately after completing the assigned checkpoint and verification handover. Do **not** automatically proceed to the next checkpoint without explicit developer approval.
