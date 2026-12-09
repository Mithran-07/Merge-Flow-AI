"""Campaign scheduling, persistence, resume, retry, and cap tests (§94)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from mergeflow.bench.models import CampaignRunStatus
from mergeflow.bench.protocol import (
    freeze_campaign_protocol,
    load_protocol,
    save_protocol,
    verify_protocol_hash,
)
from mergeflow.bench.reporting import analyze_and_export_campaign
from mergeflow.bench.runner import ResumableCampaignRunner, load_campaign_state
from mergeflow.bench.scheduler import PRIMARY_STRATEGIES, build_matched_execution_schedule
from mergeflow.errors import ExecutionUnavailableError


def test_frozen_protocol_hash_and_tamper_detection() -> None:
    p1 = freeze_campaign_protocol(
        protocol_id="test-proto",
        selected_task_ids=("MF-001", "MF-009"),
        control_task_ids=("MF-004",),
    )
    assert verify_protocol_hash(p1) is True

    with tempfile.TemporaryDirectory() as tmp:
        path = save_protocol(p1, Path(tmp) / "proto.json")
        loaded = load_protocol(path)
        assert loaded.protocol_sha256 == p1.protocol_sha256

        # Tamper budget without updating hash
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["candidate_budget"] = 99
        path.write_text(json.dumps(raw), encoding="utf-8")
        tampered = load_protocol(path)
        assert verify_protocol_hash(tampered) is False


def test_seeded_balanced_schedule_order_reproducibility() -> None:
    proto = freeze_campaign_protocol(
        protocol_id="sched-test",
        selected_task_ids=("MF-001", "MF-002", "MF-003", "MF-006"),
        control_task_ids=("MF-004",),
        order_seed=12345,
    )
    s1 = build_matched_execution_schedule(proto)
    s2 = build_matched_execution_schedule(proto)
    assert [r.run_id for r in s1] == [r.run_id for r in s2]
    assert len(s1) == 17  # 4 tasks * 4 strategies + 1 control

    # Every block covers all 4 strategies and avoids fixed S4 position across all blocks
    first_strats_per_block = [s1[i * 4].strategy_name for i in range(4)]
    assert len(set(first_strats_per_block)) == 4
    for i in range(4):
        block_strats = {r.strategy_name for r in s1[i * 4 : i * 4 + 4]}
        assert block_strats == {s.value for s in PRIMARY_STRATEGIES}


def test_resumable_runner_partial_run_idempotent_resume_and_mismatch_rejection() -> None:
    proto = freeze_campaign_protocol(
        protocol_id="mock-resume-proto",
        selected_task_ids=("MF-001", "MF-009"),
        control_task_ids=("MF-004",),
        max_live_runs=20,
    )
    with tempfile.TemporaryDirectory() as tmp:
        camp_dir = Path(tmp) / "camp1"
        proto_path = Path(tmp) / "proto.json"
        save_protocol(proto, proto_path)

        runner = ResumableCampaignRunner(mock_mode=True)
        part_state = runner.execute_campaign(
            protocol_path=proto_path,
            campaign_dir=camp_dir,
            max_runs_this_invocation=3,
        )
        assert part_state.stopped_due_to_limit == "max_runs_this_invocation_reached"
        finished_first = [
            r
            for r in part_state.runs
            if r.status in {CampaignRunStatus.COMPLETED, CampaignRunStatus.FAILED_AGENT}
        ]
        assert len(finished_first) == 3
        saved_timestamps = {r.run_id: (r.start_timestamp, r.end_timestamp) for r in finished_first}

        # Resume completes remaining 6 runs WITHOUT re-running first 3
        full_state = runner.execute_campaign(
            protocol_path=proto_path,
            campaign_dir=camp_dir,
            resume=True,
        )
        assert all(
            r.status in {CampaignRunStatus.COMPLETED, CampaignRunStatus.FAILED_AGENT}
            for r in full_state.runs
        )
        for r in full_state.runs:
            if r.run_id in saved_timestamps:
                assert (r.start_timestamp, r.end_timestamp) == saved_timestamps[r.run_id]

        # Idempotent extra resume does zero new work
        again = runner.execute_campaign(
            protocol_path=proto_path,
            campaign_dir=camp_dir,
            resume=True,
        )
        assert again.runs == full_state.runs

        # Analysis export matches campaign totals and preserves raw artifacts
        analysis = analyze_and_export_campaign(campaign_dir=camp_dir)
        assert analysis["strategy_results"]["repair_scheduled_total"] == 8
        assert analysis["strategy_results"]["control_correctly_classified"] == 1
        assert (camp_dir / "summary.csv").is_file()

        # Protocol mismatch rejection on resume
        bad_proto = freeze_campaign_protocol(
            protocol_id="mock-resume-proto",
            selected_task_ids=("MF-001", "MF-009"),
            control_task_ids=("MF-004",),
            model_identifier="different-model:7b",
        )
        bad_path = Path(tmp) / "bad_proto.json"
        save_protocol(bad_proto, bad_path)
        with pytest.raises(ValueError, match="mismatch"):
            runner.execute_campaign(
                protocol_path=bad_path,
                campaign_dir=camp_dir,
                resume=True,
            )


def test_infra_retry_recovery_and_campaign_budget_caps() -> None:
    proto = freeze_campaign_protocol(
        protocol_id="retry-cap-proto",
        selected_task_ids=("MF-009",),
        control_task_ids=(),
        max_live_runs=2,
        max_infra_retries_per_run=1,
    )
    with tempfile.TemporaryDirectory() as tmp:
        camp_dir = Path(tmp) / "camp_retry"
        proto_path = Path(tmp) / "proto.json"
        save_protocol(proto, proto_path)

        # Simulate first run hitting infrastructure error then retrying
        class _FailFirstRunner(ResumableCampaignRunner):
            def __init__(self) -> None:
                super().__init__(mock_mode=True)
                self.calls = 0

            def _run_one(self, *, rec, protocol, campaign_dir, attempt_index):  # type: ignore[override]
                self.calls += 1
                if self.calls == 1 and attempt_index == 0:
                    raise ExecutionUnavailableError("Docker transient outage")
                return super()._run_one(
                    rec=rec,
                    protocol=protocol,
                    campaign_dir=campaign_dir,
                    attempt_index=attempt_index,
                )

        # Wrap exception via runner path or force FAILED_INFRASTRUCTURE cleanly:
        runner = ResumableCampaignRunner(mock_mode=True)
        st = runner.initialize_campaign(protocol=proto, campaign_dir=camp_dir)
        # Mark run 0 FAILED_INFRASTRUCTURE and run 1 INTERRUPTED to test retry & recovery
        from dataclasses import replace

        mod_runs = list(st.runs)
        mod_runs[0] = replace(
            mod_runs[0],
            status=CampaignRunStatus.FAILED_INFRASTRUCTURE,
            error_detail="Docker daemon restarted",
            retry_attempts=0,
        )
        mod_runs[1] = replace(
            mod_runs[1],
            status=CampaignRunStatus.INTERRUPTED,
            error_detail="Operator interrupt",
            retry_attempts=0,
        )
        from mergeflow.bench.runner import _save_campaign_state

        _save_campaign_state(camp_dir, replace(st, runs=tuple(mod_runs)))

        resumed = runner.execute_campaign(
            protocol_path=proto_path,
            campaign_dir=camp_dir,
            resume=True,
        )
        # max_live_runs=2 stops cleanly after retrying run 0 and run 1!
        assert resumed.stopped_due_to_limit == "max_live_runs_cap_reached"
        assert resumed.runs[0].retry_attempts == 1
        assert resumed.runs[0].artifact_location.endswith("__retry1")
        assert resumed.runs[1].retry_attempts == 1
        assert resumed.runs[2].status == CampaignRunStatus.SCHEDULED

        # Missing results kept out of completed_valid_runs
        loaded = load_campaign_state(camp_dir)
        assert any(r.status == CampaignRunStatus.SCHEDULED for r in loaded.runs)


def test_control_mf017_classifies_completed_without_failure_categories() -> None:
    proto = freeze_campaign_protocol(
        protocol_id="ctrl-mf017-proto",
        selected_task_ids=(),
        control_task_ids=("MF-017",),
        max_live_runs=4,
    )
    with tempfile.TemporaryDirectory() as tmp:
        camp_dir = Path(tmp) / "camp_ctrl"
        proto_path = Path(tmp) / "proto.json"
        save_protocol(proto, proto_path)

        runner = ResumableCampaignRunner(mock_mode=True)
        state = runner.execute_campaign(protocol_path=proto_path, campaign_dir=camp_dir)
        assert len(state.runs) == 1
        ctrl_run = state.runs[0]
        assert ctrl_run.task_id == "MF-017"
        assert ctrl_run.status == CampaignRunStatus.COMPLETED
        assert ctrl_run.run_outcome == "PREEXISTING_FAILURE"
        assert ctrl_run.failure_categories == ()

        analysis = analyze_and_export_campaign(campaign_dir=camp_dir)
        assert analysis["strategy_results"]["control_scheduled_total"] == 1
        assert analysis["strategy_results"]["control_correctly_classified"] == 1
        assert analysis["failure_analysis"]["unsuccessful_or_incomplete_runs"] == 0


def test_run_agent_scenario_propagates_max_output_tokens() -> None:
    from mergeflow.agents.models import StrategyName
    from mergeflow.agents.strategies import run_agent_scenario

    run = run_agent_scenario(
        scenario_id="MF-009",
        strategy_name=StrategyName.GRAPH_JOINT,
        provider_name="mock",
        max_output_tokens=1800,
    )
    assert run.config.max_output_tokens == 1800
