"""Paired exact binomial, factorial, bootstrap, Holm-adjusted & efficiency analyses (§78–§82)."""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Sequence
from typing import Any

from mergeflow.bench.models import CampaignRunRecord, CampaignRunStatus, CampaignState
from mergeflow.bench.scheduler import PRIMARY_STRATEGIES

SECONDARY_PAIRS: tuple[tuple[str, str], ...] = (
    ("graph-sequential", "diff-sequential"),  # S3 vs S1
    ("graph-joint", "diff-joint"),  # S4 vs S2
    ("diff-joint", "diff-sequential"),  # S2 vs S1
    ("graph-joint", "graph-sequential"),  # S4 vs S3
)


def _exact_mcnemar_two_sided(b: int, c: int) -> dict[str, Any]:
    """Compute exact two-sided McNemar binomial p-value on discordant counts b and c."""
    n = b + c
    if n == 0:
        return {
            "discordant_pairs": 0,
            "b_wins": b,
            "c_losses": c,
            "p_value": None,
            "undefined_zero_discordant": True,
            "note": "No discordant pairs; exact two-sided McNemar p-value is undefined.",
        }
    k = min(b, c)
    one_tail = sum(math.comb(n, i) * (0.5**n) for i in range(0, k + 1))
    p_val = min(1.0, 2.0 * one_tail)
    return {
        "discordant_pairs": n,
        "b_wins": b,
        "c_losses": c,
        "p_value": round(float(p_val), 6),
        "undefined_zero_discordant": False,
        "note": f"Exact two-sided binomial calculation with n_disc={n}, k={k}.",
    }


def _holm_adjust(p_items: list[tuple[str, float | None]]) -> dict[str, float | None]:
    """Apply Holm-Bonferroni step-down adjustment to finite secondary p-values."""
    valid = [(k, p) for k, p in p_items if p is not None]
    out: dict[str, float | None] = {k: None for k, _ in p_items}
    if not valid:
        return out
    m = len(valid)
    valid.sort(key=lambda item: float(item[1]))
    running_max = 0.0
    for idx, (k, p) in enumerate(valid):
        adj = min(1.0, float(p) * (m - idx))
        running_max = max(running_max, adj)
        out[k] = round(running_max, 6)
    return out


def _is_valid_protocol_run(r: CampaignRunRecord) -> bool:
    return r.status in {CampaignRunStatus.COMPLETED, CampaignRunStatus.FAILED_AGENT}


def compute_denominators_and_strategy_summary(
    state: CampaignState,
) -> dict[str, Any]:
    """Compute §66–§67 strategy metrics separating controls and infrastructure blocks."""
    repair_runs = [r for r in state.runs if not r.is_control]
    control_runs = [r for r in state.runs if r.is_control]

    by_strategy: dict[str, dict[str, Any]] = {}
    for strat in PRIMARY_STRATEGIES:
        s_runs = [r for r in repair_runs if r.strategy_name == strat.value]
        scheduled = len(s_runs)
        attempted = sum(1 for r in s_runs if r.status != CampaignRunStatus.SCHEDULED)
        completed_valid = [r for r in s_runs if _is_valid_protocol_run(r)]
        infra_blocked = sum(
            1
            for r in s_runs
            if r.status in {CampaignRunStatus.FAILED_INFRASTRUCTURE, CampaignRunStatus.INTERRUPTED}
        )
        proto_invalid = sum(1 for r in s_runs if r.status == CampaignRunStatus.INVALID_PROTOCOL)
        verified = sum(1 for r in completed_valid if r.verified_for_scope)
        dev_corr = sum(1 for r in completed_valid if r.dev_correctness_passed)
        dev_joint = sum(1 for r in completed_valid if r.dev_joint_eligible)
        total_props = sum(r.total_proposals for r in completed_valid)
        app_props = sum(r.applicable_proposals for r in completed_valid)

        by_strategy[strat.value] = {
            "scheduled_tasks": scheduled,
            "attempted_tasks": attempted,
            "completed_valid_runs": len(completed_valid),
            "infra_blocked_runs": infra_blocked,
            "protocol_invalid_runs": proto_invalid,
            "independently_verified_repairs": verified,
            "all_scheduled_success_rate": round(verified / scheduled, 4) if scheduled else None,
            "completed_valid_success_rate": (
                round(verified / len(completed_valid), 4) if completed_valid else None
            ),
            "dev_correctness_successes": dev_corr,
            "dev_joint_eligibilities": dev_joint,
            "total_candidate_proposals": total_props,
            "applicable_proposals": app_props,
            "applicable_edit_rate": round(app_props / total_props, 4) if total_props else None,
            "total_charged_units": sum(r.charged_units for r in completed_valid),
            "total_model_calls": sum(r.model_calls for r in completed_valid),
            "total_wall_clock_seconds": round(sum(r.wall_clock_seconds for r in s_runs), 2),
        }

    ctrl_completed = [r for r in control_runs if _is_valid_protocol_run(r)]
    ctrl_correct = sum(
        1
        for r in ctrl_completed
        if r.run_outcome in {"NO_REPAIR_REQUIRED", "PREEXISTING_FAILURE", "SINGLE_BRANCH_FAILURE"}
    )
    return {
        "campaign_id": state.campaign_id,
        "protocol_id": state.protocol_id,
        "protocol_sha256": state.protocol_sha256,
        "dataset_sha256": state.dataset_sha256,
        "repair_scheduled_total": len(repair_runs),
        "control_scheduled_total": len(control_runs),
        "control_completed_total": len(ctrl_completed),
        "control_correctly_classified": ctrl_correct,
        "control_accuracy": (
            round(ctrl_correct / len(ctrl_completed), 4) if ctrl_completed else None
        ),
        "strategies": by_strategy,
    }


