"""Pilot execution engine for single-scenario evaluation, comparison, and reproducibility."""

from __future__ import annotations

import platform
import sqlite3
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mergeflow.evaluation.interference import analyze_interference
from mergeflow.evaluation.revisions import FourRevisionEvaluator
from mergeflow.models import (
    CandidateExecutionRecord,
    ContinuationDecision,
    ExperimentBudget,
    FinalEvaluationResult,
    FixtureRepoInfo,
    FullPoolReference,
    InterferenceAnalysis,
    PolicyResult,
    RevisionEvaluation,
    RevisionRole,
    RunOutcome,
    ScenarioComparisonResult,
    serialize_value,
)
from mergeflow.pilot.protocol import (
    PRIMARY_BUDGET,
    SENSITIVITY_BUDGETS,
    build_protocol_manifest,
    evaluate_continuation_decision,
)
from mergeflow.pilot.scenarios import get_scenario, list_scenarios
from mergeflow.repository.workspace import RepositoryManager, SyntheticRepoBuilder
from mergeflow.search.base import PolicyEnvironment
from mergeflow.search.baselines import (
    FirstCorrectPolicy,
    OrdinaryIntegrationGatePolicy,
    StrongSequentialPolicy,
)
from mergeflow.search.joint import JointFeedbackPolicy
from mergeflow.verification.gate import CandidateEvaluator, run_independent_final_evaluation


@dataclass(frozen=True)
class SingleScenarioEvaluation:
    """Output of evaluating B, X, Y, XY for a single scenario without repair search."""

    scenario_id: str
    title: str
    repo_info: FixtureRepoInfo
    revisions: dict[str, RevisionEvaluation]
    interference: InterferenceAnalysis


@dataclass(frozen=True)
class PilotRunBundle:
    """Complete result bundle for a CP1 pilot run."""

    protocol_manifest: dict[str, Any]
    comparisons: tuple[ScenarioComparisonResult, ...]
    continuation_decision: ContinuationDecision
    sensitivity_results: dict[str, list[dict[str, Any]]]
    reproducibility_report: dict[str, Any]
    environment_metadata: dict[str, str]


def _evaluate_full_pool_reference(
    *,
    repo_manager: RepositoryManager,
    repo_info: FixtureRepoInfo,
    scenario_id: str,
) -> FullPoolReference:
    scenario = get_scenario(scenario_id)
    evaluator = CandidateEvaluator(
        repo_manager=repo_manager,
        repo_info=repo_info,
        scenario=scenario,
    )
    records: list[CandidateExecutionRecord] = []
    final_results: list[FinalEvaluationResult] = []
    dev_correct_count = 0
    within_budget_count = 0
    dev_eligible_count = 0
    final_verified_count = 0
    feasible_ids: list[str] = []

    for candidate in scenario.candidates:
        rec = evaluator.run_both(candidate)
        records.append(rec)
        elig = rec.eligibility
        if elig.required_correctness_checks_pass and elig.protected_requirements_preserved:
            dev_correct_count += 1
        if elig.within_query_budget:
            within_budget_count += 1
        if elig.eligible:
            dev_eligible_count += 1
        fin = run_independent_final_evaluation(
            repo_manager=repo_manager,
            repo_info=repo_info,
            scenario=scenario,
            candidate=candidate,
        )
        final_results.append(fin)
        if fin.outcome == RunOutcome.VERIFIED_FOR_SCOPE:
            final_verified_count += 1
            if elig.eligible:
                feasible_ids.append(candidate.metadata.candidate_id)

    return FullPoolReference(
        scenario_id=scenario.scenario_id,
        pool_size=len(scenario.candidates),
        dev_correct_count=dev_correct_count,
        within_budget_count=within_budget_count,
        dev_eligible_count=dev_eligible_count,
        final_verified_count=final_verified_count,
        feasible_candidate_ids=tuple(feasible_ids),
        records=tuple(records),
        final_results=tuple(final_results),
    )


def _attach_final_eval(
    *,
    policy_res: PolicyResult,
    repo_manager: RepositoryManager,
    repo_info: FixtureRepoInfo,
    scenario_id: str,
) -> PolicyResult:
    scenario = get_scenario(scenario_id)
    if policy_res.selected_candidate_id is None:
        return policy_res

    cand_by_id = {c.metadata.candidate_id: c for c in scenario.candidates}
    selected_cand = cand_by_id[policy_res.selected_candidate_id]
    final_res = run_independent_final_evaluation(
        repo_manager=repo_manager,
        repo_info=repo_info,
        scenario=scenario,
        candidate=selected_cand,
    )
    return PolicyResult(
        policy_name=policy_res.policy_name,
        scenario_id=policy_res.scenario_id,
        applicable_task=policy_res.applicable_task,
        evaluation_sequence=policy_res.evaluation_sequence,
        action_log=policy_res.action_log,
        selected_candidate_id=policy_res.selected_candidate_id,
        search_outcome=policy_res.search_outcome,
        dev_eligibility=policy_res.dev_eligibility,
        candidate_records=policy_res.candidate_records,
        budget_usage=policy_res.budget_usage,
        final_evaluation=final_res,
    )


