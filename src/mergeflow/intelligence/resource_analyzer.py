"""Conservative static SQL resource and cache-intelligence extractors."""

from __future__ import annotations

import ast
import contextlib
import re
from dataclasses import dataclass

from mergeflow.intelligence.ast_analyzer import ParsedModuleFacts, RawCallSite
from mergeflow.intelligence.models import (
    AnalysisDiagnostic,
    BranchSide,
    CacheAccess,
    CacheOperationKind,
    DiagnosticSeverity,
    EvidenceReference,
    ResolutionStatus,
    ResourceAccess,
    SqlOperationKind,
)
from mergeflow.intelligence.symbol_index import RevisionSymbolIndex

SUPPORTED_SQL_SUBSET: tuple[str, ...] = (
    "SELECT ... FROM <table> [JOIN <table> ...]",
    "INSERT INTO <table>",
    "UPDATE <table> SET ...",
    "DELETE FROM <table>",
    "REPLACE INTO <table>",
    "Literal strings, static '+' concatenations, single-assignment constants, "
    "and template f-strings with static table tokens.",
)

_DYNAMIC_TOKEN = "__DYNAMIC_EXPR__"
_SQL_EXEC_METHODS = frozenset({"execute", "executemany", "executescript"})
_DDL_VERBS = frozenset(
    {"CREATE", "DROP", "ALTER", "PRAGMA", "VACUUM", "ANALYZE", "REINDEX", "ATTACH", "DETACH"}
)

_IDENT = r"[`\"\[]?([A-Za-z_][A-Za-z0-9_]*|`__DYNAMIC_EXPR__`|__DYNAMIC_EXPR__)[`\"\]]?"
_SELECT_FROM_RE = re.compile(rf"\bFROM\s+{_IDENT}", re.IGNORECASE)
_JOIN_RE = re.compile(rf"\bJOIN\s+{_IDENT}", re.IGNORECASE)
_INSERT_RE = re.compile(rf"\bINSERT\s+(?:OR\s+\w+\s+)?INTO\s+{_IDENT}", re.IGNORECASE)
_REPLACE_RE = re.compile(rf"\bREPLACE\s+INTO\s+{_IDENT}", re.IGNORECASE)
_UPDATE_RE = re.compile(rf"\bUPDATE\s+(?:OR\s+\w+\s+)?{_IDENT}", re.IGNORECASE)
_DELETE_RE = re.compile(rf"\bDELETE\s+FROM\s+{_IDENT}", re.IGNORECASE)


@dataclass(frozen=True)
class ResourceBundle:
    """All conservative SQL and cache resource observations for one revision."""

    revision_sha: str
    branch: BranchSide
    sql_accesses: tuple[ResourceAccess, ...]
    cache_accesses: tuple[CacheAccess, ...]
    diagnostics: tuple[AnalysisDiagnostic, ...]


def _strip_sql_comments_and_whitespace(sql: str) -> str:
    without_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    without_line = re.sub(r"--[^\n]*", " ", without_block)
    return re.sub(r"\s+", " ", without_line).strip()


