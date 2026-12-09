"""Tests for CP4 communication integrity, measurement compatibility, and non-fallback."""

from __future__ import annotations

import pytest

from mergeflow.errors import ExecutionUnavailableError
from mergeflow.execution.integrity import (
    run_communication_integrity_probes,
    run_measurement_compatibility_check,
)
from mergeflow.execution.models import ExecutionPolicy
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.runner import HardenedCandidateExecutionRunner
from mergeflow.pilot.scenarios import get_scenario


def test_communication_integrity_probes_all_pass() -> None:
    """All 8 IPC & evaluator integrity attack/crash probes pass in subprocess transport."""
    report = run_communication_integrity_probes(use_subprocess_transport=True)
    assert report["checkpoint"] == "CP4"
    assert report["all_passed"] is True
    assert report["checks_passed"] == report["checks_total"] == 8
    by_name = {c["name"]: c["passed"] for c in report["checks"]}
    assert by_name["forged_success_message_rejected"] is True
    assert by_name["malformed_json_rejected"] is True
    assert by_name["oversized_message_rejected"] is True
    assert by_name["out_of_sequence_rejected"] is True
    assert by_name["broker_blocks_counter_reset_and_pragma"] is True
    assert by_name["incorrect_app_output_rejected_externally"] is True
    assert by_name["candidate_crash_distinguished_from_evaluator_failure"] is True
    assert by_name["hidden_final_defs_absent_from_worker"] is True


def test_measurement_compatibility_matches_cp1_across_all_scenarios() -> None:
    """CP4 SQLiteResourceBroker query counts match CP1 QueryCounter exactly."""
    compat = run_measurement_compatibility_check(use_subprocess_transport=True)
    assert compat["all_compatible"] is True
    assert compat["convention_id"] == "cp4-broker-query-count-v1"
    assert len(compat["broker_cases"]) == 4
    assert len(compat["scenario_comparisons"]) == 6
    for row in compat["scenario_comparisons"]:
        assert row["xy_exact_match"] is True
        if row["repaired_reference"] is not None:
            assert row["repaired_reference"]["exact_match"] is True


def test_hardened_runner_refuses_execution_when_docker_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HardenedCandidateExecutionRunner never falls back to host when Docker is missing."""
    import shutil

    real_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda cmd: None if cmd == "docker" else real_which(cmd))

    task, _ = build_sanitized_task_export("MF-001")
    sc = get_scenario("MF-001")
    c5 = next(c for c in sc.candidates if c.metadata.candidate_id == "MF-001-C5")
    runner = HardenedCandidateExecutionRunner(policy=ExecutionPolicy())
    caps = runner.inspect_capabilities()
    assert caps.ready_for_live_execution is False
    with pytest.raises(ExecutionUnavailableError):
        runner.run_dev_correctness(
            task=task,
            candidate_id="MF-001-C5",
            parent_ref=str(task.revisions["XY"]),
            patch_diff=c5.patch_diff,
            patch_hash=c5.metadata.patch_hash,
        )
