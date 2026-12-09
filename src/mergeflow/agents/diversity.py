"""Mechanism-level candidate diversity analysis and 3-tier duplicate prevention."""

from __future__ import annotations

import ast
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class DiversityClassification(StrEnum):
    """Three-tier candidate novelty & duplication classification."""

    UNIQUE = "unique"
    EXACT_PATCH_DUPLICATE = "exact_patch_duplicate"
    RESULTING_CONTENT_DUPLICATE = "resulting_content_duplicate"
    SIMILAR_FAILED_MECHANISM = "similar_failed_mechanism"


@dataclass(frozen=True)
class RepairMechanismRecord:
    """Compact mechanism-level fingerprint of a candidate attempt."""

    candidate_id: str
    parent_candidate_id: str
    target_files: tuple[str, ...]
    edited_anchors: tuple[str, ...]
    edited_symbols: tuple[str, ...]
    operations: tuple[str, ...]
    patch_sha256: str
    resulting_content_sha256: str | None
    mechanism_signature: str
    mechanism_tags: tuple[str, ...]
    dev_correctness_passed: bool | None = None
    dev_workload_passed: bool | None = None
    rejected_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "parent_candidate_id": self.parent_candidate_id,
            "target_files": list(self.target_files),
            "edited_anchors": list(self.edited_anchors),
            "edited_symbols": list(self.edited_symbols),
            "operations": list(self.operations),
            "patch_sha256": self.patch_sha256,
            "resulting_content_sha256": self.resulting_content_sha256,
            "mechanism_signature": self.mechanism_signature,
            "mechanism_tags": list(self.mechanism_tags),
            "dev_correctness_passed": self.dev_correctness_passed,
            "dev_workload_passed": self.dev_workload_passed,
            "rejected_reason": self.rejected_reason,
        }


@dataclass(frozen=True)
class DiversityAssessment:
    """Result of evaluating candidate novelty against historical attempts."""

    classification: DiversityClassification
    should_reject: bool
    warning_message: str
    matched_candidate_id: str | None
    mechanism_record: RepairMechanismRecord

    def to_dict(self) -> dict[str, Any]:
        return {
            "classification": self.classification.value,
            "should_reject": self.should_reject,
            "warning_message": self.warning_message,
            "matched_candidate_id": self.matched_candidate_id,
            "mechanism_record": self.mechanism_record.to_dict(),
        }


def _find_symbol_node(tree: ast.AST, short_or_qual_name: str) -> ast.AST | None:
    short = short_or_qual_name.split("::", 1)[0].rsplit(".", 1)[-1]
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and (
            node.name == short
        ):
            return node
    return None


def _inspect_ast_subtree_tags(node: ast.AST) -> set[str]:
    tags: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, (ast.For, ast.AsyncFor, ast.While)):
            for inner in ast.walk(child):
                if isinstance(inner, ast.Call):
                    func_txt = ast.unparse(inner.func) if hasattr(ast, "unparse") else ""
                    if "execute" in func_txt or "fetchone" in func_txt or "fetchall" in func_txt:
                        tags.add("sql_inside_loop")
        elif isinstance(child, ast.Call):
            if isinstance(child.func, ast.Attribute):
                attr = child.func.attr
                if attr == "clear":
                    tags.add("dict_clear_call")
                elif attr in {"pop", "discard"}:
                    tags.add("targeted_key_eviction")
                elif attr == "execute":
                    tags.add("sql_execute_call")
        elif isinstance(child, ast.Constant) and isinstance(child.value, str):
            upper = child.value.upper()
            if " IN (" in upper or " IN({" in upper or " IN ({" in upper:
                tags.add("sql_in_clause")
            if " JOIN " in upper:
                tags.add("sql_join")
            if "ORDER BY" in upper:
                tags.add("sql_order_by")
            if "LIMIT " in upper:
                tags.add("sql_limit_clause")
            if "OFFSET " in upper:
                tags.add("sql_offset_clause")
            if "GROUP BY" in upper or "COUNT(" in upper or "SUM(" in upper:
                tags.add("sql_aggregation")
            if "UPDATE " in upper or "INSERT " in upper or "DELETE " in upper:
                tags.add("sql_write_statement")
        elif isinstance(child, ast.If):
            tags.add("conditional_guard")
        elif isinstance(child, ast.Subscript):
            tags.add("subscript_or_cache_access")
        elif isinstance(child, ast.BinOp):
            tags.add("arithmetic_expression")
    return tags


def extract_source_mechanism_features(
    source_files: Mapping[str, str],
    *,
    modified_paths: Sequence[str],
    edited_symbols: Sequence[str],
    operations: Sequence[str] = (),
) -> tuple[tuple[str, ...], str]:
    """Extract generic static AST mechanism tags & signature from modified candidate source."""
    tags: set[str] = {f"op:{op}" for op in operations if op}
    for rel_path in sorted(set(modified_paths)):
        text = source_files.get(rel_path)
        if not isinstance(text, str) or not rel_path.endswith(".py"):
            continue
        try:
            tree = ast.parse(text, filename=rel_path)
        except SyntaxError:
            tags.add("syntax_invalid")
            continue

        matched_any = False
        for sym in edited_symbols:
            sub = _find_symbol_node(tree, sym)
            if sub is not None:
                tags.update(_inspect_ast_subtree_tags(sub))
                matched_any = True
        if not matched_any:
            tags.update(_inspect_ast_subtree_tags(tree))

    ordered_tags = tuple(sorted(tags))
    sig_input = "|".join(
        [
            ",".join(sorted(set(modified_paths))),
            ",".join(sorted(set(edited_symbols))),
            ",".join(ordered_tags),
        ]
    )
    sig = hashlib.sha256(sig_input.encode("utf-8")).hexdigest()[:24]
    return ordered_tags, sig