def _paired_comparison(
    pairs: Sequence[tuple[str, str, CampaignRunRecord, CampaignRunRecord]],
    *,
    label_a: str,
    label_b: str,
) -> dict[str, Any]:
    a_wins = 0
    b_wins = 0
    both_ok = 0
    both_fail = 0
    task_outcomes: list[dict[str, Any]] = []
    for tid, fam, ra, rb in pairs:
        sa = bool(ra.verified_for_scope)
        sb = bool(rb.verified_for_scope)
        if sa and not sb:
            a_wins += 1
        elif sb and not sa:
            b_wins += 1
        elif sa and sb:
            both_ok += 1
        else:
            both_fail += 1
        task_outcomes.append(
            {
                "task_id": tid,
                "task_family": fam,
                "a_success": sa,
                "b_success": sb,
            }
        )

    n = len(pairs)
    rate_a = (a_wins + both_ok) / n if n else None
    rate_b = (b_wins + both_ok) / n if n else None
    diff = (rate_a - rate_b) if (rate_a is not None and rate_b is not None) else None
    exact = _exact_mcnemar_two_sided(a_wins, b_wins)
    return {
        "strategy_a": label_a,
        "strategy_b": label_b,
        "matched_pairs": n,
        "a_wins_b_fails": a_wins,
        "b_wins_a_fails": b_wins,
        "both_succeed": both_ok,
        "both_fail": both_fail,
        "rate_a": round(rate_a, 4) if rate_a is not None else None,
        "rate_b": round(rate_b, 4) if rate_b is not None else None,
        "absolute_rate_diff": round(diff, 4) if diff is not None else None,
        "mcnemar_exact": exact,
        "per_task": task_outcomes,
    }


def _index_repair_runs(
    runs: Sequence[CampaignRunRecord],
) -> dict[str, dict[str, CampaignRunRecord]]:
    table: dict[str, dict[str, CampaignRunRecord]] = {}
    for r in runs:
        if r.is_control or not _is_valid_protocol_run(r):
            continue
        table.setdefault(r.task_id, {})[r.strategy_name] = r
    return table


def compute_paired_comparisons(state: CampaignState) -> dict[str, Any]:
    """Compute S4 vs S1 primary comparison + graph/feedback secondary comparisons (§78)."""
    table = _index_repair_runs(state.runs)

    def _collect_pairs(
        sa: str, sb: str
    ) -> list[tuple[str, str, CampaignRunRecord, CampaignRunRecord]]:
        out = []
        for tid in sorted(table):
            row = table[tid]
            if sa in row and sb in row:
                out.append((tid, row[sa].task_family, row[sa], row[sb]))
        return out

    primary = _paired_comparison(
        _collect_pairs("graph-joint", "diff-sequential"),
        label_a="graph-joint",
        label_b="diff-sequential",
    )
    secondary_list = []
    p_items: list[tuple[str, float | None]] = []
    for sa, sb in SECONDARY_PAIRS:
        comp = _paired_comparison(_collect_pairs(sa, sb), label_a=sa, label_b=sb)
        key = f"{sa}_vs_{sb}"
        comp["comparison_key"] = key
        secondary_list.append(comp)
        p_items.append((key, comp["mcnemar_exact"]["p_value"]))

    holm = _holm_adjust(p_items)
    for comp in secondary_list:
        comp["holm_adjusted_p_value"] = holm.get(comp["comparison_key"])
        comp["exploratory_note"] = (
            "Secondary comparison; Holm-Bonferroni adjusted across secondary arms."
        )

    return {
        "primary_comparison": {**primary, "predeclared_primary": True},
        "secondary_comparisons": secondary_list,
    }


