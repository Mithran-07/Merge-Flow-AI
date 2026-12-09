"""Hardened independent final grader enforcing CP4 reconstruction, isolation, and receipts."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mergeflow.errors import ExecutionUnavailableError, PatchApplicationError, PatchValidationError
from mergeflow.models import FinalEvaluationResult, RunOutcome
from mergeflow.verification.acceptance import evaluate_structured_acceptance
from mergeflow.verification.models import (
    PerformanceGatePolicy,
    StructuredAcceptanceResult,
    VerificationReceipt,
)
from mergeflow.verification.receipts import build_verification_receipt

if TYPE_CHECKING:
    from mergeflow.execution.models import ExecutionStatus, ProtectedFinalEvaluationSpec
    from mergeflow.execution.trusted_evaluator import TrustedEvaluator


class IndependentFinalGrader:
    """Evaluates frozen candidates strictly outside search state and candidate containers."""

    def __init__(
        self,
        evaluator: TrustedEvaluator,
        *,
        performance_policy: PerformanceGatePolicy = PerformanceGatePolicy.QUERY_BUDGET_ONLY,
    ) -> None:
        self._evaluator = evaluator
        self._performance_policy = performance_policy

    def grade(
        self,
        *,
        final_spec: ProtectedFinalEvaluationSpec,
        candidate_id: str,
        parent_ref: str,
        patch_diff: str,
        patch_hash: str,
        expected_content_hash: str,
        run_id: str = "independent-final",
        strategy_name: str = "controlled",
        provider_name: str = "controlled",
        model_id: str = "controlled-reference",
        model_artifact_identity: dict[str, Any] | None = None,
        revision_identities: dict[str, str | None] | None = None,
        source_manifest_identity: str = "",
        experiment_protocol_hash: str = "",
        dev_spec_identity: str = "",
        dev_workload_id: str = "",
        statistical_evidence: dict[str, Any] | None = None,
        artifact_hashes: dict[str, str] | None = None,
        receipt_id: str | None = None,
    ) -> tuple[FinalEvaluationResult, StructuredAcceptanceResult, VerificationReceipt]:
        """Reconstruct candidate independently, run fresh Docker+broker grading, emit receipt."""
        from mergeflow.execution.models import ExecutionStatus
        from mergeflow.execution.patch_validator import validate_candidate_patch
        from mergeflow.execution.policy import validate_execution_policy
        from mergeflow.execution.workspace import prepare_candidate_workspace

        policy = self._evaluator.policy
        policy_valid = True
        try:
            validate_execution_policy(policy)
        except ExecutionUnavailableError:
            policy_valid = False

        # Revalidate patch boundaries independently before reconstruction
        patch_val = validate_candidate_patch(
            patch_diff=patch_diff,
            parent_ref=parent_ref,
            allowed_paths=final_spec.allowed_patch_paths,
            policy=policy,
            expected_parent_ref=final_spec.combined_sha,
        )
        if not patch_val.valid:
            acc = evaluate_structured_acceptance(
                candidate_identity_valid=False,
                execution_policy_valid=policy_valid,
                execution_status=ExecutionStatus.PATCH_REJECTED,
                canary_verified=True,
                correctness=None,
                workload=None,
                frozen_query_budget=final_spec.final_query_budget,
                performance_policy=self._performance_policy,
            )
            fin = FinalEvaluationResult(
                scenario_id=final_spec.scenario_id,
                candidate_id=candidate_id,
                executed=False,
                outcome=RunOutcome.INVALID_EVIDENCE,
                correctness=None,
                workload=None,
                eligibility=None,
                final_workload_id=final_spec.final_workload_id,
                final_query_budget=final_spec.final_query_budget,
                error_diagnostic="; ".join(patch_val.rejection_reasons),
            )
            rec = self._emit_receipt(
                receipt_id=receipt_id or f"rcpt-{run_id}-{candidate_id}",
                run_id=run_id,
                final_spec=final_spec,
                strategy_name=strategy_name,
                provider_name=provider_name,
                model_id=model_id,
                model_artifact_identity=model_artifact_identity or {},
                revision_identities=revision_identities or {"XY": final_spec.combined_sha},
                candidate_id=candidate_id,
                patch_hash=patch_hash,
                content_hash="",
                source_manifest_identity=source_manifest_identity,
                experiment_protocol_hash=experiment_protocol_hash,
                dev_spec_identity=dev_spec_identity,
                dev_workload_id=dev_workload_id,
                correctness=None,
                workload=None,
                acceptance=acc,
                execution_status=ExecutionStatus.PATCH_REJECTED,
                canary_verified=True,
                candidate_identity_valid=False,
                execution_policy_valid=policy_valid,
                statistical_evidence=statistical_evidence,
                artifact_hashes=artifact_hashes,
            )
            return fin, acc, rec

        try:
            with prepare_candidate_workspace(
                candidate_id=f"{candidate_id}_final",
                parent_ref=parent_ref,
                parent_files=final_spec.combined_files,
                patch_diff=patch_diff,
                patch_hash=patch_hash,
                allowed_paths=final_spec.allowed_patch_paths,
            ) as (ws_dir, ws_spec):
                identity_ok = ws_spec.content_hash == expected_content_hash
                if not identity_ok:
                    acc = evaluate_structured_acceptance(
                        candidate_identity_valid=False,
                        execution_policy_valid=policy_valid,
                        execution_status=ExecutionStatus.INVALID_EVIDENCE,
                        canary_verified=True,
                        correctness=None,
                        workload=None,
                        frozen_query_budget=final_spec.final_query_budget,
                        performance_policy=self._performance_policy,
                    )
                    fin = FinalEvaluationResult(
                        scenario_id=final_spec.scenario_id,
                        candidate_id=candidate_id,
                        executed=False,
                        outcome=RunOutcome.INVALID_EVIDENCE,
                        correctness=None,
                        workload=None,
                        eligibility=None,
                        final_workload_id=final_spec.final_workload_id,
                        final_query_budget=final_spec.final_query_budget,
                        error_diagnostic=(
                            f"Candidate content_hash mismatch: expected={expected_content_hash}, "
                            f"reconstructed={ws_spec.content_hash}"
                        ),
                    )
                    rec = self._emit_receipt(
                        receipt_id=receipt_id or f"rcpt-{run_id}-{candidate_id}",
                        run_id=run_id,
                        final_spec=final_spec,
                        strategy_name=strategy_name,
                        provider_name=provider_name,
                        model_id=model_id,
                        model_artifact_identity=model_artifact_identity or {},
                        revision_identities=revision_identities or {"XY": final_spec.combined_sha},
                        candidate_id=candidate_id,
                        patch_hash=patch_hash,
                        content_hash=ws_spec.content_hash,
                        source_manifest_identity=source_manifest_identity,
                        experiment_protocol_hash=experiment_protocol_hash,
                        dev_spec_identity=dev_spec_identity,
                        dev_workload_id=dev_workload_id,
                        correctness=None,
                        workload=None,
                        acceptance=acc,
                        execution_status=ExecutionStatus.INVALID_EVIDENCE,
                        canary_verified=True,
                        candidate_identity_valid=False,
                        execution_policy_valid=policy_valid,
                        statistical_evidence=statistical_evidence,
                        artifact_hashes=artifact_hashes,
                    )
                    return fin, acc, rec

                # Fresh hardened container correctness phase
                corr_res = self._evaluator.run_correctness(
                    scenario_id=final_spec.scenario_id,
                    workspace_dir=ws_dir,
                    target_id=f"{candidate_id}:final",
                    phase="final_correctness",
                )
                # Fresh hardened container workload phase
                wl_res = self._evaluator.run_workload(
                    scenario_id=final_spec.scenario_id,
                    workspace_dir=ws_dir,
                    target_id=f"{candidate_id}:final",
                    phase="final_workload",
                )
        except (PatchApplicationError, PatchValidationError) as exc:
            acc = evaluate_structured_acceptance(
                candidate_identity_valid=False,
                execution_policy_valid=policy_valid,
                execution_status=ExecutionStatus.PATCH_REJECTED,
                canary_verified=True,
                correctness=None,
                workload=None,
                frozen_query_budget=final_spec.final_query_budget,
                performance_policy=self._performance_policy,
            )
            fin = FinalEvaluationResult(
                scenario_id=final_spec.scenario_id,
                candidate_id=candidate_id,
                executed=False,
                outcome=RunOutcome.INVALID_EVIDENCE,
                correctness=None,
                workload=None,
                eligibility=None,
                final_workload_id=final_spec.final_workload_id,
                final_query_budget=final_spec.final_query_budget,
                error_diagnostic=str(exc),
            )
            rec = self._emit_receipt(
                receipt_id=receipt_id or f"rcpt-{run_id}-{candidate_id}",
                run_id=run_id,
                final_spec=final_spec,
                strategy_name=strategy_name,
                provider_name=provider_name,
                model_id=model_id,
                model_artifact_identity=model_artifact_identity or {},
                revision_identities=revision_identities or {"XY": final_spec.combined_sha},
                candidate_id=candidate_id,
                patch_hash=patch_hash,
                content_hash=expected_content_hash,
                source_manifest_identity=source_manifest_identity,
                experiment_protocol_hash=experiment_protocol_hash,
                dev_spec_identity=dev_spec_identity,
                dev_workload_id=dev_workload_id,
                correctness=None,
                workload=None,
                acceptance=acc,
                execution_status=ExecutionStatus.PATCH_REJECTED,
                canary_verified=True,
                candidate_identity_valid=False,
                execution_policy_valid=policy_valid,
                statistical_evidence=statistical_evidence,
                artifact_hashes=artifact_hashes,
            )
            return fin, acc, rec

        # Combine execution status carefully without allowing infra/protocol faults to pass
        if (
            corr_res.execution_status == ExecutionStatus.INVALID_EVIDENCE
            or wl_res.execution_status == ExecutionStatus.INVALID_EVIDENCE
            or not wl_res.canary_verified
        ):
            eff_status = ExecutionStatus.INVALID_EVIDENCE
        elif (
            corr_res.execution_status == ExecutionStatus.TIMEOUT
            or wl_res.execution_status == ExecutionStatus.TIMEOUT
        ):
            eff_status = ExecutionStatus.TIMEOUT
        elif (
            corr_res.execution_status == ExecutionStatus.INFRASTRUCTURE_ERROR
            or wl_res.execution_status == ExecutionStatus.INFRASTRUCTURE_ERROR
        ):
            eff_status = ExecutionStatus.INFRASTRUCTURE_ERROR
        else:
            eff_status = ExecutionStatus.COMPLETED

        lat_dec = (
            str(statistical_evidence.get("latency_decision"))
            if isinstance(statistical_evidence, dict)
            and statistical_evidence.get("latency_decision")
            else None
        )
        acc = evaluate_structured_acceptance(
            candidate_identity_valid=True,
            execution_policy_valid=policy_valid,
            execution_status=eff_status,
            canary_verified=wl_res.canary_verified,
            correctness=corr_res.correctness,
            workload=wl_res.workload,
            frozen_query_budget=final_spec.final_query_budget,
            performance_policy=self._performance_policy,
            latency_decision=lat_dec,
        )
        if acc.verified_for_scope:
            outcome = RunOutcome.VERIFIED_FOR_SCOPE
        elif (
            eff_status == ExecutionStatus.INVALID_EVIDENCE
            or not acc.conditions.authoritative_measurements_valid
        ):
            outcome = RunOutcome.INVALID_EVIDENCE
        elif eff_status in {ExecutionStatus.INFRASTRUCTURE_ERROR, ExecutionStatus.TIMEOUT}:
            outcome = RunOutcome.INFRASTRUCTURE_ERROR
        else:
            outcome = RunOutcome.HELD_OUT_FAILED

        from mergeflow.verification.gate import evaluate_eligibility

        compat_elig = evaluate_eligibility(
            patch_applied=True,
            patch_error="",
            correctness=corr_res.correctness,
            workload=wl_res.workload if wl_res.canary_verified else None,
            query_budget=final_spec.final_query_budget,
            infrastructure_error=(eff_status != ExecutionStatus.COMPLETED),
        )
        fin = FinalEvaluationResult(
            scenario_id=final_spec.scenario_id,
            candidate_id=candidate_id,
            executed=(eff_status == ExecutionStatus.COMPLETED),
            outcome=outcome,
            correctness=corr_res.correctness,
            workload=wl_res.workload,
            eligibility=compat_elig,
            final_workload_id=final_spec.final_workload_id,
            final_query_budget=final_spec.final_query_budget,
            error_diagnostic="; ".join(
                d for d in (corr_res.error_diagnostic, wl_res.error_diagnostic) if d
            ),
        )
        rec = self._emit_receipt(
            receipt_id=receipt_id or f"rcpt-{run_id}-{candidate_id}",
            run_id=run_id,
            final_spec=final_spec,
            strategy_name=strategy_name,
            provider_name=provider_name,
            model_id=model_id,
            model_artifact_identity=model_artifact_identity or {},
            revision_identities=revision_identities or {"XY": final_spec.combined_sha},
            candidate_id=candidate_id,
            patch_hash=patch_hash,
            content_hash=ws_spec.content_hash,
            source_manifest_identity=source_manifest_identity,
            experiment_protocol_hash=experiment_protocol_hash,
            dev_spec_identity=dev_spec_identity,
            dev_workload_id=dev_workload_id,
            correctness=corr_res.correctness,
            workload=wl_res.workload,
            acceptance=acc,
            execution_status=eff_status,
            canary_verified=wl_res.canary_verified,
            candidate_identity_valid=True,
            execution_policy_valid=policy_valid,
            statistical_evidence=statistical_evidence,
            artifact_hashes=artifact_hashes,
        )
        return fin, acc, rec

    def _emit_receipt(
        self,
        *,
        receipt_id: str,
        run_id: str,
        final_spec: ProtectedFinalEvaluationSpec,
        strategy_name: str,
        provider_name: str,
        model_id: str,
        model_artifact_identity: dict[str, Any],
        revision_identities: dict[str, str | None],
        candidate_id: str,
        patch_hash: str,
        content_hash: str,
        source_manifest_identity: str,
        experiment_protocol_hash: str,
        dev_spec_identity: str,
        dev_workload_id: str,
        correctness: Any,
        workload: Any,
        acceptance: StructuredAcceptanceResult,
        execution_status: ExecutionStatus,
        canary_verified: bool,
        candidate_identity_valid: bool,
        execution_policy_valid: bool,
        statistical_evidence: dict[str, Any] | None,
        artifact_hashes: dict[str, str] | None,
    ) -> VerificationReceipt:
        caps = self._evaluator.inspect_capabilities()
        from mergeflow.execution.patch_validator import compute_sha256
        from mergeflow.execution.resource_broker import CP4_MEASUREMENT_CONVENTION_ID

        final_spec_sha = compute_sha256(
            f"{final_spec.scenario_id}:{','.join(final_spec.final_check_ids)}:{final_spec.final_workload_id}"
        )
        return build_verification_receipt(
            receipt_id=receipt_id,
            run_id=run_id,
            scenario_id=final_spec.scenario_id,
            strategy_name=strategy_name,
            provider_name=provider_name,
            model_id=model_id,
            model_artifact_identity=model_artifact_identity,
            immutable_revision_identities=revision_identities,
            selected_candidate_id=candidate_id,
            selected_patch_hash=patch_hash,
            candidate_content_hash=content_hash,
            source_manifest_identity=source_manifest_identity,
            experiment_protocol_hash=experiment_protocol_hash,
            dev_spec_identity=dev_spec_identity,
            final_spec_identity=final_spec_sha,
            workload_identities={
                "dev_workload_id": dev_workload_id,
                "final_workload_id": final_spec.final_workload_id,
            },
            execution_environment_identity={
                "backend": "hardened_trusted_evaluator",
                "container_image": self._evaluator.policy.container_image,
                "image_id": caps.image_id,
                "docker_server_version": caps.server_version,
                "subprocess_test_mode": self._evaluator._use_subprocess,
            },
            resource_measurement_convention=CP4_MEASUREMENT_CONVENTION_ID,
            correctness=correctness,
            workload=workload,
            acceptance=acceptance,
            execution_status=execution_status,
            canary_verified=canary_verified,
            candidate_identity_valid=candidate_identity_valid,
            execution_policy_valid=execution_policy_valid,
            statistical_performance_evidence=statistical_evidence,
            artifact_hashes=artifact_hashes,
        )
