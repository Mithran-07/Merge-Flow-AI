"""Controlled paired latency & query-count benchmark runner over hardened execution (§37-39)."""

from __future__ import annotations

import platform
import random
from pathlib import Path

from mergeflow.errors import ExecutionUnavailableError
from mergeflow.execution.models import ExecutionStatus
from mergeflow.execution.patch_validator import compute_sha256
from mergeflow.execution.policy import build_sanitized_task_export
from mergeflow.execution.trusted_evaluator import TrustedEvaluator
from mergeflow.execution.workspace import prepare_candidate_workspace
from mergeflow.performance.models import (
    BenchmarkResult,
    BenchmarkWorkloadSpec,
    LatencyDecision,
    PairedObservation,
    TimingBreakdownNs,
)
from mergeflow.performance.statistics import compute_descriptive_stats, compute_paired_comparison
from mergeflow.pilot.scenarios import get_scenario


def _exec_single_trial(
    *,
    evaluator: TrustedEvaluator,
    scenario_id: str,
    candidate_id: str,
    ws_dir: Path,
    phase: str,
) -> tuple[bool, int | None, TimingBreakdownNs | None, int | None, str]:
    wl_res = evaluator.run_workload(
        scenario_id=scenario_id,
        workspace_dir=ws_dir,
        target_id=candidate_id,
        phase=phase,
    )
    t_ns = TimingBreakdownNs(
        startup_ns=wl_res.timing_ns.startup_ns,
        init_ns=wl_res.timing_ns.init_ns,
        warmup_ns=wl_res.timing_ns.warmup_ns,
        measured_ns=wl_res.timing_ns.measured_ns,
        cleanup_ns=wl_res.timing_ns.cleanup_ns,
    )
    ok = (
        wl_res.execution_status == ExecutionStatus.COMPLETED
        and wl_res.canary_verified
        and wl_res.workload is not None
        and wl_res.workload.valid
        and wl_res.workload.measurement is not None
    )
    q_cost = (
        wl_res.workload.measurement.primary_cost
        if wl_res.workload and wl_res.workload.measurement
        else None
    )
    return ok, (t_ns.measured_ns if ok else None), t_ns, q_cost, wl_res.error_diagnostic


