"""Pure Python AST parser extracting symbols, calls, imports, state, and dataflow."""

from __future__ import annotations

import ast
import hashlib
from dataclasses import dataclass

from mergeflow.intelligence.models import (
    AnalysisDiagnostic,
    BranchSide,
    DiagnosticSeverity,
    SourceLocation,
    SymbolDefinition,
    SymbolIdentity,
    SymbolKind,
)


@dataclass(frozen=True)
class RawImportItem:
    """Statically parsed import statement prior to cross-file module resolution."""

    location: SourceLocation
    imported_module: str
    imported_symbol: str | None
    alias: str | None
    is_relative: bool
    level: int
    local_binding: str


@dataclass(frozen=True)
class RawCallSite:
    """Statically parsed call expression within a known enclosing symbol."""

    caller_symbol: str
    location: SourceLocation
    call_expression: str
    callee_name: str | None
    receiver_name: str | None
    attr_name: str | None
    in_loop: bool
    is_dynamic: bool
    node: ast.Call


@dataclass(frozen=True)
class RawStateEvent:
    """Statically parsed attribute or global/module state read or write."""

    symbol: str
    scope_name: str
    attribute_or_var: str
    is_class_attr: bool
    op_hint: str
    location: SourceLocation
    node: ast.AST


@dataclass(frozen=True)
class IntraProceduralDataFlow:
    """Producer-to-consumer local call dataflow detected inside one enclosing function."""

    enclosing_symbol: str
    producer_call_expr: str
    producer_callee: str | None
    producer_receiver: str | None
    producer_attr: str | None
    consumer_call_expr: str
    consumer_callee: str | None
    consumer_receiver: str | None
    consumer_attr: str | None
    via_variables: tuple[str, ...]
    location: SourceLocation


@dataclass(frozen=True)
class ParsedModuleFacts:
    """Complete AST-derived facts for a single Python source file at a specific revision."""

    revision_sha: str
    branch: BranchSide
    path: str
    module_name: str
    parse_succeeded: bool
    module_ast_fingerprint: str | None
    symbols: tuple[SymbolDefinition, ...]
    imports: tuple[RawImportItem, ...]
    calls: tuple[RawCallSite, ...]
    state_events: tuple[RawStateEvent, ...]
    dataflow_links: tuple[IntraProceduralDataFlow, ...]
    string_constants: dict[str, str]
    local_var_assignments: dict[str, dict[str, str]]
    diagnostics: tuple[AnalysisDiagnostic, ...]


def path_to_module_name(rel_path: str) -> str:
    """Convert a repo-relative Python path into a dotted module identifier."""
    clean = rel_path.strip("/")
    if clean.endswith("/__init__.py"):
        clean = clean[: -len("/__init__.py")]
    elif clean == "__init__.py":
        return "__init__"
    elif clean.endswith(".py"):
        clean = clean[:-3]
    return clean.replace("/", ".")


def _canonical_ast_fingerprint(node: ast.AST) -> str:
    dumped = ast.dump(node, annotate_fields=True, include_attributes=False)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()