def evaluate_scenario(scenario_id: str) -> SingleScenarioEvaluation:
    """Materialize a disposable Git repo for ``scenario_id`` and run 4-revision evaluation."""
    scenario = get_scenario(scenario_id)
    builder = SyntheticRepoBuilder()
    evaluator = FourRevisionEvaluator()

    with tempfile.TemporaryDirectory(prefix=f"mergeflow_eval_{scenario.scenario_id}_") as tmp_dir:
        repo_info = builder.build_fixture_repo(
            scenario_id=scenario.scenario_id,
            repo_dir=Path(tmp_dir) / "fixture",
            base_files=scenario.base_files,
            branch_x_files=scenario.branch_x_files,
            branch_y_files=scenario.branch_y_files,
        )
        repo_manager = RepositoryManager(Path(repo_info.repo_dir))
        rev_map = evaluator.evaluate_all(
            repo_manager=repo_manager,
            repo_info=repo_info,
            scenario=scenario,
        )
        interference = analyze_interference(
            scenario_id=scenario.scenario_id,
            revisions=rev_map,
            query_budget=scenario.dev_query_budget,
            checks=scenario.dev_checks,
            workload_comparable=scenario.workload_comparable,
        )
        sanitized_info = FixtureRepoInfo(
            scenario_id=repo_info.scenario_id,
            repo_dir="disposable_fixture",
            base_sha=repo_info.base_sha,
            branch_x_sha=repo_info.branch_x_sha,
            branch_y_sha=repo_info.branch_y_sha,
            merge_base_sha=repo_info.merge_base_sha,
            combined_sha=repo_info.combined_sha,
            merge_clean=repo_info.merge_clean,
            outcome=repo_info.outcome,
            conflict_files=repo_info.conflict_files,
            diagnostics=repo_info.diagnostics,
        )
        return SingleScenarioEvaluation(
            scenario_id=scenario.scenario_id,
            title=scenario.title,
            repo_info=sanitized_info,
            revisions={role.value: rev for role, rev in rev_map.items()},
            interference=interference,
        )


