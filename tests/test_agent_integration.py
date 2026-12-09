"""End-to-end CLI, live-refusal, reproducibility, and CP0-CP2 preservation tests."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from mergeflow.agents.reporting import write_cp3_evidence


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "mergeflow", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_agent_cli_doctor_providers_mock_run_compare_report_and_live_refusal(
    tmp_path: Path,
) -> None:
    """Exercise all CP3 CLI subcommands and ensure live mode refuses without execution runtime."""
    cp1_before = hashlib.sha256(Path("checkpoints/CP1/protocol.json").read_bytes()).hexdigest()
    cp2_before = hashlib.sha256(Path("checkpoints/CP2/verification.json").read_bytes()).hexdigest()

    doc = _run_cli("agent", "doctor", "--json")
    assert doc.returncode == 0
    doc_pay = json.loads(doc.stdout)
    assert doc_pay["current_checkpoint"] == "FINAL-CORRECTIONS"
    assert doc_pay["evaluators"]["development_evaluator_ready"] is True

    prov = _run_cli("agent", "providers", "--json")
    assert prov.returncode == 0
    assert any(p["name"] == "mock" for p in json.loads(prov.stdout)["providers"])

    # Mock run + report persistence
    out_runs = tmp_path / "runs"
    run_res = _run_cli(
        "agent",
        "run",
        "--scenario",
        "MF-001",
        "--provider",
        "mock",
        "--strategy",
        "graph-joint",
        "--output-dir",
        str(out_runs),
        "--json",
    )
    assert run_res.returncode == 0
    run_pay = json.loads(run_res.stdout)
    assert run_pay["is_mock_run"] is True
    assert run_pay["final_state"] == "VERIFIED_FOR_SCOPE"

    rep = _run_cli(
        "agent",
        "report",
        "--run-id",
        run_pay["run_id"],
        "--runs-dir",
        str(out_runs),
        "--json",
    )
    assert rep.returncode == 0
    assert json.loads(rep.stdout)["manifest"]["run_id"] == run_pay["run_id"]

    # Matched strategy comparison via CLI
    cmp_res = _run_cli("agent", "compare", "--scenario", "MF-006", "--provider", "mock", "--json")
    assert cmp_res.returncode == 0
    assert len(json.loads(cmp_res.stdout)["summary"]) == 4

    # Live ollama run MUST cleanly refuse when required execution image/runtime is missing
    live_refuse = _run_cli(
        "agent",
        "run",
        "--scenario",
        "MF-001",
        "--provider",
        "ollama",
        "--strategy",
        "graph-joint",
        "--container-image",
        "python:3.11-nonexistent-refusal-test",
        "--json",
    )
    assert live_refuse.returncode == 4
    pay = json.loads(live_refuse.stdout)
    assert pay["final_state"] in {"EXECUTION_UNAVAILABLE", "PROVIDER_FAILURE"}
    assert pay["is_mock_run"] is False

    # Historical CP1 & CP2 evidence unchanged
    assert (
        hashlib.sha256(Path("checkpoints/CP1/protocol.json").read_bytes()).hexdigest() == cp1_before
    )
    assert (
        hashlib.sha256(Path("checkpoints/CP2/verification.json").read_bytes()).hexdigest()
        == cp2_before
    )


def test_cp3_evidence_writer_and_deterministic_reproducibility(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Confirm deterministic 2-run mock reproducibility and CP3 evidence generation."""
    real_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda cmd: None if cmd == "docker" else real_which(cmd))
    summary = write_cp3_evidence(tmp_path / "cp3_ev", reproducibility_runs=2)
    assert summary["deterministic_match"] is True
    repro = json.loads((tmp_path / "cp3_ev" / "results" / "reproducibility.json").read_text())
    assert repro["deterministic_match"] is True
    assert repro["runs_executed"] == 2
