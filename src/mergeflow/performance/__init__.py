"""CP4 controlled performance benchmarking and statistical latency comparison package."""

from __future__ import annotations

from mergeflow.performance.benchmark import (
    ControlledBenchmarkRunner,
    run_controlled_scenario_benchmark,
)
from mergeflow.performance.comparison import (
    PerformanceComparisonReport,
    run_representative_benchmarks,
)
from mergeflow.performance.models import (
    BenchmarkResult,
    BenchmarkWorkloadSpec,
    BootstrapInterval,
    DescriptiveStats,
    LatencyDecision,
    PairedComparisonStats,
    PairedObservation,
    TimingBreakdownNs,
)
from mergeflow.performance.statistics import (
    compute_descriptive_stats,
    compute_paired_comparison,
    evaluate_practical_threshold,
    paired_bootstrap_ci,
)
from mergeflow.performance.workload import DEFAULT_CONTROLLED_PAIRS, get_benchmark_spec

__all__ = [
    "BenchmarkResult",
    "BenchmarkWorkloadSpec",
    "BootstrapInterval",
    "ControlledBenchmarkRunner",
    "DEFAULT_CONTROLLED_PAIRS",
    "DescriptiveStats",
    "LatencyDecision",
    "PairedComparisonStats",
    "PairedObservation",
    "PerformanceComparisonReport",
    "TimingBreakdownNs",
    "compute_descriptive_stats",
    "compute_paired_comparison",
    "evaluate_practical_threshold",
    "get_benchmark_spec",
    "paired_bootstrap_ci",
    "run_controlled_scenario_benchmark",
    "run_representative_benchmarks",
]