def compare_scenario(
    scenario_id: str,
    *,
    budget: ExperimentBudget = PRIMARY_BUDGET,
    include_full_pool: bool = True,
) -> ScenarioComparisonResult:
    """Run four-revision evaluation plus fair isolated policy comparisons for a scenario."""
    scenario = get_scenario(scenario_id)
    builder = SyntheticRepoBuilder()
    rev_evaluator = FourRevisionEvaluator()

    with tempfile.TemporaryDirectory(prefix=f"mergeflow_cmp_{scenario.scenario_id}_") as tmp_dir:
        repo_info = builder.build_fixture_repo(
            scenario_id=scenario.scenario_id,
            repo_dir=Path(tmp_dir) / "fixture",
            base_files=scenario.base_files,
            branch_x_files=scenario.branch_x_files,
            branch_y_files=scenario.branch_y_files,
        )
        repo_manager = RepositoryManager(Path(repo_info.repo_dir))
        rev_map = rev_evaluator.evaluate_all(
            repo_manager=repo_manager,
            repo_info=repo_info,
            scenario=scenario,
        )
        interference = analyze_interference(
            scenario_id=scenario.scenario_id,
            revisions=rev_map,
            query_budget=scenario.dev_query_budget,
            checks=scenario.dev_checks,
            workload_comparable=scenario.workload_comparable,
        )
        combined_rev = rev_map[RevisionRole.COMBINED]
        baseline_a = OrdinaryIntegrationGatePolicy().run(
            scenario_id=scenario.scenario_id,
            combined_eval=combined_rev,
            query_budget=scenario.dev_query_budget,
            applicable_task=interference.repair_applicable,
        )

        if not interference.repair_applicable or not scenario.candidates:
            non_repair_outcome = interference.run_outcome
            stub_policies: dict[str, PolicyResult] = {}
            for policy_cls in (FirstCorrectPolicy, StrongSequentialPolicy, JointFeedbackPolicy):
                env = PolicyEnvironment(
                    scenario_id=scenario.scenario_id,
                    candidates=(),
                    evaluator=CandidateEvaluator(
                        repo_manager=repo_manager,
                        repo_info=repo_info,
                        scenario=scenario,
                    ),
                    query_budget=scenario.dev_query_budget,
                    budget=budget,
                )
                stub_policies[policy_cls.name] = PolicyResult(
                    policy_name=policy_cls.name,
                    scenario_id=scenario.scenario_id,
                    applicable_task=False,
                    evaluation_sequence=(),
                    action_log=("skipped:non_repair_or_single_branch_task",),
                    selected_candidate_id=None,
                    search_outcome=non_repair_outcome,
                    dev_eligibility=None,
                    candidate_records=(),
                    budget_usage=env.usage(),
                    final_evaluation=None,
                )
            return ScenarioComparisonResult(
                scenario_id=scenario.scenario_id,
                title=scenario.title,
                is_repair_control=scenario.is_repair_control,
                control_expectation=scenario.control_expectation,
                revisions={role.value: rev for role, rev in rev_map.items()},
                interference=interference,
                baseline_a=baseline_a,
                full_pool_reference=None,
                policy_results=stub_policies,
                pair_summary={
                    "applicable_task": False,
                    "classification": interference.classification.value,
                    "outcome": non_repair_outcome.value,
                    "joint_vs_sequential_success": "not_applicable",
                    "joint_vs_sequential_efficiency": "not_applicable",
                },
            )

        full_pool = (
            _evaluate_full_pool_reference(
                repo_manager=repo_manager,
                repo_info=repo_info,
                scenario_id=scenario.scenario_id,
            )
            if include_full_pool
            else None
        )

        cand_evaluator = CandidateEvaluator(
            repo_manager=repo_manager,
            repo_info=repo_info,
            scenario=scenario,
        )

        policy_results: dict[str, PolicyResult] = {}
        for policy in (FirstCorrectPolicy(), StrongSequentialPolicy(), JointFeedbackPolicy()):
            isolated_env = PolicyEnvironment(
                scenario_id=scenario.scenario_id,
                candidates=scenario.candidates,
                evaluator=cand_evaluator,
                query_budget=scenario.dev_query_budget,
                budget=budget,
            )
            raw_res = policy.run(isolated_env, applicable_task=True)
            policy_results[policy.name] = _attach_final_eval(
                policy_res=raw_res,
                repo_manager=repo_manager,
                repo_info=repo_info,
                scenario_id=scenario.scenario_id,
            )

        seq = policy_results[StrongSequentialPolicy.name]
        jnt = policy_results[JointFeedbackPolicy.name]
        seq_ok = (
            seq.final_evaluation is not None
            and seq.final_evaluation.outcome == RunOutcome.VERIFIED_FOR_SCOPE
        )
        jnt_ok = (
            jnt.final_evaluation is not None
            and jnt.final_evaluation.outcome == RunOutcome.VERIFIED_FOR_SCOPE
        )
        if jnt_ok and not seq_ok:
            succ_cmp = "joint_win"
            eff_cmp = "not_applicable"
        elif seq_ok and not jnt_ok:
            succ_cmp = "sequential_win"
            eff_cmp = "not_applicable"
        else:
            succ_cmp = "tie"
            if jnt_ok and seq_ok:
                ju = jnt.budget_usage.total_units_charged
                su = seq.budget_usage.total_units_charged
                eff_cmp = "joint_win" if ju < su else ("sequential_win" if su < ju else "tie")
            else:
                eff_cmp = "tie"

        return ScenarioComparisonResult(
            scenario_id=scenario.scenario_id,
            title=scenario.title,
            is_repair_control=scenario.is_repair_control,
            control_expectation=scenario.control_expectation,
            revisions={role.value: rev for role, rev in rev_map.items()},
            interference=interference,
            baseline_a=baseline_a,
            full_pool_reference=full_pool,
            policy_results=policy_results,
            pair_summary={
                "applicable_task": True,
                "classification": interference.classification.value,
                "joint_selected": jnt.selected_candidate_id,
                "joint_final_outcome": (
                    jnt.final_evaluation.outcome.value
                    if jnt.final_evaluation
                    else jnt.search_outcome.value
                ),
                "joint_units": jnt.budget_usage.total_units_charged,
                "sequential_selected": seq.selected_candidate_id,
                "sequential_final_outcome": (
                    seq.final_evaluation.outcome.value
                    if seq.final_evaluation
                    else seq.search_outcome.value
                ),
                "sequential_units": seq.budget_usage.total_units_charged,
                "joint_vs_sequential_success": succ_cmp,
                "joint_vs_sequential_efficiency": eff_cmp,
            },
        )


