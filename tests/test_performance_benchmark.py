"""Tests for ControlledBenchmarkRunner paired warmup, ordering, and equivalence gate."""

from __future__ import annotations

from mergeflow.execution.patch_validator import compute_sha256
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.trusted_evaluator import TrustedEvaluator
from mergeflow.performance.benchmark import (
    ControlledBenchmarkRunner,
    run_controlled_scenario_benchmark,
)
from mergeflow.performance.models import LatencyDecision
from mergeflow.performance.workload import get_benchmark_spec
from mergeflow.pilot.scenarios import get_scenario
from mergeflow.repository.workspace import compute_unified_diff


def test_controlled_benchmark_warmup_seeded_order_and_timings() -> None:
    """Verify paired benchmark discards warmups, balances order, and replays identically."""
    ev = TrustedEvaluator(use_subprocess_transport=True)
    spec = get_benchmark_spec(
        "MF-001",
        warmup_pairs=1,
        repetitions=4,
        min_valid_pairs=2,
        seed=4204,
        bootstrap_resamples=200,
    )
    r1 = run_controlled_scenario_benchmark(
        evaluator=ev,
        scenario_id="MF-001",
        reference_candidate_id="MF-001-C1",
        candidate_id="MF-001-C5",
        spec=spec,
    )
    r2 = run_controlled_scenario_benchmark(
        evaluator=ev,
        scenario_id="MF-001",
        reference_candidate_id="MF-001-C1",
        candidate_id="MF-001-C5",
        spec=spec,
    )
    assert r1.comparable_correctness_verified is True
    assert len(r1.raw_observations) == 4
    assert [obs.execution_order for obs in r1.raw_observations] == [
        obs.execution_order for obs in r2.raw_observations
    ]
    assert r1.comparison.query_cost_reference == 12
    assert r1.comparison.query_cost_candidate == 5
    assert r1.comparison.query_cost_delta == -7
    for obs in r1.raw_observations:
        assert obs.reference_valid and obs.candidate_valid
        assert obs.reference_timings is not None and obs.candidate_timings is not None
        assert obs.reference_timings.measured_ns == obs.reference_measured_ns
        assert obs.reference_timings.startup_ns >= 0
        assert obs.reference_timings.cleanup_ns >= 0


def test_controlled_benchmark_aborts_when_correctness_not_equivalent() -> None:
    """Benchmark refuses latency comparison when candidate fails functional equivalence."""
    ev = TrustedEvaluator(use_subprocess_transport=True)
    runner = ControlledBenchmarkRunner(ev)
    task, _ = build_sanitized_task_export("MF-001")
    sc = get_scenario("MF-001")
    c5 = next(c for c in sc.candidates if c.metadata.candidate_id == "MF-001-C5")

    bad_src = task.combined_files["app/store.py"]
    bad_diff = compute_unified_diff(
        {"app/store.py": bad_src},
        {"app/store.py": bad_src + "\n# broken equivalence\n"},
    )
    spec = get_benchmark_spec(
        "MF-001", warmup_pairs=1, repetitions=2, min_valid_pairs=2, bootstrap_resamples=100
    )
    res = runner.run_paired_benchmark(
        spec=spec,
        reference_id="MF-001-C5",
        reference_patch_diff=c5.patch_diff,
        reference_patch_hash=c5.metadata.patch_hash,
        candidate_id="non_equiv_xy",
        candidate_patch_diff=bad_diff,
        candidate_patch_hash=compute_sha256(bad_diff),
    )
    assert res.comparable_correctness_verified is False
    assert res.statistical_verdict == "NOT_APPLICABLE"
    assert res.comparison.latency_decision == LatencyDecision.NOT_APPLICABLE
    assert res.raw_observations == ()
