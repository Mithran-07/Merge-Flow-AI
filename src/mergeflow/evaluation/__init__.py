"""Deterministic four-revision evaluation, correctness checking, and SQLite counting."""

from __future__ import annotations

from mergeflow.evaluation.correctness import (
    CheckDefinition,
    ScenarioSpec,
    WorkloadDefinition,
    evaluate_correctness_suite,
    execute_workload,
    load_snapshot_module,
)
from mergeflow.evaluation.interference import (
    analyze_interference,
    classify_semantic_interference,
    compute_performance_contrast,
)
from mergeflow.evaluation.query_counter import (
    INSTRUMENTATION_CONVENTION,
    QueryCounter,
    classify_sql_statement,
    create_instrumented_connection,
)
from mergeflow.evaluation.revisions import FourRevisionEvaluator

__all__ = [
    "INSTRUMENTATION_CONVENTION",
    "CheckDefinition",
    "FourRevisionEvaluator",
    "QueryCounter",
    "ScenarioSpec",
    "WorkloadDefinition",
    "analyze_interference",
    "classify_semantic_interference",
    "classify_sql_statement",
    "compute_performance_contrast",
    "create_instrumented_connection",
    "evaluate_correctness_suite",
    "execute_workload",
    "load_snapshot_module",
]
