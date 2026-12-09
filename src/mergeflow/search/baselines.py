"""Baseline search policies A (Ordinary Gate), B (First-Correct), and C (Strong Sequential)."""

from __future__ import annotations

from mergeflow.models import (
    BudgetUsage,
    CorrectnessObservation,
    PolicyResult,
    RevisionEvaluation,
    RunOutcome,
)
from mergeflow.search.base import PolicyEnvironment
from mergeflow.verification.gate import evaluate_eligibility


def _is_functionally_correct(obs: CorrectnessObservation | None) -> bool:
    return (
        obs is not None
        and obs.execution_valid
        and obs.all_required_passed
        and obs.protected_preserved
    )


class OrdinaryIntegrationGatePolicy:
    """Baseline A: evaluate merged XY directly without repair search."""

    name = "baseline_a_ordinary_gate"

    def run(
        self,
        *,
        scenario_id: str,
        combined_eval: RevisionEvaluation,
        query_budget: int,
        applicable_task: bool,
    ) -> PolicyResult:
        """Check whether XY passes correctness and query budget without repairs."""
        elig = evaluate_eligibility(
            patch_applied=combined_eval.commit_sha is not None,
            patch_error="" if combined_eval.commit_sha else "Missing combined revision XY",
            correctness=combined_eval.correctness,
            workload=combined_eval.workload,
            query_budget=query_budget,
        )
        outcome = (
            RunOutcome.NO_REPAIR_REQUIRED
            if elig.eligible
            else RunOutcome.NO_FEASIBLE_CANDIDATE_FOUND
        )
        return PolicyResult(
            policy_name=self.name,
            scenario_id=scenario_id,
            applicable_task=applicable_task,
            evaluation_sequence=(),
            action_log=("evaluate:XY",),
            selected_candidate_id=None,
            search_outcome=outcome,
            dev_eligibility=elig,
            candidate_records=(),
            budget_usage=BudgetUsage(
                proposals=0,
                correctness_runs=0,
                workload_runs=0,
                total_units_charged=0,
                candidates_touched=0,
                elapsed_seconds=0.0,
                budget_exhausted=False,
            ),
            final_evaluation=None,
        )


class FirstCorrectPolicy:
    """Baseline B: diagnostic policy accepting the first functionally correct candidate."""

    name = "baseline_b_first_correct"

    def run(self, env: PolicyEnvironment, *, applicable_task: bool = True) -> PolicyResult:
        """Scan candidates in frozen order, measure workload on first correct, and stop."""
        selected: str | None = None
        selected_elig = None

        for meta in env.static_candidates:
            cid = meta.candidate_id
            if not env.can_evaluate_correctness(cid):
                env.mark_budget_exhausted()
                break
            corr = env.evaluate_correctness(cid)
            if _is_functionally_correct(corr):
                if not env.can_evaluate_workload(cid):
                    env.mark_budget_exhausted()
                    break
                env.evaluate_workload(cid)
                elig = env.check_dev_gate(cid)
                if elig.eligible:
                    selected = cid
                    selected_elig = elig
                break

        usage = env.usage()
        if selected is not None:
            outcome = RunOutcome.VERIFIED_FOR_SCOPE
        elif usage.budget_exhausted or usage.proposals < len(env.static_candidates):
            outcome = (
                RunOutcome.BUDGET_EXHAUSTED
                if usage.budget_exhausted
                else RunOutcome.NO_FEASIBLE_CANDIDATE_FOUND
            )
        else:
            outcome = RunOutcome.NO_FEASIBLE_CANDIDATE_FOUND

        return PolicyResult(
            policy_name=self.name,
            scenario_id=env.scenario_id,
            applicable_task=applicable_task,
            evaluation_sequence=env.evaluation_sequence(),
            action_log=env.action_log(),
            selected_candidate_id=selected,
            search_outcome=outcome,
            dev_eligibility=selected_elig,
            candidate_records=env.candidate_records(),
            budget_usage=usage,
            final_evaluation=None,
        )


class StrongSequentialPolicy:
    """Baseline C: correctness-first search followed by performance optimization."""

    name = "baseline_c_strong_sequential"

    def run(self, env: PolicyEnvironment, *, applicable_task: bool = True) -> PolicyResult:
        """Stage 1 finds first correct candidate; Stage 2 uses all remaining budget to optimize."""
        evaluated: set[str] = set()
        first_correct_id: str | None = None
        selected: str | None = None
        selected_elig = None
        expensive_families: set[str] = set()

        # Stage 1: Correctness-first scan in frozen order
        for meta in env.static_candidates:
            cid = meta.candidate_id
            if not env.can_evaluate_correctness(cid):
                env.mark_budget_exhausted()
                break
            evaluated.add(cid)
            corr = env.evaluate_correctness(cid)
            if _is_functionally_correct(corr):
                first_correct_id = cid
                if not env.can_evaluate_workload(cid):
                    env.mark_budget_exhausted()
                    break
                env.evaluate_workload(cid)
                elig = env.check_dev_gate(cid)
                if elig.eligible:
                    selected = cid
                    selected_elig = elig
                else:
                    expensive_families.add(meta.strategy_family)
                break

        # Stage 2: Performance optimization using ALL remaining budget if Stage 1 exceeded budget
        if selected is None and first_correct_id is not None and not env.usage().budget_exhausted:
            while True:
                remaining = [m for m in env.static_candidates if m.candidate_id not in evaluated]
                if not remaining:
                    break

                # Prioritize optimize/refines children of the correct-but-expensive candidate,
                # then unexplored strategy families, preserving frozen order within tiers.
                related_set = set(env.graph.related_ids(first_correct_id))

                def _stage2_rank(
                    m_item,
                    *,
                    target_id: str = first_correct_id,
                    related: set[str] = related_set,
                ) -> tuple[int, int]:
                    cid_item = m_item.candidate_id
                    is_opt_child = m_item.refines_candidate_id == target_id or (
                        cid_item in related and m_item.operation_kind == "optimize"
                    )
                    if is_opt_child:
                        tier = 2
                    elif m_item.strategy_family not in expensive_families:
                        tier = 1
                    else:
                        tier = 0
                    return (-tier, env.graph.order_index(cid_item))

                remaining.sort(key=_stage2_rank)
                next_cand = remaining[0]
                cid = next_cand.candidate_id

                if not env.can_evaluate_correctness(cid):
                    env.mark_budget_exhausted()
                    break
                evaluated.add(cid)
                corr = env.evaluate_correctness(cid)
                if _is_functionally_correct(corr):
                    if not env.can_evaluate_workload(cid):
                        env.mark_budget_exhausted()
                        break
                    env.evaluate_workload(cid)
                    elig = env.check_dev_gate(cid)
                    if elig.eligible:
                        selected = cid
                        selected_elig = elig
                        break
                    expensive_families.add(next_cand.strategy_family)

        usage = env.usage()
        if selected is not None:
            outcome = RunOutcome.VERIFIED_FOR_SCOPE
        elif usage.budget_exhausted:
            outcome = RunOutcome.BUDGET_EXHAUSTED
        else:
            outcome = RunOutcome.NO_FEASIBLE_CANDIDATE_FOUND

        return PolicyResult(
            policy_name=self.name,
            scenario_id=env.scenario_id,
            applicable_task=applicable_task,
            evaluation_sequence=env.evaluation_sequence(),
            action_log=env.action_log(),
            selected_candidate_id=selected,
            search_outcome=outcome,
            dev_eligibility=selected_elig,
            candidate_records=env.candidate_records(),
            budget_usage=usage,
            final_evaluation=None,
        )
