"""End-to-end CP2 integration, non-leakage, non-execution, CLI, and ablation tests."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from mergeflow.intelligence.engine import ChangeIntelligenceEngine
from mergeflow.intelligence.evaluation import run_intelligence_evaluation_suite
from mergeflow.intelligence.models import (
    AblationLevel,
    HypothesisEvidenceState,
    InteractionStatus,
    ResolutionStatus,
)
from mergeflow.models import serialize_value
from mergeflow.pilot.scenarios import get_scenario
from mergeflow.repository.git import SYNTHETIC_AUTHOR_EMAIL, SYNTHETIC_AUTHOR_NAME, run_git
from mergeflow.repository.workspace import SyntheticRepoBuilder


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "mergeflow", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_static_analysis_does_not_execute_import_side_effects_or_load_llms(tmp_path: Path) -> None:
    """Confirm static Git+AST analysis never executes repo Python code or imports LLM SDKs."""
    sentinel = tmp_path / "SENTINEL_EXECUTED.txt"
    evil_b = "def clean() -> int:\n    return 1\n"
    evil_x = (
        "from pathlib import Path\n"
        f"Path({str(sentinel)!r}).write_text('EXECUTED', encoding='utf-8')\n"
        "def clean() -> int:\n    return 2\n"
    )
    evil_y = "def other() -> int:\n    return 3\n"

    repo_dir = tmp_path / "side_effect_repo"
    info = SyntheticRepoBuilder().build_fixture_repo(
        scenario_id="sentinel_test",
        repo_dir=repo_dir,
        base_files={"evil/side.py": evil_b, "app/y.py": evil_y},
        branch_x_files={"evil/side.py": evil_x, "app/y.py": evil_y},
        branch_y_files={
            "evil/side.py": evil_b,
            "app/y.py": "from evil.side import clean\ndef other() -> int:\n    return clean()\n",
        },
    )

    res = ChangeIntelligenceEngine().analyze_repository(
        repo_dir=repo_dir,
        base_ref=info.base_sha,
        branch_x_ref=info.branch_x_sha,
        branch_y_ref=info.branch_y_sha,
        combined_ref=info.combined_sha,
    )
    assert not sentinel.exists()
    assert len(res.report.interactions) >= 1

    # Confirm no LLM SDK modules were loaded during CP2 analysis
    forbidden_modules = {"openai", "anthropic", "langgraph", "google.genai"}
    assert forbidden_modules.isdisjoint(set(sys.modules))


def test_scenario_id_rename_invariance_and_hidden_info_exclusion(tmp_path: Path) -> None:
    """Renaming scenario ID produces identical source-derived analysis without hidden info."""
    sc = get_scenario("MF-001")
    renamed = replace(sc, scenario_id="UNSEEN-RENAMED-999")

    dir_orig = tmp_path / "repo_orig"
    dir_ren = tmp_path / "repo_renamed"
    builder = SyntheticRepoBuilder()
    info_orig = builder.build_fixture_repo(
        scenario_id="fixture",
        repo_dir=dir_orig,
        base_files=sc.base_files,
        branch_x_files=sc.branch_x_files,
        branch_y_files=sc.branch_y_files,
    )
    info_ren = builder.build_fixture_repo(
        scenario_id="fixture",
        repo_dir=dir_ren,
        base_files=renamed.base_files,
        branch_x_files=renamed.branch_x_files,
        branch_y_files=renamed.branch_y_files,
    )

    engine = ChangeIntelligenceEngine()
    res_orig = engine.analyze_repository(
        repo_dir=dir_orig,
        base_ref=info_orig.base_sha,
        branch_x_ref=info_orig.branch_x_sha,
        branch_y_ref=info_orig.branch_y_sha,
        combined_ref=info_orig.combined_sha,
    )
    res_ren = engine.analyze_repository(
        repo_dir=dir_ren,
        base_ref=info_ren.base_sha,
        branch_x_ref=info_ren.branch_x_sha,
        branch_y_ref=info_ren.branch_y_sha,
        combined_ref=info_ren.combined_sha,
    )

    assert res_orig.graph.to_dict() == res_ren.graph.to_dict()
    assert serialize_value(res_orig.report.interactions) == serialize_value(
        res_ren.report.interactions
    )
    assert serialize_value(res_orig.report.investigation_context) == serialize_value(
        res_ren.report.investigation_context
    )

    ctx_json = json.dumps(serialize_value(res_orig.report.investigation_context))
    assert "final_query_budget" not in ctx_json
    assert "mf001_final_" not in ctx_json
    assert "MF-001-C5" not in ctx_json


def test_all_six_cp1_scenarios_ablation_and_runtime_reconciliation() -> None:
    """Verify all 6 CP1 scenarios, 4-level ablation, and runtime status separation."""
    suite = run_intelligence_evaluation_suite(reproducibility_runs=2)
    assert suite["reproducibility"]["deterministic_match"] is True

    full_cp1 = suite["full_runs_cp1"]
    assert set(full_cp1) == {"MF-001", "MF-002", "MF-003", "MF-004", "MF-005", "MF-006"}

    # Static MF-004 retrieves 0 interactions (disjoint users vs audit_log)
    assert full_cp1["MF-004"].report.interactions == ()
    # Static MF-005 finds shared read on stock; single-branch outcome leaves it inconclusive
    assert full_cp1["MF-005"].report.interactions[0].status == InteractionStatus.INCONCLUSIVE
    assert (
        full_cp1["MF-005"].report.interactions[0].evidence_state
        == HypothesisEvidenceState.INCONCLUSIVE
    )
    # MF-001 scenario failure is observed without pretending an unexecuted probe ran
    assert (
        full_cp1["MF-001"].report.interactions[0].status
        == InteractionStatus.SCENARIO_FAILURE_OBSERVED
    )
    assert (
        full_cp1["MF-001"].report.interactions[0].evidence_state
        == HypothesisEvidenceState.SCENARIO_FAILURE_OBSERVED
    )

    # Check supplementary unresolved SA-005 & cross-file SA-001 gains over diff_only
    supp_full = suite["ablation_summary"][AblationLevel.FULL_GRAPH.value][
        "supplementary_6_fixtures"
    ]
    supp_diff = suite["ablation_summary"][AblationLevel.DIFF_ONLY.value]["supplementary_6_fixtures"]
    assert supp_full["micro_recall"] == 1.0
    assert supp_diff["micro_recall"] == 0.0

    sa5_res = suite["full_runs_supp"]["SA-005"].report
    unres_cnt = sum(
        1
        for item in (*sa5_res.calls, *sa5_res.sql_accesses)
        if item.resolution_status == ResolutionStatus.UNRESOLVED
    )
    assert unres_cnt >= 2


def test_cp1_and_cp2_cli_commands_and_cp1_evidence_immutability(tmp_path: Path) -> None:
    """Verify CP1/CP2 CLI compatibility, read-only --repo mode, and CP1 immutability."""
    # Record hashes of CP1 evidence before CLI execution
    cp1_proto = Path("checkpoints/CP1/protocol.json").read_bytes()
    cp1_hash_before = hashlib.sha256(cp1_proto).hexdigest()

    # CP1 commands still function
    sc_list = _run_cli("scenarios", "list", "--json")
    assert sc_list.returncode == 0
    assert len(json.loads(sc_list.stdout)) == 6

    # CP2 CLI commands
    an = _run_cli("analyze", "--scenario", "MF-001", "--json")
    assert an.returncode == 0
    an_payload = json.loads(an.stdout)
    assert an_payload["interactions"][0]["status"] == "potential_interaction"

    gr = _run_cli("graph", "--scenario", "MF-001", "--json")
    assert gr.returncode == 0
    assert json.loads(gr.stdout)["summary"]["node_count"] > 0

    ctx = _run_cli("context", "--scenario", "MF-001", "--max-bytes", "3000", "--json")
    assert ctx.returncode == 0
    ctx_payload = json.loads(ctx.stdout)
    assert ctx_payload["truncation_summary"]["serialized_bytes"] <= 3000

    # Safe read-only --repo analysis outside main repo
    repo_dir = tmp_path / "external_ro_repo"
    repo_dir.mkdir()
    run_git(["init", "-b", "main"], cwd=repo_dir)
    run_git(["config", "user.name", SYNTHETIC_AUTHOR_NAME], cwd=repo_dir)
    run_git(["config", "user.email", SYNTHETIC_AUTHOR_EMAIL], cwd=repo_dir)
    run_git(["config", "commit.gpgsign", "false"], cwd=repo_dir)
    (repo_dir / "mod.py").write_text("def a():\n    return 1\n", encoding="utf-8")
    run_git(["add", "-A"], cwd=repo_dir)
    run_git(["commit", "-m", "base"], cwd=repo_dir)
    b_sha = run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()

    run_git(["checkout", "-b", "fx", b_sha], cwd=repo_dir)
    (repo_dir / "mod.py").write_text(
        "def a():\n    return 2\ndef b():\n    return a()\n", encoding="utf-8"
    )
    run_git(["add", "-A"], cwd=repo_dir)
    run_git(["commit", "-m", "x"], cwd=repo_dir)
    x_sha = run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()

    run_git(["checkout", "-b", "fy", b_sha], cwd=repo_dir)
    (repo_dir / "mod.py").write_text(
        "def a():\n    return 1\ndef c():\n    return a()\n", encoding="utf-8"
    )
    run_git(["add", "-A"], cwd=repo_dir)
    run_git(["commit", "-m", "y"], cwd=repo_dir)

    ro_cli = _run_cli(
        "analyze",
        "--repo",
        str(repo_dir),
        "--base",
        b_sha,
        "--branch-x",
        x_sha,
        "--branch-y",
        "fy",
        "--json",
    )
    assert ro_cli.returncode == 0
    assert json.loads(ro_cli.stdout)["revisions"]["B"] == b_sha

    cp1_hash_after = hashlib.sha256(Path("checkpoints/CP1/protocol.json").read_bytes()).hexdigest()
    assert cp1_hash_before == cp1_hash_after
