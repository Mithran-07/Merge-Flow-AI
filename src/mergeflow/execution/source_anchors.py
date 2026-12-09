"""Evaluator-generated immutable AST source anchors for deterministic AST-guided editing."""

from __future__ import annotations

import ast
import hashlib
import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def compute_files_content_sha256(files_by_path: Mapping[str, str]) -> str:
    """Compute canonical SHA-256 over immutable relative file paths and source texts."""
    ordered = [[Path(p).as_posix(), files_by_path[p]] for p in sorted(files_by_path)]
    encoded = json.dumps(ordered, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _detect_newline_style(source_text: str) -> str:
    if "\r\n" in source_text:
        return "\r\n"
    if "\r" in source_text and "\n" not in source_text:
        return "\r"
    return "\n"


def _compute_line_table(source_text: str) -> tuple[list[str], list[int]]:
    lines = source_text.splitlines(keepends=True)
    if not lines and source_text == "":
        return [""], [0]
    starts: list[int] = []
    pos = 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln)
    return lines, starts


def _byte_col_to_char_col(line_text: str, byte_col: int) -> int:
    """Convert Python AST UTF-8 byte offset within ``line_text`` to a character column."""
    raw = line_text.encode("utf-8")
    clamped = max(0, min(int(byte_col), len(raw)))
    return len(raw[:clamped].decode("utf-8"))


def _ast_span_to_chars(
    lines: list[str],
    line_starts: list[int],
    *,
    lineno: int,
    col_offset: int,
    end_lineno: int,
    end_col_offset: int,
) -> tuple[int, int]:
    """Resolve 1-based AST line and UTF-8 byte-column span into global character offsets."""
    s_idx = lineno - 1
    e_idx = end_lineno - 1
    if s_idx < 0 or s_idx >= len(lines) or e_idx < 0 or e_idx >= len(lines):
        raise ValueError(f"AST line span out of range: {lineno}..{end_lineno} vs {len(lines)}")
    s_char_col = _byte_col_to_char_col(lines[s_idx], col_offset)
    e_char_col = _byte_col_to_char_col(lines[e_idx], end_col_offset)
    start_char = line_starts[s_idx] + s_char_col
    end_char = line_starts[e_idx] + e_char_col
    if end_char < start_char:
        raise ValueError(f"Inverted character span {start_char}..{end_char}")
    return start_char, end_char


def _structural_fingerprint(node: ast.AST) -> str:
    dumped = ast.dump(node, annotate_fields=True, include_attributes=False)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()


def _text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class SourceAnchor:
    """Evaluator-constructed immutable source anchor bound to one parent revision/tree."""

    anchor_id: str
    stable_key: str
    path: str
    parent_ref: str
    parent_content_sha256: str
    symbol: str
    short_name: str
    node_type: str
    scope_kind: str  # "function", "method", or "statement"
    operation_hint: str  # "replace_function", "replace_method", or "replace_statement"
    line_start: int
    line_end: int
    decorator_line_start: int | None
    col_offset: int
    end_col_offset: int
    start_char: int
    end_char: int
    indent: str
    uses_tabs: bool
    newline_style: str
    has_decorators: bool
    decorator_sources: tuple[str, ...]
    signature_line: str
    inline_shared_line: bool
    source_sha256: str
    structural_fingerprint: str
    source_excerpt: str

    def to_model_dict(self, *, include_source: bool = True) -> dict[str, Any]:
        """Serialize compact model-visible anchor metadata without protected internals."""
        payload: dict[str, Any] = {
            "anchor_id": self.anchor_id,
            "path": self.path,
            "symbol": self.symbol,
            "node_type": self.node_type,
            "scope_kind": self.scope_kind,
            "recommended_operation": self.operation_hint,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "parent_ref": self.parent_ref,
            "source_sha256": self.source_sha256,
            "has_decorators": self.has_decorators,
            "inline_shared_line": self.inline_shared_line,
            "signature_line": self.signature_line,
        }
        if include_source:
            payload["source_text"] = self.source_excerpt
        return payload