class ControlledBenchmarkRunner:
    """Runs warmup + seeded interleaved paired repetitions using TrustedEvaluator."""

    def __init__(self, evaluator: TrustedEvaluator) -> None:
        self._evaluator = evaluator

    def run_paired_benchmark(
        self,
        *,
        spec: BenchmarkWorkloadSpec,
        reference_id: str,
        reference_patch_diff: str,
        reference_patch_hash: str,
        candidate_id: str,
        candidate_patch_diff: str,
        candidate_patch_hash: str,
        phase: str = "dev_workload",
        ollama_idle_disclosed: bool = True,
    ) -> BenchmarkResult:
        """Verify correctness equivalence first, run warmups, then execute paired benchmark."""
        task, _ = build_sanitized_task_export(spec.scenario_id)
        if not self._evaluator._use_subprocess:
            caps = self._evaluator.inspect_capabilities()
            if not caps.ready_for_live_execution:
                raise ExecutionUnavailableError(
                    caps.blocker_reason or "Restricted container backend unavailable for benchmark."
                )
            docker_ver = caps.server_version or ""
        else:
            docker_ver = "subprocess_test"

        corr_phase = "dev_correctness" if phase == "dev_workload" else "final_correctness"

        with (
            prepare_candidate_workspace(
                candidate_id=f"bench_ref_{reference_id}",
                parent_ref=str(task.revisions["XY"]),
                parent_files=task.combined_files,
                patch_diff=reference_patch_diff,
                patch_hash=reference_patch_hash,
                allowed_paths=task.allowed_patch_paths,
            ) as (ref_ws, _ref_spec),
            prepare_candidate_workspace(
                candidate_id=f"bench_cand_{candidate_id}",
                parent_ref=str(task.revisions["XY"]),
                parent_files=task.combined_files,
                patch_diff=candidate_patch_diff,
                patch_hash=candidate_patch_hash,
                allowed_paths=task.allowed_patch_paths,
            ) as (cand_ws, _cand_spec),
        ):
            # Step 1: Verify equivalent correctness BEFORE comparing performance (§34-35)
            ref_corr = self._evaluator.run_correctness(
                scenario_id=spec.scenario_id,
                workspace_dir=ref_ws,
                target_id=reference_id,
                phase=corr_phase,
            )
            cand_corr = self._evaluator.run_correctness(
                scenario_id=spec.scenario_id,
                workspace_dir=cand_ws,
                target_id=candidate_id,
                phase=corr_phase,
            )
            ref_corr_ok = bool(
                ref_corr.execution_status == ExecutionStatus.COMPLETED
                and ref_corr.correctness is not None
                and ref_corr.correctness.all_required_passed
            )
            cand_corr_ok = bool(
                cand_corr.execution_status == ExecutionStatus.COMPLETED
                and cand_corr.correctness is not None
                and cand_corr.correctness.all_required_passed
            )
            comparable = ref_corr_ok and cand_corr_ok

            if not comparable:
                empty_stats = compute_descriptive_stats(())
                comp = compute_paired_comparison(
                    (),
                    (),
                    resamples=spec.bootstrap_resamples,
                    seed=spec.seed,
                    confidence_level=spec.confidence_level,
                    tolerance_ratio=spec.tolerance_ratio,
                    min_valid_pairs=spec.min_valid_pairs,
                    comparable=False,
                )
                return BenchmarkResult(
                    spec=spec,
                    reference_id=reference_id,
                    candidate_id=candidate_id,
                    comparable_correctness_verified=False,
                    reference_stats=empty_stats,
                    candidate_stats=empty_stats,
                    comparison=comp,
                    raw_observations=(),
                    environment_metadata={
                        "platform": platform.platform(),
                        "machine": platform.machine(),
                        "container_image": self._evaluator.policy.container_image,
                        "docker_server_version": str(docker_ver),
                        "ollama_idle": str(ollama_idle_disclosed),
                        "incomparable_reason": (
                            f"reference_correct={ref_corr_ok}, candidate_correct={cand_corr_ok}"
                        ),
                    },
                    statistical_verdict="NOT_APPLICABLE",
                )

            # Step 2: Unmeasured warmup pairs
            for idx in range(spec.warmup_pairs):
                if idx % 2 == 0:
                    _exec_single_trial(
                        evaluator=self._evaluator,
                        scenario_id=spec.scenario_id,
                        candidate_id=reference_id,
                        ws_dir=ref_ws,
                        phase=phase,
                    )
                    _exec_single_trial(
                        evaluator=self._evaluator,
                        scenario_id=spec.scenario_id,
                        candidate_id=candidate_id,
                        ws_dir=cand_ws,
                        phase=phase,
                    )
                else:
                    _exec_single_trial(
                        evaluator=self._evaluator,
                        scenario_id=spec.scenario_id,
                        candidate_id=candidate_id,
                        ws_dir=cand_ws,
                        phase=phase,
                    )
                    _exec_single_trial(
                        evaluator=self._evaluator,
                        scenario_id=spec.scenario_id,
                        candidate_id=reference_id,
                        ws_dir=ref_ws,
                        phase=phase,
                    )

            # Step 3: Balanced seeded AB / BA randomized paired order (§39)
            rng = random.Random(spec.seed)
            half = spec.repetitions // 2
            orders = ["AB"] * half + ["BA"] * (spec.repetitions - half)
            rng.shuffle(orders)

            raw_obs: list[PairedObservation] = []
            ref_times: list[int | None] = []
            cand_times: list[int | None] = []
            ref_qs: list[int] = []
            cand_qs: list[int] = []

            for pair_idx, order in enumerate(orders, start=1):
                if order == "AB":
                    r_ok, r_ns, r_brk, r_q, r_err = _exec_single_trial(
                        evaluator=self._evaluator,
                        scenario_id=spec.scenario_id,
                        candidate_id=reference_id,
                        ws_dir=ref_ws,
                        phase=phase,
                    )
                    c_ok, c_ns, c_brk, c_q, c_err = _exec_single_trial(
                        evaluator=self._evaluator,
                        scenario_id=spec.scenario_id,
                        candidate_id=candidate_id,
                        ws_dir=cand_ws,
                        phase=phase,
                    )
                else:
                    c_ok, c_ns, c_brk, c_q, c_err = _exec_single_trial(
                        evaluator=self._evaluator,
                        scenario_id=spec.scenario_id,
                        candidate_id=candidate_id,
                        ws_dir=cand_ws,
                        phase=phase,
                    )
                    r_ok, r_ns, r_brk, r_q, r_err = _exec_single_trial(
                        evaluator=self._evaluator,
                        scenario_id=spec.scenario_id,
                        candidate_id=reference_id,
                        ws_dir=ref_ws,
                        phase=phase,
                    )

                excl = ""
                if not (r_ok and c_ok):
                    excl = "; ".join(p for p in (r_err, c_err) if p) or "invalid_execution"
                raw_obs.append(
                    PairedObservation(
                        pair_index=pair_idx,
                        execution_order=order,
                        reference_id=reference_id,
                        candidate_id=candidate_id,
                        workload_id=spec.workload_id,
                        reference_valid=r_ok,
                        candidate_valid=c_ok,
                        reference_measured_ns=r_ns,
                        candidate_measured_ns=c_ns,
                        reference_timings=r_brk,
                        candidate_timings=c_brk,
                        reference_query_cost=r_q,
                        candidate_query_cost=c_q,
                        reference_error=r_err,
                        candidate_error=c_err,
                        exclusion_reason=excl,
                    )
                )
                ref_times.append(r_ns if (r_ok and c_ok) else None)
                cand_times.append(c_ns if (r_ok and c_ok) else None)
                if r_ok and r_q is not None:
                    ref_qs.append(r_q)
                if c_ok and c_q is not None:
                    cand_qs.append(c_q)

        ref_stats = compute_descriptive_stats(ref_times)
        cand_stats = compute_descriptive_stats(cand_times)
        q_ref = ref_qs[0] if ref_qs else None
        q_cand = cand_qs[0] if cand_qs else None
        comp = compute_paired_comparison(
            ref_times,
            cand_times,
            resamples=spec.bootstrap_resamples,
            seed=spec.seed,
            confidence_level=spec.confidence_level,
            tolerance_ratio=spec.tolerance_ratio,
            min_valid_pairs=spec.min_valid_pairs,
            comparable=True,
            query_cost_reference=q_ref,
            query_cost_candidate=q_cand,
        )

        # Statistical evaluation verdict mapping (§88)
        if comp.latency_decision == LatencyDecision.NON_REGRESSION_SUPPORTED:
            if (
                comp.rel_change_bootstrap_ci.ci_high is not None
                and comp.rel_change_bootstrap_ci.ci_high < 0.0
            ):
                stat_verdict = "PERFORMANCE_IMPROVEMENT_SUPPORTED"
            else:
                stat_verdict = "PERFORMANCE_NON_REGRESSION_SUPPORTED"
        elif comp.latency_decision == LatencyDecision.REGRESSION_SUPPORTED:
            stat_verdict = "PERFORMANCE_REGRESSION_SUPPORTED"
        else:
            stat_verdict = "INCONCLUSIVE"

        return BenchmarkResult(
            spec=spec,
            reference_id=reference_id,
            candidate_id=candidate_id,
            comparable_correctness_verified=True,
            reference_stats=ref_stats,
            candidate_stats=cand_stats,
            comparison=comp,
            raw_observations=tuple(raw_obs),
            environment_metadata={
                "platform": platform.platform(),
                "machine": platform.machine(),
                "container_image": self._evaluator.policy.container_image,
                "docker_server_version": str(docker_ver),
                "ollama_idle": str(ollama_idle_disclosed),
            },
            statistical_verdict=stat_verdict,
        )