def _resolve_sql_ast_expr(
    node: ast.AST,
    *,
    caller_symbol: str,
    parsed: ParsedModuleFacts,
) -> tuple[str | None, bool]:
    """Resolve static SQL string fragments conservatively without ever executing code.

    Returns ``(sql_text_or_template, has_dynamic_fragment)``.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value, False

    if isinstance(node, ast.Name):
        local_map = parsed.local_var_assignments.get(caller_symbol, {})
        if node.id in local_map:
            return local_map[node.id], False
        if node.id in parsed.string_constants:
            return parsed.string_constants[node.id], False
        return None, True

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left_txt, left_dyn = _resolve_sql_ast_expr(
            node.left, caller_symbol=caller_symbol, parsed=parsed
        )
        right_txt, right_dyn = _resolve_sql_ast_expr(
            node.right, caller_symbol=caller_symbol, parsed=parsed
        )
        if left_txt is not None and right_txt is not None:
            return left_txt + right_txt, left_dyn or right_dyn
        if left_txt is not None:
            return left_txt + " " + _DYNAMIC_TOKEN, True
        if right_txt is not None:
            return _DYNAMIC_TOKEN + " " + right_txt, True
        return None, True

    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        has_dyn = False
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            else:
                has_dyn = True
                parts.append(_DYNAMIC_TOKEN)
        return "".join(parts), has_dyn

    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
        and isinstance(node.func.value, ast.Constant)
        and isinstance(node.func.value.value, str)
    ):
        replaced = re.sub(r"\{[^{}]*\}", _DYNAMIC_TOKEN, node.func.value.value)
        return replaced, True

    return None, True


def _extract_leading_verb(cleaned_sql: str) -> str:
    match = re.match(r"([A-Za-z_]+)", cleaned_sql)
    return match.group(1).upper() if match else ""


def _parse_sql_operations(
    cleaned_sql: str,
) -> tuple[SqlOperationKind, tuple[str, ...], bool, bool, bool]:
    """Parse conservative SQL subset into ``(op_kind, tables, is_read, is_write, unsupported)``."""
    if not cleaned_sql:
        return SqlOperationKind.UNSUPPORTED, (), False, False, True

    verb = _extract_leading_verb(cleaned_sql)
    if verb in _DDL_VERBS or verb in {"BEGIN", "COMMIT", "END", "ROLLBACK"}:
        return SqlOperationKind.DDL, (), False, False, False

    if verb == "SELECT":
        tables: list[str] = []
        for match in _SELECT_FROM_RE.finditer(cleaned_sql):
            tbl = match.group(1)
            if tbl not in tables:
                tables.append(tbl)
        joins = [m.group(1) for m in _JOIN_RE.finditer(cleaned_sql)]
        for tbl in joins:
            if tbl not in tables:
                tables.append(tbl)
        op = SqlOperationKind.JOIN_SELECT if joins else SqlOperationKind.SELECT
        return op, tuple(tables), True, False, False

    if verb == "INSERT":
        tables = [m.group(1) for m in _INSERT_RE.finditer(cleaned_sql)]
        return SqlOperationKind.INSERT, tuple(dict.fromkeys(tables)), False, True, False

    if verb == "REPLACE":
        tables = [m.group(1) for m in _REPLACE_RE.finditer(cleaned_sql)]
        return SqlOperationKind.REPLACE, tuple(dict.fromkeys(tables)), False, True, False

    if verb == "UPDATE":
        tables = [m.group(1) for m in _UPDATE_RE.finditer(cleaned_sql)]
        return SqlOperationKind.UPDATE, tuple(dict.fromkeys(tables)), False, True, False

    if verb == "DELETE":
        tables = [m.group(1) for m in _DELETE_RE.finditer(cleaned_sql)]
        return SqlOperationKind.DELETE, tuple(dict.fromkeys(tables)), False, True, False

    if verb == "WITH":
        # Fallback for simple CTEs when outer SELECT/UPDATE/DELETE references clear tables
        upper = cleaned_sql.upper()
        is_w = any(tok in upper for tok in (" INSERT ", " UPDATE ", " DELETE ", " REPLACE "))
        tables = [m.group(1) for m in _SELECT_FROM_RE.finditer(cleaned_sql)]
        return (
            SqlOperationKind.UPDATE if is_w else SqlOperationKind.SELECT,
            tuple(dict.fromkeys(tables)),
            not is_w,
            is_w,
            True,
        )

    return SqlOperationKind.UNSUPPORTED, (), False, False, True


def _infer_db_context_map(parsed: ParsedModuleFacts) -> dict[str, str]:
    """Detect literal ``sqlite3.connect('foo.db')`` bindings per variable/attribute."""
    mapping: dict[str, str] = {}
    for call in parsed.calls:
        if call.call_expression.endswith("connect") and call.node.args:
            arg0 = call.node.args[0]
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                db_label = arg0.value
                # Find assignment target on same line if any local var or attribute exists
                for local_k, local_v in parsed.local_var_assignments.get(
                    call.caller_symbol, {}
                ).items():
                    if local_v == db_label:
                        mapping[local_k] = db_label
                # Also map by call line scan on state events
                for ev in parsed.state_events:
                    if (
                        ev.symbol == call.caller_symbol
                        and ev.location.start_line == call.location.start_line
                    ):
                        mapping[f"self.{ev.attribute_or_var}"] = db_label
    return mapping


def _extract_sqlite_connect_literals_in_ast(tree: ast.AST) -> dict[str, str]:
    """Scan Assign nodes cleanly via AST for literal ``conn = sqlite3.connect('...')``."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            call = node.value
            fn_name = ""
            if isinstance(call.func, ast.Attribute):
                fn_name = call.func.attr
            elif isinstance(call.func, ast.Name):
                fn_name = call.func.id
            if fn_name == "connect" and call.args:
                arg0 = call.args[0]
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    for tgt in node.targets:
                        with contextlib.suppress(Exception):
                            out[ast.unparse(tgt)] = arg0.value
    return out


