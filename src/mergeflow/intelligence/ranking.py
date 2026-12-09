"""Frozen explainable deterministic heuristic ranking for CP2 interactions."""

from __future__ import annotations

from mergeflow.intelligence.models import (
    InteractionCategory,
    ResolutionStatus,
    SymbolChange,
)

RANKING_FORMULA_VERSION = "cp2-heuristic-rank-v1"
RANKING_FORMULA_EXPRESSION = (
    "priority = clamp01("
    "changed_symbol_signal + resource_overlap_signal + mutation_signal "
    "+ dependency_proximity_signal + supporting_evidence_signal - uncertainty_penalty)"
)

_CATEGORY_WEIGHTS: dict[InteractionCategory, float] = {
    InteractionCategory.CACHE_CONSISTENCY: 0.35,
    InteractionCategory.DB_READ_WRITE: 0.30,
    InteractionCategory.DB_WRITE_WRITE: 0.30,
    InteractionCategory.SHARED_MUTABLE_STATE: 0.25,
    InteractionCategory.SHARED_DATA_TRANSFORMATION: 0.22,
    InteractionCategory.CALLER_CALLEE: 0.22,
    InteractionCategory.CHANGED_SYMBOL_DEFINITION: 0.22,
    InteractionCategory.SHARED_DB_RESOURCE: 0.15,
    InteractionCategory.IMPORT_DEPENDENCY: 0.15,
    InteractionCategory.INDIRECT_DEPENDENCY: 0.10,
}

_UNCERTAINTY_PENALTY: dict[ResolutionStatus, float] = {
    ResolutionStatus.RESOLVED: 0.00,
    ResolutionStatus.PARTIAL: 0.05,
    ResolutionStatus.EXTERNAL: 0.08,
    ResolutionStatus.UNRESOLVED: 0.12,
}


def compute_heuristic_priority(
    *,
    category: InteractionCategory,
    change_x: SymbolChange,
    change_y: SymbolChange,
    has_mutation_or_write: bool,
    has_uninvalidated_cache_write: bool,
    path_edge_count: int,
    direct_evidence_count: int,
    resolution_status: ResolutionStatus,
    in_loop_access: bool = False,
) -> tuple[float, dict[str, float], str]:
    """Compute bounded [0.0, 1.0] heuristic investigation priority without scenario features.

    Note: Scores are deterministic heuristic prioritization values for ordering
    investigation candidates, NOT calibrated probabilities of failure.
    """
    if change_x.structural_changed and change_y.structural_changed:
        changed_signal = 0.20
    elif change_x.structural_changed or change_y.structural_changed:
        changed_signal = 0.10
    else:
        changed_signal = 0.03

    resource_signal = _CATEGORY_WEIGHTS.get(category, 0.10)

    if has_uninvalidated_cache_write:
        mutation_signal = 0.20
    elif has_mutation_or_write:
        mutation_signal = 0.15
    elif in_loop_access:
        mutation_signal = 0.12
    else:
        mutation_signal = 0.05

    if path_edge_count <= 2:
        proximity_signal = 0.15
    elif path_edge_count == 3:
        proximity_signal = 0.10
    else:
        proximity_signal = 0.05

    evidence_signal = min(0.10, round(0.03 * max(0, direct_evidence_count), 4))
    penalty = _UNCERTAINTY_PENALTY.get(resolution_status, 0.05)

    raw_total = (
        changed_signal
        + resource_signal
        + mutation_signal
        + proximity_signal
        + evidence_signal
        - penalty
    )
    score = round(max(0.0, min(1.0, raw_total)), 4)
    components = {
        "changed_symbol_signal": changed_signal,
        "resource_overlap_signal": resource_signal,
        "mutation_signal": mutation_signal,
        "dependency_proximity_signal": proximity_signal,
        "supporting_evidence_signal": evidence_signal,
        "uncertainty_penalty": penalty,
    }
    explanation = (
        f"Heuristic priority {score:.4f} ({RANKING_FORMULA_VERSION}; not a probability): "
        f"changed={changed_signal:.2f} + category[{category.value}]={resource_signal:.2f} "
        f"+ mutation/loop={mutation_signal:.2f} + proximity(len={path_edge_count})="
        f"{proximity_signal:.2f} + evidence(n={direct_evidence_count})={evidence_signal:.2f} "
        f"- uncertainty({resolution_status.value})={penalty:.2f}."
    )
    return score, components, explanation
