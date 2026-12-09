"""MergeFlow-Core deterministic Change Intelligence Engine (CP2)."""

from __future__ import annotations

from mergeflow.intelligence.engine import (
    ChangeIntelligenceEngine,
    EngineRunResult,
    apply_probe_result_to_hypothesis,
)
from mergeflow.intelligence.models import (
    AblationLevel,
    BranchSide,
    ChangeIntelligenceReport,
    ContextBudgetConfig,
    HypothesisEvidenceState,
    InteractionCandidate,
    InteractionCategory,
    InteractionStatus,
    InvestigationContext,
    ResolutionStatus,
)

__all__ = [
    "AblationLevel",
    "BranchSide",
    "ChangeIntelligenceEngine",
    "ChangeIntelligenceReport",
    "ContextBudgetConfig",
    "EngineRunResult",
    "HypothesisEvidenceState",
    "apply_probe_result_to_hypothesis",
    "InteractionCandidate",
    "InteractionCategory",
    "InteractionStatus",
    "InvestigationContext",
    "ResolutionStatus",
]