@dataclass(frozen=True)
class SourceAnchorTable:
    """Immutable anchor index for a specific parent source snapshot."""

    parent_ref: str
    parent_content_sha256: str
    anchors: tuple[SourceAnchor, ...]

    def get(self, anchor_id: str) -> SourceAnchor | None:
        key = anchor_id.strip()
        for item in self.anchors:
            if item.anchor_id == key:
                return item
        return None

    def by_path(self, path: str) -> tuple[SourceAnchor, ...]:
        norm = Path(path).as_posix()
        return tuple(item for item in self.anchors if item.path == norm)

    def symbol_anchors(self) -> tuple[SourceAnchor, ...]:
        return tuple(item for item in self.anchors if item.scope_kind in {"function", "method"})

    def statement_anchors(self, *, symbol_prefix: str | None = None) -> tuple[SourceAnchor, ...]:
        out: list[SourceAnchor] = []
        for item in self.anchors:
            if item.scope_kind != "statement":
                continue
            if symbol_prefix and not item.symbol.startswith(symbol_prefix):
                continue
            out.append(item)
        return tuple(out)

    def to_model_catalog(
        self,
        *,
        include_statements: bool = False,
        include_source: bool = False,
        max_anchors: int = 48,
    ) -> list[dict[str, Any]]:
        selected = [
            a for a in self.anchors if include_statements or a.scope_kind in {"function", "method"}
        ][:max_anchors]
        return [a.to_model_dict(include_source=include_source) for a in selected]


@dataclass
class _DraftAnchor:
    path: str
    symbol: str
    short_name: str
    node_type: str
    scope_kind: str
    operation_hint: str
    line_start: int
    line_end: int
    decorator_line_start: int | None
    col_offset: int
    end_col_offset: int
    start_char: int
    end_char: int
    indent: str
    uses_tabs: bool
    newline_style: str
    has_decorators: bool
    decorator_sources: tuple[str, ...]
    signature_line: str
    source_sha256: str
    structural_fingerprint: str
    source_excerpt: str