def _resolve_db_context(
    *,
    call: RawCallSite,
    connect_literals: dict[str, str],
) -> tuple[str | None, str]:
    receiver = call.receiver_name or "connection"
    if receiver in connect_literals:
        db_val = connect_literals[receiver]
        if db_val != ":memory:":
            return db_val, f"literal_sqlite_connect:{db_val}"
        return None, "sqlite_connect_in_memory"
    return None, f"unresolved_connection:{receiver}"


def _extract_sql_from_module(
    *,
    parsed: ParsedModuleFacts,
    source_text: str | None,
    revision_sha: str,
    branch: BranchSide,
) -> tuple[list[ResourceAccess], list[AnalysisDiagnostic]]:
    accesses: list[ResourceAccess] = []
    diags: list[AnalysisDiagnostic] = []

    connect_literals: dict[str, str] = {}
    if source_text is not None:
        try:
            connect_literals = _extract_sqlite_connect_literals_in_ast(ast.parse(source_text))
        except SyntaxError:
            connect_literals = {}

    for call in parsed.calls:
        if call.attr_name not in _SQL_EXEC_METHODS and call.callee_name not in _SQL_EXEC_METHODS:
            continue
        if not call.node.args:
            continue

        sql_arg = call.node.args[0]
        raw_sql, has_dynamic_expr = _resolve_sql_ast_expr(
            sql_arg, caller_symbol=call.caller_symbol, parsed=parsed
        )
        literal_db, db_ctx = _resolve_db_context(call=call, connect_literals=connect_literals)
        db_uncertainty = (
            ""
            if literal_db is not None
            else (
                f"SQLite connection {db_ctx} target database identity is unresolved; "
                "table identity assumes single logical DB unless scoped."
            )
        )

        if raw_sql is None:
            rid = f"unresolved_sql:{call.caller_symbol}:L{call.location.start_line}"
            msg = (
                f"Dynamic SQL argument passed to {call.call_expression} in "
                f"{call.caller_symbol} cannot be statically resolved."
            )
            accesses.append(
                ResourceAccess(
                    revision_sha=revision_sha,
                    branch=branch,
                    symbol=call.caller_symbol,
                    resource_id=rid,
                    table_name=None,
                    operation=SqlOperationKind.DYNAMIC_UNRESOLVED,
                    is_read=False,
                    is_write=False,
                    in_loop=call.in_loop,
                    path=parsed.path,
                    location=call.location,
                    sql_preview=ast.unparse(sql_arg) if hasattr(ast, "unparse") else "<dynamic>",
                    database_context=db_ctx,
                    evidence=(
                        EvidenceReference(
                            revision_sha=revision_sha,
                            branch=branch,
                            path=parsed.path,
                            location=call.location,
                            extraction_method="conservative_static_sql",
                            summary=msg,
                            resolution_status=ResolutionStatus.UNRESOLVED,
                            uncertainty=msg,
                        ),
                    ),
                    resolution_status=ResolutionStatus.UNRESOLVED,
                    uncertainty=msg,
                )
            )
            diags.append(
                AnalysisDiagnostic(
                    diagnostic_id=(
                        f"dynamic_sql:{branch.value}:{revision_sha[:8]}:"
                        f"{parsed.path}:{call.location.start_line}"
                    ),
                    severity=DiagnosticSeverity.WARNING,
                    category="dynamic_or_unresolved_sql",
                    revision_sha=revision_sha,
                    branch=branch,
                    path=parsed.path,
                    location=call.location,
                    message=msg,
                    partial_analysis_used=False,
                )
            )
            continue

        cleaned = _strip_sql_comments_and_whitespace(raw_sql)
        op, tables, is_read, is_write, is_unsupported = _parse_sql_operations(cleaned)
        if op == SqlOperationKind.DDL:
            continue

        clean_tables = [t.lower() for t in tables if t != _DYNAMIC_TOKEN]
        has_dynamic_table = _DYNAMIC_TOKEN in tables or not clean_tables

        if has_dynamic_table or is_unsupported:
            rid = (
                f"unresolved_sql:{call.caller_symbol}:L{call.location.start_line}"
                if not clean_tables
                else (
                    f"sql_table:{literal_db}::{clean_tables[0]}"
                    if literal_db
                    else f"sql_table:{clean_tables[0]}"
                )
            )
            reason = (
                "Dynamic table token in SQL string"
                if _DYNAMIC_TOKEN in tables
                else (
                    "Unsupported SQL syntax outside static extractor subset"
                    if is_unsupported
                    else "Could not extract SQL table target conservatively"
                )
            )
            res_status = (
                ResolutionStatus.PARTIAL
                if clean_tables and not has_dynamic_table
                else ResolutionStatus.UNRESOLVED
            )
            final_op = (
                op
                if (clean_tables and op != SqlOperationKind.UNSUPPORTED)
                else SqlOperationKind.DYNAMIC_UNRESOLVED
            )
            accesses.append(
                ResourceAccess(
                    revision_sha=revision_sha,
                    branch=branch,
                    symbol=call.caller_symbol,
                    resource_id=rid,
                    table_name=clean_tables[0] if clean_tables else None,
                    operation=final_op,
                    is_read=is_read,
                    is_write=is_write,
                    in_loop=call.in_loop,
                    path=parsed.path,
                    location=call.location,
                    sql_preview=cleaned[:120],
                    database_context=db_ctx,
                    evidence=(
                        EvidenceReference(
                            revision_sha=revision_sha,
                            branch=branch,
                            path=parsed.path,
                            location=call.location,
                            extraction_method="conservative_static_sql",
                            summary=f"{reason}: {cleaned[:80]}",
                            resolution_status=res_status,
                            uncertainty=reason,
                        ),
                    ),
                    resolution_status=res_status,
                    uncertainty=reason,
                )
            )
            diags.append(
                AnalysisDiagnostic(
                    diagnostic_id=(
                        f"sql_partial:{branch.value}:{revision_sha[:8]}:"
                        f"{parsed.path}:{call.location.start_line}"
                    ),
                    severity=DiagnosticSeverity.WARNING,
                    category="partial_or_unresolved_sql",
                    revision_sha=revision_sha,
                    branch=branch,
                    path=parsed.path,
                    location=call.location,
                    message=f"{reason} at {parsed.path}:{call.location.start_line}",
                    partial_analysis_used=bool(clean_tables),
                )
            )
            continue

        res_status = ResolutionStatus.PARTIAL if has_dynamic_expr else ResolutionStatus.RESOLVED
        unc_parts: list[str] = []
        if has_dynamic_expr:
            unc_parts.append("SQL filter/placeholder clause contains dynamic interpolation.")
        if db_uncertainty:
            unc_parts.append(db_uncertainty)
        combined_unc = " ".join(unc_parts)

        for tbl in clean_tables:
            rid = f"sql_table:{literal_db}::{tbl}" if literal_db else f"sql_table:{tbl}"
            accesses.append(
                ResourceAccess(
                    revision_sha=revision_sha,
                    branch=branch,
                    symbol=call.caller_symbol,
                    resource_id=rid,
                    table_name=tbl,
                    operation=op,
                    is_read=is_read,
                    is_write=is_write,
                    in_loop=call.in_loop,
                    path=parsed.path,
                    location=call.location,
                    sql_preview=cleaned[:120],
                    database_context=db_ctx,
                    evidence=(
                        EvidenceReference(
                            revision_sha=revision_sha,
                            branch=branch,
                            path=parsed.path,
                            location=call.location,
                            extraction_method="conservative_static_sql",
                            summary=f"{op.value} on {rid} (in_loop={call.in_loop})",
                            resolution_status=res_status,
                            uncertainty=combined_unc,
                        ),
                    ),
                    resolution_status=res_status,
                    uncertainty=combined_unc,
                )
            )

    return accesses, diags


