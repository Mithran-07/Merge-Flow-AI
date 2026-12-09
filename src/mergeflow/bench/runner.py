"""Sequential resumable MergeFlow-Bench campaign execution runner (§74–§77)."""

from __future__ import annotations

import json
import os
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mergeflow.agents.models import AgentBudget, AgentRun, StrategyName
from mergeflow.agents.reporting import _redact_personal_paths, write_run_artifacts
from mergeflow.agents.strategies import build_provider_and_runner, run_agent_scenario
from mergeflow.bench.metrics import classify_run_failure_taxonomy, compute_run_secondary_metrics
from mergeflow.bench.models import (
    CampaignRunRecord,
    CampaignRunStatus,
    CampaignState,
    FrozenCampaignProtocol,
)
from mergeflow.bench.protocol import load_protocol, verify_protocol_hash
from mergeflow.bench.scheduler import build_matched_execution_schedule
from mergeflow.errors import ExecutionUnavailableError
from mergeflow.execution.models import ExecutionPolicy, RepairRepresentation
from mergeflow.models import serialize_value
from mergeflow.verification.receipts import verify_receipt


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    cleaned = _redact_personal_paths(serialize_value(payload))
    tmp_path.write_text(json.dumps(cleaned, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def _save_campaign_state(campaign_dir: Path, state: CampaignState) -> None:
    _atomic_write_json(campaign_dir / "campaign_state.json", state)


def load_campaign_state(campaign_dir: Path) -> CampaignState:
    """Load persisted CampaignState from ``campaign_dir/campaign_state.json``."""
    raw = json.loads((campaign_dir / "campaign_state.json").read_text(encoding="utf-8"))
    runs = tuple(
        CampaignRunRecord(
            run_id=str(r["run_id"]),
            task_id=str(r["task_id"]),
            task_family=str(r["task_family"]),
            is_control=bool(r["is_control"]),
            block_index=int(r["block_index"]),
            strategy_name=str(r["strategy_name"]),
            protocol_id=str(r["protocol_id"]),
            protocol_sha256=str(r["protocol_sha256"]),
            run_seed=int(r["run_seed"]),
            status=CampaignRunStatus(str(r["status"])),
            start_timestamp=r.get("start_timestamp"),
            end_timestamp=r.get("end_timestamp"),
            artifact_location=str(r.get("artifact_location", "")),
            termination_reason=str(r.get("termination_reason", "")),
            run_outcome=str(r.get("run_outcome", "")),
            failure_categories=tuple(r.get("failure_categories", ())),
            verified_for_scope=bool(r.get("verified_for_scope", False)),
            dev_correctness_passed=bool(r.get("dev_correctness_passed", False)),
            dev_joint_eligible=bool(r.get("dev_joint_eligible", False)),
            applicable_proposals=int(r.get("applicable_proposals", 0)),
            total_proposals=int(r.get("total_proposals", 0)),
            correctness_runs=int(r.get("correctness_runs", 0)),
            workload_runs=int(r.get("workload_runs", 0)),
            diagnostic_runs=int(r.get("diagnostic_runs", 0)),
            model_calls=int(r.get("model_calls", 0)),
            charged_units=int(r.get("charged_units", 0)),
            input_tokens=r.get("input_tokens"),
            output_tokens=r.get("output_tokens"),
            wall_clock_seconds=float(r.get("wall_clock_seconds", 0.0)),
            dev_metric_cost=r.get("dev_metric_cost"),
            final_metric_cost=r.get("final_metric_cost"),
            final_budget=r.get("final_budget"),
            receipt_id=r.get("receipt_id"),
            receipt_verified=r.get("receipt_verified"),
            retry_attempts=int(r.get("retry_attempts", 0)),
            error_detail=str(r.get("error_detail", "")),
        )
        for r in raw["runs"]
    )
    return CampaignState(
        campaign_id=str(raw["campaign_id"]),
        protocol_id=str(raw["protocol_id"]),
        protocol_sha256=str(raw["protocol_sha256"]),
        dataset_sha256=str(raw["dataset_sha256"]),
        model_identifier=str(raw["model_identifier"]),
        model_digest=str(raw["model_digest"]),
        execution_backend=str(raw["execution_backend"]),
        created_at_utc=str(raw["created_at_utc"]),
        updated_at_utc=str(raw["updated_at_utc"]),
        execution_order=tuple(raw["execution_order"]),
        runs=runs,
        cumulative_wall_clock_seconds=float(raw.get("cumulative_wall_clock_seconds", 0.0)),
        cumulative_charged_units=int(raw.get("cumulative_charged_units", 0)),
        interruptions=tuple(raw.get("interruptions", ())),
        stopped_due_to_limit=str(raw.get("stopped_due_to_limit", "")),
    )


def _budget_from_protocol(protocol: FrozenCampaignProtocol) -> AgentBudget:
    return AgentBudget(
        name=protocol.protocol_id,
        max_candidates=protocol.candidate_budget,
        max_model_calls=protocol.model_call_budget,
        max_validation_retries=protocol.validation_retry_budget,
        max_correctness_runs=protocol.correctness_run_budget,
        max_workload_runs=protocol.workload_run_budget,
        max_diagnostic_runs=protocol.diagnostic_budget,
        max_tool_calls=protocol.tool_call_budget,
        max_total_units=protocol.total_charged_unit_budget,
        max_wall_clock_seconds=protocol.run_deadline_seconds,
    )


class ResumableCampaignRunner:
    """Executes and resumes matched benchmark campaigns sequentially with atomic state."""

    def __init__(
        self,
        *,
        provider: Any | None = None,
        execution_runner: Any | None = None,
        mock_mode: bool = False,
    ) -> None:
        self._provider_override = provider
        self._runner_override = execution_runner
        self._mock_mode = mock_mode

    def initialize_campaign(
        self,
        *,
        protocol: FrozenCampaignProtocol,
        campaign_dir: Path,
        campaign_id: str | None = None,
    ) -> CampaignState:
        """Schedule runs deterministically and write initial ``campaign_state.json``."""
        if not verify_protocol_hash(protocol):
            raise ValueError("FrozenCampaignProtocol SHA-256 verification failed.")
        campaign_dir.mkdir(parents=True, exist_ok=True)
        (campaign_dir / "runs").mkdir(parents=True, exist_ok=True)
        _atomic_write_json(campaign_dir / "protocol_snapshot.json", protocol)

        schedule = build_matched_execution_schedule(protocol)
        now = _utc_now()
        cid = campaign_id or campaign_dir.name
        state = CampaignState(
            campaign_id=cid,
            protocol_id=protocol.protocol_id,
            protocol_sha256=protocol.protocol_sha256,
            dataset_sha256=protocol.dataset_sha256,
            model_identifier=protocol.model_identifier,
            model_digest=protocol.model_digest,
            execution_backend="mock" if self._mock_mode else "hardened",
            created_at_utc=now,
            updated_at_utc=now,
            execution_order=tuple(r.run_id for r in schedule),
            runs=schedule,
        )
        _save_campaign_state(campaign_dir, state)
        return state

    def validate_resume_compatibility(
        self,
        *,
        state: CampaignState,
        protocol: FrozenCampaignProtocol,
    ) -> None:
        """Reject resumption if protocol, dataset, or model identity changed (§76)."""
        if not verify_protocol_hash(protocol):
            raise ValueError("Cannot resume: protocol SHA-256 check failed.")
        if state.protocol_sha256 != protocol.protocol_sha256:
            raise ValueError(
                f"Protocol mismatch on resume: state={state.protocol_sha256[:12]}, "
                f"protocol={protocol.protocol_sha256[:12]}"
            )
        if state.dataset_sha256 != protocol.dataset_sha256:
            raise ValueError(
                f"Dataset mismatch on resume: state={state.dataset_sha256[:12]}, "
                f"protocol={protocol.dataset_sha256[:12]}"
            )
        if (
            state.model_identifier != protocol.model_identifier
            or state.model_digest != protocol.model_digest
        ):
            raise ValueError(
                "Model mismatch on resume: "
                f"state=({state.model_identifier}, {state.model_digest}), "
                f"protocol=({protocol.model_identifier}, {protocol.model_digest})"
            )

    def _run_one(
        self,
        *,
        rec: CampaignRunRecord,
        protocol: FrozenCampaignProtocol,
        campaign_dir: Path,
        attempt_index: int,
    ) -> CampaignRunRecord:
        start_ts = _utc_now()
        run_subdir_name = (
            rec.run_id if attempt_index == 0 else f"{rec.run_id}__retry{attempt_index}"
        )
        run_dir = campaign_dir / "runs" / run_subdir_name
        eff_pol = ExecutionPolicy(container_image=protocol.execution_image_identity)
        budget = _budget_from_protocol(protocol)
        rep_fmt = RepairRepresentation(protocol.repair_representation)

        if self._provider_override is not None and self._runner_override is not None:
            prov = self._provider_override
            runner = self._runner_override
            model_id = protocol.model_identifier
        elif self._mock_mode:
            prov, runner, model_id = build_provider_and_runner(
                provider_name="mock",
                model_id=protocol.model_identifier,
                execution_policy=eff_pol,
                request_timeout_seconds=protocol.request_timeout_seconds,
            )
        else:
            prov, runner, model_id = build_provider_and_runner(
                provider_name=protocol.provider_name,
                model_id=protocol.model_identifier,
                execution_policy=eff_pol,
                request_timeout_seconds=protocol.request_timeout_seconds,
                execution_backend="hardened",
            )

        t0 = time.monotonic()
        try:
            agent_run: AgentRun = run_agent_scenario(
                scenario_id=rec.task_id,
                strategy_name=StrategyName(rec.strategy_name),
                provider_name=prov.provider_name,
                model_id=model_id,
                budget=budget,
                provider=prov,
                execution_runner=runner,
                execution_policy=eff_pol,
                run_id=run_subdir_name,
                seed=rec.run_seed,
                request_timeout_seconds=protocol.request_timeout_seconds,
                repair_representation=rep_fmt,
                max_output_tokens=int(protocol.generation_settings.get("max_output_tokens", 1800)),
                num_ctx=int(protocol.generation_settings.get("num_ctx", 16384)),
                keep_alive=str(protocol.generation_settings.get("keep_alive", "5m")),
            )
        except ExecutionUnavailableError as exc:
            elapsed = round(time.monotonic() - t0, 3)
            return replace(
                rec,
                status=CampaignRunStatus.FAILED_INFRASTRUCTURE,
                start_timestamp=start_ts,
                end_timestamp=_utc_now(),
                wall_clock_seconds=elapsed,
                retry_attempts=attempt_index,
                error_detail=str(exc),
            )
        except Exception as exc:  # noqa: BLE001
            elapsed = round(time.monotonic() - t0, 3)
            return replace(
                rec,
                status=CampaignRunStatus.FAILED_INFRASTRUCTURE,
                start_timestamp=start_ts,
                end_timestamp=_utc_now(),
                wall_clock_seconds=elapsed,
                retry_attempts=attempt_index,
                error_detail=f"{type(exc).__name__}: {exc}",
            )

        write_run_artifacts(agent_run, run_dir)
        receipt_id = (
            str(agent_run.verification_receipt.receipt_id)
            if agent_run.verification_receipt is not None
            else None
        )
        receipt_ok: bool | None = None
        if receipt_id is not None and (run_dir / "receipt.json").is_file():
            ver = verify_receipt(run_dir / "receipt.json", base_dir=run_dir)
            receipt_ok = bool(ver.valid)

        sec = compute_run_secondary_metrics(agent_run)
        fail_cats = classify_run_failure_taxonomy(agent_run, receipt_verified=receipt_ok)
        outcome_val = agent_run.recommendation.outcome.value
        verified = outcome_val == "VERIFIED_FOR_SCOPE" and (
            receipt_ok is True if not agent_run.is_mock_run else receipt_ok in {True, None}
        )
        is_classified_control = rec.is_control and outcome_val in {
            "NO_REPAIR_REQUIRED",
            "PREEXISTING_FAILURE",
            "SINGLE_BRANCH_FAILURE",
            "UNSUPPORTED_TEXTUAL_CONFLICT",
        }
        if agent_run.termination_reason.value in {
            "execution_unavailable",
            "infrastructure_failure",
        }:
            st = CampaignRunStatus.FAILED_INFRASTRUCTURE
        elif verified or outcome_val == "NO_REPAIR_REQUIRED" or is_classified_control:
            st = CampaignRunStatus.COMPLETED
        else:
            st = CampaignRunStatus.FAILED_AGENT

        return replace(
            rec,
            status=st,
            start_timestamp=start_ts,
            end_timestamp=_utc_now(),
            artifact_location=f"runs/{run_subdir_name}",
            termination_reason=agent_run.termination_reason.value,
            run_outcome=outcome_val,
            failure_categories=tuple(c.value for c in fail_cats),
            verified_for_scope=verified,
            dev_correctness_passed=bool(sec["dev_correctness_passed"]),
            dev_joint_eligible=bool(sec["dev_joint_eligible"]),
            applicable_proposals=int(sec["applicable_proposals"]),
            total_proposals=int(sec["total_proposals"]),
            correctness_runs=int(sec["correctness_runs"]),
            workload_runs=int(sec["workload_runs"]),
            diagnostic_runs=int(sec["diagnostic_runs"]),
            model_calls=int(sec["model_calls"]),
            charged_units=int(sec["charged_units"]),
            input_tokens=sec["input_tokens"],
            output_tokens=sec["output_tokens"],
            wall_clock_seconds=float(sec["wall_clock_seconds"]),
            dev_metric_cost=sec["dev_metric_cost"],
            final_metric_cost=sec["final_metric_cost"],
            final_budget=sec["final_budget"],
            receipt_id=receipt_id,
            receipt_verified=receipt_ok,
            retry_attempts=attempt_index,
        )

    def execute_campaign(
        self,
        *,
        protocol_path: Path,
        campaign_dir: Path,
        campaign_id: str | None = None,
        resume: bool = False,
        max_runs_this_invocation: int | None = None,
    ) -> CampaignState:
        """Execute or resume a benchmark campaign sequentially under frozen resource caps."""
        protocol = load_protocol(protocol_path)
        state_file = campaign_dir / "campaign_state.json"
        if resume:
            if not state_file.is_file():
                raise FileNotFoundError(f"Cannot resume missing campaign state: {state_file}")
            state = load_campaign_state(campaign_dir)
            self.validate_resume_compatibility(state=state, protocol=protocol)
        else:
            state = self.initialize_campaign(
                protocol=protocol,
                campaign_dir=campaign_dir,
                campaign_id=campaign_id,
            )

        runs_list = list(state.runs)
        executed_count = 0
        cum_wall = float(state.cumulative_wall_clock_seconds)
        cum_units = int(state.cumulative_charged_units)
        interruptions = list(state.interruptions)
        stopped_reason = ""

        # Count already finalized or active attempts toward campaign run cap
        prior_executed = sum(
            1
            for r in runs_list
            if r.status in {CampaignRunStatus.COMPLETED, CampaignRunStatus.FAILED_AGENT}
        )

        for idx, rec in enumerate(runs_list):
            if rec.status in {
                CampaignRunStatus.COMPLETED,
                CampaignRunStatus.FAILED_AGENT,
                CampaignRunStatus.INVALID_PROTOCOL,
            }:
                continue

            if rec.status == CampaignRunStatus.FAILED_INFRASTRUCTURE:
                if rec.retry_attempts >= protocol.max_infra_retries_per_run:
                    continue
                attempt_idx = rec.retry_attempts + 1
            elif rec.status == CampaignRunStatus.INTERRUPTED:
                attempt_idx = rec.retry_attempts + 1
            else:
                attempt_idx = rec.retry_attempts

            if max_runs_this_invocation is not None and executed_count >= max_runs_this_invocation:
                stopped_reason = "max_runs_this_invocation_reached"
                break
            if prior_executed + executed_count >= protocol.max_live_runs:
                stopped_reason = "max_live_runs_cap_reached"
                break
            if cum_wall >= protocol.campaign_deadline_seconds:
                stopped_reason = "campaign_deadline_seconds_reached"
                break
            if cum_units >= protocol.max_cumulative_charged_units:
                stopped_reason = "max_cumulative_charged_units_reached"
                break

            running_rec = replace(
                rec,
                status=CampaignRunStatus.RUNNING,
                start_timestamp=_utc_now(),
            )
            runs_list[idx] = running_rec
            _save_campaign_state(
                campaign_dir,
                replace(
                    state,
                    updated_at_utc=_utc_now(),
                    runs=tuple(runs_list),
                    cumulative_wall_clock_seconds=round(cum_wall, 3),
                    cumulative_charged_units=cum_units,
                ),
            )

            try:
                updated = self._run_one(
                    rec=running_rec,
                    protocol=protocol,
                    campaign_dir=campaign_dir,
                    attempt_index=attempt_idx,
                )
            except KeyboardInterrupt:
                interrupted = replace(
                    running_rec,
                    status=CampaignRunStatus.INTERRUPTED,
                    end_timestamp=_utc_now(),
                    retry_attempts=attempt_idx,
                    error_detail="Interrupted by operator signal.",
                )
                runs_list[idx] = interrupted
                interruptions.append(
                    {
                        "run_id": running_rec.run_id,
                        "at_utc": _utc_now(),
                        "reason": "KeyboardInterrupt",
                    }
                )
                state = replace(
                    state,
                    updated_at_utc=_utc_now(),
                    runs=tuple(runs_list),
                    cumulative_wall_clock_seconds=round(cum_wall, 3),
                    cumulative_charged_units=cum_units,
                    interruptions=tuple(interruptions),
                    stopped_due_to_limit="interrupted",
                )
                _save_campaign_state(campaign_dir, state)
                return state

            runs_list[idx] = updated
            executed_count += 1
            cum_wall += updated.wall_clock_seconds
            cum_units += updated.charged_units
            state = replace(
                state,
                updated_at_utc=_utc_now(),
                runs=tuple(runs_list),
                cumulative_wall_clock_seconds=round(cum_wall, 3),
                cumulative_charged_units=cum_units,
                interruptions=tuple(interruptions),
                stopped_due_to_limit="",
            )
            _save_campaign_state(campaign_dir, state)

        if stopped_reason:
            state = replace(state, updated_at_utc=_utc_now(), stopped_due_to_limit=stopped_reason)
            _save_campaign_state(campaign_dir, state)
        return state
