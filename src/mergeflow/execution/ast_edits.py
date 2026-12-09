"""Deterministic AST-guided anchored source editing and Git unified diff synthesis."""

from __future__ import annotations

import ast
import hashlib
import shutil
import tempfile
import textwrap
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from mergeflow.execution.models import (
    AstEditOperation,
    AstEditTransformResult,
    AstGuidedEdit,
    ExecutionPolicy,
    PatchValidationResult,
)
from mergeflow.execution.patch_validator import (
    compute_sha256,
    validate_candidate_patch,
    verify_applied_workspace,
)
from mergeflow.execution.policy import is_forbidden_path
from mergeflow.execution.source_anchors import (
    SourceAnchor,
    SourceAnchorTable,
    _compute_line_table,
    compute_files_content_sha256,
)
from mergeflow.repository.workspace import compute_unified_diff


@dataclass(frozen=True)
class _PreparedFileMutation:
    sort_start: int
    sort_end: int
    replace_start: int
    replace_end: int
    inserted_text: str
    anchor: SourceAnchor
    is_insertion: bool


def _normalize_replacement_lines(raw_source: str) -> list[str]:
    unix = raw_source.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = unix.split("\n")
    while raw_lines and not raw_lines[0].strip():
        raw_lines.pop(0)
    while raw_lines and not raw_lines[-1].strip():
        raw_lines.pop()
    if not raw_lines:
        return []
    dedented = textwrap.dedent("\n".join(raw_lines))
    return dedented.split("\n")


def _render_for_replace(lines: list[str], *, indent: str, newline: str) -> str:
    adjusted = list(lines)
    if indent and len(adjusted) > 1 and not adjusted[0].startswith((" ", "\t")):
        body_indents = [len(ln) - len(ln.lstrip(" ")) for ln in adjusted[1:] if ln.strip()]
        if min(body_indents, default=0) >= len(indent) + 4 and all(
            ln.startswith(indent) or not ln.strip() for ln in adjusted[1:]
        ):
            adjusted[1:] = [ln[len(indent) :] if ln.strip() else "" for ln in adjusted[1:]]
    rendered: list[str] = []
    for idx, ln in enumerate(adjusted):
        if idx == 0:
            rendered.append(ln)
        elif not ln.strip():
            rendered.append("")
        else:
            rendered.append(f"{indent}{ln}")
    return newline.join(rendered)


def _render_for_insert(lines: list[str], *, indent: str, newline: str) -> str:
    rendered: list[str] = []
    for ln in lines:
        if not ln.strip():
            rendered.append("")
        else:
            rendered.append(f"{indent}{ln}")
    return newline.join(rendered)