def _extract_key_expr(node: ast.AST) -> str | None:
    if isinstance(node, ast.Subscript):
        return ast.unparse(node.slice)
    if isinstance(node, ast.Call) and node.args:
        return ast.unparse(node.args[0])
    if isinstance(node, ast.Compare) and any(isinstance(op, ast.In) for op in node.ops):
        return ast.unparse(node.left)
    return None


def _is_cache_candidate_name(attr_name: str, parsed: ParsedModuleFacts) -> bool:
    if "cache" in attr_name.lower():
        return True
    # Recognize dict-like attributes/globals accessed with cache invalidation operations
    return any(
        ev.attribute_or_var == attr_name
        and ev.op_hint in {"method_pop", "method_clear", "subscript_write", "subscript_delete"}
        for ev in parsed.state_events
    )


def _extract_cache_from_module(
    *,
    parsed: ParsedModuleFacts,
    source_text: str | None,
    revision_sha: str,
    branch: BranchSide,
) -> list[CacheAccess]:
    cache_ops: list[CacheAccess] = []
    seen_keys: set[tuple[str, str, str, int]] = set()

    def _add(
        *,
        symbol: str,
        cache_id: str,
        op: CacheOperationKind,
        key_expr: str | None,
        line: int,
        loc,
    ) -> None:
        dedup = (symbol, cache_id, op.value, line)
        if dedup in seen_keys:
            return
        seen_keys.add(dedup)
        cache_ops.append(
            CacheAccess(
                revision_sha=revision_sha,
                branch=branch,
                symbol=symbol,
                cache_resource_id=cache_id,
                operation=op,
                key_expression=key_expr,
                path=parsed.path,
                location=loc,
                evidence=(
                    EvidenceReference(
                        revision_sha=revision_sha,
                        branch=branch,
                        path=parsed.path,
                        location=loc,
                        extraction_method="python_ast_cache",
                        summary=f"{symbol} cache {op.value} on {cache_id}",
                        resolution_status=ResolutionStatus.RESOLVED,
                    ),
                ),
            )
        )

    for ev in parsed.state_events:
        if not _is_cache_candidate_name(ev.attribute_or_var, parsed):
            continue
        cache_id = f"state:{ev.scope_name}.{ev.attribute_or_var}"
        key_expr = _extract_key_expr(ev.node)

        if ev.op_hint == "subscript_write":
            _add(
                symbol=ev.symbol,
                cache_id=cache_id,
                op=CacheOperationKind.POPULATE,
                key_expr=key_expr,
                line=ev.location.start_line,
                loc=ev.location,
            )
        elif ev.op_hint in {"subscript_delete", "method_pop", "method_remove", "delete"}:
            _add(
                symbol=ev.symbol,
                cache_id=cache_id,
                op=CacheOperationKind.INVALIDATE,
                key_expr=key_expr,
                line=ev.location.start_line,
                loc=ev.location,
            )
        elif ev.op_hint == "method_clear":
            _add(
                symbol=ev.symbol,
                cache_id=cache_id,
                op=CacheOperationKind.CLEAR,
                key_expr=None,
                line=ev.location.start_line,
                loc=ev.location,
            )
        elif ev.op_hint in {"method_update", "method_setdefault"}:
            _add(
                symbol=ev.symbol,
                cache_id=cache_id,
                op=CacheOperationKind.POPULATE,
                key_expr=key_expr,
                line=ev.location.start_line,
                loc=ev.location,
            )
        elif ev.op_hint == "method_get":
            _add(
                symbol=ev.symbol,
                cache_id=cache_id,
                op=CacheOperationKind.LOOKUP,
                key_expr=key_expr,
                line=ev.location.start_line,
                loc=ev.location,
            )
        elif (
            ev.op_hint == "write"
            and not ev.symbol.endswith(".__init__")
            and (isinstance(ev.node, ast.Attribute) or ev.symbol != parsed.module_name)
        ):
            # Resetting cache outside __init__ acts as clear/reinit
            _add(
                symbol=ev.symbol,
                cache_id=cache_id,
                op=CacheOperationKind.CLEAR,
                key_expr=None,
                line=ev.location.start_line,
                loc=ev.location,
            )

    # Also detect `key in self._cache` and `return self._cache[key]` lookup patterns
    if source_text is not None:
        try:
            tree = ast.parse(source_text, filename=parsed.path)
            _scan_cache_lookups(
                tree=tree,
                parsed=parsed,
                seen_keys=seen_keys,
                add_fn=_add,
            )
        except SyntaxError:
            pass

    return cache_ops