def _body_only_fingerprint(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> str:
    body_dump = "|".join(
        ast.dump(stmt, annotate_fields=True, include_attributes=False) for stmt in node.body
    )
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        sig_dump = ast.dump(node.args, annotate_fields=True, include_attributes=False)
        body_dump = f"{sig_dump}->{body_dump}"
    return hashlib.sha256(body_dump.encode("utf-8")).hexdigest()


def _node_location(path: str, node: ast.AST, *, fallback_end: int = 1) -> SourceLocation:
    start_line = int(getattr(node, "lineno", 1) or 1)
    end_line = int(getattr(node, "end_lineno", start_line) or start_line)
    if end_line < start_line:
        end_line = max(start_line, fallback_end)
    start_col = getattr(node, "col_offset", None)
    end_col = getattr(node, "end_col_offset", None)
    return SourceLocation(
        path=path,
        start_line=start_line,
        end_line=end_line,
        start_col=int(start_col) + 1 if isinstance(start_col, int) else None,
        end_col=int(end_col) + 1 if isinstance(end_col, int) else None,
    )


def _format_params(args: ast.arguments) -> tuple[str, ...]:
    names: list[str] = []
    for arg in getattr(args, "posonlyargs", []):
        names.append(arg.arg)
    for arg in args.args:
        names.append(arg.arg)
    if args.vararg is not None:
        names.append(f"*{args.vararg.arg}")
    for arg in args.kwonlyargs:
        names.append(arg.arg)
    if args.kwarg is not None:
        names.append(f"**{args.kwarg.arg}")
    return tuple(names)


def _safe_unparse(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return type(node).__name__


def _collect_referenced_names(node: ast.AST | None) -> set[str]:
    if node is None:
        return set()
    return {sub.id for sub in ast.walk(node) if isinstance(sub, ast.Name)}


class _ModuleAstExtractor(ast.NodeVisitor):
    """Single-file AST visitor preserving exact enclosing symbol scopes."""

    def __init__(
        self,
        *,
        revision_sha: str,
        branch: BranchSide,
        path: str,
        module_name: str,
        line_count: int,
    ) -> None:
        self.revision_sha = revision_sha
        self.branch = branch
        self.path = path
        self.module_name = module_name
        self.line_count = max(1, line_count)

        self.scope_stack: list[tuple[str, SymbolKind, str | None]] = [
            (module_name, SymbolKind.MODULE, None)
        ]
        self.loop_depth = 0
        self.seen_qnames: set[str] = {module_name}

        self.symbols: list[SymbolDefinition] = []
        self.imports: list[RawImportItem] = []
        self.calls: list[RawCallSite] = []
        self.state_events: list[RawStateEvent] = []
        self.dataflow_links: list[IntraProceduralDataFlow] = []
        self.module_string_constants: dict[str, str] = {}
        self.local_var_assignments: dict[str, dict[str, str]] = {}

        self._global_vars_by_scope: dict[str, set[str]] = {}
        self._nonlocal_vars_by_scope: dict[str, set[str]] = {}
        self._var_origins_stack: list[dict[str, set[RawCallSite]]] = [{}]

    @property
    def current_symbol(self) -> str:
        return self.scope_stack[-1][0]

    @property
    def current_class_scope(self) -> str | None:
        for qname, kind, _ in reversed(self.scope_stack):
            if kind == SymbolKind.CLASS:
                return qname
        return None

    def _allocate_qname(self, base_qname: str, lineno: int) -> str:
        if base_qname not in self.seen_qnames:
            self.seen_qnames.add(base_qname)
            return base_qname
        candidate = f"{base_qname}@L{lineno}"
        self.seen_qnames.add(candidate)
        return candidate

    def _resolve_static_string(self, node: ast.AST, scope_qname: str) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            local_map = self.local_var_assignments.get(scope_qname, {})
            if node.id in local_map:
                return local_map[node.id]
            return self.module_string_constants.get(node.id)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = self._resolve_static_string(node.left, scope_qname)
            right = self._resolve_static_string(node.right, scope_qname)
            if left is not None and right is not None:
                return left + right
        return None

    def visit_Import(self, node: ast.Import) -> None:
        loc = _node_location(self.path, node)
        for alias in node.names:
            binding = alias.asname or alias.name.split(".", 1)[0]
            self.imports.append(
                RawImportItem(
                    location=loc,
                    imported_module=alias.name,
                    imported_symbol=None,
                    alias=alias.asname,
                    is_relative=False,
                    level=0,
                    local_binding=binding,
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        loc = _node_location(self.path, node)
        mod = node.module or ""
        for alias in node.names:
            binding = alias.asname or alias.name
            self.imports.append(
                RawImportItem(
                    location=loc,
                    imported_module=mod,
                    imported_symbol=alias.name,
                    alias=alias.asname,
                    is_relative=node.level > 0,
                    level=node.level,
                    local_binding=binding,
                )
            )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        parent_q = self.current_symbol
        raw_q = f"{parent_q}.{node.name}"
        qname = self._allocate_qname(raw_q, getattr(node, "lineno", 1))
        loc = _node_location(self.path, node)
        decs = tuple(_safe_unparse(d) or "" for d in node.decorator_list)
        identity = SymbolIdentity(
            qualified_name=qname,
            module_name=self.module_name,
            short_name=node.name,
            kind=SymbolKind.CLASS,
            parent_qualified_name=parent_q,
        )
        self.symbols.append(
            SymbolDefinition(
                identity=identity,
                revision_sha=self.revision_sha,
                branch=self.branch,
                path=self.path,
                location=loc,
                ast_fingerprint=_canonical_ast_fingerprint(node),
                body_fingerprint=_body_only_fingerprint(node),
                decorators=decs,
            )
        )
        for dec in node.decorator_list:
            self.visit(dec)
        for base in node.bases:
            self.visit(base)
        for kw in node.keywords:
            self.visit(kw)

        self.scope_stack.append((qname, SymbolKind.CLASS, qname))
        self._var_origins_stack.append({})
        for stmt in node.body:
            self.visit(stmt)
        self._var_origins_stack.pop()
        self.scope_stack.pop()

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        parent_q, parent_kind, _ = self.scope_stack[-1]
        is_async = isinstance(node, ast.AsyncFunctionDef)
        if parent_kind == SymbolKind.CLASS:
            kind = SymbolKind.ASYNC_METHOD if is_async else SymbolKind.METHOD
        else:
            kind = SymbolKind.ASYNC_FUNCTION if is_async else SymbolKind.FUNCTION

        raw_q = f"{parent_q}.{node.name}"
        qname = self._allocate_qname(raw_q, getattr(node, "lineno", 1))
        loc = _node_location(self.path, node)
        decs = tuple(_safe_unparse(d) or "" for d in node.decorator_list)
        params = _format_params(node.args)
        ret = _safe_unparse(node.returns)

        for dec in node.decorator_list:
            self.visit(dec)

        self.scope_stack.append((qname, kind, self.current_class_scope))
        self._global_vars_by_scope[qname] = set()
        self._nonlocal_vars_by_scope[qname] = set()
        self.local_var_assignments.setdefault(qname, {})
        self._var_origins_stack.append({})

        saved_loop = self.loop_depth
        self.loop_depth = 0
        for stmt in node.body:
            self.visit(stmt)
        self.loop_depth = saved_loop

        globals_found = tuple(sorted(self._global_vars_by_scope[qname]))
        nonlocals_found = tuple(sorted(self._nonlocal_vars_by_scope[qname]))
        identity = SymbolIdentity(
            qualified_name=qname,
            module_name=self.module_name,
            short_name=node.name,
            kind=kind,
            parent_qualified_name=parent_q,
        )
        self.symbols.append(
            SymbolDefinition(
                identity=identity,
                revision_sha=self.revision_sha,
                branch=self.branch,
                path=self.path,
                location=loc,
                ast_fingerprint=_canonical_ast_fingerprint(node),
                body_fingerprint=_body_only_fingerprint(node),
                decorators=decs,
                parameters=params,
                return_annotation=ret,
                global_names=globals_found,
                nonlocal_names=nonlocals_found,
            )
        )
        self._var_origins_stack.pop()
        self.scope_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Global(self, node: ast.Global) -> None:
        self._global_vars_by_scope.setdefault(self.current_symbol, set()).update(node.names)

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self._nonlocal_vars_by_scope.setdefault(self.current_symbol, set()).update(node.names)

    def visit_For(self, node: ast.For) -> None:
        self.visit(node.iter)
        self.loop_depth += 1
        for stmt in node.body:
            self.visit(stmt)
        self.loop_depth -= 1
        for stmt in node.orelse:
            self.visit(stmt)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self.visit(node.iter)
        self.loop_depth += 1
        for stmt in node.body:
            self.visit(stmt)
        self.loop_depth -= 1
        for stmt in node.orelse:
            self.visit(stmt)

    def visit_While(self, node: ast.While) -> None:
        self.visit(node.test)
        self.loop_depth += 1
        for stmt in node.body:
            self.visit(stmt)
        self.loop_depth -= 1
        for stmt in node.orelse:
            self.visit(stmt)

    def _record_state_target(self, target: ast.AST, op_hint: str) -> None:
        loc = _node_location(self.path, target)
        sym = self.current_symbol
        cls_scope = self.current_class_scope
        if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
            if target.value.id in {"self", "cls"} and cls_scope is not None:
                self.state_events.append(
                    RawStateEvent(
                        symbol=sym,
                        scope_name=cls_scope,
                        attribute_or_var=target.attr,
                        is_class_attr=True,
                        op_hint=op_hint,
                        location=loc,
                        node=target,
                    )
                )
        elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Attribute):
            inner = target.value
            if (
                isinstance(inner.value, ast.Name)
                and inner.value.id in {"self", "cls"}
                and cls_scope is not None
            ):
                self.state_events.append(
                    RawStateEvent(
                        symbol=sym,
                        scope_name=cls_scope,
                        attribute_or_var=inner.attr,
                        is_class_attr=True,
                        op_hint="subscript_" + op_hint,
                        location=loc,
                        node=target,
                    )
                )
        elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
            vname = target.value.id
            if self._is_module_global(sym, vname):
                self.state_events.append(
                    RawStateEvent(
                        symbol=sym,
                        scope_name=self.module_name,
                        attribute_or_var=vname,
                        is_class_attr=False,
                        op_hint="subscript_" + op_hint,
                        location=loc,
                        node=target,
                    )
                )
        elif isinstance(target, ast.Name) and self._is_module_global(sym, target.id):
            self.state_events.append(
                RawStateEvent(
                    symbol=sym,
                    scope_name=self.module_name,
                    attribute_or_var=target.id,
                    is_class_attr=False,
                    op_hint=op_hint,
                    location=loc,
                    node=target,
                )
            )

    def _is_module_global(self, sym: str, name: str) -> bool:
        if sym == self.module_name:
            return True
        if name in self._global_vars_by_scope.get(sym, set()):
            return True
        return bool(name in self.module_string_constants or name.isupper())

    def _update_var_origins(self, targets: list[ast.AST], value: ast.AST | None) -> None:
        if value is None:
            return
        cur_origins = self._var_origins_stack[-1]
        direct_calls = [
            c for c in self.calls if c.caller_symbol == self.current_symbol and c.node is value
        ]
        if direct_calls:
            rhs_origins = set(direct_calls)
        else:
            ref_names = _collect_referenced_names(value)
            rhs_origins = set()
            for rname in ref_names:
                rhs_origins.update(cur_origins.get(rname, set()))
            # Include direct nested calls inside value (e.g. wrapper expressions)
            for sub in ast.walk(value):
                if isinstance(sub, ast.Call):
                    for c in self.calls:
                        if c.caller_symbol == self.current_symbol and c.node is sub:
                            rhs_origins.add(c)
        if not rhs_origins:
            return
        for tgt in targets:
            if isinstance(tgt, ast.Name):
                cur_origins.setdefault(tgt.id, set()).update(rhs_origins)

    def visit_Assign(self, node: ast.Assign) -> None:
        self.visit(node.value)
        resolved_str = self._resolve_static_string(node.value, self.current_symbol)
        for tgt in node.targets:
            if isinstance(tgt, ast.Name) and resolved_str is not None:
                if self.current_symbol == self.module_name:
                    self.module_string_constants[tgt.id] = resolved_str
                else:
                    self.local_var_assignments.setdefault(self.current_symbol, {})[tgt.id] = (
                        resolved_str
                    )
            op_hint = "init" if self.current_symbol.endswith(".__init__") else "write"
            self._record_state_target(tgt, op_hint)
            self.visit(tgt)
        self._update_var_origins(node.targets, node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self.visit(node.value)
            resolved_str = self._resolve_static_string(node.value, self.current_symbol)
            if isinstance(node.target, ast.Name) and resolved_str is not None:
                if self.current_symbol == self.module_name:
                    self.module_string_constants[node.target.id] = resolved_str
                else:
                    self.local_var_assignments.setdefault(self.current_symbol, {})[
                        node.target.id
                    ] = resolved_str
        op_hint = "init" if self.current_symbol.endswith(".__init__") else "write"
        self._record_state_target(node.target, op_hint)
        self.visit(node.target)
        if node.value is not None:
            self._update_var_origins([node.target], node.value)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self.visit(node.value)
        self._record_state_target(node.target, "mutate")
        self.visit(node.target)

    def visit_Delete(self, node: ast.Delete) -> None:
        for tgt in node.targets:
            self._record_state_target(tgt, "delete")
            self.visit(tgt)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if (
            isinstance(node.ctx, ast.Load)
            and isinstance(node.value, ast.Name)
            and node.value.id in {"self", "cls"}
            and self.current_class_scope is not None
        ):
            self.state_events.append(
                RawStateEvent(
                    symbol=self.current_symbol,
                    scope_name=self.current_class_scope,
                    attribute_or_var=node.attr,
                    is_class_attr=True,
                    op_hint="read",
                    location=_node_location(self.path, node),
                    node=node,
                )
            )
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if (
            isinstance(node.ctx, ast.Load)
            and self.current_symbol != self.module_name
            and self._is_module_global(self.current_symbol, node.id)
        ):
            self.state_events.append(
                RawStateEvent(
                    symbol=self.current_symbol,
                    scope_name=self.module_name,
                    attribute_or_var=node.id,
                    is_class_attr=False,
                    op_hint="read",
                    location=_node_location(self.path, node),
                    node=node,
                )
            )

    def visit_Call(self, node: ast.Call) -> None:
        # Visit children inside arguments first so producer variables/nested calls register
        for arg in node.args:
            self.visit(arg)
        for kw in node.keywords:
            self.visit(kw.value)

        loc = _node_location(self.path, node)
        call_expr = _safe_unparse(node.func) or "<call>"
        callee_name: str | None = None
        receiver_name: str | None = None
        attr_name: str | None = None
        is_dynamic = False

        if isinstance(node.func, ast.Name):
            callee_name = node.func.id
            if callee_name in {"getattr", "__import__", "eval", "exec"}:
                is_dynamic = True
        elif isinstance(node.func, ast.Attribute):
            attr_name = node.func.attr
            if isinstance(node.func.value, ast.Name):
                receiver_name = node.func.value.id
            elif isinstance(node.func.value, ast.Attribute):
                receiver_name = _safe_unparse(node.func.value)
            elif isinstance(node.func.value, ast.Call):
                receiver_name = "<chained_call>"
                self.visit(node.func.value)
            elif isinstance(node.func.value, ast.Constant):
                receiver_name = "<literal>"
            else:
                is_dynamic = True
                self.visit(node.func.value)
        else:
            is_dynamic = True
            self.visit(node.func)

        # Visit attribute receiver only if Load Name/Attribute so self._price_cache.pop is logged
        if isinstance(node.func, ast.Attribute) and isinstance(
            node.func.value, (ast.Name, ast.Attribute)
        ):
            self.visit(node.func.value)
            # Record collection method mutation if receiver is self.<attr> or module global
            if attr_name in {"pop", "clear", "update", "setdefault", "append", "add", "remove"}:
                cls_scope = self.current_class_scope
                if (
                    isinstance(node.func.value, ast.Attribute)
                    and isinstance(node.func.value.value, ast.Name)
                    and node.func.value.value.id in {"self", "cls"}
                    and cls_scope is not None
                ):
                    self.state_events.append(
                        RawStateEvent(
                            symbol=self.current_symbol,
                            scope_name=cls_scope,
                            attribute_or_var=node.func.value.attr,
                            is_class_attr=True,
                            op_hint=f"method_{attr_name}",
                            location=loc,
                            node=node,
                        )
                    )
                elif isinstance(node.func.value, ast.Name) and self._is_module_global(
                    self.current_symbol, node.func.value.id
                ):
                    self.state_events.append(
                        RawStateEvent(
                            symbol=self.current_symbol,
                            scope_name=self.module_name,
                            attribute_or_var=node.func.value.id,
                            is_class_attr=False,
                            op_hint=f"method_{attr_name}",
                            location=loc,
                            node=node,
                        )
                    )

        call_site = RawCallSite(
            caller_symbol=self.current_symbol,
            location=loc,
            call_expression=call_expr,
            callee_name=callee_name,
            receiver_name=receiver_name,
            attr_name=attr_name,
            in_loop=self.loop_depth > 0,
            is_dynamic=is_dynamic,
            node=node,
        )
        self.calls.append(call_site)

        # Record intra-procedural producer -> consumer links when call args use call-derived vars
        if self.current_symbol != self.module_name:
            cur_origins = self._var_origins_stack[-1]
            arg_names: set[str] = set()
            for arg in node.args:
                arg_names.update(_collect_referenced_names(arg))
            for kw in node.keywords:
                arg_names.update(_collect_referenced_names(kw.value))
            by_producer: dict[RawCallSite, list[str]] = {}
            for aname in sorted(arg_names):
                for prod in cur_origins.get(aname, set()):
                    if prod.location.start_line <= loc.start_line and prod.node is not node:
                        by_producer.setdefault(prod, []).append(aname)
            for prod, via in by_producer.items():
                self.dataflow_links.append(
                    IntraProceduralDataFlow(
                        enclosing_symbol=self.current_symbol,
                        producer_call_expr=prod.call_expression,
                        producer_callee=prod.callee_name,
                        producer_receiver=prod.receiver_name,
                        producer_attr=prod.attr_name,
                        consumer_call_expr=call_expr,
                        consumer_callee=callee_name,
                        consumer_receiver=receiver_name,
                        consumer_attr=attr_name,
                        via_variables=tuple(sorted(set(via))),
                        location=loc,
                    )
                )

    def visit_Return(self, node: ast.Return) -> None:
        if node.value is not None:
            self.visit(node.value)
            # If return expression is itself a Call that received a call-derived argument,
            # visit_Call already emitted the producer -> consumer link.


def parse_python_module(
    *,
    source_text: str,
    revision_sha: str,
    branch: BranchSide,
    path: str,
) -> ParsedModuleFacts:
    """Parse Python source strictly via ``ast.parse`` without executing repository code."""
    module_name = path_to_module_name(path)
    lines = source_text.splitlines()
    line_count = max(1, len(lines))

    try:
        tree = ast.parse(source_text, filename=path)
    except SyntaxError as exc:
        err_line = int(exc.lineno or 1)
        loc = SourceLocation(path=path, start_line=err_line, end_line=err_line)
        diag = AnalysisDiagnostic(
            diagnostic_id=f"syntax:{branch.value}:{revision_sha[:8]}:{path}:{err_line}",
            severity=DiagnosticSeverity.ERROR,
            category="python_syntax_error",
            revision_sha=revision_sha,
            branch=branch,
            path=path,
            location=loc,
            message=f"SyntaxError parsing {path} line {err_line}: {exc.msg}",
            partial_analysis_used=False,
        )
        return ParsedModuleFacts(
            revision_sha=revision_sha,
            branch=branch,
            path=path,
            module_name=module_name,
            parse_succeeded=False,
            module_ast_fingerprint=None,
            symbols=(),
            imports=(),
            calls=(),
            state_events=(),
            dataflow_links=(),
            string_constants={},
            local_var_assignments={},
            diagnostics=(diag,),
        )

    extractor = _ModuleAstExtractor(
        revision_sha=revision_sha,
        branch=branch,
        path=path,
        module_name=module_name,
        line_count=line_count,
    )
    extractor.visit(tree)

    mod_fp = _canonical_ast_fingerprint(tree)
    module_symbol = SymbolDefinition(
        identity=SymbolIdentity(
            qualified_name=module_name,
            module_name=module_name,
            short_name=module_name.rsplit(".", 1)[-1],
            kind=SymbolKind.MODULE,
            parent_qualified_name=None,
        ),
        revision_sha=revision_sha,
        branch=branch,
        path=path,
        location=SourceLocation(path=path, start_line=1, end_line=line_count),
        ast_fingerprint=mod_fp,
    )

    all_symbols = [module_symbol, *extractor.symbols]
    all_symbols.sort(key=lambda s: (s.location.start_line, s.identity.qualified_name))

    return ParsedModuleFacts(
        revision_sha=revision_sha,
        branch=branch,
        path=path,
        module_name=module_name,
        parse_succeeded=True,
        module_ast_fingerprint=mod_fp,
        symbols=tuple(all_symbols),
        imports=tuple(extractor.imports),
        calls=tuple(extractor.calls),
        state_events=tuple(extractor.state_events),
        dataflow_links=tuple(extractor.dataflow_links),
        string_constants=dict(extractor.module_string_constants),
        local_var_assignments={k: dict(v) for k, v in extractor.local_var_assignments.items()},
        diagnostics=(),
    )