def _deterministic_signature(
    comparisons: tuple[ScenarioComparisonResult, ...],
) -> list[dict[str, Any]]:
    """Strip intentionally variable runtime metadata (elapsed_seconds) for determinism diffing."""
    sig: list[dict[str, Any]] = []
    for comp in comparisons:
        revs_sig = {}
        for role_key, rev in sorted(comp.revisions.items()):
            revs_sig[role_key] = {
                "commit_sha": rev.commit_sha,
                "passed_tests": list(rev.correctness.passed_tests),
                "failed_tests": list(rev.correctness.failed_tests),
                "inapplicable_tests": list(rev.correctness.inapplicable_tests),
                "missing_tests": list(rev.correctness.missing_tests),
                "primary_cost": (
                    rev.workload.measurement.primary_cost
                    if rev.workload.measurement is not None
                    else None
                ),
            }
        pol_sig = {}
        for pname, pres in sorted(comp.policy_results.items()):
            pol_sig[pname] = {
                "sequence": list(pres.evaluation_sequence),
                "selected": pres.selected_candidate_id,
                "search_outcome": pres.search_outcome.value,
                "units": pres.budget_usage.total_units_charged,
                "proposals": pres.budget_usage.proposals,
                "final_outcome": (
                    pres.final_evaluation.outcome.value if pres.final_evaluation else None
                ),
                "final_cost": (
                    pres.final_evaluation.workload.measurement.primary_cost
                    if pres.final_evaluation
                    and pres.final_evaluation.workload
                    and pres.final_evaluation.workload.measurement
                    else None
                ),
            }
        sig.append(
            {
                "scenario_id": comp.scenario_id,
                "classification": comp.interference.classification.value
                if comp.interference
                else None,
                "contrast": (
                    comp.interference.performance_contrast.interaction_contrast
                    if comp.interference
                    else None
                ),
                "revisions": revs_sig,
                "policies": pol_sig,
            }
        )
    return sig


def run_pilot(
    *,
    budget: ExperimentBudget = PRIMARY_BUDGET,
    sensitivity_budgets: tuple[ExperimentBudget, ...] = SENSITIVITY_BUDGETS,
    reproducibility_runs: int = 2,
) -> PilotRunBundle:
    """Execute the complete six-scenario CP1 pilot, sensitivity sweep, and reproducibility check."""
    manifest = build_protocol_manifest(budget=budget, sensitivity_budgets=sensitivity_budgets)
    scenarios = list_scenarios()

    comparisons = tuple(
        compare_scenario(sc.scenario_id, budget=budget, include_full_pool=True) for sc in scenarios
    )
    continuation = evaluate_continuation_decision(comparisons)

    sensitivity_summary: dict[str, list[dict[str, Any]]] = {}
    for s_budget in sensitivity_budgets:
        if s_budget.name == budget.name:
            s_comparisons = comparisons
        else:
            s_comparisons = tuple(
                compare_scenario(sc.scenario_id, budget=s_budget, include_full_pool=False)
                for sc in scenarios
            )
        sensitivity_summary[s_budget.name] = [
            serialize_value(comp.pair_summary) | {"scenario_id": comp.scenario_id}
            for comp in s_comparisons
        ]

    base_sig = _deterministic_signature(comparisons)
    run_count = max(1, reproducibility_runs)
    mismatches: list[dict[str, Any]] = []
    for run_idx in range(2, run_count + 1):
        repeat_comparisons = tuple(
            compare_scenario(sc.scenario_id, budget=budget, include_full_pool=False)
            for sc in scenarios
        )
        repeat_sig = _deterministic_signature(repeat_comparisons)
        if repeat_sig != base_sig:
            mismatches.append({"run_index": run_idx, "mismatch": True})

    repro_report = {
        "protocol_version": manifest["protocol_version"],
        "protocol_sha256": manifest["protocol_sha256"],
        "runs_executed": run_count,
        "deterministic_match": len(mismatches) == 0,
        "excluded_variable_fields": ["elapsed_seconds", "execution_timestamp", "temp_repo_dir"],
        "mismatches": mismatches,
        "verified_signature": base_sig,
    }
    env_meta = {
        "python_version": platform.python_version(),
        "sqlite_version": sqlite3.sqlite_version,
        "os": f"{platform.system()} {platform.mac_ver()[0] or platform.release()}",
        "architecture": platform.machine(),
    }

    return PilotRunBundle(
        protocol_manifest=manifest,
        comparisons=comparisons,
        continuation_decision=continuation,
        sensitivity_results=sensitivity_summary,
        reproducibility_report=repro_report,
        environment_metadata=env_meta,
    )
