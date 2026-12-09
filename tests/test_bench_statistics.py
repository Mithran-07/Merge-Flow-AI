"""Unit tests for CP5 exact paired binomial, factorial, bootstrap, Holm & taxonomy stats (§95)."""

from __future__ import annotations

import pytest

from mergeflow.agents.models import (
    AgentBudget,
    AgentConfiguration,
    AgentRun,
    AgentState,
    BudgetConsumption,
    FinalRecommendation,
    StrategyName,
    TerminationReason,
)
from mergeflow.bench.metrics import classify_run_failure_taxonomy
from mergeflow.bench.models import (
    CampaignRunRecord,
    CampaignRunStatus,
    CampaignState,
    FailureCategory,
)
from mergeflow.bench.statistics import (
    _exact_mcnemar_two_sided,
    compute_denominators_and_strategy_summary,
    compute_factorial_analysis,
    compute_paired_comparisons,
    compute_resource_efficiency,
    compute_statistical_analysis,
)
from mergeflow.execution.models import ExecutionBackendKind
from mergeflow.models import RunOutcome


def _make_run(
    tid: str,
    fam: str,
    strat: StrategyName,
    ok: bool,
    *,
    status: CampaignRunStatus = CampaignRunStatus.COMPLETED,
    units: int = 4,
    wall: float = 12.0,
) -> CampaignRunRecord:
    return CampaignRunRecord(
        run_id=f"{tid}_{strat.value}",
        task_id=tid,
        task_family=fam,
        is_control=False,
        block_index=0,
        strategy_name=strat.value,
        protocol_id="p",
        protocol_sha256="sha",
        run_seed=42,
        status=status
        if ok
        else (CampaignRunStatus.FAILED_AGENT if status == CampaignRunStatus.COMPLETED else status),
        verified_for_scope=ok,
        model_calls=3,
        charged_units=units,
        correctness_runs=1,
        workload_runs=1,
        diagnostic_runs=0,
        wall_clock_seconds=wall,
    )


def _state_from_rows(rows: list[tuple[str, str, bool, bool, bool, bool]]) -> CampaignState:
    runs: list[CampaignRunRecord] = []
    for tid, fam, s1, s2, s3, s4 in rows:
        runs.extend(
            [
                _make_run(tid, fam, StrategyName.DIFF_SEQUENTIAL, s1),
                _make_run(tid, fam, StrategyName.DIFF_JOINT, s2),
                _make_run(tid, fam, StrategyName.GRAPH_SEQUENTIAL, s3),
                _make_run(tid, fam, StrategyName.GRAPH_JOINT, s4),
            ]
        )
    return CampaignState(
        campaign_id="stat-test",
        protocol_id="p",
        protocol_sha256="sha",
        dataset_sha256="dsha",
        model_identifier="m",
        model_digest="md",
        execution_backend="mock",
        created_at_utc="2026-12-03T00:00:00Z",
        updated_at_utc="2026-12-03T00:00:00Z",
        execution_order=tuple(r.run_id for r in runs),
        runs=tuple(runs),
    )


def test_exact_mcnemar_binomial_and_zero_discordant_handling() -> None:
    res_tie = _exact_mcnemar_two_sided(0, 0)
    assert res_tie["p_value"] is None
    assert res_tie["undefined_zero_discordant"] is True

    res_6_0 = _exact_mcnemar_two_sided(6, 0)
    assert res_6_0["p_value"] == pytest.approx(2 * (0.5**6), abs=1e-6)  # 0.03125
    assert res_6_0["undefined_zero_discordant"] is False

    res_4_1 = _exact_mcnemar_two_sided(4, 1)
    assert res_4_1["p_value"] == pytest.approx(0.375, abs=1e-6)


def test_paired_factorial_holm_bootstrap_and_efficiency_calculations() -> None:
    # Identical / all-failure edge case
    all_fail = _state_from_rows([("T1", "F1", False, False, False, False)])
    stat_fail = compute_statistical_analysis(all_fail, bootstrap_seed=77, bootstrap_resamples=200)
    assert (
        stat_fail["primary_hypothesis_test"]["mcnemar_exact"]["undefined_zero_discordant"] is True
    )
    assert stat_fail["primary_hypothesis_test"]["absolute_rate_diff"] == 0.0

    # Mixed paired & factorial outcomes across 6 distinct families
    state = _state_from_rows(
        [
            ("T1", "F1", False, False, True, True),
            ("T2", "F2", False, True, False, True),
            ("T3", "F3", False, False, False, True),
            ("T4", "F4", True, True, True, True),
            ("T5", "F5", False, False, False, True),
            ("T6", "F6", True, False, True, False),
        ]
    )
    paired = compute_paired_comparisons(state)["primary_comparison"]
    assert paired["matched_pairs"] == 6
    assert paired["a_wins_b_fails"] == 4
    assert paired["b_wins_a_fails"] == 1
    assert paired["both_succeed"] == 1
    assert paired["both_fail"] == 0
    assert paired["mcnemar_exact"]["p_value"] == pytest.approx(0.375, abs=1e-6)

    fact = compute_factorial_analysis(state)
    assert fact["complete_matched_blocks"] == 6
    assert fact["mean_graph_effect"] is not None
    assert fact["mean_feedback_effect"] is not None

    # Bootstrap reproducibility under equal seed and family grouping (F1 repeated twice)
    state_rep_fam = _state_from_rows(
        [
            ("T1a", "F1", False, False, False, True),
            ("T1b", "F1", False, False, False, True),
            ("T2", "F2", True, True, True, True),
        ]
    )
    s_a = compute_statistical_analysis(state_rep_fam, bootstrap_seed=99, bootstrap_resamples=500)
    s_b = compute_statistical_analysis(state_rep_fam, bootstrap_seed=99, bootstrap_resamples=500)
    assert (
        s_a["primary_hypothesis_test"]["family_bootstrap_ci"]
        == s_b["primary_hypothesis_test"]["family_bootstrap_ci"]
    )
    assert s_a["primary_hypothesis_test"]["family_bootstrap_ci"]["family_count"] == 2

    # Holm-adjusted secondary comparisons all in [0, 1] or None
    for sec in compute_statistical_analysis(state)["secondary_comparisons"]:
        if sec["mcnemar_exact"]["p_value"] is not None:
            assert sec["holm_adjusted_p_value"] >= sec["mcnemar_exact"]["p_value"]

    # Resource efficiency includes both overall and selection-bias disclosed matched pairs
    eff = compute_resource_efficiency(state)
    assert eff["matched_successful_pairs_s1_vs_s4"]["pair_count"] == 1
    disclosure = eff["matched_successful_pairs_s1_vs_s4"]["selection_bias_disclosure"].lower()
    assert "excludes failed attempts" in disclosure
    assert "must not be interpreted independently" in disclosure


