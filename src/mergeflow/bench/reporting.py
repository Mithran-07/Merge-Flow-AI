"""Campaign analysis exporters, summary.csv generator, and receipt verifier (§97)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from mergeflow.agents.reporting import _redact_personal_paths
from mergeflow.bench.metrics import extract_representative_trajectories
from mergeflow.bench.models import CampaignRunStatus, CampaignState
from mergeflow.bench.runner import load_campaign_state
from mergeflow.bench.statistics import (
    compute_denominators_and_strategy_summary,
    compute_factorial_analysis,
    compute_paired_comparisons,
    compute_resource_efficiency,
    compute_statistical_analysis,
)
from mergeflow.models import serialize_value
from mergeflow.verification.receipts import verify_receipt


def _write_clean_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = _redact_personal_paths(serialize_value(payload))
    path.write_text(json.dumps(cleaned, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return path


def verify_campaign_receipts(campaign_dir: Path, state: CampaignState) -> dict[str, Any]:
    """Independently verify every receipt recorded in a campaign directory."""
    records: list[dict[str, Any]] = []
    valid_cnt = 0
    for r in state.runs:
        if not r.receipt_id or not r.artifact_location:
            continue
        run_dir = campaign_dir / r.artifact_location
        rcpt_path = run_dir / "receipt.json"
        if not rcpt_path.is_file():
            records.append(
                {
                    "run_id": r.run_id,
                    "receipt_id": r.receipt_id,
                    "status": "ARTIFACT_MISSING",
                    "valid": False,
                }
            )
            continue
        ver = verify_receipt(rcpt_path, base_dir=run_dir)
        if ver.valid:
            valid_cnt += 1
        records.append(
            {
                "run_id": r.run_id,
                "task_id": r.task_id,
                "strategy_name": r.strategy_name,
                "receipt_id": ver.receipt_id,
                "status": ver.status.value,
                "valid": ver.valid,
                "recomputed_verified_for_scope": ver.recomputed_verified_for_scope,
                "failures": list(ver.failures),
            }
        )
    return {
        "total_receipts_checked": len(records),
        "valid_receipts": valid_cnt,
        "all_valid": len(records) == valid_cnt,
        "records": records,
    }


def build_failure_analysis(state: CampaignState) -> dict[str, Any]:
    """Aggregate CP5 failure taxonomy counts and representative trajectories (§84–§85)."""
    primary_counts: dict[str, int] = {}
    all_factor_counts: dict[str, int] = {}
    per_run_failures: list[dict[str, Any]] = []

    for r in state.runs:
        if r.verified_for_scope or (
            r.is_control and r.status == CampaignRunStatus.COMPLETED and not r.failure_categories
        ):
            continue
        if r.failure_categories:
            earliest = r.failure_categories[0]
            primary_counts[earliest] = primary_counts.get(earliest, 0) + 1
            for fcat in r.failure_categories:
                all_factor_counts[fcat] = all_factor_counts.get(fcat, 0) + 1
        per_run_failures.append(
            {
                "run_id": r.run_id,
                "task_id": r.task_id,
                "strategy_name": r.strategy_name,
                "is_control": r.is_control,
                "status": r.status.value,
                "termination_reason": r.termination_reason,
                "run_outcome": r.run_outcome,
                "earliest_failure": r.failure_categories[0] if r.failure_categories else None,
                "all_failure_factors": list(r.failure_categories),
                "error_detail": r.error_detail,
            }
        )

    return {
        "campaign_id": state.campaign_id,
        "unsuccessful_or_incomplete_runs": len(per_run_failures),
        "earliest_failure_distribution": dict(sorted(primary_counts.items())),
        "all_contributing_factor_counts": dict(sorted(all_factor_counts.items())),
        "representative_trajectories": extract_representative_trajectories(state.runs),
        "per_run_classification": per_run_failures,
    }


def write_campaign_summary_csv(state: CampaignState, out_path: Path) -> Path:
    """Write deterministic machine-readable ``summary.csv`` across all campaign runs."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "run_id",
        "task_id",
        "task_family",
        "is_control",
        "block_index",
        "strategy_name",
        "status",
        "verified_for_scope",
        "dev_correctness_passed",
        "dev_joint_eligible",
        "applicable_proposals",
        "total_proposals",
        "model_calls",
        "charged_units",
        "correctness_runs",
        "workload_runs",
        "diagnostic_runs",
        "input_tokens",
        "output_tokens",
        "wall_clock_seconds",
        "dev_metric_cost",
        "final_metric_cost",
        "final_budget",
        "termination_reason",
        "run_outcome",
        "earliest_failure",
        "receipt_id",
        "receipt_verified",
    ]
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in state.runs:
            writer.writerow(
                {
                    "run_id": r.run_id,
                    "task_id": r.task_id,
                    "task_family": r.task_family,
                    "is_control": r.is_control,
                    "block_index": r.block_index,
                    "strategy_name": r.strategy_name,
                    "status": r.status.value,
                    "verified_for_scope": r.verified_for_scope,
                    "dev_correctness_passed": r.dev_correctness_passed,
                    "dev_joint_eligible": r.dev_joint_eligible,
                    "applicable_proposals": r.applicable_proposals,
                    "total_proposals": r.total_proposals,
                    "model_calls": r.model_calls,
                    "charged_units": r.charged_units,
                    "correctness_runs": r.correctness_runs,
                    "workload_runs": r.workload_runs,
                    "diagnostic_runs": r.diagnostic_runs,
                    "input_tokens": r.input_tokens,
                    "output_tokens": r.output_tokens,
                    "wall_clock_seconds": r.wall_clock_seconds,
                    "dev_metric_cost": r.dev_metric_cost,
                    "final_metric_cost": r.final_metric_cost,
                    "final_budget": r.final_budget,
                    "termination_reason": r.termination_reason,
                    "run_outcome": r.run_outcome,
                    "earliest_failure": (r.failure_categories[0] if r.failure_categories else ""),
                    "receipt_id": r.receipt_id or "",
                    "receipt_verified": r.receipt_verified,
                }
            )
    return out_path