def _scan_cache_lookups(
    *,
    tree: ast.AST,
    parsed: ParsedModuleFacts,
    seen_keys: set[tuple[str, str, str, int]],
    add_fn: AnyCallable,
) -> None:
    sym_ranges = [
        s
        for s in parsed.symbols
        if s.identity.kind.value in {"function", "async_function", "method", "async_method"}
    ]

    def _enclosing_sym(line: int) -> tuple[str, str | None]:
        best = None
        for s in sym_ranges:
            if s.location.start_line <= line <= s.location.end_line and (
                best is None or s.location.start_line > best.location.start_line
            ):
                best = s
        if best is None:
            return parsed.module_name, None
        cls_q = best.identity.parent_qualified_name
        parent_cls = cls_q if best.identity.kind.value in {"method", "async_method"} else None
        return best.identity.qualified_name, parent_cls

    for node in ast.walk(tree):
        line = int(getattr(node, "lineno", 1) or 1)
        if isinstance(node, ast.Compare) and any(isinstance(op, ast.In) for op in node.ops):
            for comp in node.comparators:
                cache_id = _resolve_cache_expr_id(comp, line, _enclosing_sym, parsed)
                if cache_id is not None:
                    sym, _ = _enclosing_sym(line)
                    loc = _loc_from_node(parsed.path, node)
                    add_fn(
                        symbol=sym,
                        cache_id=cache_id,
                        op=CacheOperationKind.LOOKUP,
                        key_expr=ast.unparse(node.left),
                        line=line,
                        loc=loc,
                    )
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
            cache_id = _resolve_cache_expr_id(node.value, line, _enclosing_sym, parsed)
            if cache_id is not None:
                sym, _ = _enclosing_sym(line)
                loc = _loc_from_node(parsed.path, node)
                add_fn(
                    symbol=sym,
                    cache_id=cache_id,
                    op=CacheOperationKind.LOOKUP,
                    key_expr=ast.unparse(node.slice),
                    line=line,
                    loc=loc,
                )


