"""Typed models for controlled statistical latency and resource benchmarking (CP4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class LatencyDecision(StrEnum):
    """Structured practical threshold outcome for paired latency comparisons (§43)."""

    NON_REGRESSION_SUPPORTED = "NON_REGRESSION_SUPPORTED"
    REGRESSION_SUPPORTED = "REGRESSION_SUPPORTED"
    INCONCLUSIVE = "INCONCLUSIVE"
    INVALID_MEASUREMENT = "INVALID_MEASUREMENT"
    NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass(frozen=True)
class BenchmarkWorkloadSpec:
    """Explicit comparable workload and repetition declaration (§34, §39)."""

    scenario_id: str
    workload_id: str
    workload_hash: str
    dataset_id: str
    dataset_size: str
    required_operations: tuple[str, ...]
    expected_semantics: str
    initialization_rules: str
    cache_state: str
    warmup_procedure: str
    measured_boundaries: str
    timing_source: str = "time.perf_counter_ns"
    benchmark_protocol_version: str = "cp4-bench-proto-v1"
    warmup_pairs: int = 5
    repetitions: int = 30
    min_valid_pairs: int = 20
    seed: int = 4204
    tolerance_ratio: float = 0.10
    bootstrap_resamples: int = 5000
    confidence_level: float = 0.95
    includes_broker_ipc_overhead: bool = True
    excludes_container_startup_and_teardown: bool = True
    note: str = ""


@dataclass(frozen=True)
class TimingBreakdownNs:
    """Host monotonic nanosecond breakdown separated cleanly by lifecycle stage."""

    startup_ns: int
    init_ns: int
    warmup_ns: int
    measured_ns: int
    cleanup_ns: int


@dataclass(frozen=True)
class PairedObservation:
    """Single paired reference vs candidate execution record preserved for raw audit (§82)."""

    pair_index: int
    execution_order: str
    reference_id: str
    candidate_id: str
    workload_id: str
    reference_valid: bool
    candidate_valid: bool
    reference_measured_ns: int | None
    candidate_measured_ns: int | None
    reference_timings: TimingBreakdownNs | None
    candidate_timings: TimingBreakdownNs | None
    reference_query_cost: int | None
    candidate_query_cost: int | None
    reference_error: str = ""
    candidate_error: str = ""
    exclusion_reason: str = ""


@dataclass(frozen=True)
class DescriptiveStats:
    """Edge-safe non-parametric and parametric descriptive statistics (§40, §44)."""

    sample_count: int
    valid_count: int
    failed_count: int
    min_ns: float | None
    max_ns: float | None
    median_ns: float | None
    mean_ns: float | None
    stdev_ns: float | None
    iqr_ns: float | None
    mad_ns: float | None
    relative_variability_cv: float | None
    p95_ns_descriptive: float | None
    percentile_convention: str = "nearest_rank_exploratory_small_sample"


@dataclass(frozen=True)
class BootstrapInterval:
    """Seeded paired bootstrap confidence interval summary (§42)."""

    estimator: str
    point_estimate: float | None
    ci_low: float | None
    ci_high: float | None
    confidence_level: float
    resamples: int
    seed: int
    valid: bool
    note: str = ""


@dataclass(frozen=True)
class PairedComparisonStats:
    """Paired effect comparison preserving estimator distinction (§41-43)."""

    valid_pairs: int
    total_pairs: int
    median_paired_diff_ns: float | None
    median_paired_relative_change: float | None
    ratio_of_aggregate_medians: float | None
    diff_bootstrap_ci: BootstrapInterval
    rel_change_bootstrap_ci: BootstrapInterval
    tolerance_ratio: float
    latency_decision: LatencyDecision
    query_cost_reference: int | None
    query_cost_candidate: int | None
    query_cost_delta: int | None
    note: str = ""


@dataclass(frozen=True)
class BenchmarkResult:
    """Complete benchmark output for one reference vs candidate pair."""

    spec: BenchmarkWorkloadSpec
    reference_id: str
    candidate_id: str
    comparable_correctness_verified: bool
    reference_stats: DescriptiveStats
    candidate_stats: DescriptiveStats
    comparison: PairedComparisonStats
    raw_observations: tuple[PairedObservation, ...]
    environment_metadata: dict[str, str] = field(default_factory=dict)
    statistical_verdict: str = "INCONCLUSIVE"