def analyze_and_export_campaign(
    *,
    campaign_dir: Path,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Compute all CP5 statistical & failure analyses and export clean JSON/CSV files."""
    state = load_campaign_state(campaign_dir)
    dest = output_dir or campaign_dir
    dest.mkdir(parents=True, exist_ok=True)

    status_doc = {
        "campaign_id": state.campaign_id,
        "protocol_id": state.protocol_id,
        "protocol_sha256": state.protocol_sha256,
        "dataset_sha256": state.dataset_sha256,
        "model_identifier": state.model_identifier,
        "model_digest": state.model_digest,
        "execution_backend": state.execution_backend,
        "scheduled_total": len(state.runs),
        "completed_valid_total": sum(
            1 for r in state.runs if r.status.value in {"COMPLETED", "FAILED_AGENT"}
        ),
        "cumulative_wall_clock_seconds": state.cumulative_wall_clock_seconds,
        "cumulative_charged_units": state.cumulative_charged_units,
        "stopped_due_to_limit": state.stopped_due_to_limit,
        "runs": serialize_value(state.runs),
    }
    strat_doc = compute_denominators_and_strategy_summary(state)
    paired_doc = compute_paired_comparisons(state)
    fact_doc = compute_factorial_analysis(state)
    stat_doc = compute_statistical_analysis(state)
    eff_doc = compute_resource_efficiency(state)
    fail_doc = build_failure_analysis(state)
    rcpt_doc = verify_campaign_receipts(campaign_dir, state)

    files = {
        "campaign_status": _write_clean_json(dest / "campaign_status.json", status_doc),
        "strategy_results": _write_clean_json(dest / "strategy_results.json", strat_doc),
        "paired_comparisons": _write_clean_json(dest / "paired_comparisons.json", paired_doc),
        "factorial_analysis": _write_clean_json(dest / "factorial_analysis.json", fact_doc),
        "statistical_analysis": _write_clean_json(dest / "statistical_analysis.json", stat_doc),
        "resource_efficiency": _write_clean_json(dest / "resource_efficiency.json", eff_doc),
        "failure_analysis": _write_clean_json(dest / "failure_analysis.json", fail_doc),
        "receipt_verification": _write_clean_json(dest / "receipt_verification.json", rcpt_doc),
        "summary_csv": write_campaign_summary_csv(state, dest / "summary.csv"),
    }

    return {
        "campaign_id": state.campaign_id,
        "strategy_results": strat_doc,
        "paired_comparisons": paired_doc,
        "factorial_analysis": fact_doc,
        "statistical_analysis": stat_doc,
        "resource_efficiency": eff_doc,
        "failure_analysis": fail_doc,
        "receipt_verification": rcpt_doc,
        "exported_files": {k: str(v) for k, v in files.items()},
    }


def render_campaign_markdown_report(analysis: dict[str, Any]) -> str:
    """Render concise Markdown scientific campaign report from analyzed JSON output."""
    sr = analysis["strategy_results"]
    paired = analysis["paired_comparisons"]["primary_comparison"]
    fact = analysis["factorial_analysis"]
    rcpt = analysis["receipt_verification"]
    lines = [
        f"# MergeFlow-Bench Campaign Report (`{analysis['campaign_id']}`)",
        "",
        f"- **Protocol ID / SHA-256:** `{sr['protocol_id']}` / `{sr['protocol_sha256'][:16]}`",
        f"- **Dataset SHA-256:** `{sr['dataset_sha256'][:16]}`",
        f"- **Control Accuracy:** "
        f"`{sr['control_correctly_classified']}/{sr['control_completed_total']}` "
        f"(`{sr['control_accuracy']}`)",
        f"- **Receipts Verified:** `{rcpt['valid_receipts']}/{rcpt['total_receipts_checked']}` "
        f"(`all_valid={rcpt['all_valid']}`)",
        "",
        "## Strategy Summary",
    ]
    for sname, sdata in sr["strategies"].items():
        lines.append(
            f"- `{sname}`: verified=`{sdata['independently_verified_repairs']}/"
            f"{sdata['scheduled_tasks']}`, applicable=`{sdata['applicable_proposals']}/"
            f"{sdata['total_candidate_proposals']}`, units=`{sdata['total_charged_units']}`"
        )
    lines.extend(
        [
            "",
            "## Primary Paired & Factorial Effects (S4 vs S1)",
            f"- Matched pairs: `{paired['matched_pairs']}` | S4 wins=`{paired['a_wins_b_fails']}`, "
            f"S1 wins=`{paired['b_wins_a_fails']}`, both ok=`{paired['both_succeed']}`, "
            f"both fail=`{paired['both_fail']}`",
            f"- Absolute diff: `{paired['absolute_rate_diff']}` | McNemar p: "
            f"`{paired['mcnemar_exact']['p_value']}`",
            f"- Factorial mean effects (n={fact['complete_matched_blocks']}): "
            f"graph=`{fact['mean_graph_effect']}`, feedback=`{fact['mean_feedback_effect']}`, "
            f"interaction=`{fact['mean_interaction']}`",
        ]
    )
    return "\n".join(lines) + "\n"
