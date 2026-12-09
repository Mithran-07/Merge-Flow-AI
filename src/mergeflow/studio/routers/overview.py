"""Overview dashboard endpoints strictly separating historical evidence vs Studio runs."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from mergeflow.studio.dependencies import StudioDep
from mergeflow.studio.schemas import (
    ActivityItem,
    ActivityResponse,
    OverviewResponse,
    ProvenanceCategory,
)

router = APIRouter(prefix="/overview", tags=["overview"])


@router.get("", response_model=OverviewResponse)
def get_overview(studio: StudioDep) -> OverviewResponse:
    repos = studio.persistence.list_repositories()
    ds = studio.benchmark_service.get_dataset_overview()
    runs = studio.persistence.list_agent_runs(limit=500)
    ho_campaigns = studio.persistence.list_campaigns()
    ho_camp = next(
        (c for c in ho_campaigns if c["campaign_id"] == "cp5-held-out-v1"),
        ho_campaigns[0] if ho_campaigns else None,
    )
    strat_map = (ho_camp or {}).get("summary", {}).get("strategy_results", {}) if ho_camp else {}

    strat_summary = [
        {
            "strategy_name": arm,
            "verified_repairs": int(vals.get("independently_verified_repairs", 0)),
            "scheduled_tasks": int(vals.get("scheduled_tasks", 6)),
            "applicable_edit_rate": float(vals.get("applicable_edit_rate", 0.0)),
            "dev_correctness_successes": int(vals.get("dev_correctness_successes", 0)),
            "total_model_calls": int(vals.get("total_model_calls", 0)),
            "total_charged_units": int(vals.get("total_charged_units", 0)),
        }
        for arm, vals in strat_map.items()
    ]

    outcome_dist: dict[str, int] = {}
    hist_count = 0
    live_studio_count = 0
    mock_studio_count = 0
    hist_dev_verified = 0
    hist_held_verified = 0
    for r in runs:
        out = str(r["outcome"])
        outcome_dist[out] = outcome_dist.get(out, 0) + 1
        prov = r["provenance"]
        if prov == ProvenanceCategory.HISTORICAL_LIVE_MODEL_RUN.value:
            hist_count += 1
            if r["verified_for_scope"]:
                if r.get("dataset_split") == "held_out":
                    hist_held_verified += 1
                else:
                    hist_dev_verified += 1
        elif prov == ProvenanceCategory.NEW_LIVE_MODEL_RUN.value:
            live_studio_count += 1
        elif prov == ProvenanceCategory.MOCK_TEST_RUN.value:
            mock_studio_count += 1

    val_counts = ds.get("validation_status_counts", {})
    readiness = studio.runtime_service.get_readiness()
    return OverviewResponse(
        registered_repositories_count=len(repos),
        benchmark_tasks_total=int(ds.get("total_tasks", 18)),
        benchmark_tasks_validated=int(val_counts.get("VALIDATED", 17)),
        benchmark_tasks_unsupported=int(val_counts.get("UNSUPPORTED", 1)),
        historical_agent_runs_count=hist_count,
        studio_live_runs_count=live_studio_count,
        studio_mock_runs_count=mock_studio_count,
        verified_dev_repairs_historical=hist_dev_verified,
        verified_held_out_repairs_historical=hist_held_verified,
        held_out_repair_runs_total=24,
        held_out_control_accuracy=str(
            (ho_camp or {}).get("summary", {}).get("control_accuracy", "1.0")
        ),
        hypothesis_verdicts={
            "HYP-A": "NO_DEMONSTRATED_ADVANTAGE",
            "HYP-B": "NO_DEMONSTRATED_ADVANTAGE",
            "HYP-C": "NO_DEMONSTRATED_ADVANTAGE",
        },
        active_jobs_count=len(studio.persistence.list_active_jobs()),
        readiness=readiness,
        historical_cp5_verdict="CP5 PASS (Engineering) / LIVE_REPAIR_FAILED (Held-Out)",
        historical_repair_verdict="LIVE_REPAIR_FAILED",
        provenance_note=(
            "Historical CP5 evidence records 2 verified development repairs on MF-001 "
            "(dev Q=5/6, final Q=10/10) and 0/24 verified held-out repairs across S1-S4."
        ),
        strategy_summary=strat_summary,
        outcome_distribution=outcome_dist,
    )


@router.get("/activity", response_model=ActivityResponse)
def get_recent_activity(
    studio: StudioDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ActivityResponse:
    items: list[ActivityItem] = []
    for job in studio.persistence.list_jobs(limit=10, offset=0):
        items.append(
            ActivityItem(
                activity_id=f"act-job-{job['job_id']}",
                category="job",
                title=f"{job['job_type']} ({job['target_id']})",
                status=job["status"],
                provenance=ProvenanceCategory(job["provenance"]),
                checkpoint="CP6",
                timestamp_utc=job["created_utc"],
                target_route="/agents" if job["job_type"] == "agent_run" else "/repositories",
                detail=str(job.get("error_message") or ""),
            )
        )
    for run in studio.persistence.list_agent_runs(limit=limit, offset=0):
        items.append(
            ActivityItem(
                activity_id=f"act-run-{run['run_id']}",
                category="agent_run",
                title=f"{run['scenario_id']} [{run['strategy_name']}] — {run['run_id']}",
                status=run["outcome"],
                provenance=ProvenanceCategory(run["provenance"]),
                checkpoint=run["checkpoint"],
                timestamp_utc=run["created_utc"],
                target_route=f"/repairs?run_id={run['run_id']}",
                detail=(
                    f"{run['provider_name']}:{run['model_id']} | "
                    f"split={run.get('dataset_split') or 'n/a'}"
                ),
            )
        )
    items.sort(key=lambda x: x.timestamp_utc, reverse=True)
    trimmed = items[:limit]
    return ActivityResponse(items=trimmed, total=len(items))