def run_controlled_scenario_benchmark(
    *,
    evaluator: TrustedEvaluator,
    scenario_id: str,
    reference_candidate_id: str,
    candidate_id: str,
    spec: BenchmarkWorkloadSpec,
) -> BenchmarkResult:
    """Resolve two reviewed scenario candidates and run ControlledBenchmarkRunner."""
    scenario = get_scenario(scenario_id)
    by_id = {c.metadata.candidate_id: c for c in scenario.candidates}
    if reference_candidate_id not in by_id:
        raise ValueError(
            f"Unknown reference candidate {reference_candidate_id!r} for {scenario_id}"
        )
    if candidate_id not in by_id:
        raise ValueError(f"Unknown candidate {candidate_id!r} for {scenario_id}")
    ref_c = by_id[reference_candidate_id]
    cand_c = by_id[candidate_id]
    runner = ControlledBenchmarkRunner(evaluator)
    return runner.run_paired_benchmark(
        spec=spec,
        reference_id=ref_c.metadata.candidate_id,
        reference_patch_diff=ref_c.patch_diff,
        reference_patch_hash=compute_sha256(ref_c.patch_diff),
        candidate_id=cand_c.metadata.candidate_id,
        candidate_patch_diff=cand_c.patch_diff,
        candidate_patch_hash=compute_sha256(cand_c.patch_diff),
    )
