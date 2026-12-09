"""End-to-end integration tests for all six CP1 scenarios, controls, and CLI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from mergeflow.evidence.reporting import write_pilot_evidence
from mergeflow.models import RunOutcome, SemanticClassification
from mergeflow.pilot.runner import compare_scenario, evaluate_scenario, run_pilot
from mergeflow.pilot.scenarios import list_scenarios


def test_all_six_scenarios_evaluate_and_classify() -> None:
    """Every scenario builds a clean Git fixture and matches its expected classification."""
    scenarios = list_scenarios()
    assert [s.scenario_id for s in scenarios] == [
        "MF-001",
        "MF-002",
        "MF-003",
        "MF-004",
        "MF-005",
        "MF-006",
    ]

    for sc in scenarios:
        res = evaluate_scenario(sc.scenario_id)
        assert res.repo_info.merge_clean is True
        assert res.interference.classification.value == sc.expected_classification


def test_controls_and_equal_cost_behavior() -> None:
    """Verify MF-004 clean control, MF-005 single-branch control, and MF-006 equal-cost tie."""
    c4 = compare_scenario("MF-004")
    assert c4.interference is not None
    assert c4.interference.classification == SemanticClassification.NO_CONFLICT_DETECTED
    assert c4.interference.run_outcome == RunOutcome.NO_REPAIR_REQUIRED
    assert c4.pair_summary["applicable_task"] is False

    c5 = compare_scenario("MF-005")
    assert c5.interference is not None
    assert c5.interference.classification == SemanticClassification.BRANCH_X_FAILURE
    assert c5.interference.run_outcome == RunOutcome.SINGLE_BRANCH_FAILURE
    assert c5.pair_summary["applicable_task"] is False

    c6 = compare_scenario("MF-006")
    assert c6.interference is not None
    assert c6.full_pool_reference is not None
    assert len(c6.full_pool_reference.feasible_candidate_ids) == 4
    # All 4 valid candidates execute the exact same query cost (2 reads)
    costs = {
        rec.eligibility.measured_query_cost
        for rec in c6.full_pool_reference.records
        if rec.candidate_id in c6.full_pool_reference.feasible_candidate_ids
    }
    assert costs == {2}
    assert c6.pair_summary["joint_vs_sequential_success"] == "tie"
    assert c6.pair_summary["joint_vs_sequential_efficiency"] == "sequential_win"


def test_pilot_run_evidence_serialization_and_no_contamination(tmp_path: Path) -> None:
    """Full pilot run produces deterministic results and writes clean artifacts."""
    bundle = run_pilot(reproducibility_runs=2)
    assert bundle.reproducibility_report["deterministic_match"] is True
    assert bundle.continuation_decision.controls_all_correct is True

    out_dir = tmp_path / "cp1_out"
    paths = write_pilot_evidence(bundle, out_dir)
    for key, p in paths.items():
        assert p.is_file(), f"Expected evidence file {key} missing at {p}"
        if p.suffix == ".json":
            data = json.loads(p.read_text(encoding="utf-8"))
            assert data

    # Verify serialized files contain no temporary directory absolute paths
    for p in paths.values():
        text = p.read_text(encoding="utf-8")
        assert "/var/folders" not in text
        assert "/tmp/mergeflow" not in text


def test_cli_cp1_commands_execute_actual_evaluations(tmp_path: Path) -> None:
    """Verify CLI scenarios list, evaluate, compare, pilot run, and invalid input handling."""
    list_res = subprocess.run(
        [sys.executable, "-m", "mergeflow", "scenarios", "list", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert list_res.returncode == 0
    listed = json.loads(list_res.stdout)
    assert len(listed) == 6

    eval_res = subprocess.run(
        [sys.executable, "-m", "mergeflow", "evaluate", "--scenario", "MF-001", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert eval_res.returncode == 0
    eval_data = json.loads(eval_res.stdout)
    assert eval_data["interference"]["classification"] == "combined_only_semantic_interference"

    cmp_res = subprocess.run(
        [sys.executable, "-m", "mergeflow", "compare", "--scenario", "MF-001", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cmp_res.returncode == 0
    cmp_data = json.loads(cmp_res.stdout)
    assert cmp_data["pair_summary"]["joint_selected"] == "MF-001-C5"

    bad_res = subprocess.run(
        [sys.executable, "-m", "mergeflow", "evaluate", "--scenario", "MF-999"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad_res.returncode == 2