class _AnchorAstCollector:
    """Deterministic Python AST collector extracting function, method, and statement anchors."""

    def __init__(self, *, path: str, module_name: str, source_text: str) -> None:
        self.path = path
        self.module_name = module_name
        self.source_text = source_text
        self.newline_style = _detect_newline_style(source_text)
        self.lines, self.line_starts = _compute_line_table(source_text)
        self.seen_symbols: dict[str, int] = {}
        self.drafts: list[_DraftAnchor] = []
        self.line_stmt_counts: dict[int, int] = {}

    def _alloc_symbol(self, raw_sym: str) -> str:
        cnt = self.seen_symbols.get(raw_sym, 0) + 1
        self.seen_symbols[raw_sym] = cnt
        if cnt == 1:
            return raw_sym
        return f"{raw_sym}#dup{cnt}"

    def _extract_span(
        self, node: ast.stmt | ast.expr
    ) -> tuple[int, int, int, int, int, int, str, str]:
        lineno = int(node.lineno)
        end_lineno = int(node.end_lineno) if node.end_lineno is not None else lineno
        col_offset = int(node.col_offset)
        end_col_offset = int(node.end_col_offset) if node.end_col_offset is not None else col_offset
        start_char, end_char = _ast_span_to_chars(
            self.lines,
            self.line_starts,
            lineno=lineno,
            col_offset=col_offset,
            end_lineno=end_lineno,
            end_col_offset=end_col_offset,
        )
        raw_line = self.lines[lineno - 1]
        char_col = _byte_col_to_char_col(raw_line, col_offset)
        indent = raw_line[:char_col]
        snippet = self.source_text[start_char:end_char]
        return lineno, end_lineno, col_offset, end_col_offset, start_char, end_char, indent, snippet

    def collect(self, tree: ast.Module) -> list[_DraftAnchor]:
        self._visit_body(tree.body, parent_q=self.module_name, in_class=False)
        return self.drafts

    def _visit_body(self, stmts: list[ast.stmt], *, parent_q: str, in_class: bool) -> None:
        for stmt in stmts:
            lno = int(getattr(stmt, "lineno", 0))
            if lno > 0:
                self.line_stmt_counts[lno] = self.line_stmt_counts.get(lno, 0) + 1
            if isinstance(stmt, ast.ClassDef):
                cls_sym = self._alloc_symbol(f"{parent_q}.{stmt.name}")
                self._visit_body(stmt.body, parent_q=cls_sym, in_class=True)
                continue
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._record_callable(stmt, parent_q=parent_q, is_method=in_class)
                continue
            self._record_statement(stmt, parent_q=parent_q)

    def _record_callable(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        *,
        parent_q: str,
        is_method: bool,
    ) -> None:
        lineno, end_lineno, col_off, end_col, start_c, end_c, indent, snippet = self._extract_span(
            node
        )
        fn_sym = self._alloc_symbol(f"{parent_q}.{node.name}")
        decs: list[str] = []
        dec_line_start: int | None = None
        if node.decorator_list:
            dec_line_start = min(int(getattr(d, "lineno", lineno)) for d in node.decorator_list)
            for dec in node.decorator_list:
                _, _, _, _, d_s, d_e, _, d_txt = self._extract_span(dec)
                _ = (d_s, d_e)
                decs.append(f"@{d_txt}")

        sig_line = snippet.splitlines()[0] if snippet else ""
        scope_kind = "method" if is_method else "function"
        op_hint = "replace_method" if is_method else "replace_function"
        self.drafts.append(
            _DraftAnchor(
                path=self.path,
                symbol=fn_sym,
                short_name=node.name,
                node_type=type(node).__name__,
                scope_kind=scope_kind,
                operation_hint=op_hint,
                line_start=lineno,
                line_end=end_lineno,
                decorator_line_start=dec_line_start,
                col_offset=col_off,
                end_col_offset=end_col,
                start_char=start_c,
                end_char=end_c,
                indent=indent,
                uses_tabs="\t" in indent or "\t" in snippet,
                newline_style=self.newline_style,
                has_decorators=bool(node.decorator_list),
                decorator_sources=tuple(decs),
                signature_line=sig_line,
                source_sha256=_text_sha256(snippet),
                structural_fingerprint=_structural_fingerprint(node),
                source_excerpt=snippet,
            )
        )
        # Index direct statements inside this callable, plus nested callables
        nested_parent = f"{fn_sym}.<locals>"
        self._visit_callable_statements(node.body, owner_sym=fn_sym, nested_parent=nested_parent)

    def _visit_callable_statements(
        self,
        stmts: list[ast.stmt],
        *,
        owner_sym: str,
        nested_parent: str,
    ) -> None:
        for idx, stmt in enumerate(stmts, start=1):
            lno = int(getattr(stmt, "lineno", 0))
            if lno > 0:
                self.line_stmt_counts[lno] = self.line_stmt_counts.get(lno, 0) + 1
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._record_callable(stmt, parent_q=nested_parent, is_method=False)
                continue
            if isinstance(stmt, ast.ClassDef):
                cls_sym = self._alloc_symbol(f"{nested_parent}.{stmt.name}")
                self._visit_body(stmt.body, parent_q=cls_sym, in_class=True)
                continue
            self._record_statement(stmt, parent_q=owner_sym, stmt_ordinal=idx)
            # Also descend into compound statement bodies so inner statements get anchors
            for child_body in _compound_child_bodies(stmt):
                self._visit_callable_statements(
                    child_body,
                    owner_sym=owner_sym,
                    nested_parent=nested_parent,
                )

    def _record_statement(
        self,
        stmt: ast.stmt,
        *,
        parent_q: str,
        stmt_ordinal: int | None = None,
    ) -> None:
        lineno, end_lineno, col_off, end_col, start_c, end_c, indent, snippet = self._extract_span(
            stmt
        )
        tag = f"stmt_L{lineno}" if stmt_ordinal is None else f"stmt_L{lineno}_{stmt_ordinal}"
        stmt_sym = self._alloc_symbol(f"{parent_q}::{tag}:{type(stmt).__name__}")
        first_line = snippet.splitlines()[0] if snippet else ""
        self.drafts.append(
            _DraftAnchor(
                path=self.path,
                symbol=stmt_sym,
                short_name=type(stmt).__name__,
                node_type=type(stmt).__name__,
                scope_kind="statement",
                operation_hint="replace_statement",
                line_start=lineno,
                line_end=end_lineno,
                decorator_line_start=None,
                col_offset=col_off,
                end_col_offset=end_col,
                start_char=start_c,
                end_char=end_c,
                indent=indent,
                uses_tabs="\t" in indent or "\t" in snippet,
                newline_style=self.newline_style,
                has_decorators=False,
                decorator_sources=(),
                signature_line=first_line[:120],
                source_sha256=_text_sha256(snippet),
                structural_fingerprint=_structural_fingerprint(stmt),
                source_excerpt=snippet,
            )
        )


