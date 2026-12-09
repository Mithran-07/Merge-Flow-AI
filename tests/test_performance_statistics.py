"""Tests for CP4 edge-safe descriptive statistics, bootstrap CIs, and thresholds."""

from __future__ import annotations

import math

import pytest

from mergeflow.performance.models import LatencyDecision
from mergeflow.performance.statistics import (
    compute_descriptive_stats,
    compute_paired_comparison,
    evaluate_practical_threshold,
    paired_bootstrap_ci,
)


def test_descriptive_stats_edge_cases() -> None:
    """Handle empty, NaN-only, single, constant, zero, and skewed inputs safely."""
    empty = compute_descriptive_stats([])
    assert empty.sample_count == 0
    assert empty.valid_count == 0
    assert empty.median_ns is None

    nans = compute_descriptive_stats([None, float("nan"), float("inf"), True])
    assert nans.sample_count == 4
    assert nans.valid_count == 0
    assert nans.failed_count == 4
    assert nans.mean_ns is None

    single = compute_descriptive_stats([100])
    assert single.valid_count == 1
    assert single.median_ns == 100.0
    assert single.stdev_ns is None

    zeros = compute_descriptive_stats([0, 0, 0, 0])
    assert zeros.valid_count == 4
    assert zeros.stdev_ns == 0.0
    assert zeros.relative_variability_cv is None

    s = compute_descriptive_stats([10, 20, 30, 40, 100])
    assert s.min_ns == 10.0 and s.max_ns == 100.0
    assert s.median_ns == 30.0
    assert math.isclose(s.iqr_ns or 0.0, 20.0)
    assert s.p95_ns_descriptive == 100.0


def test_paired_bootstrap_ci_determinism_and_decisions() -> None:
    """Paired bootstrap CI is seed-deterministic and distinguishes decisions accurately."""
    ref = [1000] * 25
    improved = [750] * 25
    regressed = [1350] * 25
    noisy = [800 if i % 2 == 0 else 1300 for i in range(25)]

    c1 = compute_paired_comparison(ref, improved, resamples=500, seed=4204, min_valid_pairs=20)
    c2 = compute_paired_comparison(ref, improved, resamples=500, seed=4204, min_valid_pairs=20)
    assert c1 == c2
    assert c1.latency_decision == LatencyDecision.NON_REGRESSION_SUPPORTED
    assert (c1.rel_change_bootstrap_ci.ci_high or 1.0) < 0.0

    reg = compute_paired_comparison(ref, regressed, resamples=500, seed=4204, min_valid_pairs=20)
    assert reg.latency_decision == LatencyDecision.REGRESSION_SUPPORTED

    inc = compute_paired_comparison(ref, noisy, resamples=500, seed=4204, min_valid_pairs=20)
    assert inc.latency_decision == LatencyDecision.INCONCLUSIVE

    few = compute_paired_comparison(ref[:10], improved[:10], resamples=300, min_valid_pairs=20)
    assert few.latency_decision == LatencyDecision.INCONCLUSIVE

    incomp = compute_paired_comparison(ref, improved, comparable=False)
    assert incomp.latency_decision == LatencyDecision.NOT_APPLICABLE

    zero_ref = compute_paired_comparison([0, 0, 0], [10, 10, 10])
    assert zero_ref.valid_pairs == 0
    assert zero_ref.latency_decision == LatencyDecision.INVALID_MEASUREMENT

    with pytest.raises(ValueError):
        compute_paired_comparison([1, 2], [1])


def test_evaluate_practical_threshold_direct() -> None:
    """Threshold evaluator separates margin exceedance vs inconclusive span cleanly."""
    ci_ok = paired_bootstrap_ci([-0.05] * 20, estimator_name="rel", resamples=100, seed=1)
    assert (
        evaluate_practical_threshold(ci_ok, valid_pairs=20, min_valid_pairs=20)
        == LatencyDecision.NON_REGRESSION_SUPPORTED
    )