def _validate_edit_semantics(
    *,
    edit: AstGuidedEdit,
    anchor: SourceAnchor,
    dedented_lines: list[str],
) -> str | None:
    if not dedented_lines:
        return f"empty_replacement_source:{anchor.anchor_id}"
    dedented_text = "\n".join(dedented_lines)
    if (
        "\n" not in dedented_text
        and anchor.inline_shared_line
        and edit.operation != (AstEditOperation.REPLACE_STATEMENT)
    ):
        return f"ambiguous_inline_statement_span:{anchor.anchor_id}"
    if anchor.inline_shared_line and edit.operation in {
        AstEditOperation.INSERT_BEFORE_STATEMENT,
        AstEditOperation.INSERT_AFTER_STATEMENT,
    }:
        return f"ambiguous_inline_statement_span:{anchor.anchor_id}"
    if anchor.inline_shared_line and "\n" in dedented_text:
        return f"multiline_replacement_on_inline_shared_line:{anchor.anchor_id}"

    try:
        parsed = ast.parse(dedented_text, filename=anchor.path)
    except SyntaxError as exc:
        return f"invalid_replacement_syntax:{anchor.anchor_id}:line {exc.lineno}: {exc.msg}"

    if not parsed.body:
        return f"empty_replacement_ast:{anchor.anchor_id}"

    if edit.operation == AstEditOperation.REPLACE_FUNCTION:
        if anchor.scope_kind != "function":
            return (
                f"operation_anchor_scope_mismatch:{anchor.anchor_id}:"
                f"replace_function_requires_function_not_{anchor.scope_kind}"
            )
    elif edit.operation == AstEditOperation.REPLACE_METHOD:
        if anchor.scope_kind != "method":
            return (
                f"operation_anchor_scope_mismatch:{anchor.anchor_id}:"
                f"replace_method_requires_method_not_{anchor.scope_kind}"
            )
    elif (
        edit.operation
        in {
            AstEditOperation.REPLACE_STATEMENT,
            AstEditOperation.INSERT_BEFORE_STATEMENT,
            AstEditOperation.INSERT_AFTER_STATEMENT,
        }
        and anchor.scope_kind != "statement"
    ):
        return (
            f"operation_anchor_scope_mismatch:{anchor.anchor_id}:"
            f"{edit.operation.value}_requires_statement_not_{anchor.scope_kind}"
        )

    if edit.operation in {
        AstEditOperation.REPLACE_FUNCTION,
        AstEditOperation.REPLACE_METHOD,
    }:
        if len(parsed.body) != 1 or not isinstance(
            parsed.body[0], (ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            return f"replacement_must_be_single_callable_def:{anchor.anchor_id}"
        fn_node = parsed.body[0]
        if fn_node.name != anchor.short_name:
            return (
                f"protected_symbol_name_changed:{anchor.anchor_id}:"
                f"expected_{anchor.short_name}_got_{fn_node.name}"
            )
        if fn_node.decorator_list and anchor.has_decorators:
            return f"decorators_preserved_outside_anchor:{anchor.anchor_id}"
    return None


def _build_mutation(
    *,
    edit: AstGuidedEdit,
    anchor: SourceAnchor,
    file_text: str,
) -> tuple[_PreparedFileMutation | None, str | None]:
    lines = _normalize_replacement_lines(edit.replacement_source)
    sem_err = _validate_edit_semantics(edit=edit, anchor=anchor, dedented_lines=lines)
    if sem_err is not None:
        return None, sem_err

    if edit.operation in {
        AstEditOperation.REPLACE_FUNCTION,
        AstEditOperation.REPLACE_METHOD,
        AstEditOperation.REPLACE_STATEMENT,
    }:
        rendered = _render_for_replace(lines, indent=anchor.indent, newline=anchor.newline_style)
        return (
            _PreparedFileMutation(
                sort_start=anchor.start_char,
                sort_end=anchor.end_char,
                replace_start=anchor.start_char,
                replace_end=anchor.end_char,
                inserted_text=rendered,
                anchor=anchor,
                is_insertion=False,
            ),
            None,
        )

    raw_lines, line_starts = _compute_line_table(file_text)
    block = _render_for_insert(lines, indent=anchor.indent, newline=anchor.newline_style)
    if edit.operation == AstEditOperation.INSERT_BEFORE_STATEMENT:
        ins_pos = line_starts[anchor.line_start - 1]
        return (
            _PreparedFileMutation(
                sort_start=ins_pos,
                sort_end=ins_pos,
                replace_start=ins_pos,
                replace_end=ins_pos,
                inserted_text=block + anchor.newline_style,
                anchor=anchor,
                is_insertion=True,
            ),
            None,
        )

    # INSERT_AFTER_STATEMENT: place after entire line_end so inline trailing comments survive.
    end_idx = anchor.line_end - 1
    target_line = raw_lines[end_idx]
    ins_pos = line_starts[end_idx] + len(target_line)
    has_trailing_nl = target_line.endswith(("\n", "\r"))
    inserted = (
        f"{block}{anchor.newline_style}" if has_trailing_nl else f"{anchor.newline_style}{block}"
    )
    return (
        _PreparedFileMutation(
            sort_start=ins_pos,
            sort_end=ins_pos,
            replace_start=ins_pos,
            replace_end=ins_pos,
            inserted_text=inserted,
            anchor=anchor,
            is_insertion=True,
        ),
        None,
    )


def apply_ast_guided_edits(
    *,
    edits: Sequence[AstGuidedEdit],
    anchor_table: SourceAnchorTable,
    parent_files: Mapping[str, str],
    allowed_paths: Collection[str],
    policy: ExecutionPolicy,
    parent_ref: str,
    expected_parent_ref: str | None = None,
    seen_patch_hashes: Collection[str] = (),
    base_xy_files: Mapping[str, str] | None = None,
    base_xy_ref: str | None = None,
) -> AstEditTransformResult:
    """Validate immutable AST anchors, apply localized source edits, and synthesize Git diffs."""
    reasons: list[str] = []
    actual_parent_content_sha = compute_files_content_sha256(parent_files)
    norm_parent = parent_ref.strip()

    if expected_parent_ref and norm_parent != expected_parent_ref.strip():
        reasons.append(
            f"parent_ref_mismatch (got {parent_ref!r}, expected {expected_parent_ref!r})"
        )
    if anchor_table.parent_content_sha256 != actual_parent_content_sha:
        reasons.append(
            "stale_anchor_table_parent_content_mismatch "
            f"(anchor_table={anchor_table.parent_content_sha256[:12]}, "
            f"actual={actual_parent_content_sha[:12]})"
        )
    if anchor_table.parent_ref.strip() and norm_parent != anchor_table.parent_ref.strip():
        reasons.append(
            f"anchor_table_parent_ref_mismatch (got {norm_parent!r}, "
            f"expected {anchor_table.parent_ref!r})"
        )

    if not edits:
        reasons.append("empty_ast_edits_list")

    max_edits = max(policy.max_changed_files * 8, 16)
    if len(edits) > max_edits:
        reasons.append(f"exceeds_max_ast_edits ({len(edits)} > {max_edits})")

    total_bytes = sum(len(e.replacement_source.encode("utf-8", errors="replace")) for e in edits)
    if total_bytes > policy.max_patch_bytes:
        reasons.append(f"ast_edits_exceed_max_bytes ({total_bytes} > {policy.max_patch_bytes})")

    allowed_norm = {Path(p).as_posix() for p in allowed_paths}
    grouped: dict[str, list[_PreparedFileMutation]] = {}
    seen_anchors: set[str] = set()
    changed_anchor_ids: list[str] = []
    changed_symbols: list[str] = []

    for edit in edits:
        aid = edit.anchor_id.strip()
        anchor = anchor_table.get(aid)
        if anchor is None:
            reasons.append(f"unknown_source_anchor:{aid or '<empty>'}")
            continue
        if aid in seen_anchors:
            reasons.append(f"duplicate_anchor_id:{aid}")
            continue
        seen_anchors.add(aid)

        if is_forbidden_path(anchor.path):
            reasons.append(f"forbidden_target_path ({anchor.path})")
            continue
        if anchor.path not in allowed_norm:
            reasons.append(f"disallowed_target_path ({anchor.path})")
            continue
        if anchor.path not in parent_files:
            reasons.append(f"missing_parent_file ({anchor.path})")
            continue

        file_text = parent_files[anchor.path]
        if anchor.end_char > len(file_text):
            reasons.append(f"stale_anchor_out_of_bounds:{aid}")
            continue
        live_slice = file_text[anchor.start_char : anchor.end_char]
        live_sha = hashlib.sha256(live_slice.encode("utf-8")).hexdigest()
        if live_sha != anchor.source_sha256:
            reasons.append(f"stale_anchor_source_sha256_mismatch:{aid}")
            continue
        exp_sha = (edit.expected_source_sha256 or "").strip()
        if exp_sha:
            sha_ok = exp_sha == anchor.source_sha256 or (
                len(exp_sha) >= 12 and anchor.source_sha256.startswith(exp_sha)
            )
            if not sha_ok:
                reasons.append(f"expected_source_sha256_mismatch:{aid}")
                continue

        mut, mut_err = _build_mutation(edit=edit, anchor=anchor, file_text=file_text)
        if mut_err is not None or mut is None:
            reasons.append(mut_err or f"invalid_ast_edit:{aid}")
            continue
        grouped.setdefault(anchor.path, []).append(mut)
        changed_anchor_ids.append(anchor.anchor_id)
        changed_symbols.append(anchor.symbol)

    if len(grouped) > policy.max_changed_files:
        reasons.append(f"exceeds_max_changed_files ({len(grouped)} > {policy.max_changed_files})")

    updated_files = dict(parent_files)
    applied_count = 0

    for rel_path in sorted(grouped):
        muts = sorted(
            grouped[rel_path],
            key=lambda m: (m.sort_start, m.sort_end, 1 if m.is_insertion else 0),
        )
        conflict = False
        for i in range(1, len(muts)):
            prev = muts[i - 1]
            curr = muts[i]
            # Check raw AST anchor span overlap first (catches parent method + child stmt edits)
            if (
                curr.anchor.start_char < prev.anchor.end_char
                and prev.anchor.start_char < curr.anchor.end_char
            ):
                reasons.append(f"overlapping_or_conflicting_anchors:{rel_path}")
                conflict = True
                break
            if prev.is_insertion and curr.is_insertion and prev.sort_start == curr.sort_start:
                reasons.append(f"ambiguous_same_point_insertions:{rel_path}")
                conflict = True
                break
            if curr.sort_start < prev.sort_end:
                reasons.append(f"overlapping_or_conflicting_anchors:{rel_path}")
                conflict = True
                break
        if conflict:
            continue

        new_text = parent_files[rel_path]
        for mut in reversed(muts):
            new_text = (
                new_text[: mut.replace_start] + mut.inserted_text + new_text[mut.replace_end :]
            )
            applied_count += 1
        if new_text == parent_files[rel_path]:
            reasons.append(f"no_op_ast_edit:{rel_path}")
            continue
        updated_files[rel_path] = new_text

    ordered_paths = tuple(sorted(grouped))
    if reasons:
        return AstEditTransformResult(
            valid=False,
            parent_ref=parent_ref,
            parent_content_sha256=actual_parent_content_sha,
            edits_applied_count=applied_count,
            modified_paths=ordered_paths,
            changed_anchor_ids=tuple(changed_anchor_ids),
            changed_symbols=tuple(dict.fromkeys(changed_symbols)),
            unified_diff="",
            patch_hash=compute_sha256(""),
            cumulative_diff_from_xy="",
            cumulative_patch_hash_from_xy=compute_sha256(""),
            content_hash=None,
            patch_validation=None,
            rejection_reasons=tuple(dict.fromkeys(reasons)),
        )

    stage_dir = Path(tempfile.mkdtemp(prefix="mergeflow_ast_stage_"))
    try:
        for rel_path, content in updated_files.items():
            dest = stage_dir / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
        valid_ws, content_hash, ws_err, modified_paths = verify_applied_workspace(
            base_files=parent_files,
            workspace_dir=stage_dir,
            allowed_paths=allowed_paths,
        )
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    if not valid_ws:
        return AstEditTransformResult(
            valid=False,
            parent_ref=parent_ref,
            parent_content_sha256=actual_parent_content_sha,
            edits_applied_count=applied_count,
            modified_paths=ordered_paths,
            changed_anchor_ids=tuple(changed_anchor_ids),
            changed_symbols=tuple(dict.fromkeys(changed_symbols)),
            unified_diff="",
            patch_hash=compute_sha256(""),
            cumulative_diff_from_xy="",
            cumulative_patch_hash_from_xy=compute_sha256(""),
            content_hash=None,
            patch_validation=None,
            rejection_reasons=(f"post_edit_workspace_invalid:{ws_err}",),
        )

    unified_diff = compute_unified_diff(parent_files, updated_files)
    xy_root_files = base_xy_files if base_xy_files is not None else parent_files
    xy_root_ref = base_xy_ref if base_xy_ref is not None else parent_ref
    cumulative_diff = (
        unified_diff
        if base_xy_files is None
        else compute_unified_diff(xy_root_files, updated_files)
    )
    cumulative_hash = compute_sha256(cumulative_diff)

    val_res = validate_candidate_patch(
        cumulative_diff,
        allowed_paths=allowed_paths,
        policy=policy,
        parent_ref=xy_root_ref,
        expected_parent_ref=xy_root_ref,
        seen_patch_hashes=seen_patch_hashes,
    )
    # Also validate incremental patch hash against seen hashes if refining a candidate
    inc_patch_hash = compute_sha256(unified_diff)
    seen_set = set(seen_patch_hashes)
    is_dup_patch = val_res.is_duplicate_patch or (inc_patch_hash in seen_set)
    enriched_val = PatchValidationResult(
        valid=val_res.valid,
        patch_hash=cumulative_hash,
        content_hash=content_hash,
        parent_ref=norm_parent,
        target_paths=val_res.target_paths,
        changed_files_count=val_res.changed_files_count,
        changed_lines_count=val_res.changed_lines_count,
        patch_bytes=val_res.patch_bytes,
        rejection_reasons=val_res.rejection_reasons,
        is_duplicate_patch=is_dup_patch,
        is_duplicate_content=val_res.is_duplicate_content,
    )
    return AstEditTransformResult(
        valid=enriched_val.valid,
        parent_ref=norm_parent,
        parent_content_sha256=actual_parent_content_sha,
        edits_applied_count=applied_count,
        modified_paths=modified_paths,
        changed_anchor_ids=tuple(changed_anchor_ids),
        changed_symbols=tuple(dict.fromkeys(changed_symbols)),
        unified_diff=unified_diff,
        patch_hash=inc_patch_hash,
        cumulative_diff_from_xy=cumulative_diff,
        cumulative_patch_hash_from_xy=cumulative_hash,
        content_hash=content_hash,
        patch_validation=enriched_val,
        rejection_reasons=enriched_val.rejection_reasons,
        updated_files=updated_files if enriched_val.valid else {},
    )