def _loc_from_node(path: str, node: ast.AST):
    from mergeflow.intelligence.models import SourceLocation

    s = int(getattr(node, "lineno", 1) or 1)
    e = int(getattr(node, "end_lineno", s) or s)
    return SourceLocation(path=path, start_line=s, end_line=max(s, e))


def _resolve_cache_expr_id(
    expr: ast.AST, line: int, encl_fn, parsed: ParsedModuleFacts
) -> str | None:
    sym, cls_q = encl_fn(line)
    if (
        isinstance(expr, ast.Attribute)
        and isinstance(expr.value, ast.Name)
        and expr.value.id in {"self", "cls"}
        and cls_q is not None
        and _is_cache_candidate_name(expr.attr, parsed)
    ):
        return f"state:{cls_q}.{expr.attr}"
    if (
        isinstance(expr, ast.Name)
        and _is_cache_candidate_name(expr.id, parsed)
        and (expr.id in parsed.string_constants or expr.id.isupper() or "cache" in expr.id.lower())
    ):
        # Only bind as module-level cache if declared at module scope or global
        return f"state:{parsed.module_name}.{expr.id}"
    return None


def analyze_revision_resources(
    *,
    revision_sha: str,
    branch: BranchSide,
    symbol_index: RevisionSymbolIndex,
    source_texts_by_path: dict[str, str],
) -> ResourceBundle:
    """Extract conservative SQL resource accesses and cache operations across a revision."""
    all_sql: list[ResourceAccess] = []
    all_cache: list[CacheAccess] = []
    all_diags: list[AnalysisDiagnostic] = []

    for rel_path, parsed in sorted(symbol_index.modules_by_path.items()):
        if not parsed.parse_succeeded:
            continue
        src = source_texts_by_path.get(rel_path)
        sql_items, sql_diags = _extract_sql_from_module(
            parsed=parsed,
            source_text=src,
            revision_sha=revision_sha,
            branch=branch,
        )
        cache_items = _extract_cache_from_module(
            parsed=parsed,
            source_text=src,
            revision_sha=revision_sha,
            branch=branch,
        )
        all_sql.extend(sql_items)
        all_diags.extend(sql_diags)
        all_cache.extend(cache_items)

    all_sql.sort(key=lambda x: (x.resource_id, x.symbol, x.location.start_line, x.operation.value))
    all_cache.sort(
        key=lambda x: (x.cache_resource_id, x.symbol, x.location.start_line, x.operation.value)
    )
    all_diags.sort(key=lambda d: (d.path or "", d.diagnostic_id))

    return ResourceBundle(
        revision_sha=revision_sha,
        branch=branch,
        sql_accesses=tuple(all_sql),
        cache_accesses=tuple(all_cache),
        diagnostics=tuple(all_diags),
    )


AnyCallable = object