def test_incomplete_blocks_and_invalid_measurement_taxonomy() -> None:
    runs = (
        _make_run("T1", "F1", StrategyName.DIFF_SEQUENTIAL, True),
        _make_run(
            "T1",
            "F1",
            StrategyName.GRAPH_JOINT,
            False,
            status=CampaignRunStatus.FAILED_INFRASTRUCTURE,
        ),
    )
    state = CampaignState(
        campaign_id="inc",
        protocol_id="p",
        protocol_sha256="sha",
        dataset_sha256="dsha",
        model_identifier="m",
        model_digest="md",
        execution_backend="mock",
        created_at_utc="2026-12-03T00:00:00Z",
        updated_at_utc="2026-12-03T00:00:00Z",
        execution_order=("T1_diff-sequential", "T1_graph-joint"),
        runs=runs,
    )
    denom = compute_denominators_and_strategy_summary(state)
    assert denom["strategies"]["graph-joint"]["scheduled_tasks"] == 1
    assert denom["strategies"]["graph-joint"]["infra_blocked_runs"] == 1
    assert denom["strategies"]["graph-joint"]["completed_valid_runs"] == 0
    assert compute_paired_comparisons(state)["primary_comparison"]["matched_pairs"] == 0

    # Invalid receipt classifies run under MEASUREMENT_INVALID
    dummy_run = AgentRun(
        run_id="bad_rcpt",
        config=AgentConfiguration(
            scenario_id="MF-001",
            strategy_name=StrategyName.GRAPH_JOINT,
            provider_name="mock",
            model_id="mock",
            is_mock_provider=True,
            execution_backend=ExecutionBackendKind.MOCK_NON_EXECUTING,
            budget=AgentBudget(),
        ),
        final_state=AgentState.VERIFIED_FOR_SCOPE,
        termination_reason=TerminationReason.VERIFIED_FOR_SCOPE,
        is_mock_run=False,
        provider_capabilities_snapshot={},
        execution_capabilities_snapshot={},
        context_summary={},
        investigation_summary=None,
        hypotheses=(),
        candidates=(),
        events=(),
        budget_consumption=BudgetConsumption(
            model_calls=1,
            unique_accepted_patches=1,
            candidate_proposals=1,
            validation_retries=0,
            correctness_runs=1,
            diagnostic_runs=0,
            workload_runs=1,
            total_units_charged=2,
            tool_calls=0,
            duplicate_proposals=0,
            elapsed_seconds=1.0,
            reported_input_tokens=10,
            reported_output_tokens=10,
            estimated_input_tokens=10,
            estimated_output_tokens=10,
            exhausted=False,
        ),
        final_evaluation=None,
        recommendation=FinalRecommendation(
            success=True,
            outcome=RunOutcome.VERIFIED_FOR_SCOPE,
            termination_reason=TerminationReason.VERIFIED_FOR_SCOPE,
            selected_candidate_id="C1",
            selected_patch_diff="",
            selected_patch_hash="",
            revision_provenance={},
            supporting_evidence=(),
            executed_checks=(),
            measured_dev_cost=2,
            measured_final_cost=2,
            final_evaluation=None,
            attempted_hypotheses=(),
            attempted_candidates_count=1,
            observed_failures=(),
            remaining_uncertainty=(),
            infrastructure_or_model_limitations=(),
            human_review_required=False,
            suggested_human_direction="",
        ),
        model_requests_summary=(),
        model_responses_summary=(),
        rejected_tool_requests=(),
        memory_entries_count=0,
        experiment_manifest_sha256="sha",
    )
    cats = classify_run_failure_taxonomy(dummy_run, receipt_verified=False)
    assert cats == (FailureCategory.MEASUREMENT_INVALID,)
