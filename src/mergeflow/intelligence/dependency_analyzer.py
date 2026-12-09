"""Conservative static import, call, and scoped shared-state analyzers."""

from __future__ import annotations

import builtins
import sys
from collections import defaultdict
from dataclasses import dataclass

from mergeflow.intelligence.ast_analyzer import (
    IntraProceduralDataFlow,
    ParsedModuleFacts,
    RawCallSite,
    path_to_module_name,
)
from mergeflow.intelligence.models import (
    AnalysisDiagnostic,
    BranchSide,
    CallDependency,
    DiagnosticSeverity,
    EvidenceReference,
    ImportDependency,
    ResolutionStatus,
    SharedStateAccess,
    StateAccessKind,
    SymbolDefinition,
)
from mergeflow.intelligence.symbol_index import RevisionSymbolIndex

_BUILTIN_NAMES = frozenset(dir(builtins))
_BENIGN_CONTAINER_METHODS = frozenset(
    {
        "append",
        "clear",
        "copy",
        "count",
        "extend",
        "fetchall",
        "fetchone",
        "fetchmany",
        "format",
        "get",
        "index",
        "insert",
        "items",
        "join",
        "keys",
        "lower",
        "lstrip",
        "pop",
        "remove",
        "replace",
        "reverse",
        "rstrip",
        "setdefault",
        "sort",
        "split",
        "splitlines",
        "startswith",
        "endswith",
        "strip",
        "update",
        "upper",
        "values",
    }
)
_DB_HANDLE_METHODS = frozenset(
    {"execute", "executemany", "executescript", "commit", "rollback", "close", "cursor"}
)


@dataclass(frozen=True)
class ResolvedDataFlowLink:
    """Call-resolved intra-procedural producer -> consumer dependency inside one symbol."""

    revision_sha: str
    branch: BranchSide
    enclosing_symbol: str
    producer_symbol: str | None
    consumer_symbol: str | None
    producer_expr: str
    consumer_expr: str
    via_variables: tuple[str, ...]
    resolution_status: ResolutionStatus


@dataclass(frozen=True)
class DependencyBundle:
    """All dependency and shared-state observations extracted for a single revision."""

    revision_sha: str
    branch: BranchSide
    imports: tuple[ImportDependency, ...]
    calls: tuple[CallDependency, ...]
    shared_states: tuple[SharedStateAccess, ...]
    dataflow_links: tuple[ResolvedDataFlowLink, ...]
    diagnostics: tuple[AnalysisDiagnostic, ...]


