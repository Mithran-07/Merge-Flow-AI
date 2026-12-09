"""Multi-scenario controlled benchmark aggregation and raw comparison reporting."""

from __future__ import annotations

from dataclasses import dataclass, field

from mergeflow.execution.trusted_evaluator import TrustedEvaluator
from mergeflow.performance.benchmark import run_controlled_scenario_benchmark
from mergeflow.performance.models import BenchmarkResult, LatencyDecision
from mergeflow.performance.workload import DEFAULT_CONTROLLED_PAIRS, get_benchmark_spec


@dataclass(frozen=True)
class PerformanceComparisonReport:
    """Aggregated report over representative comparable benchmark pairs (§67, §88)."""

    benchmark_protocol_version: str
    results: tuple[BenchmarkResult, ...]
    overall_statistical_verdict: str
    notes: tuple[str, ...] = field(default_factory=tuple)


def run_representative_benchmarks(
    *,
    evaluator: TrustedEvaluator,
    warmup_pairs: int = 5,
    repetitions: int = 30,
    min_valid_pairs: int = 20,
    seed: int = 4204,
    tolerance_ratio: float = 0.10,
    bootstrap_resamples: int = 5000,
    scenarios: tuple[str, ...] = ("MF-001", "MF-002", "MF-003"),
) -> PerformanceComparisonReport:
    """Execute controlled paired comparisons across representative scenarios."""
    out: list[BenchmarkResult] = []
    for sid in scenarios:
        ref_id, cand_id = DEFAULT_CONTROLLED_PAIRS[sid]
        spec = get_benchmark_spec(
            sid,
            warmup_pairs=warmup_pairs,
            repetitions=repetitions,
            min_valid_pairs=min_valid_pairs,
            seed=seed,
            tolerance_ratio=tolerance_ratio,
            bootstrap_resamples=bootstrap_resamples,
        )
        out.append(
            run_controlled_scenario_benchmark(
                evaluator=evaluator,
                scenario_id=sid,
                reference_candidate_id=ref_id,
                candidate_id=cand_id,
                spec=spec,
            )
        )

    decisions = [r.comparison.latency_decision for r in out]
    if any(d == LatencyDecision.REGRESSION_SUPPORTED for d in decisions):
        overall = "PERFORMANCE_REGRESSION_SUPPORTED"
    elif out and all(r.statistical_verdict == "PERFORMANCE_IMPROVEMENT_SUPPORTED" for r in out):
        overall = "PERFORMANCE_IMPROVEMENT_SUPPORTED"
    elif out and all(d == LatencyDecision.NON_REGRESSION_SUPPORTED for d in decisions):
        overall = "PERFORMANCE_NON_REGRESSION_SUPPORTED"
    else:
        overall = "INCONCLUSIVE"

    return PerformanceComparisonReport(
        benchmark_protocol_version="cp4-bench-proto-v1",
        results=tuple(out),
        overall_statistical_verdict=overall,
        notes=(
            "Tier-1 SQLite query counts and Tier-2 Docker-IPC latencies are reported separately; "
            "results apply strictly to the tested synthetic scenario contracts on local hardware.",
        ),
    )
