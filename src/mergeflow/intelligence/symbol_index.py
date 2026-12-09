"""Qualified symbol indexing and Git hunk to AST changed-symbol localization."""

from __future__ import annotations

import difflib
from dataclasses import dataclass

from mergeflow.intelligence.ast_analyzer import ParsedModuleFacts
from mergeflow.intelligence.models import (
    BranchDiffSummary,
    BranchSide,
    DiffHunk,
    EvidenceReference,
    FileChange,
    FileChangeType,
    ResolutionStatus,
    SymbolChange,
    SymbolChangeKind,
    SymbolDefinition,
    SymbolKind,
)


@dataclass(frozen=True)
class RevisionSymbolIndex:
    """Indexed symbols for all parsed Python files in one immutable Git revision."""

    revision_sha: str
    branch: BranchSide
    modules_by_path: dict[str, ParsedModuleFacts]
    symbols_by_qname: dict[str, SymbolDefinition]
    symbols_by_path: dict[str, tuple[SymbolDefinition, ...]]


def build_revision_symbol_index(
    *,
    revision_sha: str,
    branch: BranchSide,
    parsed_modules: list[ParsedModuleFacts],
) -> RevisionSymbolIndex:
    """Build deterministic symbol tables keyed by qualified name and repo path."""
    modules_by_path: dict[str, ParsedModuleFacts] = {}
    symbols_by_qname: dict[str, SymbolDefinition] = {}
    symbols_by_path: dict[str, tuple[SymbolDefinition, ...]] = {}

    for mod in sorted(parsed_modules, key=lambda item: item.path):
        modules_by_path[mod.path] = mod
        symbols_by_path[mod.path] = mod.symbols
        for sym in mod.symbols:
            symbols_by_qname[sym.identity.qualified_name] = sym

    return RevisionSymbolIndex(
        revision_sha=revision_sha,
        branch=branch,
        modules_by_path=modules_by_path,
        symbols_by_qname=symbols_by_qname,
        symbols_by_path=symbols_by_path,
    )


def _hunk_overlaps_old(hunk: DiffHunk, sym: SymbolDefinition) -> bool:
    s_start, s_end = sym.location.start_line, sym.location.end_line
    if hunk.old_count <= 0:
        return s_start <= hunk.old_start <= s_end
    h_start = hunk.old_start
    h_end = hunk.old_end
    return not (h_end < s_start or h_start > s_end)


def _hunk_overlaps_new(hunk: DiffHunk, sym: SymbolDefinition) -> bool:
    s_start, s_end = sym.location.start_line, sym.location.end_line
    if hunk.new_count <= 0:
        return s_start <= hunk.new_start <= s_end
    h_start = hunk.new_start
    h_end = hunk.new_end
    return not (h_end < s_start or h_start > s_end)


def _non_module_symbols(
    index: RevisionSymbolIndex,
    path: str | None,
) -> list[SymbolDefinition]:
    if path is None:
        return []
    return [s for s in index.symbols_by_path.get(path, ()) if s.identity.kind != SymbolKind.MODULE]


def _module_symbol(index: RevisionSymbolIndex, path: str | None) -> SymbolDefinition | None:
    if path is None:
        return None
    for s in index.symbols_by_path.get(path, ()):
        if s.identity.kind == SymbolKind.MODULE:
            return s
    return None


def _is_leaf_changed(
    sym: SymbolDefinition,
    all_symbols: list[SymbolDefinition],
    hunks: tuple[DiffHunk, ...],
    *,
    use_new: bool,
) -> bool:
    """Return True if ``sym`` overlaps a hunk outside any stricter nested child symbol."""
    overlaps = _hunk_overlaps_new if use_new else _hunk_overlaps_old
    if not any(overlaps(h, sym) for h in hunks):
        return False
    children = [
        other
        for other in all_symbols
        if other.identity.qualified_name != sym.identity.qualified_name
        and other.identity.parent_qualified_name == sym.identity.qualified_name
    ]
    if not children:
        return True
    # Check whether every overlapping hunk falls completely inside child symbols
    for hunk in hunks:
        if not overlaps(hunk, sym):
            continue
        h_lo = hunk.new_start if use_new else hunk.old_start
        h_hi = hunk.new_end if use_new else hunk.old_end
        covered_by_child = any(
            child.location.start_line <= h_lo and h_hi <= child.location.end_line
            for child in children
        )
        if not covered_by_child:
            return True
    return False


