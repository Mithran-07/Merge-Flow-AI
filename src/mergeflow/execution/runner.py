"""Restricted and mock-non-executing candidate execution runners + independent final grader."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from mergeflow.errors import ExecutionUnavailableError
from mergeflow.execution.container_runner import (
    ContainerExecutionRunner,
    inspect_execution_capabilities,
)
from mergeflow.execution.models import (
    CandidateCheckExecResult,
    CandidateWorkloadExecResult,
    DiagnosticProbeResult,
    ExecutionBackendKind,
    ExecutionPolicy,
    ExecutionStatus,
    IsolationCapabilities,
    ProtectedFinalEvaluationSpec,
    SanitizedTaskExport,
)
from mergeflow.execution.workspace import make_mount_tree_readable, prepare_candidate_workspace
from mergeflow.models import (
    CorrectnessObservation,
    FinalEvaluationResult,
    MetricType,
    QueryMeasurement,
    RunOutcome,
    TestApplicability,
    TestCaseResult,
    TestOutcomeStatus,
    WorkloadObservation,
)
from mergeflow.verification.gate import evaluate_eligibility


def _parse_correctness_payload(target_id: str, payload: dict[str, Any]) -> CorrectnessObservation:
    results = tuple(
        TestCaseResult(
            test_id=str(item["test_id"]),
            applicability=TestApplicability.APPLICABLE,
            status=TestOutcomeStatus(str(item["status"])),
            protected=bool(item.get("protected", False)),
            detail=str(item.get("detail", "")),
        )
        for item in payload.get("results", [])
    )
    return CorrectnessObservation(
        target_id=target_id,
        execution_valid=bool(payload.get("execution_valid", False)),
        all_required_passed=bool(payload.get("all_required_passed", False)),
        protected_preserved=bool(payload.get("protected_preserved", False)),
        applicable_tests=tuple(str(x) for x in payload.get("applicable_tests", [])),
        passed_tests=tuple(str(x) for x in payload.get("passed_tests", [])),
        failed_tests=tuple(str(x) for x in payload.get("failed_tests", [])),
        inapplicable_tests=tuple(str(x) for x in payload.get("inapplicable_tests", [])),
        missing_tests=tuple(str(x) for x in payload.get("missing_tests", [])),
        results=results,
        error_diagnostic=str(payload.get("error_diagnostic", "")),
    )


def _parse_workload_payload(
    target_id: str,
    workload_id: str,
    metric: MetricType,
    payload: dict[str, Any],
) -> tuple[WorkloadObservation, bool]:
    canary_ok = bool(payload.get("canary_verified", False))
    ok = bool(payload.get("ok", False)) and canary_ok
    raw_meas = payload.get("measurement")
    if not ok or not isinstance(raw_meas, dict):
        return (
            WorkloadObservation(
                target_id=target_id,
                workload_id=workload_id,
                valid=False,
                measurement=None,
                error_diagnostic=str(payload.get("error", "missing_or_invalid_measurement")),
            ),
            canary_ok,
        )
    meas = QueryMeasurement(
        metric_type=metric,
        primary_cost=int(raw_meas["primary_cost"]),
        reads=int(raw_meas["reads"]),
        inserts=int(raw_meas["inserts"]),
        updates=int(raw_meas["updates"]),
        deletes=int(raw_meas["deletes"]),
        writes=int(raw_meas["writes"]),
        transactions=int(raw_meas["transactions"]),
        ddl_or_pragma=int(raw_meas["ddl_or_pragma"]),
        other=int(raw_meas["other"]),
        total_measured_statements=int(raw_meas["total_measured_statements"]),
        setup_statements=int(raw_meas["setup_statements"]),
        warmup_statements=int(raw_meas["warmup_statements"]),
        convention_id=str(raw_meas.get("convention_id", "sqlite3-trace-stmt-v1")),
        phase_breakdown=(),
    )
    return (
        WorkloadObservation(
            target_id=target_id,
            workload_id=str(payload.get("workload_id", workload_id)),
            valid=True,
            measurement=meas,
            error_diagnostic="",
        ),
        canary_ok,
    )


class CandidateExecutionRunner(ABC):
    """Abstract interface for candidate diagnostic, correctness, workload, and final execution."""

    @property
    @abstractmethod
    def backend_kind(self) -> ExecutionBackendKind: ...

    @property
    @abstractmethod
    def is_mock_execution(self) -> bool: ...

    @abstractmethod
    def inspect_capabilities(self) -> IsolationCapabilities: ...

    @abstractmethod
    def run_diagnostic_probe(
        self,
        *,
        task: SanitizedTaskExport,
        probe_id: str,
    ) -> DiagnosticProbeResult: ...

    @abstractmethod
    def run_dev_correctness(
        self,
        *,
        task: SanitizedTaskExport,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> CandidateCheckExecResult: ...

    @abstractmethod
    def run_dev_workload(
        self,
        *,
        task: SanitizedTaskExport,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> CandidateWorkloadExecResult: ...

    @abstractmethod
    def run_independent_final(
        self,
        *,
        final_spec: ProtectedFinalEvaluationSpec,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> FinalEvaluationResult: ...


class RestrictedCandidateExecutionRunner(CandidateExecutionRunner):
    """Production CP3 runner strictly backed by ContainerExecutionRunner (no host fallback)."""

    def __init__(self, policy: ExecutionPolicy | None = None) -> None:
        self._container = ContainerExecutionRunner(policy=policy)

    @property
    def backend_kind(self) -> ExecutionBackendKind:
        return ExecutionBackendKind.RESTRICTED_CONTAINER

    @property
    def is_mock_execution(self) -> bool:
        return False

    def inspect_capabilities(self) -> IsolationCapabilities:
        return self._container.inspect_capabilities()

    def _require_live_ready(self) -> None:
        caps = self.inspect_capabilities()
        if not caps.ready_for_live_execution:
            raise ExecutionUnavailableError(
                caps.blocker_reason or "Restricted execution backend is not available."
            )

    def run_diagnostic_probe(
        self,
        *,
        task: SanitizedTaskExport,
        probe_id: str,
    ) -> DiagnosticProbeResult:
        self._require_live_ready()
        import shutil
        import tempfile

        ws_dir = Path(tempfile.mkdtemp(prefix="mergeflow_diag_ws_"))
        try:
            for rel_path, content in task.combined_files.items():
                dest = ws_dir / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")
            make_mount_tree_readable(ws_dir)
            status, payload, _, _, _, err = self._container.run_phase(
                workspace_dir=ws_dir,
                phase="diagnostic_probe",
                scenario_id=task.scenario_id,
                probe_id=probe_id,
            )
            if status != ExecutionStatus.COMPLETED or not payload or not payload.get("ok"):
                return DiagnosticProbeResult(
                    probe_id=probe_id,
                    executed=False,
                    relevant_to_hypothesis=False,
                    supports_hypothesis=None,
                    observed_summary=err or str((payload or {}).get("error", "probe_failed")),
                    execution_status=status,
                    error_diagnostic=err,
                )
            diag = payload["diagnostic"]
            return DiagnosticProbeResult(
                probe_id=probe_id,
                executed=True,
                relevant_to_hypothesis=bool(diag.get("relevant_to_hypothesis", False)),
                supports_hypothesis=diag.get("supports_hypothesis"),
                observed_summary=str(diag.get("observed_summary", "")),
                details=dict(diag.get("details", {})),
                execution_status=ExecutionStatus.COMPLETED,
            )
        finally:
            shutil.rmtree(ws_dir, ignore_errors=True)

    def run_dev_correctness(
        self,
        *,
        task: SanitizedTaskExport,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> CandidateCheckExecResult:
        self._require_live_ready()
        with prepare_candidate_workspace(
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            parent_files=task.combined_files,
            patch_diff=patch_diff,
            patch_hash=patch_hash,
            allowed_paths=task.allowed_patch_paths,
        ) as (ws_dir, _spec):
            status, payload, out_txt, err_txt, elapsed, err = self._container.run_phase(
                workspace_dir=ws_dir,
                phase="dev_correctness",
                scenario_id=task.scenario_id,
            )
            corr = (
                _parse_correctness_payload(candidate_id, payload["correctness"])
                if status == ExecutionStatus.COMPLETED and payload and payload.get("ok")
                else None
            )
            return CandidateCheckExecResult(
                candidate_id=candidate_id,
                execution_status=status,
                backend_kind=self.backend_kind,
                is_mock=False,
                patch_applied=True,
                correctness=corr,
                stdout_excerpt=out_txt,
                stderr_excerpt=err_txt,
                elapsed_seconds=elapsed,
                error_diagnostic=err,
            )

    def run_dev_workload(
        self,
        *,
        task: SanitizedTaskExport,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> CandidateWorkloadExecResult:
        self._require_live_ready()
        with prepare_candidate_workspace(
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            parent_files=task.combined_files,
            patch_diff=patch_diff,
            patch_hash=patch_hash,
            allowed_paths=task.allowed_patch_paths,
        ) as (ws_dir, _spec):
            status, payload, out_txt, err_txt, elapsed, err = self._container.run_phase(
                workspace_dir=ws_dir,
                phase="dev_workload",
                scenario_id=task.scenario_id,
            )
            wl_obs: WorkloadObservation | None = None
            canary_ok = False
            if payload is not None:
                wl_obs, canary_ok = _parse_workload_payload(
                    candidate_id,
                    task.dev_workload_id,
                    task.dev_workload_metric,
                    payload,
                )
            eff_status = (
                ExecutionStatus.INVALID_EVIDENCE
                if status == ExecutionStatus.COMPLETED and (not canary_ok or wl_obs is None)
                else status
            )
            return CandidateWorkloadExecResult(
                candidate_id=candidate_id,
                execution_status=eff_status,
                backend_kind=self.backend_kind,
                is_mock=False,
                patch_applied=True,
                workload=wl_obs,
                canary_verified=canary_ok,
                stdout_excerpt=out_txt,
                stderr_excerpt=err_txt,
                elapsed_seconds=elapsed,
                error_diagnostic=err or (wl_obs.error_diagnostic if wl_obs else ""),
            )

    def run_independent_final(
        self,
        *,
        final_spec: ProtectedFinalEvaluationSpec,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> FinalEvaluationResult:
        self._require_live_ready()
        try:
            with prepare_candidate_workspace(
                candidate_id=candidate_id,
                parent_ref=parent_ref,
                parent_files=final_spec.combined_files,
                patch_diff=patch_diff,
                patch_hash=patch_hash,
                allowed_paths=final_spec.allowed_patch_paths,
            ) as (ws_dir, _spec):
                c_stat, c_pay, _, _, _, c_err = self._container.run_phase(
                    workspace_dir=ws_dir,
                    phase="final_correctness",
                    scenario_id=final_spec.scenario_id,
                )
                w_stat, w_pay, _, _, _, w_err = self._container.run_phase(
                    workspace_dir=ws_dir,
                    phase="final_workload",
                    scenario_id=final_spec.scenario_id,
                )
        except Exception as exc:  # noqa: BLE001
            elig = evaluate_eligibility(
                patch_applied=False,
                patch_error=str(exc),
                correctness=None,
                workload=None,
                query_budget=final_spec.final_query_budget,
                infrastructure_error=True,
            )
            return FinalEvaluationResult(
                scenario_id=final_spec.scenario_id,
                candidate_id=candidate_id,
                executed=False,
                outcome=RunOutcome.INFRASTRUCTURE_ERROR,
                correctness=None,
                workload=None,
                eligibility=elig,
                final_workload_id=final_spec.final_workload_id,
                final_query_budget=final_spec.final_query_budget,
                error_diagnostic=str(exc),
            )

        corr = (
            _parse_correctness_payload(f"{candidate_id}:final", c_pay["correctness"])
            if c_stat == ExecutionStatus.COMPLETED and c_pay and c_pay.get("ok")
            else None
        )
        wl_obs: WorkloadObservation | None = None
        canary_ok = False
        if w_pay is not None:
            wl_obs, canary_ok = _parse_workload_payload(
                f"{candidate_id}:final",
                final_spec.final_workload_id,
                final_spec.final_workload_metric,
                w_pay,
            )
        infra_err = c_stat != ExecutionStatus.COMPLETED or w_stat != ExecutionStatus.COMPLETED
        elig = evaluate_eligibility(
            patch_applied=True,
            patch_error="",
            correctness=corr,
            workload=wl_obs if canary_ok else None,
            query_budget=final_spec.final_query_budget,
            infrastructure_error=infra_err,
        )
        if elig.eligible:
            outcome = RunOutcome.VERIFIED_FOR_SCOPE
        elif not elig.valid_execution:
            outcome = RunOutcome.INVALID_EVIDENCE
        else:
            outcome = RunOutcome.HELD_OUT_FAILED

        return FinalEvaluationResult(
            scenario_id=final_spec.scenario_id,
            candidate_id=candidate_id,
            executed=not infra_err,
            outcome=outcome,
            correctness=corr,
            workload=wl_obs,
            eligibility=elig,
            final_workload_id=final_spec.final_workload_id,
            final_query_budget=final_spec.final_query_budget,
            error_diagnostic="; ".join(part for part in (c_err, w_err) if part),
        )


class HardenedCandidateExecutionRunner(CandidateExecutionRunner):
    """CP4 hardened runner backed by host TrustedEvaluator + SQLiteResourceBroker + IPC."""

    def __init__(
        self,
        policy: ExecutionPolicy | None = None,
        *,
        use_subprocess_transport: bool = False,
    ) -> None:
        from mergeflow.execution.trusted_evaluator import TrustedEvaluator
        from mergeflow.verification.independent_grader import IndependentFinalGrader

        self._evaluator = TrustedEvaluator(
            policy=policy,
            use_subprocess_transport=use_subprocess_transport,
        )
        self._grader = IndependentFinalGrader(self._evaluator)
        self.last_acceptance = None
        self.last_receipt = None

    @property
    def backend_kind(self) -> ExecutionBackendKind:
        return ExecutionBackendKind.HARDENED_TRUSTED_EVALUATOR

    @property
    def is_mock_execution(self) -> bool:
        return False

    def inspect_capabilities(self) -> IsolationCapabilities:
        caps = self._evaluator.inspect_capabilities()
        return IsolationCapabilities(
            backend_kind=ExecutionBackendKind.HARDENED_TRUSTED_EVALUATOR,
            executable_path=caps.executable_path,
            docker_version=caps.docker_version,
            daemon_running=caps.daemon_running,
            server_version=caps.server_version,
            configured_image=caps.configured_image,
            image_available=caps.image_available,
            image_id=caps.image_id,
            app_bundle_present=caps.app_bundle_present,
            policy_valid=caps.policy_valid,
            ready_for_live_execution=caps.ready_for_live_execution,
            blocker_reason=caps.blocker_reason,
            manual_setup_commands=caps.manual_setup_commands,
            residual_limitations=(
                "Runs candidate modules inside restricted Docker over typed stdin/stdout IPC while "
                "keeping correctness assertions, SQLite DB state, and query accounting on host.",
                "Docker VM/host kernel boundaries and non-DB pure-CPU paths remain outside scope.",
            ),
        )

    def _require_ready(self) -> None:
        if self._evaluator._use_subprocess:
            return
        caps = self.inspect_capabilities()
        if not caps.ready_for_live_execution:
            raise ExecutionUnavailableError(
                caps.blocker_reason or "Hardened CP4 container execution backend unavailable."
            )

    def run_diagnostic_probe(
        self,
        *,
        task: SanitizedTaskExport,
        probe_id: str,
    ) -> DiagnosticProbeResult:
        self._require_ready()
        import shutil
        import tempfile

        ws_dir = Path(tempfile.mkdtemp(prefix="mergeflow_cp4_diag_"))
        try:
            for rel_path, content in task.combined_files.items():
                dest = ws_dir / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")
            make_mount_tree_readable(ws_dir)
            d_res = self._evaluator.run_diagnostic_probe(
                scenario_id=task.scenario_id,
                probe_id=probe_id,
                workspace_dir=ws_dir,
            )
            return DiagnosticProbeResult(
                probe_id=probe_id,
                executed=d_res.executed,
                relevant_to_hypothesis=d_res.relevant_to_hypothesis,
                supports_hypothesis=d_res.supports_hypothesis,
                observed_summary=d_res.observed_summary,
                details=dict(d_res.details),
                execution_status=d_res.execution_status,
                error_diagnostic=d_res.error_diagnostic,
            )
        finally:
            shutil.rmtree(ws_dir, ignore_errors=True)

    def run_dev_correctness(
        self,
        *,
        task: SanitizedTaskExport,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> CandidateCheckExecResult:
        self._require_ready()
        with prepare_candidate_workspace(
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            parent_files=task.combined_files,
            patch_diff=patch_diff,
            patch_hash=patch_hash,
            allowed_paths=task.allowed_patch_paths,
        ) as (ws_dir, _spec):
            t_res = self._evaluator.run_correctness(
                scenario_id=task.scenario_id,
                workspace_dir=ws_dir,
                target_id=candidate_id,
                phase="dev_correctness",
            )
            elapsed = round(
                (
                    t_res.timing_ns.startup_ns
                    + t_res.timing_ns.init_ns
                    + t_res.timing_ns.measured_ns
                    + t_res.timing_ns.cleanup_ns
                )
                / 1e9,
                4,
            )
            return CandidateCheckExecResult(
                candidate_id=candidate_id,
                execution_status=t_res.execution_status,
                backend_kind=self.backend_kind,
                is_mock=False,
                patch_applied=True,
                correctness=t_res.correctness,
                stderr_excerpt=t_res.stderr_excerpt,
                elapsed_seconds=elapsed,
                error_diagnostic=t_res.error_diagnostic,
            )

    def run_dev_workload(
        self,
        *,
        task: SanitizedTaskExport,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> CandidateWorkloadExecResult:
        self._require_ready()
        with prepare_candidate_workspace(
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            parent_files=task.combined_files,
            patch_diff=patch_diff,
            patch_hash=patch_hash,
            allowed_paths=task.allowed_patch_paths,
        ) as (ws_dir, _spec):
            w_res = self._evaluator.run_workload(
                scenario_id=task.scenario_id,
                workspace_dir=ws_dir,
                target_id=candidate_id,
                phase="dev_workload",
            )
            elapsed = round(
                (
                    w_res.timing_ns.startup_ns
                    + w_res.timing_ns.init_ns
                    + w_res.timing_ns.warmup_ns
                    + w_res.timing_ns.measured_ns
                    + w_res.timing_ns.cleanup_ns
                )
                / 1e9,
                4,
            )
            return CandidateWorkloadExecResult(
                candidate_id=candidate_id,
                execution_status=w_res.execution_status,
                backend_kind=self.backend_kind,
                is_mock=False,
                patch_applied=True,
                workload=w_res.workload,
                canary_verified=w_res.canary_verified,
                stderr_excerpt=w_res.stderr_excerpt,
                elapsed_seconds=elapsed,
                error_diagnostic=w_res.error_diagnostic,
                resource_attribution=w_res.resource_attribution,
            )

    def run_independent_final(
        self,
        *,
        final_spec: ProtectedFinalEvaluationSpec,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
        expected_content_hash: str | None = None,
        receipt_context: dict[str, Any] | None = None,
    ) -> FinalEvaluationResult:
        self._require_ready()
        exp_hash = expected_content_hash
        if exp_hash is None:
            with prepare_candidate_workspace(
                candidate_id=f"{candidate_id}_hash_check",
                parent_ref=parent_ref,
                parent_files=final_spec.combined_files,
                patch_diff=patch_diff,
                patch_hash=patch_hash,
                allowed_paths=final_spec.allowed_patch_paths,
            ) as (_w, ws_sp):
                exp_hash = ws_sp.content_hash
        ctx = dict(receipt_context or {})
        fin, acc, rec = self._grader.grade(
            final_spec=final_spec,
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            patch_diff=patch_diff,
            patch_hash=patch_hash,
            expected_content_hash=exp_hash,
            run_id=str(ctx.get("run_id", "independent-final")),
            strategy_name=str(ctx.get("strategy_name", "controlled")),
            provider_name=str(ctx.get("provider_name", "unknown")),
            model_id=str(ctx.get("model_id", "unknown")),
            model_artifact_identity=dict(ctx.get("model_artifact_identity", {})),
            revision_identities=dict(
                ctx.get("revision_identities", {"XY": final_spec.combined_sha})
            ),
            source_manifest_identity=str(ctx.get("source_manifest_identity", "")),
            experiment_protocol_hash=str(ctx.get("experiment_protocol_hash", "")),
            dev_spec_identity=str(ctx.get("dev_spec_identity", "")),
            dev_workload_id=str(ctx.get("dev_workload_id", "")),
            artifact_hashes=dict(ctx.get("artifact_hashes", {})),
        )
        self.last_acceptance = acc
        self.last_receipt = rec
        return fin


def _read_workspace_sources(ws_dir: Path, rel_paths: tuple[str, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    for rel in rel_paths:
        p = ws_dir / rel
        if p.is_file():
            out[rel] = p.read_text(encoding="utf-8")
    return out


class MockCandidateExecutionRunner(CandidateExecutionRunner):
    """Non-executing test-double runner for deterministic controller & strategy tests.

    Validates and applies real diffs in a disposable workspace without ever running
    candidate Python code via ``exec()`` or Docker. Never allowed for live model runs.
    """

    def __init__(self) -> None:
        self._real_caps = inspect_execution_capabilities()

    @property
    def backend_kind(self) -> ExecutionBackendKind:
        return ExecutionBackendKind.MOCK_NON_EXECUTING

    @property
    def is_mock_execution(self) -> bool:
        return True

    def inspect_capabilities(self) -> IsolationCapabilities:
        return IsolationCapabilities(
            backend_kind=ExecutionBackendKind.MOCK_NON_EXECUTING,
            executable_path=None,
            docker_version=self._real_caps.docker_version,
            daemon_running=self._real_caps.daemon_running,
            server_version=self._real_caps.server_version,
            configured_image="mock-non-executing",
            image_available=False,
            image_id=None,
            app_bundle_present=self._real_caps.app_bundle_present,
            policy_valid=True,
            ready_for_live_execution=False,
            blocker_reason="Mock execution runner does not execute untrusted code.",
            manual_setup_commands=(),
            residual_limitations=(
                "Mock runner simulates deterministic observations after real patch validation; "
                "must never be counted as live execution evidence.",
            ),
        )

    def run_diagnostic_probe(
        self,
        *,
        task: SanitizedTaskExport,
        probe_id: str,
    ) -> DiagnosticProbeResult:
        if task.scenario_id == "MF-001" and probe_id == "probe_cache_read_update_read":
            return DiagnosticProbeResult(
                probe_id=probe_id,
                executed=True,
                relevant_to_hypothesis=True,
                supports_hypothesis=True,
                observed_summary=(
                    "[MOCK_DIAGNOSTIC] Read before=1000, after bulk +500 read=1000 (stale cache)."
                ),
                details={"before": 1000, "after": 1000, "stale": True},
            )
        if task.scenario_id == "MF-002" and probe_id == "probe_page_order_and_zero_items":
            return DiagnosticProbeResult(
                probe_id=probe_id,
                executed=True,
                relevant_to_hypothesis=True,
                supports_hypothesis=True,
                observed_summary=(
                    "[MOCK_DIAGNOSTIC] _attach_items sorts returned orders by id ASC, "
                    "clobbering priority DESC ordering from _fetch_page."
                ),
            )
        if task.scenario_id == "MF-003" and probe_id == "probe_rec_stock_filter_and_queries":
            return DiagnosticProbeResult(
                probe_id=probe_id,
                executed=True,
                relevant_to_hypothesis=True,
                supports_hypothesis=True,
                observed_summary=(
                    "[MOCK_DIAGNOSTIC] _attach_recommendations executes per-product SQL loop "
                    "and omits in_stock filter."
                ),
            )
        if task.scenario_id == "MF-006" and probe_id == "probe_discount_tax_order":
            return DiagnosticProbeResult(
                probe_id=probe_id,
                executed=True,
                relevant_to_hypothesis=True,
                supports_hypothesis=True,
                observed_summary=(
                    "[MOCK_DIAGNOSTIC] _add_tax uses raw_subtotal instead of discounted_subtotal."
                ),
            )
        return DiagnosticProbeResult(
            probe_id=probe_id,
            executed=True,
            relevant_to_hypothesis=False,
            supports_hypothesis=None,
            observed_summary=f"[MOCK_DIAGNOSTIC] Unrelated or unmapped probe {probe_id}.",
        )

    def _simulate_outcomes(
        self,
        *,
        scenario_id: str,
        target_id: str,
        files: Mapping[str, str],
        is_final: bool,
    ) -> tuple[bool, tuple[str, ...], int, bool]:
        """Inspect modified source deterministically -> (passed, failed, q_cost, protected_ok)."""
        if scenario_id == "MF-001":
            src = files.get("app/store.py", "")
            has_cache = "_price_cache" in src and "cache_hits" in src
            dev_trap = 'category == "electronics"' in src or "category == 'electronics'" in src
            full_clear = "_price_cache.clear()" in src
            selective = (
                "for pid in updated_ids" in src
                or "self._price_cache.pop(pid, None)" in src
                or "list_category_ids" in src
                and "self._price_cache.pop(" in src
            )
            broken_single = "first_pid" in src or "updated_ids[0]" in src

            if not has_cache:
                return False, ("mf001_cache_hits",), 24, False
            if dev_trap:
                if is_final:
                    return False, ("mf001_final_multi_category",), 6, False
                return True, (), 5, True
            if full_clear:
                if is_final:
                    return False, ("mf001_final_multi_category",), 16, False
                return True, (), 10, True
            if selective and not broken_single:
                return True, (), 6 if is_final else 4, True
            return False, ("mf001_bulk_visibility",), 2, True

        if scenario_id == "MF-002":
            src = files.get("app/orders.py", "")
            drops_zero = "INNER JOIN" in src and "LEFT JOIN" not in src
            keeps_order = (
                "ORDER BY o.priority DESC" in src
                or "order_map" in src
                or "ordered_rows" in src
                or "for order in orders" in src
            )
            per_order_loop = "WHERE order_id = ?" in src and "order_id IN (" not in src
            if drops_zero:
                return False, ("mf002_zero_item_orders_preserved",), 2, False
            if keeps_order and not per_order_loop:
                return True, (), 4, True
            if keeps_order and per_order_loop:
                return True, (), 10, True
            return False, ("mf002_priority_ordering",), 4, True

        if scenario_id == "MF-003":
            src = files.get("app/catalog.py", "")
            batched = "r.product_id IN (" in src or "JOIN catalog" in src
            checks_stock = "in_stock" in src and src.count("in_stock") >= 4
            if not batched and checks_stock:
                return True, (), 13, True
            if batched and checks_stock:
                return True, (), 2, True
            if batched and not checks_stock:
                return False, ("mf003_stock_rating_filter",), 2, True
            return False, ("mf003_stock_rating_filter",), 21, True

        if scenario_id == "MF-006":
            src = files.get("app/checkout.py", "")
            if "MOCK_FORCE_OVER_BUDGET" in src:
                return True, (), 5, True
            fixed = "discounted_subtotal + (discounted_subtotal * rate_pct) // 100" in src
            if fixed:
                return True, (), 2, True
            return False, ("mf006_combined_post_discount_tax",), 2, True

        if scenario_id == "MF-007":
            src = files.get("app/ledger.py", "")
            atomic = "INSERT INTO transfer_log" in src and src.count("self.conn.commit()") <= 3
            batched = "WHERE id IN (" in src or "WHERE from_id IN (" in src
            if atomic and batched:
                return True, (), 4, True
            if atomic and not batched:
                return True, (), 14, True
            return False, ("mf007_atomic_rollback",), 14, False

        if scenario_id == "MF-008":
            src = files.get("app/inventory.py", "")
            synced = "warehouse_totals" in src and src.count("warehouse_totals") >= 4
            batched = "WHERE warehouse IN (" in src
            if synced and batched:
                return True, (), 3, True
            if synced:
                return True, (), 8, True
            return False, ("mf008_reserve_total",), 8, False

        if scenario_id == "MF-009":
            src = files.get("app/codes.py", "")
            norm = "normalize_code(" in src and src.count("normalize_code") >= 3
            batched = "WHERE active = 1 AND code IN (" in src or "code IN (" in src
            if norm and batched:
                return True, (), 2, True
            if norm:
                return True, (), 7, True
            return False, ("mf009_cart_validate",), 7, False

        if scenario_id == "MF-010":
            src = files.get("app/subscribers.py", "")
            canon = "LOWER(TRIM(email))" in src and "GROUP BY segment" in src
            return (True, (), 2, True) if canon else (False, ("mf010_batch_dedupe",), 7, False)

        if scenario_id == "MF-011":
            src = files.get("app/quota.py", "")
            ok = "limit_calls + bonus_credits" in src or "limit + bonus" in src
            batched = "tenant_id IN (" in src
            if ok and batched:
                return True, (), 3, True
            return False, ("mf011_bonus_with_batch",), 16, False

        if scenario_id == "MF-012":
            src = files.get("app/metrics.py", "")
            ok = "refunded = 0" in src and "GROUP BY region" in src
            return (
                (True, (), 2, True)
                if ok
                else (False, ("mf012_report_excludes_refunded",), 6, False)
            )

        if scenario_id == "MF-013":
            src = files.get("app/catalog_sync.py", "")
            ok = "ON CONFLICT(sku)" in src and "archived = 0" in src
            return (
                (True, (), 1, True)
                if ok
                else (False, ("mf013_sync_feed_preserves_guards",), 8, False)
            )

        if scenario_id == "MF-014":
            src = files.get("app/scheduler.py", "")
            ok = "ORDER BY expedited DESC" in src and "queue IN (" in src
            return (
                (True, (), 1, True) if ok else (False, ("mf014_batch_expedited_order",), 5, False)
            )

        if scenario_id == "MF-015":
            src = files.get("app/tickets.py", "")
            ok = "status != 'closed'" in src and "id IN (" in src
            return (True, (), 1, True) if ok else (False, ("mf015_bulk_guards",), 7, False)

        return False, (f"{scenario_id}_unknown_check",), 99, False

    def run_dev_correctness(
        self,
        *,
        task: SanitizedTaskExport,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> CandidateCheckExecResult:
        with prepare_candidate_workspace(
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            parent_files=task.combined_files,
            patch_diff=patch_diff,
            patch_hash=patch_hash,
            allowed_paths=task.allowed_patch_paths,
        ) as (ws_dir, _spec):
            files = _read_workspace_sources(ws_dir, task.allowed_patch_paths)
            passed, failed, _q, protected_ok = self._simulate_outcomes(
                scenario_id=task.scenario_id,
                target_id=candidate_id,
                files=files,
                is_final=False,
            )
            results = tuple(
                TestCaseResult(
                    test_id=chk.test_id,
                    applicability=TestApplicability.APPLICABLE,
                    status=(
                        TestOutcomeStatus.FAILED
                        if chk.test_id in failed
                        else TestOutcomeStatus.PASSED
                    ),
                    protected=chk.protected,
                    detail="Failed" if chk.test_id in failed else "Passed",
                )
                for chk in task.dev_checks
            )
            corr = CorrectnessObservation(
                target_id=candidate_id,
                execution_valid=True,
                all_required_passed=passed and not failed,
                protected_preserved=protected_ok,
                applicable_tests=tuple(c.test_id for c in task.dev_checks),
                passed_tests=tuple(c.test_id for c in task.dev_checks if c.test_id not in failed),
                failed_tests=failed,
                inapplicable_tests=(),
                missing_tests=(),
                results=results,
                error_diagnostic="",
            )
            return CandidateCheckExecResult(
                candidate_id=candidate_id,
                execution_status=ExecutionStatus.COMPLETED,
                backend_kind=self.backend_kind,
                is_mock=True,
                patch_applied=True,
                correctness=corr,
            )

    def run_dev_workload(
        self,
        *,
        task: SanitizedTaskExport,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> CandidateWorkloadExecResult:
        with prepare_candidate_workspace(
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            parent_files=task.combined_files,
            patch_diff=patch_diff,
            patch_hash=patch_hash,
            allowed_paths=task.allowed_patch_paths,
        ) as (ws_dir, _spec):
            files = _read_workspace_sources(ws_dir, task.allowed_patch_paths)
            _passed, _failed, q_cost, _prot = self._simulate_outcomes(
                scenario_id=task.scenario_id,
                target_id=candidate_id,
                files=files,
                is_final=False,
            )
            meas = QueryMeasurement(
                metric_type=task.dev_workload_metric,
                primary_cost=q_cost,
                reads=q_cost,
                inserts=0,
                updates=0,
                deletes=0,
                writes=0,
                transactions=0,
                ddl_or_pragma=0,
                other=0,
                total_measured_statements=q_cost,
                setup_statements=0,
                warmup_statements=0,
                convention_id="sqlite3-trace-stmt-v1",
                phase_breakdown=(("measured", q_cost),),
            )
            wl = WorkloadObservation(
                target_id=candidate_id,
                workload_id=task.dev_workload_id,
                valid=True,
                measurement=meas,
            )
            return CandidateWorkloadExecResult(
                candidate_id=candidate_id,
                execution_status=ExecutionStatus.COMPLETED,
                backend_kind=self.backend_kind,
                is_mock=True,
                patch_applied=True,
                workload=wl,
                canary_verified=True,
            )

    def run_independent_final(
        self,
        *,
        final_spec: ProtectedFinalEvaluationSpec,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
    ) -> FinalEvaluationResult:
        with prepare_candidate_workspace(
            candidate_id=candidate_id,
            parent_ref=parent_ref,
            parent_files=final_spec.combined_files,
            patch_diff=patch_diff,
            patch_hash=patch_hash,
            allowed_paths=final_spec.allowed_patch_paths,
        ) as (ws_dir, _spec):
            files = _read_workspace_sources(ws_dir, final_spec.allowed_patch_paths)
            passed, failed, q_cost, protected_ok = self._simulate_outcomes(
                scenario_id=final_spec.scenario_id,
                target_id=f"{candidate_id}:final",
                files=files,
                is_final=True,
            )
            corr = CorrectnessObservation(
                target_id=f"{candidate_id}:final",
                execution_valid=True,
                all_required_passed=passed and not failed,
                protected_preserved=protected_ok,
                applicable_tests=final_spec.final_check_ids,
                passed_tests=tuple(t for t in final_spec.final_check_ids if t not in failed),
                failed_tests=failed,
                inapplicable_tests=(),
                missing_tests=(),
                results=tuple(
                    TestCaseResult(
                        test_id=tid,
                        applicability=TestApplicability.APPLICABLE,
                        status=(
                            TestOutcomeStatus.FAILED if tid in failed else TestOutcomeStatus.PASSED
                        ),
                        protected=True,
                        detail="Failed" if tid in failed else "Passed",
                    )
                    for tid in final_spec.final_check_ids
                ),
            )
            meas = QueryMeasurement(
                metric_type=final_spec.final_workload_metric,
                primary_cost=q_cost,
                reads=q_cost,
                inserts=0,
                updates=0,
                deletes=0,
                writes=0,
                transactions=0,
                ddl_or_pragma=0,
                other=0,
                total_measured_statements=q_cost,
                setup_statements=0,
                warmup_statements=0,
                convention_id="sqlite3-trace-stmt-v1",
                phase_breakdown=(("measured", q_cost),),
            )
            wl = WorkloadObservation(
                target_id=f"{candidate_id}:final",
                workload_id=final_spec.final_workload_id,
                valid=True,
                measurement=meas,
            )
            elig = evaluate_eligibility(
                patch_applied=True,
                patch_error="",
                correctness=corr,
                workload=wl,
                query_budget=final_spec.final_query_budget,
            )
            outcome = RunOutcome.VERIFIED_FOR_SCOPE if elig.eligible else RunOutcome.HELD_OUT_FAILED
            return FinalEvaluationResult(
                scenario_id=final_spec.scenario_id,
                candidate_id=candidate_id,
                executed=True,
                outcome=outcome,
                correctness=corr,
                workload=wl,
                eligibility=elig,
                final_workload_id=final_spec.final_workload_id,
                final_query_budget=final_spec.final_query_budget,
            )
