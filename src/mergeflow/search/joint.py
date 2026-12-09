"""Proposed Policy D: Bounded joint correctness-and-performance feedback search."""

from __future__ import annotations

from mergeflow.models import (
    CandidateExecutionRecord,
    CandidateStaticMetadata,
    PolicyResult,
    RunOutcome,
)
from mergeflow.search.base import PolicyEnvironment


class JointFeedbackPolicy:
    """Bounded adaptive policy using both dev correctness and workload costs early."""

    name = "policy_d_joint_feedback"

    def run(self, env: PolicyEnvironment, *, applicable_task: bool = True) -> PolicyResult:
        """Iteratively evaluate candidates using combined correctness + query feedback."""
        evaluated: set[str] = set()
        observed_records: dict[str, CandidateExecutionRecord] = {}
        within_budget_incorrect_cids: set[str] = set()
        within_budget_incorrect_families: set[str] = set()
        correct_expensive_cids: set[str] = set()
        over_budget_families: set[str] = set()
        penalized_both_families: set[str] = set()

        selected: str | None = None
        selected_elig = None

        while True:
            remaining = [m for m in env.static_candidates if m.candidate_id not in evaluated]
            if not remaining:
                break

            def _priority(meta: CandidateStaticMetadata) -> tuple[int, int]:
                cid = meta.candidate_id
                # Tier 4: explicit refinement of a fast-but-incorrect candidate
                if meta.refines_candidate_id in within_budget_incorrect_cids:
                    tier = 4
                # Tier 3: static neighbor or same family as a fast-but-incorrect candidate
                elif (
                    meta.strategy_family in within_budget_incorrect_families
                    or any(
                        cid in env.graph.related_ids(fast_cid)
                        for fast_cid in within_budget_incorrect_cids
                    )
                ) and meta.strategy_family not in over_budget_families:
                    tier = 3
                # Tier 2: explicit optimize refinement of a correct-but-expensive candidate
                elif (
                    meta.refines_candidate_id in correct_expensive_cids
                    and meta.operation_kind == "optimize"
                ):
                    tier = 2
                # Tier 1: unexplored strategy family not yet observed over budget or failing both
                elif (
                    meta.strategy_family not in over_budget_families
                    and meta.strategy_family not in penalized_both_families
                ):
                    tier = 1
                else:
                    tier = 0
                return (-tier, env.graph.order_index(cid))

            remaining.sort(key=_priority)
            next_meta = remaining[0]
            cid = next_meta.candidate_id

            if not env.can_evaluate_both(cid):
                env.mark_budget_exhausted()
                break

            evaluated.add(cid)
            rec = env.evaluate_both(cid)
            observed_records[cid] = rec
            elig = rec.eligibility

            if elig.eligible:
                selected = cid
                selected_elig = elig
                break

            corr_ok = (
                elig.required_correctness_checks_pass and elig.protected_requirements_preserved
            )
            wl_valid = (
                rec.workload is not None
                and rec.workload.valid
                and elig.measured_query_cost is not None
            )
            within_q = elig.within_query_budget

            if corr_ok and not within_q:
                correct_expensive_cids.add(cid)
                over_budget_families.add(next_meta.strategy_family)
            elif not corr_ok and wl_valid and within_q:
                within_budget_incorrect_cids.add(cid)
                within_budget_incorrect_families.add(next_meta.strategy_family)
            elif not corr_ok and wl_valid and not within_q:
                over_budget_families.add(next_meta.strategy_family)
                penalized_both_families.add(next_meta.strategy_family)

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
