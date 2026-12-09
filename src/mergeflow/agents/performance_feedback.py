"""Structured workload performance feedback & Stage-1 redaction for CP5 agents."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from mergeflow.execution.resource_broker import ResourceAttributionReport
from mergeflow.models import WorkloadObservation


class PerformanceFeedbackValidity(StrEnum):
    """Validity state governing when resource attribution may guide repair search."""

    VALID = "VALID"
    CORRECTNESS_INVALID_WORKLOAD = "CORRECTNESS_INVALID_WORKLOAD"
    EXECUTION_ERROR = "EXECUTION_ERROR"
    WITHHELD_STAGE_1 = "WITHHELD_STAGE_1"


@dataclass(frozen=True)
class StructuredPerformanceFeedback:
    """Concise, domain-general performance diagnostic grounded in host SQLite attribution."""

    validity: PerformanceFeedbackValidity
    metric_name: str
    observed_value: int | None
    dev_budget: int | None
    delta_from_budget: int | None
    baseline_xy_value: int | None
    step_breakdown: tuple[dict[str, Any], ...]
    top_sql_patterns: tuple[dict[str, Any], ...]
    bottleneck_summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "validity": self.validity.value,
            "metric_name": self.metric_name,
            "observed_value": self.observed_value,
            "dev_budget": self.dev_budget,
            "delta_from_budget": self.delta_from_budget,
            "baseline_xy_value": self.baseline_xy_value,
            "step_breakdown": [dict(x) for x in self.step_breakdown],
            "top_sql_patterns": [dict(x) for x in self.top_sql_patterns],
            "bottleneck_summary": self.bottleneck_summary,
        }


def build_structured_performance_feedback(
    *,
    withhold_performance: bool,
    correctness_passed: bool,
    metric_name: str,
    dev_budget: int,
    workload: WorkloadObservation | None,
    attribution: ResourceAttributionReport | None,
    baseline_xy_value: int | None = None,
    error_diagnostic: str = "",
) -> StructuredPerformanceFeedback:
    """Construct Stage-safe structured workload feedback from TrustedEvaluator outputs."""
    if withhold_performance:
        return StructuredPerformanceFeedback(
            validity=PerformanceFeedbackValidity.WITHHELD_STAGE_1,
            metric_name=metric_name,
            observed_value=None,
            dev_budget=None,
            delta_from_budget=None,
            baseline_xy_value=None,
            step_breakdown=(),
            top_sql_patterns=(),
            bottleneck_summary=(
                "Sequential Stage 1 correctness phase active: workload execution and performance "
                "metrics are withheld until functional correctness checks pass."
            ),
        )

    if workload is None or not workload.valid or workload.measurement is None:
        return StructuredPerformanceFeedback(
            validity=PerformanceFeedbackValidity.EXECUTION_ERROR,
            metric_name=metric_name,
            observed_value=None,
            dev_budget=dev_budget,
            delta_from_budget=None,
            baseline_xy_value=baseline_xy_value,
            step_breakdown=(),
            top_sql_patterns=(),
            bottleneck_summary=(
                error_diagnostic or "Workload execution failed or produced invalid telemetry."
            ),
        )

    observed = int(workload.measurement.primary_cost)
    delta = observed - int(dev_budget)

    steps_out: list[dict[str, Any]] = []
    sql_patterns: list[dict[str, Any]] = []
    hot_step_note = ""
    if attribution is not None:
        ranked_steps = sorted(
            attribution.step_attributions,
            key=lambda s: (-(s.reads + s.writes), -s.invocations, s.step_label),
        )
        for st in ranked_steps:
            inv = max(1, st.invocations)
            total_rw = st.reads + st.writes
            steps_out.append(
                {
                    "step_label": st.step_label,
                    "invocations": st.invocations,
                    "reads": st.reads,
                    "writes": st.writes,
                    "rows_returned": st.rows_returned,
                    "queries_per_invocation": round(total_rw / inv, 3),
                }
            )
        sql_patterns = [dict(p) for p in attribution.repeated_query_fingerprints[:6]]
        if ranked_steps:
            top_st = ranked_steps[0]
            hot_step_note = (
                f" Highest-cost step: '{top_st.step_label}' "
                f"(reads={top_st.reads}, writes={top_st.writes}, "
                f"invocations={top_st.invocations})."
            )
        if sql_patterns:
            top_fp = sql_patterns[0]
            hot_step_note += (
                f" Dominant SQL pattern ({top_fp.get('count', 0)}x, "
                f"tables={top_fp.get('tables', [])}): {top_fp.get('fingerprint', '')}"
            )

    if not correctness_passed:
        return StructuredPerformanceFeedback(
            validity=PerformanceFeedbackValidity.CORRECTNESS_INVALID_WORKLOAD,
            metric_name=metric_name,
            observed_value=observed,
            dev_budget=dev_budget,
            delta_from_budget=delta,
            baseline_xy_value=baseline_xy_value,
            step_breakdown=tuple(steps_out),
            top_sql_patterns=tuple(sql_patterns),
            bottleneck_summary=(
                f"Correctness checks FAILED while measured {metric_name}={observed} "
                f"(budget={dev_budget}, delta={delta:+d}). Workload measurements on incorrect "
                f"code are inadmissible and do NOT count as optimizations.{hot_step_note}"
            ),
        )

    status_txt = "WITHIN BUDGET" if delta <= 0 else f"OVER BUDGET by {delta}"
    return StructuredPerformanceFeedback(
        validity=PerformanceFeedbackValidity.VALID,
        metric_name=metric_name,
        observed_value=observed,
        dev_budget=dev_budget,
        delta_from_budget=delta,
        baseline_xy_value=baseline_xy_value,
        step_breakdown=tuple(steps_out),
        top_sql_patterns=tuple(sql_patterns),
        bottleneck_summary=(
            f"All dev correctness checks PASSED. Measured {metric_name}={observed} vs "
            f"dev_budget={dev_budget} ({status_txt}).{hot_step_note}"
        ),
    )
