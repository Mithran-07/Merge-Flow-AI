# MergeFlow AI — CP2 Change Intelligence & Evaluation Protocol

**Protocol Version:** `cp2-intel-v1.0.0`  
**Machine-Readable Manifest:** [analysis_protocol.json](analysis_protocol.json)  
**Pre-CP2 Snapshot Manifest:** [source_manifest.json](source_manifest.json)  
**CP1 Frozen Protocol (Preserved):** [../CP1/PROTOCOL.md](../CP1/PROTOCOL.md) (`cp1-v1.0.0`)

---

## 1. Purpose and Scope Boundaries

CP2 defines the deterministic, read-only **Shared Change Intelligence & Cross-Branch Dependency Analysis Engine** (`src/mergeflow/intelligence/`). Key operational and scientific rules:

1. **Zero LLM Execution:** Static analysis uses deterministic Git object inspection and Python standard-library `ast` parsing (`dependencies = []` runtime additions). No LLM SDKs or model calls occur.
2. **Non-Execution of Analyzed Source Code:** Repository Python files are read as immutable Git blobs (`git cat-file blob <rev>:<path>`) and parsed with `ast.parse` only; analyzed repository code is never imported, eval'd, or executed by static analysis.
3. **No Oracle / Scenario-ID Leakage:** The intelligence engine receives only repository locations and immutable commit references (`B`, `X`, `Y`, optional `XY`). Scenario identifiers, expected outcomes, hidden final checks, hidden final workloads, and full-pool candidate histories are strictly excluded from static analysis and generated contexts.
4. **Epistemic Status Separation:** Static analysis emits `potential_interaction` hypotheses only (`InteractionStatus.POTENTIAL_INTERACTION`). Runtime confirmation (`runtime_confirmed_failure`) or rejection (`runtime_rejected_hypothesis`) is attached separately post-hoc only from controlled CP1 development evaluation (`--with-runtime`) and never overrides static uncertainty records.
5. **Preserved Predecessor Evidence:** All CP0 and CP1 artifacts under `checkpoints/CP0/` and `checkpoints/CP1/` remain immutable (`cp1_regression.json` reproduces CP1 inside `tmp/cp2_cp1_repro` without touching CP1 outputs).

---

## 2. Git Change Extraction Rules (`diff_analyzer.py`)

- Validates commit SHAs using `git rev-parse --verify <ref>^{commit}`.
- Compares `B -> X` and `B -> Y` independently using `git diff --raw -z -M -C`, `git diff --numstat -z -M -C`, and targeted `-c core.quotePath=false diff --no-color --no-ext-diff -U0`.
- Uses NUL-delimited (`-z`) output so filenames containing spaces or special characters parse cleanly.
- Reads immutable file blobs (`git cat-file blob`) up to `512 KiB` (`524288` bytes), ignoring dirty working-tree files.
- Flags binary files (`NUL` byte sniff or `-z` numstat `-\t-`), decode errors, missing blobs, and oversized files with explicit `AnalysisDiagnostic` records without fabricating symbols.

---

## 3. AST, Symbol, Dependency, and Resource Methodology

### 3.1 Python AST & Symbol Localization (`ast_analyzer.py`, `symbol_index.py`)
- Maps repository-relative `.py` paths to canonical dotted qualified names (e.g., `app.store.ProductStore.get_price`).
- Computes full AST fingerprints (`ast.dump(..., include_attributes=False)`) and parameter+body fingerprints (`body_fingerprint`) to distinguish formatting/comment-only edits (`formatting_only`) from structural edits (`modified`), added/removed definitions, module/import edits, and heuristic potential renames (`potentially_renamed`, matched via body fingerprint or signature + identifier similarity >= `0.55`).
- Enclosing `ClassDef` containers are not falsely double-counted as directly changed solely because an inner child method changed; only child-outside hunks or decorator edits mark the class container directly changed.
- Explicitly notes that structural AST equality never proves behavioral equivalence.

### 3.2 Conservative Call, Import, and Shared-State Analysis (`dependency_analyzer.py`)
- Resolves local project imports, aliased imports (`import m as a`, `from m import s as a`), relative imports (`.`, `..`), external library imports (`external`), and missing/broken local imports (`unresolved` + diagnostic).
- Resolves same-module calls, imported calls, direct class-method calls (`self.method()` / `cls.method()`), and module-qualified calls. Leaves `getattr()`, dynamic dispatch, computed callables, and unknown receiver object methods explicitly `unresolved` instead of guessing. Chained container/SQLite cursor calls (e.g., `.execute(...).fetchone()`) and literal string joins (`",".join(...)`) are separated cleanly from dynamic reflection.
- Attributes/globals are scoped strictly by containing class/module (`state:<module>.<Class>.<attr>`) so identical attribute names in unrelated classes never collide. Database connection handle receivers (`self.conn` with `.execute`/`.commit`) are tagged `is_handle_receiver=True` to avoid spurious mutable-state false positives across unrelated SQL methods.