def _build_module_path_lookup(tracked_paths: tuple[str, ...]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for rel in sorted(tracked_paths):
        if rel.endswith(".py"):
            mod = path_to_module_name(rel)
            lookup[mod] = rel
    return lookup


def _resolve_relative_module(
    *,
    source_path: str,
    source_module: str,
    imported_module: str,
    level: int,
) -> str | None:
    is_pkg_init = source_path.endswith("/__init__.py") or source_path == "__init__.py"
    parts = source_module.split(".") if source_module and source_module != "__init__" else []
    if not is_pkg_init and parts:
        parts = parts[:-1]
    pop_count = max(0, level - 1)
    if pop_count > len(parts):
        return None
    anchor = parts[: len(parts) - pop_count]
    if imported_module:
        anchor.extend(imported_module.split("."))
    return ".".join(anchor) if anchor else None


def _is_external_package(
    mod_name: str,
    local_roots: set[str],
) -> bool:
    if not mod_name:
        return False
    top = mod_name.split(".", 1)[0]
    if top in sys.stdlib_module_names:
        return True
    return top not in local_roots


def analyze_revision_dependencies(
    *,
    revision_sha: str,
    branch: BranchSide,
    tracked_paths: tuple[str, ...],
    symbol_index: RevisionSymbolIndex,
) -> DependencyBundle:
    """Extract imports, resolved/unresolved calls, dataflow, and shared-state accesses."""
    mod_to_path = _build_module_path_lookup(tracked_paths)
    local_roots = {m.split(".", 1)[0] for m in mod_to_path}

    all_imports: list[ImportDependency] = []
    bindings_by_path: dict[str, dict[str, tuple[str | None, ResolutionStatus]]] = defaultdict(dict)
    diagnostics: list[AnalysisDiagnostic] = []

    for rel_path, parsed in sorted(symbol_index.modules_by_path.items()):
        if not parsed.parse_succeeded:
            continue
        for imp in parsed.imports:
            target_mod = (
                _resolve_relative_module(
                    source_path=rel_path,
                    source_module=parsed.module_name,
                    imported_module=imp.imported_module,
                    level=imp.level,
                )
                if imp.is_relative
                else imp.imported_module
            )
            resolved_target: str | None = None
            res_status = ResolutionStatus.UNRESOLVED
            uncertainty = ""

            if target_mod and target_mod in mod_to_path:
                if imp.imported_symbol is None:
                    resolved_target = target_mod
                    res_status = ResolutionStatus.RESOLVED
                else:
                    candidate_sym = f"{target_mod}.{imp.imported_symbol}"
                    if (
                        candidate_sym in symbol_index.symbols_by_qname
                        or candidate_sym in mod_to_path
                    ):
                        resolved_target = candidate_sym
                        res_status = ResolutionStatus.RESOLVED
                    elif imp.imported_symbol == "*":
                        resolved_target = target_mod
                        res_status = ResolutionStatus.PARTIAL
                        uncertainty = "Wildcard import does not enumerate individual bindings."
                    else:
                        resolved_target = candidate_sym
                        res_status = ResolutionStatus.PARTIAL
                        uncertainty = (
                            f"Local module {target_mod} exists, but {imp.imported_symbol} "
                            "was not directly defined in its AST symbol table."
                        )
            elif (
                not imp.is_relative and target_mod and _is_external_package(target_mod, local_roots)
            ):
                res_status = ResolutionStatus.EXTERNAL
                resolved_target = (
                    f"{target_mod}.{imp.imported_symbol}" if imp.imported_symbol else target_mod
                )
                uncertainty = "External library import boundary (not parsed statically)."
            else:
                res_status = ResolutionStatus.UNRESOLVED
                uncertainty = "Imported local or relative module could not be resolved."
                diagnostics.append(
                    AnalysisDiagnostic(
                        diagnostic_id=(
                            f"unresolved_import:{branch.value}:{revision_sha[:8]}:"
                            f"{rel_path}:{imp.location.start_line}:{imp.local_binding}"
                        ),
                        severity=DiagnosticSeverity.WARNING,
                        category="unresolved_import",
                        revision_sha=revision_sha,
                        branch=branch,
                        path=rel_path,
                        location=imp.location,
                        message=(
                            f"Unresolved import '{imp.imported_module}' in {rel_path} "
                            f"(relative={imp.is_relative})."
                        ),
                        partial_analysis_used=True,
                    )
                )

            dep = ImportDependency(
                revision_sha=revision_sha,
                branch=branch,
                source_module=parsed.module_name,
                source_path=rel_path,
                location=imp.location,
                imported_module=target_mod or imp.imported_module,
                imported_symbol=imp.imported_symbol,
                alias=imp.alias,
                is_relative=imp.is_relative,
                resolved_target=resolved_target,
                evidence=(
                    EvidenceReference(
                        revision_sha=revision_sha,
                        branch=branch,
                        path=rel_path,
                        location=imp.location,
                        extraction_method="python_ast_import",
                        summary=(
                            f"Import binding {imp.local_binding} -> "
                            f"{resolved_target or 'UNRESOLVED'}"
                        ),
                        resolution_status=res_status,
                        uncertainty=uncertainty,
                    ),
                ),
                resolution_status=res_status,
                uncertainty=uncertainty,
            )
            all_imports.append(dep)
            bindings_by_path[rel_path][imp.local_binding] = (resolved_target, res_status)

    all_calls: list[CallDependency] = []
    all_dataflow: list[ResolvedDataFlowLink] = []
    all_states: list[SharedStateAccess] = []

    for rel_path, parsed in sorted(symbol_index.modules_by_path.items()):
        if not parsed.parse_succeeded:
            continue
        file_bindings = bindings_by_path.get(rel_path, {})

        # Identify which class/module state names behave strictly as DB connection handles
        handle_resources = _detect_db_handle_resources(parsed)

        for call in parsed.calls:
            c_dep, c_diag = _resolve_call_site(
                call=call,
                parsed=parsed,
                file_bindings=file_bindings,
                symbol_index=symbol_index,
                revision_sha=revision_sha,
                branch=branch,
            )
            if c_dep is not None:
                all_calls.append(c_dep)
            if c_diag is not None:
                diagnostics.append(c_diag)

        for link in parsed.dataflow_links:
            resolved = _resolve_dataflow_link(
                link=link,
                parsed=parsed,
                file_bindings=file_bindings,
                symbol_index=symbol_index,
                revision_sha=revision_sha,
                branch=branch,
            )
            if resolved is not None:
                all_dataflow.append(resolved)

        for ev in parsed.state_events:
            res_id = f"state:{ev.scope_name}.{ev.attribute_or_var}"
            is_handle = res_id in handle_resources and ev.op_hint in {"init", "read"}
            akind = _map_state_op_kind(ev.op_hint)
            all_states.append(
                SharedStateAccess(
                    revision_sha=revision_sha,
                    branch=branch,
                    symbol=ev.symbol,
                    resource_id=res_id,
                    scope_name=ev.scope_name,
                    attribute_or_var=ev.attribute_or_var,
                    access_kind=akind,
                    path=rel_path,
                    location=ev.location,
                    is_handle_receiver=is_handle,
                    evidence=(
                        EvidenceReference(
                            revision_sha=revision_sha,
                            branch=branch,
                            path=rel_path,
                            location=ev.location,
                            extraction_method="python_ast_state",
                            summary=f"{ev.symbol} {akind.value} {res_id}",
                            resolution_status=ResolutionStatus.RESOLVED,
                            uncertainty=(
                                "Python reference aliasing is not tracked across arbitrary callers."
                            ),
                        ),
                    ),
                    resolution_status=ResolutionStatus.RESOLVED,
                    uncertainty=(
                        "Scoped to static class/module identity; external aliasing untracked."
                    ),
                )
            )

    all_imports.sort(key=lambda x: (x.source_path, x.location.start_line, x.imported_module))
    all_calls.sort(key=lambda x: (x.caller_symbol, x.location.start_line, x.call_expression))
    all_states.sort(
        key=lambda x: (x.resource_id, x.symbol, x.location.start_line, x.access_kind.value)
    )
    diagnostics.sort(key=lambda d: (d.path or "", d.diagnostic_id))

    return DependencyBundle(
        revision_sha=revision_sha,
        branch=branch,
        imports=tuple(all_imports),
        calls=tuple(all_calls),
        shared_states=tuple(all_states),
        dataflow_links=tuple(all_dataflow),
        diagnostics=tuple(diagnostics),
    )


def _detect_db_handle_resources(parsed: ParsedModuleFacts) -> set[str]:
    """Identify attributes such as ``self.conn`` used solely as DB connection handles."""
    mutated: set[str] = set()
    db_method_used: set[str] = set()
    for ev in parsed.state_events:
        rid = f"state:{ev.scope_name}.{ev.attribute_or_var}"
        if ev.op_hint not in {"init", "read"}:
            mutated.add(rid)
    for call in parsed.calls:
        if (
            call.receiver_name
            and call.attr_name in _DB_HANDLE_METHODS
            and call.receiver_name.startswith("self.")
        ):
            attr = call.receiver_name.split(".", 1)[1]
            cls_q = _enclosing_class(call.caller_symbol, parsed)
            if cls_q is not None:
                db_method_used.add(f"state:{cls_q}.{attr}")
    return db_method_used - mutated


def _enclosing_class(caller_symbol: str, parsed: ParsedModuleFacts) -> str | None:
    by_q: dict[str, SymbolDefinition] = {s.identity.qualified_name: s for s in parsed.symbols}
    cur = by_q.get(caller_symbol)
    while cur is not None:
        if cur.identity.parent_qualified_name is None:
            return None
        parent = by_q.get(cur.identity.parent_qualified_name)
        if parent is not None and parent.identity.kind.value == "class":
            return parent.identity.qualified_name
        cur = parent
    return None


def _resolve_target_pair(
    *,
    callee_name: str | None,
    receiver_name: str | None,
    attr_name: str | None,
    caller_symbol: str,
    parsed: ParsedModuleFacts,
    file_bindings: dict[str, tuple[str | None, ResolutionStatus]],
    symbol_index: RevisionSymbolIndex,
) -> tuple[str | None, ResolutionStatus, str, bool]:
    """Resolve a call expression conservatively without dynamic guessing.

    Returns ``(target_symbol, status, uncertainty, skip_builtin_noise)``.
    """
    if callee_name is not None:
        if callee_name in _BUILTIN_NAMES:
            return None, ResolutionStatus.EXTERNAL, "", True
        same_mod = f"{parsed.module_name}.{callee_name}"
        if same_mod in symbol_index.symbols_by_qname:
            return same_mod, ResolutionStatus.RESOLVED, "", False
        if callee_name in file_bindings:
            target, imp_status = file_bindings[callee_name]
            if imp_status == ResolutionStatus.EXTERNAL:
                return target, ResolutionStatus.EXTERNAL, "", True
            if target and target in symbol_index.symbols_by_qname:
                return target, ResolutionStatus.RESOLVED, "", False
            if target and imp_status == ResolutionStatus.RESOLVED:
                return target, ResolutionStatus.RESOLVED, "", False
            return (
                target,
                ResolutionStatus.UNRESOLVED,
                "Called symbol comes from an unverified or external import.",
                False,
            )
        return (
            None,
            ResolutionStatus.UNRESOLVED,
            f"Callee {callee_name!r} could not be resolved statically in module scope.",
            False,
        )

    if receiver_name in {"self", "cls"} and attr_name is not None:
        cls_q = _enclosing_class(caller_symbol, parsed)
        if cls_q is not None:
            method_q = f"{cls_q}.{attr_name}"
            if method_q in symbol_index.symbols_by_qname:
                return method_q, ResolutionStatus.RESOLVED, "", False
        return (
            None,
            ResolutionStatus.UNRESOLVED,
            f"Method {attr_name!r} not directly defined on current class (inheritance unanalyzed).",
            False,
        )

    if receiver_name and attr_name:
        if attr_name in _DB_HANDLE_METHODS and (
            receiver_name in {"conn", "cursor", "connection", "<chained_call>"}
            or receiver_name.endswith((".conn", ".cursor", ".connection"))
        ):
            return f"db_handle.{attr_name}", ResolutionStatus.EXTERNAL, "", True
        if attr_name in _BENIGN_CONTAINER_METHODS:
            return None, ResolutionStatus.EXTERNAL, "", True
        if receiver_name in file_bindings:
            target_mod, imp_status = file_bindings[receiver_name]
            if imp_status == ResolutionStatus.EXTERNAL:
                return f"{target_mod}.{attr_name}", ResolutionStatus.EXTERNAL, "", True
            if target_mod:
                cand = f"{target_mod}.{attr_name}"
                if cand in symbol_index.symbols_by_qname:
                    return cand, ResolutionStatus.RESOLVED, "", False
        return (
            None,
            ResolutionStatus.UNRESOLVED,
            f"Receiver type for {receiver_name}.{attr_name}() is statically unknown.",
            False,
        )

    return (
        None,
        ResolutionStatus.UNRESOLVED,
        "Dynamic or indirect call target cannot be statically resolved.",
        False,
    )


def _resolve_call_site(
    *,
    call: RawCallSite,
    parsed: ParsedModuleFacts,
    file_bindings: dict[str, tuple[str | None, ResolutionStatus]],
    symbol_index: RevisionSymbolIndex,
    revision_sha: str,
    branch: BranchSide,
) -> tuple[CallDependency | None, AnalysisDiagnostic | None]:
    if call.is_dynamic:
        uncertainty = "Dynamic dispatch/reflection/computed callable not statically resolvable."
        dep = CallDependency(
            revision_sha=revision_sha,
            branch=branch,
            caller_symbol=call.caller_symbol,
            path=parsed.path,
            location=call.location,
            call_expression=call.call_expression,
            target_symbol=None,
            in_loop=call.in_loop,
            is_dynamic=True,
            evidence=(
                EvidenceReference(
                    revision_sha=revision_sha,
                    branch=branch,
                    path=parsed.path,
                    location=call.location,
                    extraction_method="python_ast_call_dynamic",
                    summary=f"Dynamic call in {call.caller_symbol}: {call.call_expression}",
                    resolution_status=ResolutionStatus.UNRESOLVED,
                    uncertainty=uncertainty,
                ),
            ),
            resolution_status=ResolutionStatus.UNRESOLVED,
            uncertainty=uncertainty,
        )
        diag = AnalysisDiagnostic(
            diagnostic_id=(
                f"unresolved_call:{branch.value}:{revision_sha[:8]}:"
                f"{parsed.path}:{call.location.start_line}"
            ),
            severity=DiagnosticSeverity.INFO,
            category="unresolved_dynamic_call",
            revision_sha=revision_sha,
            branch=branch,
            path=parsed.path,
            location=call.location,
            message=(
                f"Unresolved dynamic call '{call.call_expression}' inside {call.caller_symbol}."
            ),
            partial_analysis_used=True,
        )
        return dep, diag

    target, status, uncertainty, skip_noise = _resolve_target_pair(
        callee_name=call.callee_name,
        receiver_name=call.receiver_name,
        attr_name=call.attr_name,
        caller_symbol=call.caller_symbol,
        parsed=parsed,
        file_bindings=file_bindings,
        symbol_index=symbol_index,
    )
    if skip_noise:
        return None, None

    dep = CallDependency(
        revision_sha=revision_sha,
        branch=branch,
        caller_symbol=call.caller_symbol,
        path=parsed.path,
        location=call.location,
        call_expression=call.call_expression,
        target_symbol=target,
        in_loop=call.in_loop,
        is_dynamic=False,
        evidence=(
            EvidenceReference(
                revision_sha=revision_sha,
                branch=branch,
                path=parsed.path,
                location=call.location,
                extraction_method="python_ast_call",
                summary=f"{call.caller_symbol} calls {target or call.call_expression}",
                resolution_status=status,
                uncertainty=uncertainty,
            ),
        ),
        resolution_status=status,
        uncertainty=uncertainty,
    )
    diag = None
    if status == ResolutionStatus.UNRESOLVED:
        diag = AnalysisDiagnostic(
            diagnostic_id=(
                f"unresolved_call:{branch.value}:{revision_sha[:8]}:"
                f"{parsed.path}:{call.location.start_line}:{call.call_expression}"
            ),
            severity=DiagnosticSeverity.INFO,
            category="unresolved_call",
            revision_sha=revision_sha,
            branch=branch,
            path=parsed.path,
            location=call.location,
            message=f"Call '{call.call_expression}' in {call.caller_symbol}: {uncertainty}",
            partial_analysis_used=True,
        )
    return dep, diag


def _resolve_dataflow_link(
    *,
    link: IntraProceduralDataFlow,
    parsed: ParsedModuleFacts,
    file_bindings: dict[str, tuple[str | None, ResolutionStatus]],
    symbol_index: RevisionSymbolIndex,
    revision_sha: str,
    branch: BranchSide,
) -> ResolvedDataFlowLink | None:
    p_target, p_status, _, p_skip = _resolve_target_pair(
        callee_name=link.producer_callee,
        receiver_name=link.producer_receiver,
        attr_name=link.producer_attr,
        caller_symbol=link.enclosing_symbol,
        parsed=parsed,
        file_bindings=file_bindings,
        symbol_index=symbol_index,
    )
    c_target, c_status, _, c_skip = _resolve_target_pair(
        callee_name=link.consumer_callee,
        receiver_name=link.consumer_receiver,
        attr_name=link.consumer_attr,
        caller_symbol=link.enclosing_symbol,
        parsed=parsed,
        file_bindings=file_bindings,
        symbol_index=symbol_index,
    )
    if p_skip or c_skip or not p_target or not c_target or p_target == c_target:
        return None
    status = (
        ResolutionStatus.RESOLVED
        if p_status == ResolutionStatus.RESOLVED and c_status == ResolutionStatus.RESOLVED
        else ResolutionStatus.PARTIAL
    )
    return ResolvedDataFlowLink(
        revision_sha=revision_sha,
        branch=branch,
        enclosing_symbol=link.enclosing_symbol,
        producer_symbol=p_target,
        consumer_symbol=c_target,
        producer_expr=link.producer_call_expr,
        consumer_expr=link.consumer_call_expr,
        via_variables=link.via_variables,
        resolution_status=status,
    )


def _map_state_op_kind(op_hint: str) -> StateAccessKind:
    if op_hint == "init":
        return StateAccessKind.INIT
    if op_hint == "read":
        return StateAccessKind.READ
    if op_hint == "write":
        return StateAccessKind.WRITE
    if op_hint == "delete":
        return StateAccessKind.DELETE
    if op_hint == "method_clear":
        return StateAccessKind.CLEAR
    if op_hint.startswith(("subscript_", "method_")):
        return StateAccessKind.COLLECTION_UPDATE
    return StateAccessKind.MUTATE