def compute_factorial_analysis(state: CampaignState) -> dict[str, Any]:
    """Compute 2x2 factorial contrasts over complete matched 4-strategy task blocks (§79)."""
    table = _index_repair_runs(state.runs)
    per_task: list[dict[str, Any]] = []
    for tid in sorted(table):
        row = table[tid]
        if not all(s.value in row for s in PRIMARY_STRATEGIES):
            continue
        s1 = 1.0 if row["diff-sequential"].verified_for_scope else 0.0
        s2 = 1.0 if row["diff-joint"].verified_for_scope else 0.0
        s3 = 1.0 if row["graph-sequential"].verified_for_scope else 0.0
        s4 = 1.0 if row["graph-joint"].verified_for_scope else 0.0
        graph_eff = 0.5 * ((s3 - s1) + (s4 - s2))
        feedback_eff = 0.5 * ((s2 - s1) + (s4 - s3))
        interaction = (s4 - s3) - (s2 - s1)
        per_task.append(
            {
                "task_id": tid,
                "task_family": row["diff-sequential"].task_family,
                "s1": int(s1),
                "s2": int(s2),
                "s3": int(s3),
                "s4": int(s4),
                "graph_effect": round(graph_eff, 4),
                "feedback_effect": round(feedback_eff, 4),
                "interaction": round(interaction, 4),
            }
        )

    n = len(per_task)
    return {
        "complete_matched_blocks": n,
        "aggregation_method": "equal_weight_per_complete_task_block_unique_families",
        "mean_graph_effect": (
            round(sum(x["graph_effect"] for x in per_task) / n, 4) if n else None
        ),
        "mean_feedback_effect": (
            round(sum(x["feedback_effect"] for x in per_task) / n, 4) if n else None
        ),
        "mean_interaction": (round(sum(x["interaction"] for x in per_task) / n, 4) if n else None),
        "causal_scope_disclaimer": (
            "Descriptive matched factorial contrasts within fixed model/prompt harness; "
            "no causal generalization beyond this controlled synthetic benchmark."
        ),
        "per_task_contrasts": per_task,
    }


def _family_bootstrap_diff_ci(
    pairs: Sequence[tuple[str, str, bool, bool]],
    *,
    seed: int = 202605,
    resamples: int = 2000,
) -> dict[str, Any]:
    """Compute seeded task-family-level bootstrap 95% CI on rate_a - rate_b (§80)."""
    if not pairs:
        return {
            "family_count": 0,
            "resamples": 0,
            "ci_95_low": None,
            "ci_95_high": None,
            "note": "No completed matched pairs.",
        }
    by_fam: dict[str, list[float]] = {}
    for _tid, fam, sa, sb in pairs:
        by_fam.setdefault(fam, []).append((1.0 if sa else 0.0) - (1.0 if sb else 0.0))
    fam_diffs = [sum(vals) / len(vals) for vals in by_fam.values()]
    k = len(fam_diffs)
    rng = random.Random(seed)
    boot_means: list[float] = []
    for _ in range(resamples):
        sample = [fam_diffs[rng.randrange(k)] for _ in range(k)]
        boot_means.append(sum(sample) / k)
    boot_means.sort()
    lo_idx = int(0.025 * (resamples - 1))
    hi_idx = int(0.975 * (resamples - 1))
    return {
        "family_count": k,
        "resamples": resamples,
        "seed": seed,
        "point_estimate_diff": round(sum(fam_diffs) / k, 4),
        "ci_95_low": round(boot_means[lo_idx], 4),
        "ci_95_high": round(boot_means[hi_idx], 4),
        "small_sample_caution": k < 8,
        "note": (
            "Small sample size (< 8 independent task families); "
            "bootstrap interval is wide and descriptive."
            if k < 8
            else "Family-level paired bootstrap interval."
        ),
    }