def assess_candidate_diversity(
    *,
    candidate_id: str,
    parent_candidate_id: str,
    target_files: Sequence[str],
    edited_anchors: Sequence[str],
    edited_symbols: Sequence[str],
    operations: Sequence[str],
    patch_sha256: str,
    resulting_content_sha256: str | None,
    candidate_source_files: Mapping[str, str],
    prior_records: Sequence[RepairMechanismRecord],
    seen_patch_hashes: frozenset[str] = frozenset(),
    seen_content_hashes: frozenset[str] = frozenset(),
) -> DiversityAssessment:
    """Apply 3-tier duplicate & mechanism-similarity check cleanly."""
    tags, mech_sig = extract_source_mechanism_features(
        candidate_source_files,
        modified_paths=target_files,
        edited_symbols=edited_symbols,
        operations=operations,
    )
    rec = RepairMechanismRecord(
        candidate_id=candidate_id,
        parent_candidate_id=parent_candidate_id,
        target_files=tuple(sorted(set(target_files))),
        edited_anchors=tuple(edited_anchors),
        edited_symbols=tuple(dict.fromkeys(edited_symbols)),
        operations=tuple(operations),
        patch_sha256=patch_sha256,
        resulting_content_sha256=resulting_content_sha256,
        mechanism_signature=mech_sig,
        mechanism_tags=tags,
    )

    for prev in prior_records:
        if prev.patch_sha256 == patch_sha256:
            return DiversityAssessment(
                classification=DiversityClassification.EXACT_PATCH_DUPLICATE,
                should_reject=True,
                warning_message=(
                    f"Exact patch SHA-256 duplicate of {prev.candidate_id} ({patch_sha256[:12]})."
                ),
                matched_candidate_id=prev.candidate_id,
                mechanism_record=rec,
            )
    if patch_sha256 in seen_patch_hashes:
        return DiversityAssessment(
            classification=DiversityClassification.EXACT_PATCH_DUPLICATE,
            should_reject=True,
            warning_message=f"Exact patch SHA-256 duplicate ({patch_sha256[:12]}).",
            matched_candidate_id=None,
            mechanism_record=rec,
        )

    if resulting_content_sha256:
        for prev in prior_records:
            if prev.resulting_content_sha256 == resulting_content_sha256:
                return DiversityAssessment(
                    classification=DiversityClassification.RESULTING_CONTENT_DUPLICATE,
                    should_reject=True,
                    warning_message=(
                        f"Resulting source tree SHA-256 matches {prev.candidate_id} "
                        f"({resulting_content_sha256[:12]})."
                    ),
                    matched_candidate_id=prev.candidate_id,
                    mechanism_record=rec,
                )
        if resulting_content_sha256 in seen_content_hashes:
            return DiversityAssessment(
                classification=DiversityClassification.RESULTING_CONTENT_DUPLICATE,
                should_reject=True,
                warning_message=(
                    f"Resulting source tree SHA-256 already evaluated "
                    f"({resulting_content_sha256[:12]})."
                ),
                matched_candidate_id=None,
                mechanism_record=rec,
            )

    # Tier 3: Warn (never auto-reject!) when mechanism signature matches a previously failed one
    for prev in reversed(prior_records):
        prev_fully_passed = bool(prev.dev_correctness_passed and prev.dev_workload_passed)
        if (
            not prev_fully_passed
            and prev.mechanism_signature == mech_sig
            and set(prev.edited_symbols) == set(rec.edited_symbols)
        ):
            return DiversityAssessment(
                classification=DiversityClassification.SIMILAR_FAILED_MECHANISM,
                should_reject=False,
                warning_message=(
                    f"Similar repair mechanism to non-passing attempt {prev.candidate_id} "
                    f"(tags={list(tags)}, prior_reason={prev.rejected_reason or 'failed'})."
                ),
                matched_candidate_id=prev.candidate_id,
                mechanism_record=rec,
            )

    return DiversityAssessment(
        classification=DiversityClassification.UNIQUE,
        should_reject=False,
        warning_message="",
        matched_candidate_id=None,
        mechanism_record=rec,
    )


def format_failed_mechanism_feedback(
    records: Sequence[RepairMechanismRecord],
    *,
    allow_performance: bool,
    max_entries: int = 6,
) -> str:
    """Format concise mechanism-level summary of prior candidates (Stage-1 safe)."""
    if not records:
        return ""
    lines: list[str] = ["Prior attempted candidate mechanisms (do NOT repeat identical code):"]
    for rec in records[-max_entries:]:
        syms = ", ".join(rec.edited_symbols) or ", ".join(rec.target_files) or "unspecified"
        tags = ", ".join(t for t in rec.mechanism_tags if not t.startswith("op:"))[:90]
        if allow_performance:
            outcome = (
                f"correct={rec.dev_correctness_passed}, within_budget={rec.dev_workload_passed}, "
                f"reason={rec.rejected_reason or 'passed'}"
            )
        else:
            redacted_reason = (
                "correctness_failed"
                if rec.dev_correctness_passed is False
                else ("validation_or_duplicate_rejected" if rec.rejected_reason else "evaluated")
            )
            outcome = f"correct={rec.dev_correctness_passed}, reason={redacted_reason}"
        lines.append(
            f"- {rec.candidate_id} (parent={rec.parent_candidate_id}): symbols=[{syms}] "
            f"tags=[{tags}] -> {outcome}"
        )
    return "\n".join(lines)