def _compound_child_bodies(stmt: ast.stmt) -> list[list[ast.stmt]]:
    bodies: list[list[ast.stmt]] = []
    for attr in ("body", "orelse", "finalbody"):
        sub = getattr(stmt, attr, None)
        if isinstance(sub, list) and sub:
            bodies.append(sub)
    if isinstance(stmt, ast.Try) or (hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar)):
        for handler in stmt.handlers:
            if handler.body:
                bodies.append(handler.body)
    return bodies


def _path_to_module_name(rel_path: str) -> str:
    clean = Path(rel_path).as_posix().strip("/")
    if clean.endswith("/__init__.py"):
        clean = clean[: -len("/__init__.py")]
    elif clean == "__init__.py":
        return "__init__"
    elif clean.endswith(".py"):
        clean = clean[:-3]
    return clean.replace("/", ".")


def build_source_anchor_table(
    *,
    files_by_path: Mapping[str, str],
    parent_ref: str,
    allowed_paths: Collection[str] | None = None,
    include_statements: bool = True,
) -> SourceAnchorTable:
    """Build deterministic evaluator-owned AST anchors for an immutable file snapshot."""
    parent_content_sha = compute_files_content_sha256(files_by_path)
    allowed_norm = (
        {Path(p).as_posix() for p in allowed_paths} if allowed_paths is not None else None
    )

    all_drafts: list[tuple[_DraftAnchor, bool]] = []
    for rel_path in sorted(files_by_path):
        norm_path = Path(rel_path).as_posix()
        if not norm_path.endswith(".py"):
            continue
        if allowed_norm is not None and norm_path not in allowed_norm:
            continue
        source_text = files_by_path[rel_path]
        try:
            tree = ast.parse(source_text, filename=norm_path)
        except SyntaxError:
            continue

        collector = _AnchorAstCollector(
            path=norm_path,
            module_name=_path_to_module_name(norm_path),
            source_text=source_text,
        )
        drafts = collector.collect(tree)
        for draft in drafts:
            if not include_statements and draft.scope_kind == "statement":
                continue
            inline_shared = (
                draft.line_start == draft.line_end
                and collector.line_stmt_counts.get(draft.line_start, 0) > 1
            )
            all_drafts.append((draft, inline_shared))

    # Canonical deterministic sort regardless of dictionary ordering
    scope_rank = {"function": 0, "method": 0, "statement": 1}
    all_drafts.sort(
        key=lambda item: (
            item[0].path,
            scope_rank.get(item[0].scope_kind, 2),
            item[0].line_start,
            item[0].col_offset,
            item[0].end_char,
            item[0].symbol,
        )
    )

    anchors: list[SourceAnchor] = []
    for idx, (d, inline_shared) in enumerate(all_drafts, start=1):
        anchor_id = f"anchor-{idx:03d}"
        key_raw = (
            f"{parent_content_sha}|{d.path}|{d.symbol}|{d.node_type}|"
            f"{d.start_char}:{d.end_char}|{d.source_sha256}"
        )
        stable_key = _text_sha256(key_raw)
        anchors.append(
            SourceAnchor(
                anchor_id=anchor_id,
                stable_key=stable_key,
                path=d.path,
                parent_ref=parent_ref,
                parent_content_sha256=parent_content_sha,
                symbol=d.symbol,
                short_name=d.short_name,
                node_type=d.node_type,
                scope_kind=d.scope_kind,
                operation_hint=d.operation_hint,
                line_start=d.line_start,
                line_end=d.line_end,
                decorator_line_start=d.decorator_line_start,
                col_offset=d.col_offset,
                end_col_offset=d.end_col_offset,
                start_char=d.start_char,
                end_char=d.end_char,
                indent=d.indent,
                uses_tabs=d.uses_tabs,
                newline_style=d.newline_style,
                has_decorators=d.has_decorators,
                decorator_sources=d.decorator_sources,
                signature_line=d.signature_line,
                inline_shared_line=inline_shared,
                source_sha256=d.source_sha256,
                structural_fingerprint=d.structural_fingerprint,
                source_excerpt=d.source_excerpt,
            )
        )

    return SourceAnchorTable(
        parent_ref=parent_ref,
        parent_content_sha256=parent_content_sha,
        anchors=tuple(anchors),
    )
