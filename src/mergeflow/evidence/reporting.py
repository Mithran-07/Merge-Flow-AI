"""Structured JSON and CSV evidence writers (sanitized for public repositories)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from mergeflow.models import serialize_value
from mergeflow.pilot.runner import PilotRunBundle


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(serialize_value(payload), indent=2) + "\n", encoding="utf-8")


def write_pilot_evidence(bundle: PilotRunBundle, output_dir: Path) -> dict[str, Path]:
    """Write protocol, raw revision/candidate/policy outputs, CSV summary, and reproducibility."""
    output_dir.mkdir(parents=True, exist_ok=True)
    results_dir = output_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    protocol_path = output_dir / "protocol.json"
    _write_json(protocol_path, bundle.protocol_manifest)

    revision_rows = [
        {
            "scenario_id": comp.scenario_id,
            "title": comp.title,
            "revisions": serialize_value(comp.revisions),
            "interference": serialize_value(comp.interference),
        }
        for comp in bundle.comparisons
    ]
    revision_path = results_dir / "revision_results.json"
    _write_json(revision_path, revision_rows)

    candidate_rows = [
        {
            "scenario_id": comp.scenario_id,
            "full_pool_reference": serialize_value(comp.full_pool_reference),
            "policy_candidates": {
                pname: serialize_value(pres.candidate_records)
                for pname, pres in comp.policy_results.items()
            },
        }
        for comp in bundle.comparisons
    ]
    candidate_path = results_dir / "candidate_results.json"
    _write_json(candidate_path, candidate_rows)

    policy_payload = {
        "protocol_version": bundle.protocol_manifest["protocol_version"],
        "protocol_sha256": bundle.protocol_manifest["protocol_sha256"],
        "environment": bundle.environment_metadata,
        "continuation_decision": serialize_value(bundle.continuation_decision),
        "scenarios": [
            {
                "scenario_id": comp.scenario_id,
                "title": comp.title,
                "is_repair_control": comp.is_repair_control,
                "control_expectation": comp.control_expectation,
                "baseline_a": serialize_value(comp.baseline_a),
                "policy_results": serialize_value(comp.policy_results),
                "pair_summary": serialize_value(comp.pair_summary),
            }
            for comp in bundle.comparisons
        ],
        "sensitivity_results": bundle.sensitivity_results,
    }
    policy_path = results_dir / "policy_comparison.json"
    _write_json(policy_path, policy_payload)

    repro_path = results_dir / "reproducibility.json"
    _write_json(repro_path, bundle.reproducibility_report)

    summary_path = results_dir / "summary.csv"
    fieldnames = [
        "scenario_id",
        "title",
        "is_repair_control",
        "classification",
        "q_base",
        "q_x",
        "q_y",
        "q_xy",
        "interaction_contrast",
        "dev_query_budget",
        "applicable_task",
        "sequential_selected",
        "sequential_final_outcome",
        "sequential_units",
        "joint_selected",
        "joint_final_outcome",
        "joint_units",
        "success_comparison",
        "efficiency_comparison",
    ]
    with summary_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for comp in bundle.comparisons:
            ia = comp.interference
            pc = ia.performance_contrast if ia else None
            seq = comp.policy_results.get("baseline_c_strong_sequential")
            jnt = comp.policy_results.get("policy_d_joint_feedback")
            writer.writerow(
                {
                    "scenario_id": comp.scenario_id,
                    "title": comp.title,
                    "is_repair_control": comp.is_repair_control,
                    "classification": ia.classification.value if ia else "",
                    "q_base": pc.q_base if pc else "",
                    "q_x": pc.q_x if pc else "",
                    "q_y": pc.q_y if pc else "",
                    "q_xy": pc.q_xy if pc else "",
                    "interaction_contrast": pc.interaction_contrast if pc else "",
                    "dev_query_budget": pc.query_budget if pc else "",
                    "applicable_task": comp.pair_summary.get("applicable_task", False),
                    "sequential_selected": seq.selected_candidate_id if seq else "",
                    "sequential_final_outcome": (
                        seq.final_evaluation.outcome.value
                        if seq and seq.final_evaluation
                        else (seq.search_outcome.value if seq else "")
                    ),
                    "sequential_units": seq.budget_usage.total_units_charged if seq else 0,
                    "joint_selected": jnt.selected_candidate_id if jnt else "",
                    "joint_final_outcome": (
                        jnt.final_evaluation.outcome.value
                        if jnt and jnt.final_evaluation
                        else (jnt.search_outcome.value if jnt else "")
                    ),
                    "joint_units": jnt.budget_usage.total_units_charged if jnt else 0,
                    "success_comparison": comp.pair_summary.get("joint_vs_sequential_success", ""),
                    "efficiency_comparison": comp.pair_summary.get(
                        "joint_vs_sequential_efficiency", ""
                    ),
                }
            )

    return {
        "protocol_json": protocol_path,
        "revision_results": revision_path,
        "candidate_results": candidate_path,
        "policy_comparison": policy_path,
        "summary_csv": summary_path,
        "reproducibility": repro_path,
    }
