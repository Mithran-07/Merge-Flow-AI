"""Edge-safe descriptive statistics and seeded paired bootstrap comparisons (stdlib only)."""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Sequence

from mergeflow.performance.models import (
    BootstrapInterval,
    DescriptiveStats,
    LatencyDecision,
    PairedComparisonStats,
)


def _quantile_linear(sorted_vals: list[float], q: float) -> float:
    """Compute linear-interpolated quantile for q in [0.0, 1.0]."""
    if not sorted_vals:
        raise ValueError("Cannot take quantile of empty sequence")
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = q * (len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def _nearest_rank_percentile(sorted_vals: list[float], p: float) -> float:
    """Nearest-rank percentile explicitly disclosed as exploratory for small samples."""
    idx = max(0, min(len(sorted_vals) - 1, math.ceil(p * len(sorted_vals)) - 1))
    return float(sorted_vals[idx])


def compute_descriptive_stats(samples: Sequence[float | int | None]) -> DescriptiveStats:
    """Compute robust summary statistics handling empty, single, constant, zero, and NaN."""
    valid: list[float] = []
    failed = 0
    for val in samples:
        if val is None or isinstance(val, bool):
            failed += 1
            continue
        fval = float(val)
        if not math.isfinite(fval):
            failed += 1
            continue
        valid.append(fval)

    total = len(samples)
    v_n = len(valid)
    if v_n == 0:
        return DescriptiveStats(
            sample_count=total,
            valid_count=0,
            failed_count=failed,
            min_ns=None,
            max_ns=None,
            median_ns=None,
            mean_ns=None,
            stdev_ns=None,
            iqr_ns=None,
            mad_ns=None,
            relative_variability_cv=None,
            p95_ns_descriptive=None,
        )

    ordered = sorted(valid)
    med = float(statistics.median(ordered))
    mean = float(statistics.fmean(ordered))
    stdev = float(statistics.stdev(ordered)) if v_n >= 2 else None
    q25 = _quantile_linear(ordered, 0.25)
    q75 = _quantile_linear(ordered, 0.75)
    iqr = float(q75 - q25)
    mad = float(statistics.median([abs(x - med) for x in ordered]))
    cv = (stdev / mean) if (stdev is not None and mean > 0.0) else None
    p95 = _nearest_rank_percentile(ordered, 0.95)
    return DescriptiveStats(
        sample_count=total,
        valid_count=v_n,
        failed_count=failed,
        min_ns=float(ordered[0]),
        max_ns=float(ordered[-1]),
        median_ns=med,
        mean_ns=mean,
        stdev_ns=stdev,
        iqr_ns=iqr,
        mad_ns=mad,
        relative_variability_cv=cv,
        p95_ns_descriptive=p95,
    )


def paired_bootstrap_ci(
    values: Sequence[float],
    *,
    estimator_name: str,
    resamples: int = 5000,
    seed: int = 4204,
    confidence_level: float = 0.95,
) -> BootstrapInterval:
    """Compute percentile bootstrap CI over paired values using deterministic seed."""
    clean = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    n = len(clean)
    if n == 0 or resamples < 1:
        return BootstrapInterval(
            estimator=estimator_name,
            point_estimate=None,
            ci_low=None,
            ci_high=None,
            confidence_level=confidence_level,
            resamples=resamples,
            seed=seed,
            valid=False,
            note="Empty paired observations or invalid resample count.",
        )

    point_est = float(statistics.median(clean))
    if n == 1:
        return BootstrapInterval(
            estimator=estimator_name,
            point_estimate=point_est,
            ci_low=point_est,
            ci_high=point_est,
            confidence_level=confidence_level,
            resamples=resamples,
            seed=seed,
            valid=True,
            note="Single pair only; CI degenerate and non-inferential.",
        )

    rng = random.Random(seed)
    boot_medians: list[float] = []
    for _ in range(resamples):
        draw = [clean[rng.randrange(n)] for _ in range(n)]
        boot_medians.append(float(statistics.median(draw)))
    boot_medians.sort()
    alpha = max(0.0, min(1.0, 1.0 - confidence_level))
    ci_low = _quantile_linear(boot_medians, alpha / 2.0)
    ci_high = _quantile_linear(boot_medians, 1.0 - alpha / 2.0)
    return BootstrapInterval(
        estimator=estimator_name,
        point_estimate=point_est,
        ci_low=ci_low,
        ci_high=ci_high,
        confidence_level=confidence_level,
        resamples=resamples,
        seed=seed,
        valid=True,
        note=(
            "Exploratory paired bootstrap over medians; assumes approximate exchangeability "
            "between interleaved pairs on local hardware."
        ),
    )


def evaluate_practical_threshold(
    rel_ci: BootstrapInterval,
    *,
    valid_pairs: int,
    min_valid_pairs: int = 20,
    tolerance_ratio: float = 0.10,
    comparable: bool = True,
) -> LatencyDecision:
    """Evaluate practical non-regression vs regression decision against frozen tolerance."""
    if not comparable:
        return LatencyDecision.NOT_APPLICABLE
    if valid_pairs == 0 or not rel_ci.valid or rel_ci.ci_low is None or rel_ci.ci_high is None:
        return LatencyDecision.INVALID_MEASUREMENT
    if valid_pairs < min_valid_pairs:
        return LatencyDecision.INCONCLUSIVE
    if rel_ci.ci_high <= tolerance_ratio:
        return LatencyDecision.NON_REGRESSION_SUPPORTED
    if rel_ci.ci_low > tolerance_ratio:
        return LatencyDecision.REGRESSION_SUPPORTED
    return LatencyDecision.INCONCLUSIVE


def compute_paired_comparison(
    reference_samples: Sequence[float | int | None],
    candidate_samples: Sequence[float | int | None],
    *,
    resamples: int = 5000,
    seed: int = 4204,
    confidence_level: float = 0.95,
    tolerance_ratio: float = 0.10,
    min_valid_pairs: int = 20,
    comparable: bool = True,
    query_cost_reference: int | None = None,
    query_cost_candidate: int | None = None,
) -> PairedComparisonStats:
    """Compute paired latency differences, relative changes, aggregate median ratio, and CI."""
    if len(reference_samples) != len(candidate_samples):
        raise ValueError(
            f"Paired sequences must have identical length ({len(reference_samples)} != "
            f"{len(candidate_samples)})"
        )

    total = len(reference_samples)
    diffs: list[float] = []
    rel_changes: list[float] = []
    valid_ref: list[float] = []
    valid_cand: list[float] = []

    for r_raw, c_raw in zip(reference_samples, candidate_samples, strict=True):
        if r_raw is None or c_raw is None or isinstance(r_raw, bool) or isinstance(c_raw, bool):
            continue
        r_val = float(r_raw)
        c_val = float(c_raw)
        if not (math.isfinite(r_val) and math.isfinite(c_val)):
            continue
        if r_val <= 0.0:
            # Zero or negative reference duration cannot form a finite relative change
            continue
        valid_ref.append(r_val)
        valid_cand.append(c_val)
        diffs.append(c_val - r_val)
        rel_changes.append((c_val - r_val) / r_val)

    valid_pairs = len(diffs)
    diff_ci = paired_bootstrap_ci(
        diffs,
        estimator_name="median_paired_difference_ns",
        resamples=resamples,
        seed=seed,
        confidence_level=confidence_level,
    )
    rel_ci = paired_bootstrap_ci(
        rel_changes,
        estimator_name="median_paired_relative_change",
        resamples=resamples,
        seed=seed,
        confidence_level=confidence_level,
    )

    agg_ratio: float | None = None
    if valid_pairs > 0:
        med_r = float(statistics.median(valid_ref))
        med_c = float(statistics.median(valid_cand))
        if med_r > 0.0:
            agg_ratio = med_c / med_r

    decision = evaluate_practical_threshold(
        rel_ci,
        valid_pairs=valid_pairs,
        min_valid_pairs=min_valid_pairs,
        tolerance_ratio=tolerance_ratio,
        comparable=comparable,
    )

    q_delta = (
        (query_cost_candidate - query_cost_reference)
        if (query_cost_candidate is not None and query_cost_reference is not None)
        else None
    )
    return PairedComparisonStats(
        valid_pairs=valid_pairs,
        total_pairs=total,
        median_paired_diff_ns=diff_ci.point_estimate,
        median_paired_relative_change=rel_ci.point_estimate,
        ratio_of_aggregate_medians=agg_ratio,
        diff_bootstrap_ci=diff_ci,
        rel_change_bootstrap_ci=rel_ci,
        tolerance_ratio=tolerance_ratio,
        latency_decision=decision,
        query_cost_reference=query_cost_reference,
        query_cost_candidate=query_cost_candidate,
        query_cost_delta=q_delta,
        note=(
            "median_paired_relative_change and ratio_of_aggregate_medians are distinct "
            "summary estimators and are never equated."
        ),
    )