### 3.3 Supported Conservative SQL & Cache Subset (`resource_analyzer.py`)
- **Supported SQLite interfaces:** `.execute(...)`, `.executemany(...)`, `.executescript(...)`.
- **Supported SQL subset:**
  - `SELECT ... FROM <table>` (including simple `JOIN <table>`)
  - `INSERT [OR ...] INTO <table>`
  - `REPLACE INTO <table>`
  - `UPDATE [OR ...] <table>`
  - `DELETE FROM <table>`
  - Comment stripping (`-- ...`, `/* ... */`), static string concatenation (`+`), single-assignment string constants, and template f-strings where table identifiers remain static (`ResolutionStatus.PARTIAL`). Dynamic table names or unresolvable variables emit `SqlOperationKind.DYNAMIC_UNRESOLVED` (`ResolutionStatus.UNRESOLVED`) and a diagnostic without fabricating table names. DDL statements (`CREATE`/`DROP`/`ALTER`/`PRAGMA`) are excluded from runtime DML overlap.
- **Database identity scoping:** Literal `sqlite3.connect("file.db")` bindings scope table IDs as `sql_table:<file.db>::<table>`. Unresolved connection parameters use `sql_table:<table>` with explicit database-identity uncertainty.
- **Cache intelligence & inferred dependency:** Recognizes `lookup` (`in`, subscript read, `.get`), `populate` (`[k]=v`, `.update`, `.setdefault`), `invalidate` (`.pop`, `del`), and `clear` (`.clear`, non-`__init__` dict reset). When one symbol both reads `sql_table:<T>` and populates `cache:<C>`, adds `POSSIBLE_DATA_DEPENDENCY` (`provenance = heuristically_inferred`).

---

## 4. Revision-Aware Graph & Deterministic Ranking (`graph.py`, `ranking.py`, `interaction_detector.py`)

- **Unified Revision-Aware Graph:** Lightweight standard-library directed typed graph preserving node/edge `revisions`, `branches`, `removed_in_branches`, `provenance`, `evidence`, `resolution_status`, and `uncertainty`. Relationships present in Base `B` and removed in Branch `X` or `Y` are flagged in `removed_in_branches` and excluded from active `XY` traversals.
- **Bounded Traversal & Consolidation:** Cycle-safe bounded BFS (`max_hops = 4`, configurable; `max_candidates = 24`, configurable) with explicit `traversal_truncated` reporting and unique consolidation per ordered changed-symbol pair `(sym_x, sym_y)` (no duplicate pair inflation).
- **Frozen Heuristic Ranking Formula (`cp2-heuristic-rank-v1`):**
  ```text
  priority = clamp01(
      changed_symbol_signal
      + resource_overlap_signal
      + mutation_signal
      + dependency_proximity_signal
      + supporting_evidence_signal
      - uncertainty_penalty
  )
  ```
  - `changed_symbol_signal`: `0.20` (both structural), `0.10` (one structural), `0.03` (formatting/non-structural).
  - `resource_overlap_signal`: `0.35` (`cache_consistency`), `0.30` (`db_read_write` / `db_write_write`), `0.25` (`shared_mutable_state`), `0.22` (`shared_data_transformation` / `caller_callee` / `changed_symbol_definition`), `0.15` (`shared_db_resource` / `import_dependency`), `0.10` (`indirect_dependency`).
  - `mutation_signal`: `0.20` (uninvalidated cache + DB write), `0.15` (SQL write / state mutation), `0.12` (loop-nested SQL), `0.05` (non-mutating read/call).
  - `dependency_proximity_signal`: `0.15` (`path_edges <= 2`), `0.10` (`path_edges == 3`), `0.05` (`path_edges >= 4`).
  - `supporting_evidence_signal`: `min(0.10, 0.03 * direct_evidence_count)`.
  - `uncertainty_penalty`: `0.00` (`resolved`), `0.05` (`partial`), `0.08` (`external`), `0.12` (`unresolved`).
  - Explicitly labeled as a **heuristic investigation priority score**, never a failure probability, with zero scenario-ID or fixture-outcome features.

---

## 5. Investigation Context & Evaluation Suite (`context_builder.py`, `evaluation.py`)

- **Default `ContextBudgetConfig`:** `max_changed_files=8`, `max_selected_symbols=16`, `max_interactions=8`, `max_dependency_edges=32`, `max_snippet_chars=600`, `max_serialized_bytes=16384`. Reports exact UTF-8 serialized bytes (explicitly noting bytes != model token counts) and structured `truncation_summary`. Excludes `.env*`, secrets/credentials, personal filesystem paths, hidden final checks, and full-pool candidate outcomes; isolates code snippets under `untrusted_source_snippets`.
- **Evaluation Fixtures (12 total, cleanly partitioned):**
  - `MF-001`–`MF-006` (CP1 development-stage integration fixtures with CP2 development reference annotations kept strictly outside analyzer inputs).
  - `SA-001`–`SA-006` (6 frozen supplementary unit/component fixtures testing cross-file shared DB, identical attribute names in separate classes, aliased imports, cross-file caller-callee changes, dynamic/unresolved SQL & `getattr`, and deliberately unrelated changes; **not counted** as MergeFlow-Bench integration scenarios).
- **Fairness Rule for Ablation (`diff_only`, `diff_ast`, `ast_calls_imports`, `full_graph`):** All four levels operate over the identical `(Branch X changed symbol, Branch Y changed symbol)` candidate universe, reporting precision/recall (`None` when denominator is zero), top-1/top-3 hit rates, irrelevant candidates, unresolved counts, serialized context bytes, and descriptive timing.