def localize_symbol_changes(
    *,
    branch: BranchSide,
    diff_summary: BranchDiffSummary,
    base_index: RevisionSymbolIndex,
    branch_index: RevisionSymbolIndex,
) -> tuple[SymbolChange, ...]:
    """Localize changed, added, removed, formatting-only, and renamed Python symbols."""
    changes: list[SymbolChange] = []

    for fc in diff_summary.file_changes:
        if fc.is_binary:
            continue
        new_p = fc.new_path
        old_p = fc.old_path
        if not ((new_p and new_p.endswith(".py")) or (old_p and old_p.endswith(".py"))):
            continue

        changes.extend(
            _localize_file_symbols(
                branch=branch,
                file_change=fc,
                base_index=base_index,
                branch_index=branch_index,
            )
        )

    changes.sort(key=lambda c: (c.path, c.qualified_name, c.change_kind.value))
    return tuple(changes)


def _localize_file_symbols(
    *,
    branch: BranchSide,
    file_change: FileChange,
    base_index: RevisionSymbolIndex,
    branch_index: RevisionSymbolIndex,
) -> list[SymbolChange]:
    out: list[SymbolChange] = []
    old_p = file_change.old_path
    new_p = file_change.new_path
    base_sha = file_change.base_sha
    rev_sha = file_change.revision_sha
    hunks = file_change.hunks

    old_mod_facts = base_index.modules_by_path.get(old_p) if old_p else None
    new_mod_facts = branch_index.modules_by_path.get(new_p) if new_p else None

    if (old_p and old_mod_facts and not old_mod_facts.parse_succeeded) or (
        new_p and new_mod_facts and not new_mod_facts.parse_succeeded
    ):
        target_p = new_p or old_p or ""
        out.append(
            SymbolChange(
                branch=branch,
                base_sha=base_sha,
                revision_sha=rev_sha,
                qualified_name=f"{target_p}:parse_incomplete",
                kind=SymbolKind.MODULE,
                change_kind=SymbolChangeKind.MODIFIED,
                path=target_p,
                old_path=old_p,
                old_location=None,
                new_location=None,
                textual_changed=True,
                structural_changed=True,
                evidence=(
                    EvidenceReference(
                        revision_sha=rev_sha,
                        branch=branch,
                        path=target_p,
                        location=None,
                        extraction_method="git_diff_fallback_parse_failed",
                        summary="Python AST parse failed; symbol localization is unresolved.",
                        resolution_status=ResolutionStatus.UNRESOLVED,
                        uncertainty="Cannot localize inner symbols due to syntax/decode error.",
                    ),
                ),
                resolution_status=ResolutionStatus.UNRESOLVED,
                uncertainty="AST parsing failed on base or branch file.",
            )
        )
        return out

    old_syms = _non_module_symbols(base_index, old_p)
    new_syms = _non_module_symbols(branch_index, new_p)

    # Whole-file additions or deletions
    if file_change.change_type == FileChangeType.ADDED and new_p:
        for sym in new_syms:
            out.append(
                SymbolChange(
                    branch=branch,
                    base_sha=base_sha,
                    revision_sha=rev_sha,
                    qualified_name=sym.identity.qualified_name,
                    kind=sym.identity.kind,
                    change_kind=SymbolChangeKind.ADDED,
                    path=new_p,
                    old_path=None,
                    old_location=None,
                    new_location=sym.location,
                    textual_changed=True,
                    structural_changed=True,
                    evidence=(
                        EvidenceReference(
                            revision_sha=rev_sha,
                            branch=branch,
                            path=new_p,
                            location=sym.location,
                            extraction_method="git_added_file_ast",
                            summary=f"Added symbol {sym.identity.qualified_name}",
                            resolution_status=ResolutionStatus.RESOLVED,
                        ),
                    ),
                )
            )
        return out

    if file_change.change_type == FileChangeType.DELETED and old_p:
        for sym in old_syms:
            out.append(
                SymbolChange(
                    branch=branch,
                    base_sha=base_sha,
                    revision_sha=rev_sha,
                    qualified_name=sym.identity.qualified_name,
                    kind=sym.identity.kind,
                    change_kind=SymbolChangeKind.REMOVED,
                    path=old_p,
                    old_path=old_p,
                    old_location=sym.location,
                    new_location=None,
                    textual_changed=True,
                    structural_changed=True,
                    evidence=(
                        EvidenceReference(
                            revision_sha=base_sha,
                            branch=branch,
                            path=old_p,
                            location=sym.location,
                            extraction_method="git_deleted_file_ast",
                            summary=f"Removed symbol {sym.identity.qualified_name}",
                            resolution_status=ResolutionStatus.RESOLVED,
                        ),
                    ),
                )
            )
        return out

    # Match old and new symbols by relative suffix within module (supports file renames!)
    def _local_key(sym: SymbolDefinition) -> str:
        prefix = sym.identity.module_name + "."
        q = sym.identity.qualified_name
        return q[len(prefix) :] if q.startswith(prefix) else q

    old_by_local = {_local_key(s): s for s in old_syms}
    new_by_local = {_local_key(s): s for s in new_syms}

    unmatched_old: list[SymbolDefinition] = []
    unmatched_new: list[SymbolDefinition] = []

    for lkey in sorted(set(old_by_local) | set(new_by_local)):
        o_sym = old_by_local.get(lkey)
        n_sym = new_by_local.get(lkey)
        if o_sym is not None and n_sym is not None:
            o_hit = _is_leaf_changed(o_sym, old_syms, hunks, use_new=False)
            n_hit = _is_leaf_changed(n_sym, new_syms, hunks, use_new=True)
            has_children = any(
                s.identity.parent_qualified_name == n_sym.identity.qualified_name for s in new_syms
            ) or any(
                s.identity.parent_qualified_name == o_sym.identity.qualified_name for s in old_syms
            )
            struct_diff = o_sym.ast_fingerprint != n_sym.ast_fingerprint
            if has_children:
                if not o_hit and not n_hit and o_sym.decorators == n_sym.decorators:
                    continue
            elif not o_hit and not n_hit and not struct_diff:
                continue
            ckind = SymbolChangeKind.MODIFIED if struct_diff else SymbolChangeKind.FORMATTING_ONLY
            note = (
                ""
                if struct_diff
                else "AST structure fingerprint unchanged; behavioral equivalence is not proven."
            )
            out.append(
                SymbolChange(
                    branch=branch,
                    base_sha=base_sha,
                    revision_sha=rev_sha,
                    qualified_name=n_sym.identity.qualified_name,
                    kind=n_sym.identity.kind,
                    change_kind=ckind,
                    path=n_sym.path,
                    old_path=o_sym.path,
                    old_location=o_sym.location,
                    new_location=n_sym.location,
                    textual_changed=o_hit or n_hit,
                    structural_changed=struct_diff,
                    renamed_from=(
                        o_sym.identity.qualified_name
                        if file_change.change_type == FileChangeType.RENAMED
                        else None
                    ),
                    evidence=(
                        EvidenceReference(
                            revision_sha=rev_sha,
                            branch=branch,
                            path=n_sym.path,
                            location=n_sym.location,
                            extraction_method="git_hunk_ast_fingerprint",
                            summary=f"{ckind.value}: {n_sym.identity.qualified_name}",
                            resolution_status=ResolutionStatus.RESOLVED,
                            uncertainty=note,
                        ),
                    ),
                    uncertainty=note,
                )
            )
        elif o_sym is not None:
            unmatched_old.append(o_sym)
        elif n_sym is not None:
            unmatched_new.append(n_sym)

    # Heuristic rename pairing when an unmatched old and unmatched new share same fingerprint/body
    matched_old_names: set[str] = set()
    matched_new_names: set[str] = set()
    for n_sym in unmatched_new:
        candidates = [
            o_sym
            for o_sym in unmatched_old
            if o_sym.identity.qualified_name not in matched_old_names
            and o_sym.identity.kind == n_sym.identity.kind
            and o_sym.identity.parent_qualified_name
            and n_sym.identity.parent_qualified_name
            and (
                (o_sym.body_fingerprint and o_sym.body_fingerprint == n_sym.body_fingerprint)
                or (
                    o_sym.parameters == n_sym.parameters
                    and difflib.SequenceMatcher(
                        None, o_sym.identity.short_name, n_sym.identity.short_name
                    ).ratio()
                    >= 0.55
                )
            )
        ]
        if candidates:
            o_sym = candidates[0]
            matched_old_names.add(o_sym.identity.qualified_name)
            matched_new_names.add(n_sym.identity.qualified_name)
            out.append(
                SymbolChange(
                    branch=branch,
                    base_sha=base_sha,
                    revision_sha=rev_sha,
                    qualified_name=n_sym.identity.qualified_name,
                    kind=n_sym.identity.kind,
                    change_kind=SymbolChangeKind.POTENTIALLY_RENAMED,
                    path=n_sym.path,
                    old_path=o_sym.path,
                    old_location=o_sym.location,
                    new_location=n_sym.location,
                    textual_changed=True,
                    structural_changed=o_sym.ast_fingerprint != n_sym.ast_fingerprint,
                    renamed_from=o_sym.identity.qualified_name,
                    evidence=(
                        EvidenceReference(
                            revision_sha=rev_sha,
                            branch=branch,
                            path=n_sym.path,
                            location=n_sym.location,
                            extraction_method="symbol_signature_rename_heuristic",
                            summary=(
                                f"Potentially renamed {o_sym.identity.qualified_name} -> "
                                f"{n_sym.identity.qualified_name}"
                            ),
                            resolution_status=ResolutionStatus.PARTIAL,
                            uncertainty="Symbol rename correspondence is heuristically inferred.",
                        ),
                    ),
                    resolution_status=ResolutionStatus.PARTIAL,
                    uncertainty="Symbol rename inferred from unmatched pair + AST/signature match.",
                )
            )

    for o_sym in unmatched_old:
        if o_sym.identity.qualified_name in matched_old_names:
            continue
        out.append(
            SymbolChange(
                branch=branch,
                base_sha=base_sha,
                revision_sha=rev_sha,
                qualified_name=o_sym.identity.qualified_name,
                kind=o_sym.identity.kind,
                change_kind=SymbolChangeKind.REMOVED,
                path=o_sym.path,
                old_path=o_sym.path,
                old_location=o_sym.location,
                new_location=None,
                textual_changed=True,
                structural_changed=True,
                evidence=(
                    EvidenceReference(
                        revision_sha=base_sha,
                        branch=branch,
                        path=o_sym.path,
                        location=o_sym.location,
                        extraction_method="ast_symbol_diff",
                        summary=f"Removed symbol {o_sym.identity.qualified_name}",
                        resolution_status=ResolutionStatus.RESOLVED,
                    ),
                ),
            )
        )

    for n_sym in unmatched_new:
        if n_sym.identity.qualified_name in matched_new_names:
            continue
        out.append(
            SymbolChange(
                branch=branch,
                base_sha=base_sha,
                revision_sha=rev_sha,
                qualified_name=n_sym.identity.qualified_name,
                kind=n_sym.identity.kind,
                change_kind=SymbolChangeKind.ADDED,
                path=n_sym.path,
                old_path=old_p,
                old_location=None,
                new_location=n_sym.location,
                textual_changed=True,
                structural_changed=True,
                evidence=(
                    EvidenceReference(
                        revision_sha=rev_sha,
                        branch=branch,
                        path=n_sym.path,
                        location=n_sym.location,
                        extraction_method="ast_symbol_diff",
                        summary=f"Added symbol {n_sym.identity.qualified_name}",
                        resolution_status=ResolutionStatus.RESOLVED,
                    ),
                ),
            )
        )

    # Check if any hunk occurred outside every non-module symbol (e.g., module imports/globals)
    old_mod_sym = _module_symbol(base_index, old_p)
    new_mod_sym = _module_symbol(branch_index, new_p)
    if new_mod_sym is not None:
        has_top_level_hunk = any(not any(_hunk_overlaps_new(h, s) for s in new_syms) for h in hunks)
        if has_top_level_hunk:
            struct_diff = (
                old_mod_sym is None or old_mod_sym.ast_fingerprint != new_mod_sym.ast_fingerprint
            )
            out.append(
                SymbolChange(
                    branch=branch,
                    base_sha=base_sha,
                    revision_sha=rev_sha,
                    qualified_name=new_mod_sym.identity.qualified_name,
                    kind=SymbolKind.MODULE,
                    change_kind=(
                        SymbolChangeKind.MODIFIED
                        if struct_diff
                        else SymbolChangeKind.FORMATTING_ONLY
                    ),
                    path=new_mod_sym.path,
                    old_path=old_p,
                    old_location=old_mod_sym.location if old_mod_sym else None,
                    new_location=new_mod_sym.location,
                    textual_changed=True,
                    structural_changed=struct_diff,
                    evidence=(
                        EvidenceReference(
                            revision_sha=rev_sha,
                            branch=branch,
                            path=new_mod_sym.path,
                            location=new_mod_sym.location,
                            extraction_method="module_top_level_hunk",
                            summary=f"Top-level module change in {new_mod_sym.path}",
                            resolution_status=ResolutionStatus.RESOLVED,
                        ),
                    ),
                )
            )

    return out
