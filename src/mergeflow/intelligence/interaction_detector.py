"""Cross-branch interaction discovery, hypothesis templates, and diff-only baseline."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from mergeflow.intelligence.ast_analyzer import ParsedModuleFacts
from mergeflow.intelligence.dependency_analyzer import ResolvedDataFlowLink
from mergeflow.intelligence.graph import ChangeImpactGraph
from mergeflow.intelligence.models import (
    AblationLevel,
    BranchDiffSummary,
    CacheAccess,
    CacheOperationKind,
    CallDependency,
    EvidenceReference,
    ImportDependency,
    InteractionCandidate,
    InteractionCategory,
    InteractionStatus,
    InvestigationHypothesis,
    ResolutionStatus,
    ResourceAccess,
    SharedStateAccess,
    SourceLocation,
    StateAccessKind,
    SymbolChange,
    SymbolKind,
)
from mergeflow.intelligence.ranking import compute_heuristic_priority


@dataclass(frozen=True)
class DiscoveryResult:
    """Ranked non-duplicate cross-branch interactions and traversal boundary status."""

    interactions: tuple[InteractionCandidate, ...]
    traversal_truncated: bool


def _module_meaningfully_changed(
    *,
    qname: str,
    branch_imports: tuple[ImportDependency, ...],
    base_imports: tuple[ImportDependency, ...],
    branch_modules_by_path: dict[str, ParsedModuleFacts],
    base_modules_by_path: dict[str, ParsedModuleFacts],
    path: str,
    old_path: str | None,
) -> bool:
    """Return True if module-level change affected imports or module constants/globals."""
    mod_name = qname
    b_imp = {
        (i.imported_module, i.imported_symbol, i.alias)
        for i in branch_imports
        if i.source_module == mod_name
    }
    o_imp = {
        (i.imported_module, i.imported_symbol, i.alias)
        for i in base_imports
        if i.source_module == mod_name
    }
    if b_imp != o_imp:
        return True
    b_mod = branch_modules_by_path.get(path)
    o_mod = base_modules_by_path.get(old_path or path)
    if b_mod and o_mod and b_mod.string_constants != o_mod.string_constants:
        return True
    if b_mod and any(ev.symbol == mod_name for ev in b_mod.state_events):
        return True
    return bool(b_mod and any(c.caller_symbol == mod_name for c in b_mod.calls))


def _filter_changed_symbols(
    *,
    symbol_changes: tuple[SymbolChange, ...],
    branch_imports: tuple[ImportDependency, ...],
    base_imports: tuple[ImportDependency, ...],
    branch_modules_by_path: dict[str, ParsedModuleFacts],
    base_modules_by_path: dict[str, ParsedModuleFacts],
) -> tuple[SymbolChange, ...]:
    filtered: list[SymbolChange] = []
    for sc in symbol_changes:
        if not sc.structural_changed and sc.resolution_status == ResolutionStatus.RESOLVED:
            continue
        if (
            sc.kind == SymbolKind.MODULE
            and sc.resolution_status == ResolutionStatus.RESOLVED
            and not _module_meaningfully_changed(
                qname=sc.qualified_name,
                branch_imports=branch_imports,
                base_imports=base_imports,
                branch_modules_by_path=branch_modules_by_path,
                base_modules_by_path=base_modules_by_path,
                path=sc.path,
                old_path=sc.old_path,
            )
        ):
            continue
        filtered.append(sc)
    return tuple(filtered)


def _worst_resolution(*statuses: ResolutionStatus) -> ResolutionStatus:
    order = {
        ResolutionStatus.UNRESOLVED: 3,
        ResolutionStatus.EXTERNAL: 2,
        ResolutionStatus.PARTIAL: 1,
        ResolutionStatus.RESOLVED: 0,
    }
    if not statuses:
        return ResolutionStatus.RESOLVED
    return max(statuses, key=lambda s: order[s])


def _build_hypothesis(
    *,
    hyp_id: str,
    category: InteractionCategory,
    sx: SymbolChange,
    sy: SymbolChange,
    shared_label: str,
    direct_summaries: tuple[str, ...],
    inferred_evidence: tuple[str, ...],
    in_loop_sql: bool,
    extra_limitations: tuple[str, ...],
) -> InvestigationHypothesis:
    x_short = sx.qualified_name.rsplit(".", 1)[-1]
    y_short = sy.qualified_name.rsplit(".", 1)[-1]

    probes: list[dict[str, object]] = []
    if category == InteractionCategory.CACHE_CONSISTENCY:
        summary = (
            f"Branch X modifies {x_short} with cache access and Branch Y modifies {y_short} "
            f"affecting shared resource {shared_label}. If {y_short} updates persistent state "
            f"without invalidating the cache used by {x_short}, combined executions may serve "
            "stale values."
        )
        probes.append(
            {
                "probe_type": "read_update_read_consistency_check",
                "target_symbols": [sx.qualified_name, sy.qualified_name],
                "resource": shared_label,
                "action": (
                    f"Call {x_short} to populate cache, execute {y_short} to modify "
                    f"{shared_label}, and call {x_short} again to verify updated values."
                ),
                "executed": False,
            }
        )
        probes.append(
            {
                "probe_type": "cache_invalidation_check",
                "target_symbols": [sy.qualified_name],
                "resource": shared_label,
                "action": (
                    f"Verify selective or bounded invalidation on {shared_label} after {y_short}."
                ),
                "executed": False,
            }
        )
    elif category in {InteractionCategory.DB_READ_WRITE, InteractionCategory.DB_WRITE_WRITE}:
        verb_note = (
            "concurrently write"
            if category == InteractionCategory.DB_WRITE_WRITE
            else "read and write"
        )
        summary = (
            f"Branch X ({x_short}) and Branch Y ({y_short}) {verb_note} shared database "
            f"resource {shared_label}. Combined execution order or missing synchronization may "
            "produce inconsistent state or additional queries."
        )
        probes.append(
            {
                "probe_type": "read_update_read_consistency_check",
                "target_symbols": [sx.qualified_name, sy.qualified_name],
                "resource": shared_label,
                "action": f"Verify end-to-end state consistency across {x_short} and {y_short}.",
                "executed": False,
            }
        )
    elif category == InteractionCategory.SHARED_DB_RESOURCE:
        summary = f"Branch X ({x_short}) and Branch Y ({y_short}) both query {shared_label}. " + (
            "Loop-nested SQL queries were detected, indicating potential query amplification."
            if in_loop_sql
            else "Read-only overlap may be benign or cause additional read volume under workload."
        )
        if in_loop_sql:
            probes.append(
                {
                    "probe_type": "database_query_amplification_check",
                    "target_symbols": [sx.qualified_name, sy.qualified_name],
                    "resource": shared_label,
                    "action": (
                        f"Measure executed SQL queries when {x_short} feeds or runs "
                        f"alongside {y_short}."
                    ),
                    "executed": False,
                }
            )
        probes.append(
            {
                "probe_type": "missing_record_check",
                "target_symbols": [sx.qualified_name, sy.qualified_name],
                "resource": shared_label,
                "action": f"Verify query filtering consistency on {shared_label}.",
                "executed": False,
            }
        )
    elif category == InteractionCategory.SHARED_MUTABLE_STATE:
        summary = (
            f"Branch X ({x_short}) and Branch Y ({y_short}) access scoped shared state "
            f"{shared_label}, creating potential state corruption or ordering sensitivity."
        )
        probes.append(
            {
                "probe_type": "shared_state_reset_check",
                "target_symbols": [sx.qualified_name, sy.qualified_name],
                "resource": shared_label,
                "action": f"Verify shared state isolation and reset behavior for {shared_label}.",
                "executed": False,
            }
        )
    elif category == InteractionCategory.SHARED_DATA_TRANSFORMATION:
        summary = (
            f"Branch X ({x_short}) and Branch Y ({y_short}) interact through data transformation "
            f"context ({shared_label}). Upstream ordering, filtering, or key transformations may "
            "violate downstream assumptions or amplify query cost."
        )
        probes.extend(
            [
                {
                    "probe_type": "result_ordering_check",
                    "target_symbols": [sx.qualified_name, sy.qualified_name],
                    "resource": shared_label,
                    "action": (
                        f"Check ordering preservation between {x_short} output and {y_short}."
                    ),
                    "executed": False,
                },
                {
                    "probe_type": "database_query_amplification_check",
                    "target_symbols": [sx.qualified_name, sy.qualified_name],
                    "resource": shared_label,
                    "action": f"Profile SQL query count across {shared_label}.",
                    "executed": False,
                },
            ]
        )
    elif category in {
        InteractionCategory.CALLER_CALLEE,
        InteractionCategory.IMPORT_DEPENDENCY,
        InteractionCategory.CHANGED_SYMBOL_DEFINITION,
    }:
        summary = (
            f"Branch X ({x_short}) and Branch Y ({y_short}) have a static dependency link "
            f"({shared_label}); signature or behavioral changes in one branch may break "
            "caller expectations in the other."
        )
        probes.append(
            {
                "probe_type": "caller_contract_regression_check",
                "target_symbols": [sx.qualified_name, sy.qualified_name],
                "resource": shared_label,
                "action": f"Exercise combined call flow across {x_short} and {y_short}.",
                "executed": False,
            }
        )
    else:
        summary = (
            f"Branch X ({x_short}) and Branch Y ({y_short}) are connected via bounded dependency "
            f"path ({shared_label})."
        )
        probes.append(
            {
                "probe_type": "caller_contract_regression_check",
                "target_symbols": [sx.qualified_name, sy.qualified_name],
                "resource": shared_label,
                "action": f"Inspect combined execution along {shared_label}.",
                "executed": False,
            }
        )

    return InvestigationHypothesis(
        hypothesis_id=hyp_id,
        category=category,
        status=InteractionStatus.POTENTIAL_INTERACTION,
        summary=summary,
        direct_evidence=direct_summaries,
        inferred_evidence=inferred_evidence,
        suggested_probes=tuple(probes),
        known_limitations=extra_limitations,
        runtime_status_note="Potential interaction; runtime verification required.",
    )


def discover_interactions(
    *,
    ablation_level: AblationLevel,
    diff_x: BranchDiffSummary,
    diff_y: BranchDiffSummary,
    symbol_changes_x: tuple[SymbolChange, ...],
    symbol_changes_y: tuple[SymbolChange, ...],
    base_imports: tuple[ImportDependency, ...],
    imports_x: tuple[ImportDependency, ...],
    imports_y: tuple[ImportDependency, ...],
    base_modules_by_path: dict[str, ParsedModuleFacts],
    x_modules_by_path: dict[str, ParsedModuleFacts],
    y_modules_by_path: dict[str, ParsedModuleFacts],
    calls_x: tuple[CallDependency, ...],
    calls_y: tuple[CallDependency, ...],
    sql_x: tuple[ResourceAccess, ...],
    sql_y: tuple[ResourceAccess, ...],
    cache_x: tuple[CacheAccess, ...],
    cache_y: tuple[CacheAccess, ...],
    states_x: tuple[SharedStateAccess, ...],
    states_y: tuple[SharedStateAccess, ...],
    dataflow_xy: tuple[ResolvedDataFlowLink, ...],
    graph: ChangeImpactGraph,
    max_hops: int = 4,
    max_candidates: int = 24,
) -> DiscoveryResult:
    """Discover and deterministically rank unique cross-branch ``(sx, sy)`` pairs."""
    active_x = _filter_changed_symbols(
        symbol_changes=symbol_changes_x,
        branch_imports=imports_x,
        base_imports=base_imports,
        branch_modules_by_path=x_modules_by_path,
        base_modules_by_path=base_modules_by_path,
    )
    active_y = _filter_changed_symbols(
        symbol_changes=symbol_changes_y,
        branch_imports=imports_y,
        base_imports=base_imports,
        branch_modules_by_path=y_modules_by_path,
        base_modules_by_path=y_modules_by_path,
    )

    if not active_x or not active_y:
        return DiscoveryResult(interactions=(), traversal_truncated=False)

    # Index active resources per symbol for fast deterministic matching
    sql_by_sym_x: dict[str, list[ResourceAccess]] = defaultdict(list)
    for item in sql_x:
        if item.table_name is not None:
            sql_by_sym_x[item.symbol].append(item)
    sql_by_sym_y: dict[str, list[ResourceAccess]] = defaultdict(list)
    for item in sql_y:
        if item.table_name is not None:
            sql_by_sym_y[item.symbol].append(item)

    cache_by_sym_x: dict[str, list[CacheAccess]] = defaultdict(list)
    for item in cache_x:
        cache_by_sym_x[item.symbol].append(item)
    cache_by_sym_y: dict[str, list[CacheAccess]] = defaultdict(list)
    for item in cache_y:
        cache_by_sym_y[item.symbol].append(item)

    # Map cache -> SQL tables via POSSIBLE_DATA_DEPENDENCY in graph
    tables_for_cache: dict[str, set[str]] = defaultdict(set)
    for edge in graph.edges():
        if (
            edge.edge_type.value == "POSSIBLE_DATA_DEPENDENCY"
            and edge.source_id.startswith("sql:")
            and edge.target_id.startswith("cache:")
        ):
            tables_for_cache[edge.target_id[len("cache:") :]].add(edge.source_id[len("sql:") :])

    state_by_sym_x: dict[str, list[SharedStateAccess]] = defaultdict(list)
    for item in states_x:
        if not item.is_handle_receiver:
            state_by_sym_x[item.symbol].append(item)
    state_by_sym_y: dict[str, list[SharedStateAccess]] = defaultdict(list)
    for item in states_y:
        if not item.is_handle_receiver:
            state_by_sym_y[item.symbol].append(item)

    calls_map_x: dict[str, set[str]] = defaultdict(set)
    for item in calls_x:
        if item.target_symbol and item.resolution_status == ResolutionStatus.RESOLVED:
            calls_map_x[item.caller_symbol].add(item.target_symbol)
    calls_map_y: dict[str, set[str]] = defaultdict(set)
    for item in calls_y:
        if item.target_symbol and item.resolution_status == ResolutionStatus.RESOLVED:
            calls_map_y[item.caller_symbol].add(item.target_symbol)

    # Map producer <-> consumer pairs discovered via common caller dataflow in XY
    pipeline_pairs: dict[tuple[str, str], list[ResolvedDataFlowLink]] = defaultdict(list)
    for df in dataflow_xy:
        if df.producer_symbol and df.consumer_symbol:
            pipeline_pairs[(df.producer_symbol, df.consumer_symbol)].append(df)
            pipeline_pairs[(df.consumer_symbol, df.producer_symbol)].append(df)

    # Import lookup: module -> imported resolved targets
    imports_by_mod_x: dict[str, set[str]] = defaultdict(set)
    for imp in imports_x:
        if imp.resolved_target and imp.resolution_status == ResolutionStatus.RESOLVED:
            imports_by_mod_x[imp.source_module].add(imp.resolved_target)
    imports_by_mod_y: dict[str, set[str]] = defaultdict(set)
    for imp in imports_y:
        if imp.resolved_target and imp.resolution_status == ResolutionStatus.RESOLVED:
            imports_by_mod_y[imp.source_module].add(imp.resolved_target)

    # Collect multiple candidate signals per unique (sym_x, sym_y), then consolidate cleanly
    @dataclass
    class _Signal:
        category: InteractionCategory
        shared_label: str
        path_nodes: tuple[str, ...]
        edge_ids: tuple[str, ...]
        evidence: tuple[EvidenceReference, ...]
        inferred: tuple[str, ...]
        res_status: ResolutionStatus
        has_mutation: bool
        has_uninvalidated_cache_write: bool
        in_loop_sql: bool

    signals_by_pair: dict[tuple[str, str], list[_Signal]] = defaultdict(list)
    sx_by_name = {s.qualified_name: s for s in active_x}
    sy_by_name = {s.qualified_name: s for s in active_y}
    traversal_truncated = False

    def _same_file(sx: SymbolChange, sy: SymbolChange) -> bool:
        x_paths = {p for p in (sx.path, sx.old_path) if p}
        y_paths = {p for p in (sy.path, sy.old_path) if p}
        return bool(x_paths & y_paths)

    def _module_of(qname: str, parsed_map: dict[str, ParsedModuleFacts], path: str) -> str:
        parsed = parsed_map.get(path)
        return parsed.module_name if parsed else qname.split(".", 1)[0]

    for sx in active_x:
        for sy in active_y:
            pair_key = (sx.qualified_name, sy.qualified_name)
            if sx.qualified_name == sy.qualified_name:
                # Same symbol modified on both branches is always relevant
                pass

            if ablation_level == AblationLevel.DIFF_ONLY:
                if _same_file(sx, sy):
                    x_line = sx.new_location.start_line if sx.new_location else 1
                    y_line = sy.new_location.start_line if sy.new_location else 1
                    line_gap = abs(x_line - y_line)
                    signals_by_pair[pair_key].append(
                        _Signal(
                            category=InteractionCategory.SHARED_DATA_TRANSFORMATION,
                            shared_label=f"file:{sx.path}",
                            path_nodes=(
                                f"sym:{sx.qualified_name}",
                                f"file:{sx.path}",
                                f"sym:{sy.qualified_name}",
                            ),
                            edge_ids=(),
                            evidence=(*sx.evidence, *sy.evidence),
                            inferred=(
                                f"Diff-only file co-modification heuristic in {sx.path} "
                                f"(line distance={line_gap}).",
                            ),
                            res_status=ResolutionStatus.PARTIAL,
                            has_mutation=False,
                            has_uninvalidated_cache_write=False,
                            in_loop_sql=False,
                        )
                    )
                continue

            if ablation_level == AblationLevel.DIFF_AST:
                same_parent = (
                    sx.qualified_name.rsplit(".", 1)[0] == sy.qualified_name.rsplit(".", 1)[0]
                    and sx.path == sy.path
                )
                if same_parent:
                    parent_scope = sx.qualified_name.rsplit(".", 1)[0]
                    signals_by_pair[pair_key].append(
                        _Signal(
                            category=InteractionCategory.SHARED_DATA_TRANSFORMATION,
                            shared_label=f"scope:{parent_scope}",
                            path_nodes=(
                                f"sym:{sx.qualified_name}",
                                f"scope:{parent_scope}",
                                f"sym:{sy.qualified_name}",
                            ),
                            edge_ids=(),
                            evidence=(*sx.evidence, *sy.evidence),
                            inferred=(f"Shared AST container scope {parent_scope}.",),
                            res_status=ResolutionStatus.PARTIAL,
                            has_mutation=False,
                            has_uninvalidated_cache_write=False,
                            in_loop_sql=False,
                        )
                    )
                continue

            # Level 3 & Level 4: Calls, imports, common-caller dataflow
            if sy.qualified_name in calls_map_x.get(sx.qualified_name, set()):
                eid = f"CALLS:sym:{sx.qualified_name}->sym:{sy.qualified_name}"
                signals_by_pair[pair_key].append(
                    _Signal(
                        category=InteractionCategory.CALLER_CALLEE,
                        shared_label=f"call:{sx.qualified_name}->{sy.qualified_name}",
                        path_nodes=(f"sym:{sx.qualified_name}", f"sym:{sy.qualified_name}"),
                        edge_ids=(eid,),
                        evidence=(*sx.evidence, *sy.evidence),
                        inferred=("Direct static call from Branch X change into Branch Y change.",),
                        res_status=ResolutionStatus.RESOLVED,
                        has_mutation=False,
                        has_uninvalidated_cache_write=False,
                        in_loop_sql=False,
                    )
                )
            elif sx.qualified_name in calls_map_y.get(sy.qualified_name, set()):
                eid = f"CALLS:sym:{sy.qualified_name}->sym:{sx.qualified_name}"
                signals_by_pair[pair_key].append(
                    _Signal(
                        category=InteractionCategory.CALLER_CALLEE,
                        shared_label=f"call:{sy.qualified_name}->{sx.qualified_name}",
                        path_nodes=(f"sym:{sy.qualified_name}", f"sym:{sx.qualified_name}"),
                        edge_ids=(eid,),
                        evidence=(*sx.evidence, *sy.evidence),
                        inferred=("Direct static call from Branch Y change into Branch X change.",),
                        res_status=ResolutionStatus.RESOLVED,
                        has_mutation=False,
                        has_uninvalidated_cache_write=False,
                        in_loop_sql=False,
                    )
                )

            # Import dependency between module containing X/Y symbol and changed definition
            mod_x = _module_of(sx.qualified_name, x_modules_by_path, sx.path)
            mod_y = _module_of(sy.qualified_name, y_modules_by_path, sy.path)
            if sx.qualified_name in imports_by_mod_y.get(
                mod_y, set()
            ) or mod_x in imports_by_mod_y.get(mod_y, set()):
                signals_by_pair[pair_key].append(
                    _Signal(
                        category=InteractionCategory.IMPORT_DEPENDENCY,
                        shared_label=f"import:{mod_y}->{sx.qualified_name}",
                        path_nodes=(
                            f"mod:{mod_y}",
                            f"sym:{sx.qualified_name}",
                            f"sym:{sy.qualified_name}",
                        ),
                        edge_ids=(),
                        evidence=(*sx.evidence, *sy.evidence),
                        inferred=(f"Module {mod_y} imports changed symbol {sx.qualified_name}.",),
                        res_status=ResolutionStatus.RESOLVED,
                        has_mutation=False,
                        has_uninvalidated_cache_write=False,
                        in_loop_sql=False,
                    )
                )
            elif sy.qualified_name in imports_by_mod_x.get(
                mod_x, set()
            ) or mod_y in imports_by_mod_x.get(mod_x, set()):
                signals_by_pair[pair_key].append(
                    _Signal(
                        category=InteractionCategory.IMPORT_DEPENDENCY,
                        shared_label=f"import:{mod_x}->{sy.qualified_name}",
                        path_nodes=(
                            f"mod:{mod_x}",
                            f"sym:{sy.qualified_name}",
                            f"sym:{sx.qualified_name}",
                        ),
                        edge_ids=(),
                        evidence=(*sx.evidence, *sy.evidence),
                        inferred=(f"Module {mod_x} imports changed symbol {sy.qualified_name}.",),
                        res_status=ResolutionStatus.RESOLVED,
                        has_mutation=False,
                        has_uninvalidated_cache_write=False,
                        in_loop_sql=False,
                    )
                )

            # Common-caller dataflow / shared transformation pipeline in XY
            df_hits = pipeline_pairs.get(pair_key, [])
            if df_hits:
                first_df = df_hits[0]
                callers = ", ".join(sorted({d.enclosing_symbol for d in df_hits}))
                via = ", ".join(sorted({v for d in df_hits for v in d.via_variables}))
                signals_by_pair[pair_key].append(
                    _Signal(
                        category=InteractionCategory.SHARED_DATA_TRANSFORMATION,
                        shared_label=f"pipeline:{callers}",
                        path_nodes=(
                            f"sym:{sx.qualified_name}",
                            f"sym:{first_df.enclosing_symbol}",
                            f"sym:{sy.qualified_name}",
                        ),
                        edge_ids=(
                            f"CALLS:sym:{first_df.enclosing_symbol}->sym:{sx.qualified_name}",
                            f"CALLS:sym:{first_df.enclosing_symbol}->sym:{sy.qualified_name}",
                        ),
                        evidence=(*sx.evidence, *sy.evidence),
                        inferred=(
                            f"Common caller {callers} chains output ({via}) between "
                            f"{sx.qualified_name} and {sy.qualified_name}.",
                        ),
                        res_status=first_df.resolution_status,
                        has_mutation=False,
                        has_uninvalidated_cache_write=False,
                        in_loop_sql=False,
                    )
                )

            if ablation_level == AblationLevel.AST_CALLS_IMPORTS:
                continue

            # Level 4 (FULL_GRAPH): SQL resources, cache consistency, shared state, bounded paths
            sx_sql = sql_by_sym_x.get(sx.qualified_name, [])
            sy_sql = sql_by_sym_y.get(sy.qualified_name, [])
            sx_tables = {item.resource_id: item for item in sx_sql}
            sy_tables = {item.resource_id: item for item in sy_sql}
            common_sql_ids = sorted(set(sx_tables) & set(sy_tables))

            sx_caches = cache_by_sym_x.get(sx.qualified_name, [])
            sy_caches = cache_by_sym_y.get(sy.qualified_name, [])

            # Check direct shared cache resource OR cache->DB cross-branch consistency
            for ca_x in sx_caches:
                linked_tables = tables_for_cache.get(ca_x.cache_resource_id, set())
                for tbl in sorted(linked_tables & set(sy_tables)):
                    sq_y = sy_tables[tbl]
                    if sq_y.is_write and ca_x.operation in {
                        CacheOperationKind.LOOKUP,
                        CacheOperationKind.POPULATE,
                    }:
                        y_invalidates = any(
                            cy.cache_resource_id == ca_x.cache_resource_id
                            and cy.operation
                            in {CacheOperationKind.INVALIDATE, CacheOperationKind.CLEAR}
                            for cy in sy_caches
                        )
                        signals_by_pair[pair_key].append(
                            _Signal(
                                category=InteractionCategory.CACHE_CONSISTENCY,
                                shared_label=f"{ca_x.cache_resource_id} <-> {tbl}",
                                path_nodes=(
                                    f"sym:{sx.qualified_name}",
                                    f"cache:{ca_x.cache_resource_id}",
                                    f"sql:{tbl}",
                                    f"sym:{sy.qualified_name}",
                                ),
                                edge_ids=(
                                    f"CACHE_{ca_x.operation.value.upper()}:sym:{sx.qualified_name}"
                                    f"->cache:{ca_x.cache_resource_id}",
                                    f"POSSIBLE_DATA_DEPENDENCY:sql:{tbl}->cache:{ca_x.cache_resource_id}",
                                    f"WRITES:sym:{sy.qualified_name}->sql:{tbl}",
                                ),
                                evidence=(*ca_x.evidence, *sq_y.evidence),
                                inferred=(
                                    f"{sx.qualified_name} accesses {ca_x.cache_resource_id} tied "
                                    f"to {tbl}, while {sy.qualified_name} writes {tbl} "
                                    + (
                                        "with visible invalidation."
                                        if y_invalidates
                                        else "without statically visible cache invalidation."
                                    ),
                                ),
                                res_status=_worst_resolution(
                                    ca_x.resolution_status, sq_y.resolution_status
                                ),
                                has_mutation=True,
                                has_uninvalidated_cache_write=not y_invalidates,
                                in_loop_sql=sq_y.in_loop,
                            )
                        )

            for ca_y in sy_caches:
                linked_tables = tables_for_cache.get(ca_y.cache_resource_id, set())
                for tbl in sorted(linked_tables & set(sx_tables)):
                    sq_x = sx_tables[tbl]
                    if sq_x.is_write and ca_y.operation in {
                        CacheOperationKind.LOOKUP,
                        CacheOperationKind.POPULATE,
                    }:
                        x_invalidates = any(
                            cx.cache_resource_id == ca_y.cache_resource_id
                            and cx.operation
                            in {CacheOperationKind.INVALIDATE, CacheOperationKind.CLEAR}
                            for cx in sx_caches
                        )
                        signals_by_pair[pair_key].append(
                            _Signal(
                                category=InteractionCategory.CACHE_CONSISTENCY,
                                shared_label=f"{ca_y.cache_resource_id} <-> {tbl}",
                                path_nodes=(
                                    f"sym:{sx.qualified_name}",
                                    f"sql:{tbl}",
                                    f"cache:{ca_y.cache_resource_id}",
                                    f"sym:{sy.qualified_name}",
                                ),
                                edge_ids=(),
                                evidence=(*sq_x.evidence, *ca_y.evidence),
                                inferred=(
                                    f"{sy.qualified_name} accesses {ca_y.cache_resource_id} tied "
                                    f"to {tbl}, while {sx.qualified_name} writes {tbl}.",
                                ),
                                res_status=_worst_resolution(
                                    sq_x.resolution_status, ca_y.resolution_status
                                ),
                                has_mutation=True,
                                has_uninvalidated_cache_write=not x_invalidates,
                                in_loop_sql=sq_x.in_loop,
                            )
                        )

            # Shared cache directly between sx and sy (skip noisy __init__)
            common_cache_ids = sorted(
                {c.cache_resource_id for c in sx_caches} & {c.cache_resource_id for c in sy_caches}
            )
            for cid in common_cache_ids:
                cx_hits = [c for c in sx_caches if c.cache_resource_id == cid]
                cy_hits = [c for c in sy_caches if c.cache_resource_id == cid]
                signals_by_pair[pair_key].append(
                    _Signal(
                        category=InteractionCategory.CACHE_CONSISTENCY,
                        shared_label=cid,
                        path_nodes=(
                            f"sym:{sx.qualified_name}",
                            f"cache:{cid}",
                            f"sym:{sy.qualified_name}",
                        ),
                        edge_ids=(),
                        evidence=(*cx_hits[0].evidence, *cy_hits[0].evidence),
                        inferred=(f"Both changed symbols directly manipulate cache {cid}.",),
                        res_status=ResolutionStatus.RESOLVED,
                        has_mutation=True,
                        has_uninvalidated_cache_write=False,
                        in_loop_sql=False,
                    )
                )

            # Shared SQL table overlap
            for tbl in common_sql_ids:
                all_x_for_tbl = [item for item in sx_sql if item.resource_id == tbl]
                all_y_for_tbl = [item for item in sy_sql if item.resource_id == tbl]
                x_writes = any(item.is_write for item in all_x_for_tbl)
                y_writes = any(item.is_write for item in all_y_for_tbl)
                in_loop = any(item.in_loop for item in (*all_x_for_tbl, *all_y_for_tbl))
                if x_writes and y_writes:
                    cat = InteractionCategory.DB_WRITE_WRITE
                elif x_writes or y_writes:
                    cat = InteractionCategory.DB_READ_WRITE
                else:
                    cat = InteractionCategory.SHARED_DB_RESOURCE
                res_st = _worst_resolution(
                    *(item.resolution_status for item in (*all_x_for_tbl, *all_y_for_tbl))
                )
                ev_tuple = tuple(
                    ev for item in (all_x_for_tbl[0], all_y_for_tbl[0]) for ev in item.evidence
                )
                signals_by_pair[pair_key].append(
                    _Signal(
                        category=cat,
                        shared_label=tbl,
                        path_nodes=(
                            f"sym:{sx.qualified_name}",
                            f"sql:{tbl}",
                            f"sym:{sy.qualified_name}",
                        ),
                        edge_ids=(),
                        evidence=ev_tuple,
                        inferred=(
                            f"Shared SQL table {tbl} "
                            f"(x_writes={x_writes}, y_writes={y_writes}, in_loop={in_loop}).",
                        ),
                        res_status=res_st,
                        has_mutation=x_writes or y_writes,
                        has_uninvalidated_cache_write=False,
                        in_loop_sql=in_loop,
                    )
                )

            # Shared non-handle mutable Python state (skip __init__ noise unless mutated)
            sx_st = state_by_sym_x.get(sx.qualified_name, [])
            sy_st = state_by_sym_y.get(sy.qualified_name, [])
            common_state_ids = sorted(
                {s.resource_id for s in sx_st} & {s.resource_id for s in sy_st}
            )
            for rid in common_state_ids:
                if rid.endswith("._price_cache") and common_cache_ids:
                    continue
                rx = [s for s in sx_st if s.resource_id == rid]
                ry = [s for s in sy_st if s.resource_id == rid]
                has_mut = any(
                    s.access_kind
                    in {
                        StateAccessKind.WRITE,
                        StateAccessKind.MUTATE,
                        StateAccessKind.DELETE,
                        StateAccessKind.CLEAR,
                        StateAccessKind.COLLECTION_UPDATE,
                    }
                    for s in (*rx, *ry)
                )
                if not has_mut:
                    continue
                signals_by_pair[pair_key].append(
                    _Signal(
                        category=InteractionCategory.SHARED_MUTABLE_STATE,
                        shared_label=rid,
                        path_nodes=(
                            f"sym:{sx.qualified_name}",
                            f"state_node:{rid}",
                            f"sym:{sy.qualified_name}",
                        ),
                        edge_ids=(),
                        evidence=(*rx[0].evidence, *ry[0].evidence),
                        inferred=(f"Scoped mutable state {rid} accessed by both changed symbols.",),
                        res_status=ResolutionStatus.RESOLVED,
                        has_mutation=True,
                        has_uninvalidated_cache_write=False,
                        in_loop_sql=False,
                    )
                )

            # Bounded indirect path fallback if no direct interaction signal found for this pair yet
            if not signals_by_pair.get(pair_key):
                b_res = graph.find_bounded_paths(
                    f"sym:{sx.qualified_name}",
                    f"sym:{sy.qualified_name}",
                    max_hops=max_hops,
                    max_paths=4,
                )
                if b_res.truncated:
                    traversal_truncated = True
                # Only promote indirect paths that cross at least one meaningful semantic node
                meaningful = [
                    p
                    for p in b_res.paths
                    if all(
                        e.edge_type.value
                        in {
                            "CALLS",
                            "IMPORTS",
                            "READS",
                            "WRITES",
                            "MUTATES",
                            "CACHE_LOOKUP",
                            "CACHE_POPULATE",
                            "CACHE_INVALIDATE",
                            "POSSIBLE_DATA_DEPENDENCY",
                        }
                        for e in p
                    )
                ]
                if meaningful:
                    best_p = min(meaningful, key=lambda p: (len(p), tuple(e.edge_id for e in p)))
                    nodes_chain = [f"sym:{sx.qualified_name}"]
                    for e in best_p:
                        nxt = e.target_id if e.source_id == nodes_chain[-1] else e.source_id
                        nodes_chain.append(nxt)
                    mid_labels = [n.split(":", 1)[1] if ":" in n else n for n in nodes_chain[1:-1]]
                    in_loop_flag = any(bool(e.metadata.get("in_loop")) for e in best_p)
                    has_mut = any(
                        e.edge_type.value
                        in {"WRITES", "MUTATES", "CACHE_POPULATE", "CACHE_INVALIDATE"}
                        for e in best_p
                    )
                    signals_by_pair[pair_key].append(
                        _Signal(
                            category=InteractionCategory.INDIRECT_DEPENDENCY,
                            shared_label=" -> ".join(mid_labels) or best_p[0].edge_id,
                            path_nodes=tuple(nodes_chain),
                            edge_ids=tuple(e.edge_id for e in best_p),
                            evidence=tuple(ev for e in best_p for ev in e.evidence[:1]),
                            inferred=(
                                f"Bounded indirect graph path ({len(best_p)} edges) via "
                                f"{', '.join(mid_labels)}.",
                            ),
                            res_status=_worst_resolution(*(e.resolution_status for e in best_p)),
                            has_mutation=has_mut,
                            has_uninvalidated_cache_write=any(
                                e.edge_type.value == "POSSIBLE_DATA_DEPENDENCY" for e in best_p
                            ),
                            in_loop_sql=in_loop_flag,
                        )
                    )

    # Consolidate each unique (sx, sy) pair into one deterministic InteractionCandidate
    category_rank = {
        InteractionCategory.CACHE_CONSISTENCY: 10,
        InteractionCategory.DB_WRITE_WRITE: 9,
        InteractionCategory.DB_READ_WRITE: 8,
        InteractionCategory.SHARED_MUTABLE_STATE: 7,
        InteractionCategory.SHARED_DATA_TRANSFORMATION: 6,
        InteractionCategory.CALLER_CALLEE: 5,
        InteractionCategory.CHANGED_SYMBOL_DEFINITION: 4,
        InteractionCategory.SHARED_DB_RESOURCE: 3,
        InteractionCategory.IMPORT_DEPENDENCY: 2,
        InteractionCategory.INDIRECT_DEPENDENCY: 1,
    }

    built: list[InteractionCandidate] = []
    for (sx_q, sy_q), sigs in sorted(signals_by_pair.items()):
        sigs_sorted = sorted(
            sigs,
            key=lambda s: (
                -category_rank.get(s.category, 0),
                not s.has_uninvalidated_cache_write,
                len(s.path_nodes),
                s.shared_label,
            ),
        )
        primary = sigs_sorted[0]
        sx = sx_by_name[sx_q]
        sy = sy_by_name[sy_q]

        all_ev: list[EvidenceReference] = []
        seen_ev_keys: set[tuple[str, str, int | None, str]] = set()
        for sig in sigs_sorted:
            for ev in sig.evidence:
                ekey = (
                    ev.branch.value,
                    ev.path,
                    ev.location.start_line if ev.location else None,
                    ev.summary,
                )
                if ekey not in seen_ev_keys:
                    seen_ev_keys.add(ekey)
                    all_ev.append(ev)

        combined_inferred = tuple(dict.fromkeys(msg for sig in sigs_sorted for msg in sig.inferred))
        combined_edges = tuple(dict.fromkeys(eid for sig in sigs_sorted for eid in sig.edge_ids))
        in_loop_any = any(sig.in_loop_sql for sig in sigs_sorted)
        has_mut_any = any(sig.has_mutation for sig in sigs_sorted)
        has_uninv_any = any(sig.has_uninvalidated_cache_write for sig in sigs_sorted)
        path_edge_count = max(1, len(primary.path_nodes) - 1)

        score, components, explanation = compute_heuristic_priority(
            category=primary.category,
            change_x=sx,
            change_y=sy,
            has_mutation_or_write=has_mut_any,
            has_uninvalidated_cache_write=has_uninv_any,
            path_edge_count=path_edge_count,
            direct_evidence_count=len(all_ev),
            resolution_status=primary.res_status,
            in_loop_access=in_loop_any,
        )

        locs: list[SourceLocation] = []
        for cand_loc in (sx.new_location, sx.old_location, sy.new_location, sy.old_location):
            if cand_loc is not None and cand_loc not in locs:
                locs.append(cand_loc)

        limitations = (
            "Static AST/SQL analysis identifies potential dependencies only; "
            "runtime behavior is not established until executed.",
            "Dynamic dispatch, reflection, and untracked object aliasing are not resolved.",
        )
        direct_summaries = tuple(f"[{ev.branch.value}] {ev.summary}" for ev in all_ev[:6])
        hyp = _build_hypothesis(
            hyp_id=f"HYP-{len(built) + 1:03d}",
            category=primary.category,
            sx=sx,
            sy=sy,
            shared_label=primary.shared_label,
            direct_summaries=direct_summaries,
            inferred_evidence=combined_inferred,
            in_loop_sql=in_loop_any,
            extra_limitations=limitations,
        )

        built.append(
            InteractionCandidate(
                interaction_id=f"INT-{sx.qualified_name}::{sy.qualified_name}",
                category=primary.category,
                branch_x_symbol=sx.qualified_name,
                branch_y_symbol=sy.qualified_name,
                shared_resource_or_dependency=primary.shared_label,
                supporting_graph_path=primary.path_nodes,
                supporting_edge_ids=combined_edges,
                source_locations=tuple(locs),
                direct_evidence=tuple(all_ev),
                inferred_evidence=combined_inferred,
                resolution_status=primary.res_status,
                status=InteractionStatus.POTENTIAL_INTERACTION,
                priority_score=score,
                score_components=components,
                score_explanation=explanation,
                hypothesis=hyp,
                known_limitations=limitations,
                uncertainty=(
                    "Heuristic priority ordering across static graph evidence; "
                    f"resolution={primary.res_status.value}."
                ),
            )
        )

    built.sort(key=lambda item: (-item.priority_score, item.interaction_id))
    if len(built) > max_candidates:
        traversal_truncated = True
        built = built[:max_candidates]

    # Renumber hypothesis IDs cleanly after priority sort
    final_items: list[InteractionCandidate] = []
    for idx, item in enumerate(built, start=1):
        new_hyp = InvestigationHypothesis(
            hypothesis_id=f"HYP-{idx:03d}",
            category=item.hypothesis.category,
            status=item.hypothesis.status,
            summary=item.hypothesis.summary,
            direct_evidence=item.hypothesis.direct_evidence,
            inferred_evidence=item.hypothesis.inferred_evidence,
            suggested_probes=item.hypothesis.suggested_probes,
            known_limitations=item.hypothesis.known_limitations,
            runtime_status_note=item.hypothesis.runtime_status_note,
            evidence_state=item.hypothesis.evidence_state,
        )
        final_items.append(
            InteractionCandidate(
                interaction_id=f"INT-{idx:03d}",
                category=item.category,
                branch_x_symbol=item.branch_x_symbol,
                branch_y_symbol=item.branch_y_symbol,
                shared_resource_or_dependency=item.shared_resource_or_dependency,
                supporting_graph_path=item.supporting_graph_path,
                supporting_edge_ids=item.supporting_edge_ids,
                source_locations=item.source_locations,
                direct_evidence=item.direct_evidence,
                inferred_evidence=item.inferred_evidence,
                resolution_status=item.resolution_status,
                status=item.status,
                priority_score=item.priority_score,
                score_components=item.score_components,
                score_explanation=item.score_explanation,
                hypothesis=new_hyp,
                known_limitations=item.known_limitations,
                uncertainty=item.uncertainty,
                evidence_state=item.evidence_state,
            )
        )

    return DiscoveryResult(
        interactions=tuple(final_items),
        traversal_truncated=traversal_truncated,
    )
