"""End-to-end CLI integration tests for MergeFlow-Bench commands and CP1–CP4 regressions."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from mergeflow.bench.protocol import freeze_campaign_protocol, save_protocol
from mergeflow.cli import main


def test_cli_scenarios_list_preserved_and_bench_list_inspect_safe(capsys) -> None:
    rc_s = main(["scenarios", "list", "--json"])
    assert rc_s == 0
    s_data = json.loads(capsys.readouterr().out)
    assert len(s_data) == 6

    rc_bl = main(["bench", "list", "--json"])
    assert rc_bl == 0
    b_data = json.loads(capsys.readouterr().out)
    assert b_data["total_tasks"] == 18

    rc_bi = main(["bench", "inspect", "--task", "MF-010", "--json"])
    assert rc_bi == 0
    raw_insp = capsys.readouterr().out
    insp = json.loads(raw_insp)
    assert insp["task_id"] == "MF-010"
    assert insp["dataset_split"] == "held_out"
    assert "MF-010-REF" not in raw_insp
    assert "mf010_final_mixed_case" not in raw_insp


def test_cli_bench_plan_validate_run_resume_analyze_report(capsys) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        plan_out = tmp_path / "plan.json"
        rc_plan = main(
            [
                "bench",
                "plan",
                "--split",
                "held-out",
                "--tasks",
                "MF-012",
                "--seed",
                "2026",
                "--output",
                str(plan_out),
                "--json",
            ]
        )
        assert rc_plan == 0
        plan_doc = json.loads(capsys.readouterr().out)
        assert plan_doc["planning_only"] is True
        assert plan_doc["executed_runs"] == 0
        assert plan_doc["scheduled_runs_count"] >= 4

        rc_val = main(
            ["bench", "validate", "--task", "MF-009", "--backend", "subprocess", "--json"]
        )
        assert rc_val == 0
        val_doc = json.loads(capsys.readouterr().out)
        assert val_doc["status_counts"]["VALIDATED"] == 1

        proto = freeze_campaign_protocol(
            protocol_id="cli-e2e-proto",
            selected_task_ids=("MF-009",),
            control_task_ids=("MF-004",),
        )
        proto_path = tmp_path / "proto.json"
        camp_dir = tmp_path / "camp"
        save_protocol(proto, proto_path)

        rc_run = main(
            [
                "bench",
                "run",
                "--protocol",
                str(proto_path),
                "--campaign-dir",
                str(camp_dir),
                "--max-runs",
                "2",
                "--mock",
                "--json",
            ]
        )
        assert rc_run == 0
        _ = capsys.readouterr()

        rc_res = main(
            [
                "bench",
                "resume",
                "--campaign-dir",
                str(camp_dir),
                "--mock",
                "--json",
            ]
        )
        assert rc_res == 0
        res_doc = json.loads(capsys.readouterr().out)
        assert res_doc["strategy_results"]["repair_scheduled_total"] == 4
        assert res_doc["strategy_results"]["control_correctly_classified"] == 1

        rc_ana = main(["bench", "analyze", "--campaign-dir", str(camp_dir), "--json"])
        assert rc_ana == 0
        ana_doc = json.loads(capsys.readouterr().out)
        assert "paired_comparisons" in ana_doc

        md_out = tmp_path / "report.md"
        rc_rep = main(
            ["bench", "report", "--campaign-dir", str(camp_dir), "--output", str(md_out), "--json"]
        )
        assert rc_rep == 0
        _ = capsys.readouterr()
        assert md_out.is_file()
