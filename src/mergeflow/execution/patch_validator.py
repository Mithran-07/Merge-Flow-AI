"""Strict candidate patch validation and post-application workspace verification."""

from __future__ import annotations

import ast
import hashlib
import json
import re
from collections.abc import Collection, Mapping
from pathlib import Path

from mergeflow.errors import PatchValidationError
from mergeflow.execution.models import ExecutionPolicy, PatchValidationResult
from mergeflow.execution.policy import is_forbidden_path
from mergeflow.repository.workspace import extract_patch_target_paths


def compute_sha256(text: str) -> str:
    """Return canonical UTF-8 SHA-256 hex digest."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_tree_content_hash(files_by_path: Mapping[str, str]) -> str:
    """Compute a deterministic hash over relative paths and source text contents."""
    ordered = [[path, files_by_path[path]] for path in sorted(files_by_path)]
    encoded = json.dumps(ordered, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _find_dev_null_file_headers(patch_diff: str) -> list[str]:
    """Return unsupported file header directives targeting /dev/null outside hunk bodies."""
    found: list[str] = []
    old_rem = 0
    new_rem = 0
    for line in patch_diff.splitlines():
        if line.startswith("diff --git "):
            old_rem = 0
            new_rem = 0
            continue
        if old_rem > 0 or new_rem > 0:
            if line.startswith("\\"):
                continue
            if line.startswith("-"):
                old_rem = max(0, old_rem - 1)
                continue
            if line.startswith("+"):
                new_rem = max(0, new_rem - 1)
                continue
            if line.startswith(" "):
                old_rem = max(0, old_rem - 1)
                new_rem = max(0, new_rem - 1)
                continue
            # Unexpected non-hunk line ends hunk tracking cleanly
            old_rem = 0
            new_rem = 0

        m = _HUNK_HEADER_RE.match(line)
        if m:
            old_rem = int(m.group(2)) if m.group(2) is not None else 1
            new_rem = int(m.group(4)) if m.group(4) is not None else 1
            continue

        if line.startswith(("--- ", "+++ ")):
            header_target = line[4:].split("\t", 1)[0].strip()
            if header_target == "/dev/null":
                found.append(f"{line[:3]} /dev/null")
    return found


def _count_diff_changed_lines(patch_diff: str) -> int:
    changed = 0
    for line in patch_diff.splitlines():
        if line.startswith(("--- ", "+++ ", "@@ ", "diff --git ", "index ")):
            continue
        if line.startswith(("+", "-")):
            changed += 1
    return changed


def validate_candidate_patch(
    patch_diff: str,
    *,
    allowed_paths: Collection[str],
    policy: ExecutionPolicy,
    parent_ref: str,
    expected_parent_ref: str | None = None,
    seen_patch_hashes: Collection[str] = (),
) -> PatchValidationResult:
    """Validate candidate unified diff structure, bounds, paths, and parent identity."""
    reasons: list[str] = []
    patch_bytes = len(patch_diff.encode("utf-8", errors="replace"))
    patch_hash = compute_sha256(patch_diff)

    if not patch_diff.strip():
        reasons.append("empty_patch_diff")
    if patch_bytes > policy.max_patch_bytes:
        reasons.append(f"patch_exceeds_max_bytes ({patch_bytes} > {policy.max_patch_bytes})")
    if expected_parent_ref and parent_ref.strip() != expected_parent_ref.strip():
        reasons.append(
            f"parent_ref_mismatch (got {parent_ref!r}, expected {expected_parent_ref!r})"
        )

    banned_tokens = (
        "GIT binary patch",
        "Binary files ",
        "new file mode ",
        "deleted file mode ",
        "old mode ",
        "new mode ",
        "symlink ",
    )
    for tok in banned_tokens:
        if tok in patch_diff:
            reasons.append(f"unsupported_patch_directive ({tok.strip()})")
    for dev_null_hdr in _find_dev_null_file_headers(patch_diff):
        reasons.append(f"unsupported_patch_directive ({dev_null_hdr})")

    if "@@ " not in patch_diff:
        reasons.append("missing_unified_diff_hunk_header")
    if "--- " not in patch_diff or "+++ " not in patch_diff:
        reasons.append("missing_unified_diff_file_headers")

    targets: tuple[str, ...] = ()
    try:
        targets = extract_patch_target_paths(patch_diff)
    except PatchValidationError as exc:
        reasons.append(f"invalid_patch_paths: {exc}")

    allowed_norm = {Path(p).as_posix() for p in allowed_paths}
    for rel in targets:
        rel_norm = Path(rel).as_posix()
        if is_forbidden_path(rel_norm):
            reasons.append(f"forbidden_target_path ({rel_norm})")
        elif rel_norm not in allowed_norm:
            reasons.append(f"disallowed_target_path ({rel_norm})")

    if len(targets) > policy.max_changed_files:
        reasons.append(f"exceeds_max_changed_files ({len(targets)} > {policy.max_changed_files})")

    changed_lines = _count_diff_changed_lines(patch_diff)
    if changed_lines == 0:
        reasons.append("no_effective_line_changes")
    elif changed_lines > policy.max_changed_lines:
        reasons.append(f"exceeds_max_changed_lines ({changed_lines} > {policy.max_changed_lines})")

    is_dup_patch = patch_hash in set(seen_patch_hashes)
    return PatchValidationResult(
        valid=len(reasons) == 0,
        patch_hash=patch_hash,
        content_hash=None,
        parent_ref=parent_ref,
        target_paths=targets,
        changed_files_count=len(targets),
        changed_lines_count=changed_lines,
        patch_bytes=patch_bytes,
        rejection_reasons=tuple(dict.fromkeys(reasons)),
        is_duplicate_patch=is_dup_patch,
        is_duplicate_content=False,
    )


def verify_applied_workspace(
    *,
    base_files: Mapping[str, str],
    workspace_dir: Path,
    allowed_paths: Collection[str],
) -> tuple[bool, str, str, tuple[str, ...]]:
    """Inspect applied files inside ``workspace_dir`` for authorization and valid Python syntax."""
    allowed_norm = {Path(p).as_posix() for p in allowed_paths}
    observed_files: dict[str, str] = {}
    modified_paths: list[str] = []
    root = workspace_dir.resolve()

    for path in sorted(root.rglob("*")):
        if path.is_dir():
            if path.name in {".git", "__pycache__"}:
                return False, "", f"forbidden directory present in workspace: {path.name}", ()
            continue
        if path.is_symlink():
            return False, "", f"symbolic link prohibited in candidate workspace: {path.name}", ()
        rel = path.relative_to(root).as_posix()
        if is_forbidden_path(rel):
            return False, "", f"forbidden file present in workspace: {rel}", ()
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            return False, "", f"non-utf8 file in workspace ({rel}): {exc}", ()
        observed_files[rel] = text

    all_keys = sorted(set(base_files) | set(observed_files))
    for rel in all_keys:
        before = base_files.get(rel)
        after = observed_files.get(rel)
        if before == after:
            continue
        if rel not in allowed_norm:
            return False, "", f"workspace modification outside allowlist: {rel}", ()
        if after is None:
            return False, "", f"authorized production file was deleted: {rel}", ()
        if rel.endswith(".py"):
            try:
                ast.parse(after, filename=rel)
            except SyntaxError as exc:
                return (
                    False,
                    "",
                    f"python syntax error in {rel}:{exc.lineno}: {exc.msg}",
                    (),
                )
        modified_paths.append(rel)

    if not modified_paths:
        return False, "", "patch resulted in zero net changes to authorized files", ()

    content_hash = compute_tree_content_hash(observed_files)
    return True, content_hash, "", tuple(modified_paths)
