"""CP0/CP1 smoke tests for the MergeFlow AI package and CLI."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import mergeflow
from mergeflow import cli


def _run_module_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "mergeflow", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _installed_cli_path() -> Path:
    bin_dir = Path(sys.executable).parent
    for name in ("mergeflow", "mergeflow.exe"):
        candidate = bin_dir / name
        if candidate.is_file():
            return candidate
    return bin_dir / "mergeflow"


def test_package_metadata_exposed() -> None:
    """Verify package imports and exposes expected metadata."""
    assert mergeflow.__version__ == "0.1.0rc3"
    assert mergeflow.PROJECT_NAME == "MergeFlow AI"
    assert mergeflow.CURRENT_CHECKPOINT == "FINAL-CORRECTIONS"


def test_module_cli_help_and_version() -> None:
    """Verify --help and --version via python -m mergeflow."""
    help_result = _run_module_cli("--help")
    assert help_result.returncode == 0
    assert "status" in help_result.stdout
    assert "doctor" in help_result.stdout
    assert "pilot" in help_result.stdout
    assert "--version" in help_result.stdout

    version_result = _run_module_cli("--version")
    assert version_result.returncode == 0
    assert "0.1.0rc3" in version_result.stdout


def test_module_cli_no_subcommand_prints_help() -> None:
    """Running mergeflow without arguments should display help cleanly."""
    result = _run_module_cli()
    assert result.returncode == 0
    assert "usage: mergeflow" in result.stdout


def test_module_cli_status_text_and_json() -> None:
    """Verify status command outputs project identity, version, and checkpoint state."""
    text_result = _run_module_cli("status")
    assert text_result.returncode == 0
    assert "MergeFlow AI" in text_result.stdout
    assert "0.1.0rc3" in text_result.stdout
    assert "FINAL-CORRECTIONS" in text_result.stdout
    assert "implemented" in text_result.stdout.lower()

    json_result = _run_module_cli("status", "--json")
    assert json_result.returncode == 0
    payload = json.loads(json_result.stdout)
    assert payload == {
        "project_name": "MergeFlow AI",
        "package_version": "0.1.0rc3",
        "current_checkpoint": "FINAL-CORRECTIONS",
        "initialization_status": cli.INITIALIZATION_STATUS,
    }


def test_module_cli_doctor_structured_checks() -> None:
    """Verify doctor command reports all required environment checks."""
    text_result = _run_module_cli("doctor")
    assert text_result.returncode == 0
    assert "Environment Doctor" in text_result.stdout

    json_result = _run_module_cli("doctor", "--json")
    assert json_result.returncode == 0
    payload = json.loads(json_result.stdout)
    assert payload["overall_status"] == "ok"

    checks_by_name = {item["name"]: item for item in payload["checks"]}
    expected_names = {
        "python_version",
        "operating_system",
        "cpu_architecture",
        "git",
        "sqlite",
        "virtual_env",
    }
    assert set(checks_by_name) == expected_names
    for check in checks_by_name.values():
        assert check["status"] in {"ok", "warn"}
        assert check["value"]
        assert check["detail"]


def test_doctor_reports_missing_git_as_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify doctor exits non-zero and reports missing git explicitly."""
    original_which = shutil.which

    def fake_which(cmd: str) -> str | None:
        if cmd == "git":
            return None
        return original_which(cmd)

    monkeypatch.setattr(shutil, "which", fake_which)
    exit_code = cli.main(["doctor", "--json"])
    captured = capsys.readouterr()

    assert exit_code == 1
    payload = json.loads(captured.out)
    assert payload["overall_status"] == "fail"
    checks_by_name = {item["name"]: item for item in payload["checks"]}
    assert checks_by_name["git"]["status"] == "missing"


def test_invalid_subcommand_exits_nonzero() -> None:
    """Verify unknown subcommands fail with standard argparse exit code 2."""
    result = _run_module_cli("unknown-cmd")
    assert result.returncode == 2
    assert "invalid choice" in result.stderr


def test_installed_console_entrypoint() -> None:
    """Verify the installed mergeflow console script works for version, status, and doctor."""
    cli_path = _installed_cli_path()
    assert cli_path.is_file(), f"Installed entrypoint not found at {cli_path}"

    version_result = subprocess.run(
        [str(cli_path), "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert version_result.returncode == 0
    assert "0.1.0rc3" in version_result.stdout

    status_result = subprocess.run(
        [str(cli_path), "status"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert status_result.returncode == 0
    assert "MergeFlow AI" in status_result.stdout

    doctor_result = subprocess.run(
        [str(cli_path), "doctor", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert doctor_result.returncode == 0
    payload = json.loads(doctor_result.stdout)
    assert payload["overall_status"] == "ok"