def compute_statistical_analysis(
    state: CampaignState,
    *,
    bootstrap_seed: int = 202605,
    bootstrap_resamples: int = 2000,
) -> dict[str, Any]:
    """Combine primary inference, family-level bootstrap, and uncertainty caveats (§80–§81)."""
    paired = compute_paired_comparisons(state)
    factorial = compute_factorial_analysis(state)
    prim = paired["primary_comparison"]
    raw_pairs = [
        (p["task_id"], p["task_family"], p["a_success"], p["b_success"]) for p in prim["per_task"]
    ]
    boot = _family_bootstrap_diff_ci(
        raw_pairs,
        seed=bootstrap_seed,
        resamples=bootstrap_resamples,
    )
    return {
        "primary_hypothesis_test": {
            "comparison": "S4 (graph-joint) vs S1 (diff-sequential)",
            "matched_pairs": prim["matched_pairs"],
            "rate_s4": prim["rate_a"],
            "rate_s1": prim["rate_b"],
            "absolute_rate_diff": prim["absolute_rate_diff"],
            "mcnemar_exact": prim["mcnemar_exact"],
            "family_bootstrap_ci": boot,
        },
        "secondary_comparisons": paired["secondary_comparisons"],
        "factorial_summary": {
            "complete_matched_blocks": factorial["complete_matched_blocks"],
            "mean_graph_effect": factorial["mean_graph_effect"],
            "mean_feedback_effect": factorial["mean_feedback_effect"],
            "mean_interaction": factorial["mean_interaction"],
        },
        "statistical_limitations": [
            ("Matched non-independent within-task outcomes evaluated only via paired exact tests."),
            "Related tasks are aggregated by task_family before bootstrap resampling.",
            (
                "Small held-out repair sample size constrains statistical power for "
                "small/moderate effects."
            ),
        ],
    }


def _agg_resource_stats(runs: Sequence[CampaignRunRecord]) -> dict[str, Any]:
    if not runs:
        return {"run_count": 0}
    in_toks = [r.input_tokens for r in runs if r.input_tokens is not None]
    out_toks = [r.output_tokens for r in runs if r.output_tokens is not None]
    return {
        "run_count": len(runs),
        "mean_model_calls": round(statistics.fmean(r.model_calls for r in runs), 2),
        "mean_charged_units": round(statistics.fmean(r.charged_units for r in runs), 2),
        "mean_correctness_runs": round(statistics.fmean(r.correctness_runs for r in runs), 2),
        "mean_workload_runs": round(statistics.fmean(r.workload_runs for r in runs), 2),
        "mean_diagnostic_runs": round(statistics.fmean(r.diagnostic_runs for r in runs), 2),
        "mean_wall_clock_seconds": round(statistics.fmean(r.wall_clock_seconds for r in runs), 2),
        "median_wall_clock_seconds": round(
            statistics.median(r.wall_clock_seconds for r in runs), 2
        ),
        "mean_input_tokens": round(statistics.fmean(in_toks), 1) if in_toks else None,
        "mean_output_tokens": round(statistics.fmean(out_toks), 1) if out_toks else None,
    }


def compute_resource_efficiency(state: CampaignState) -> dict[str, Any]:
    """Compare resource consumption across all runs and conditional matched successes (§82)."""
    table = _index_repair_runs(state.runs)
    all_completed = [r for r in state.runs if (not r.is_control) and _is_valid_protocol_run(r)]

    overall_by_strategy = {
        s.value: _agg_resource_stats([r for r in all_completed if r.strategy_name == s.value])
        for s in PRIMARY_STRATEGIES
    }

    s1_s4_success_pairs = [
        (row["diff-sequential"], row["graph-joint"])
        for row in table.values()
        if "diff-sequential" in row
        and "graph-joint" in row
        and row["diff-sequential"].verified_for_scope
        and row["graph-joint"].verified_for_scope
    ]

    return {
        "overall_all_completed_repair_runs": overall_by_strategy,
        "matched_successful_pairs_s1_vs_s4": {
            "pair_count": len(s1_s4_success_pairs),
            "s1_conditional": _agg_resource_stats([p[0] for p in s1_s4_success_pairs]),
            "s4_conditional": _agg_resource_stats([p[1] for p in s1_s4_success_pairs]),
            "selection_bias_disclosure": (
                "Conditional resource efficiency over jointly successful tasks excludes failed "
                "attempts and must not be interpreted independently of repair success rates."
            ),
        },
        "verified_performance_outcomes": [
            {
                "run_id": r.run_id,
                "task_id": r.task_id,
                "strategy_name": r.strategy_name,
                "dev_metric_cost": r.dev_metric_cost,
                "final_metric_cost": r.final_metric_cost,
                "final_budget": r.final_budget,
                "receipt_verified": r.receipt_verified,
            }
            for r in all_completed
            if r.verified_for_scope
        ],
    }
