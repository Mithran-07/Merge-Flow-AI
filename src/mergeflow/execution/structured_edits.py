"""Deterministic validation and unified-diff synthesis for structured source edits."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Collection, Mapping, Sequence
from pathlib import Path

from mergeflow.execution.models import (
    ExecutionPolicy,
    PatchValidationResult,
    StructuredEditTransformResult,
    StructuredFileEdit,
)
from mergeflow.execution.patch_validator import (
    compute_sha256,
    validate_candidate_patch,
    verify_applied_workspace,
)
from mergeflow.execution.policy import is_forbidden_path
from mergeflow.repository.workspace import compute_unified_diff


def _find_all_occurrences(haystack: str, needle: str) -> list[int]:
    """Return every byte-exact start offset of ``needle`` in ``haystack``."""
    if not needle:
        return []
    starts: list[int] = []
    pos = 0
    while True:
        idx = haystack.find(needle, pos)
        if idx == -1:
            break
        starts.append(idx)
        pos = idx + 1
    return starts


def apply_structured_edits_to_diff(
    *,
    edits: Sequence[StructuredFileEdit],
    parent_files: Mapping[str, str],
    allowed_paths: Collection[str],
    policy: ExecutionPolicy,
    parent_ref: str,
    expected_parent_ref: str | None = None,
    seen_patch_hashes: Collection[str] = (),
) -> StructuredEditTransformResult:
    """Validate structured edits strictly, materialize changes, and synthesize a Git diff.

    Enforces exact unique substring matching (zero fuzzy/regex matching), rejects
    overlapping/conflicting spans, validates allowlists/syntax in a disposable staging
    tree, synthesizes a deterministic unified diff via ``compute_unified_diff``, and runs
    ``validate_candidate_patch`` over the resulting diff.
    """
    reasons: list[str] = []
    norm_parent = parent_ref.strip()
    if expected_parent_ref and norm_parent != expected_parent_ref.strip():
        reasons.append(
            f"parent_ref_mismatch (got {parent_ref!r}, expected {expected_parent_ref!r})"
        )

    if not edits:
        reasons.append("empty_edits_list")

    max_edits = max(policy.max_changed_files * 8, 16)
    if len(edits) > max_edits:
        reasons.append(f"exceeds_max_structured_edits ({len(edits)} > {max_edits})")

    total_edit_bytes = sum(
        len(e.old_text.encode("utf-8", errors="replace"))
        + len(e.new_text.encode("utf-8", errors="replace"))
        for e in edits
    )
    if total_edit_bytes > policy.max_patch_bytes:
        reasons.append(
            f"structured_edits_exceed_max_bytes ({total_edit_bytes} > {policy.max_patch_bytes})"
        )

    allowed_norm = {Path(p).as_posix() for p in allowed_paths}
    grouped: dict[str, list[tuple[int, StructuredFileEdit]]] = {}

    for idx, edit in enumerate(edits):
        raw_path = edit.path.strip()
        if not raw_path or is_forbidden_path(raw_path):
            reasons.append(f"forbidden_target_path ({raw_path or '<empty>'})")
            continue
        rel = Path(raw_path).as_posix()
        if rel not in allowed_norm:
            reasons.append(f"disallowed_target_path ({rel})")
            continue
        if rel not in parent_files:
            reasons.append(f"missing_parent_file ({rel})")
            continue
        if not edit.old_text:
            reasons.append(f"empty_old_text ({rel})")
            continue
        if edit.old_text == edit.new_text:
            reasons.append(f"no_op_edit ({rel})")
            continue
        src_bytes = len(parent_files[rel].encode("utf-8", errors="replace"))
        if src_bytes > policy.max_patch_bytes * 8:
            reasons.append(f"source_exceeds_max_bytes ({rel}: {src_bytes})")
            continue
        grouped.setdefault(rel, []).append((idx, edit))

    if len(grouped) > policy.max_changed_files:
        reasons.append(f"exceeds_max_changed_files ({len(grouped)} > {policy.max_changed_files})")

    updated_files = dict(parent_files)
    applied_count = 0

    for rel in sorted(grouped):
        original = parent_files[rel]
        spans: list[tuple[int, int, int, str]] = []
        for idx, edit in grouped[rel]:
            hits = _find_all_occurrences(original, edit.old_text)
            if not hits:
                reasons.append(f"missing_source_match:{rel}")
                continue
            if len(hits) > 1:
                reasons.append(f"ambiguous_source_match:{rel}:matches={len(hits)}")
                continue
            start = hits[0]
            end = start + len(edit.old_text)
            spans.append((start, end, idx, edit.new_text))

        spans.sort(key=lambda item: (item[0], item[1], item[2]))
        has_overlap = False
        for pos in range(1, len(spans)):
            prev_end = spans[pos - 1][1]
            curr_start = spans[pos][0]
            if curr_start < prev_end:
                reasons.append(f"overlapping_or_conflicting_edits:{rel}")
                has_overlap = True
                break

        if has_overlap or len(spans) != len(grouped[rel]):
            continue

        pieces: list[str] = []
        cursor = 0
        for start, end, _idx, new_text in spans:
            pieces.append(original[cursor:start])
            pieces.append(new_text)
            cursor = end
            applied_count += 1
        pieces.append(original[cursor:])
        updated_files[rel] = "".join(pieces)

    ordered_paths = tuple(sorted(grouped))
    if reasons:
        return StructuredEditTransformResult(
            valid=False,
            parent_ref=parent_ref,
            edits_applied_count=applied_count,
            modified_paths=ordered_paths,
            unified_diff="",
            patch_hash=compute_sha256(""),
            content_hash=None,
            patch_validation=None,
            rejection_reasons=tuple(dict.fromkeys(reasons)),
        )

    # Materialize immutable parent sources + transformed edits in disposable staging tree
    stage_dir = Path(tempfile.mkdtemp(prefix="mergeflow_edit_stage_"))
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
        return StructuredEditTransformResult(
            valid=False,
            parent_ref=parent_ref,
            edits_applied_count=applied_count,
            modified_paths=ordered_paths,
            unified_diff="",
            patch_hash=compute_sha256(""),
            content_hash=None,
            patch_validation=None,
            rejection_reasons=(f"post_edit_workspace_invalid:{ws_err}",),
        )

    unified_diff = compute_unified_diff(parent_files, updated_files)
    val_res = validate_candidate_patch(
        unified_diff,
        allowed_paths=allowed_paths,
        policy=policy,
        parent_ref=parent_ref,
        expected_parent_ref=expected_parent_ref,
        seen_patch_hashes=seen_patch_hashes,
    )
    enriched_val = PatchValidationResult(
        valid=val_res.valid,
        patch_hash=val_res.patch_hash,
        content_hash=content_hash,
        parent_ref=val_res.parent_ref,
        target_paths=val_res.target_paths,
        changed_files_count=val_res.changed_files_count,
        changed_lines_count=val_res.changed_lines_count,
        patch_bytes=val_res.patch_bytes,
        rejection_reasons=val_res.rejection_reasons,
        is_duplicate_patch=val_res.is_duplicate_patch,
        is_duplicate_content=val_res.is_duplicate_content,
    )
    return StructuredEditTransformResult(
        valid=enriched_val.valid,
        parent_ref=parent_ref,
        edits_applied_count=applied_count,
        modified_paths=modified_paths,
        unified_diff=unified_diff,
        patch_hash=enriched_val.patch_hash,
        content_hash=content_hash,
        patch_validation=enriched_val,
        rejection_reasons=enriched_val.rejection_reasons,
    )
