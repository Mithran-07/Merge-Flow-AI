import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CalendarCheck } from "lucide-react";
import { api } from "../../api/client";
import { DataTable, type Column } from "../../components/DataTable";
import { EvidenceBadge } from "../../components/EvidenceBadge";
import { ErrorState, LoadingSkeleton, MetricCard, MotionPanel, PageHeader } from "../../components/Primitives";
import { ProvenanceLabel } from "../../components/ProvenanceLabel";
import { FilterToolbar } from "../../components/Utilities";
import type { BenchmarkTask, CampaignPlan } from "../../types/api";

export function BenchmarksPage() {
  const datasetQ = useQuery({ queryKey: ["bench-dataset"], queryFn: () => api.dataset() });
  const tasksQ = useQuery({ queryKey: ["bench-tasks"], queryFn: () => api.tasks() });
  const campaignsQ = useQuery({ queryKey: ["bench-campaigns"], queryFn: () => api.campaigns() });

  const campaignId = campaignsQ.data?.[0]?.campaign_id ?? null;
  const campResQ = useQuery({
    queryKey: ["camp-results", campaignId],
    queryFn: () => api.campaignResults(campaignId!),
    enabled: Boolean(campaignId),
  });
  const campStatsQ = useQuery({
    queryKey: ["camp-stats", campaignId],
    queryFn: () => api.campaignStatistics(campaignId!),
    enabled: Boolean(campaignId),
  });

  const [splitFilter, setSplitFilter] = useState("");
  const [planTaskIds, setPlanTaskIds] = useState<string[]>(["MF-010", "MF-018"]);
  const [planProtocolId, setPlanProtocolId] = useState("cp6-exploratory-plan");
  const [planResult, setPlanResult] = useState<CampaignPlan | null>(null);
  const [planErr, setPlanErr] = useState<string | null>(null);

  const planM = useMutation({
    mutationFn: () =>
      api.planCampaign({
        split: "held_out",
        task_ids: planTaskIds.length ? planTaskIds : ["MF-010"],
        strategies: ["diff-sequential", "diff-joint", "graph-sequential", "graph-joint"],
        model_id: "qwen2.5-coder:7b",
        protocol_id: planProtocolId,
        seed: 42,
        confirm_execution: false,
      }),
    onSuccess: (p) => {
      setPlanErr(null);
      setPlanResult(p);
    },
    onError: (err) => setPlanErr(err instanceof Error ? err.message : "Failed to generate campaign plan."),
  });

  if (datasetQ.isLoading || tasksQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (datasetQ.error || tasksQ.error || !datasetQ.data) {
    return (
      <ErrorState
        message={(datasetQ.error ?? tasksQ.error) instanceof Error ? String(datasetQ.error ?? tasksQ.error) : "Failed to load benchmark dataset."}
      />
    );
  }

  const ds = datasetQ.data;
  const tasks = (tasksQ.data ?? []).filter((t) => (!splitFilter ? true : t.dataset_split === splitFilter));

  const taskCols: Column<BenchmarkTask>[] = [
    {
      key: "id",
      header: "Task",
      sortValue: (t) => t.task_id,
      render: (t) => (
        <div>
          <div className="font-mono-code font-semibold text-xs text-[var(--text-primary)]">{t.task_id}</div>
          <div className="text-[11px] text-[var(--text-secondary)]">{t.title}</div>
        </div>
      ),
    },
    {
      key: "split",
      header: "Split",
      sortValue: (t) => t.dataset_split,
      render: (t) => <span className="font-mono-code text-xs">{t.dataset_split}</span>,
    },
    {
      key: "family",
      header: "Family",
      sortValue: (t) => t.task_family,
      render: (t) => <span className="font-mono-code text-[11px] text-[var(--text-muted)]">{t.task_family}</span>,
    },
    {
      key: "status",
      header: "Validation & Scope",
      render: (t) => (
        <div className="flex flex-wrap gap-1">
          <EvidenceBadge status={t.validation_status} />
          {t.is_negative_control && <EvidenceBadge status="CONTROL" tone="info" />}
          {!t.eligible_for_primary_benchmark && <EvidenceBadge status="EXCLUDED" tone="warn" />}
        </div>
      ),
    },
  ];

  const stratEntries = Object.entries(campResQ.data?.strategies ?? {}).map(([name, s]) => ({
    strategy: name,
    verified: s.independently_verified_repairs,
    devCorrect: s.dev_correctness_successes,
    applicablePct: Math.round(s.applicable_edit_rate * 100),
    calls: s.total_model_calls,
  }));

  const handlePlan = (e: FormEvent) => {
    e.preventDefault();
    planM.mutate();
  };

  const togglePlanTask = (id: string) => {
    setPlanTaskIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Benchmarks"
        subtitle={ds.honest_blindness_note}
        badge={<ProvenanceLabel provenance="HISTORICAL_BENCHMARK_RESULT" compact />}
      />

      <MotionPanel>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <MetricCard
            label="Total Benchmark Tasks"
            value={ds.total_tasks}
            sublabel={`dev=${ds.split_counts.development ?? 0} · cal=${ds.split_counts.calibration ?? 0} · held_out=${ds.split_counts.held_out ?? 0}`}
          />
          <MetricCard
            label="CP5 Held-Out Completed"
            value={`${campResQ.data?.completed_valid_total ?? 26} / ${campResQ.data?.scheduled_total ?? 26}`}
            sublabel="24 repair + 2 control runs (hardened Docker)"
            accent="branch-x"
          />
          <MetricCard
            label="Held-Out Verified Repairs"
            value="0 / 24"
            sublabel="HYP-A..C: NO_DEMONSTRATED_ADVANTAGE"
            accent="warn"
          />
          <MetricCard
            label="Control Accuracy"
            value={`${Math.round((campResQ.data?.control_accuracy ?? 1) * 100)}%`}
            sublabel="Protected specs hidden (excluded=clean)"
            accent="pass"
          />
        </div>
      </MotionPanel>

      {/* Strategy Breakdown */}
      {stratEntries.length > 0 && (
        <MotionPanel delay={0.05}>
          <div className="surface-card p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
                  CP5 Held-Out Campaign Results ({campaignId})
                </h2>
                <p className="text-xs text-[var(--text-secondary)]">
                  Primary comparison: {campStatsQ.data?.statistical_analysis.primary_hypothesis_test?.comparison ?? "S4 vs S1"} · absolute diff{" "}
                  {campStatsQ.data?.statistical_analysis.primary_hypothesis_test?.absolute_rate_diff ?? 0} (floor effect at 7.6B; [0, 0] bootstrap does not prove equivalence)
                </p>
              </div>
              <EvidenceBadge status="0/24 VERIFIED — NO_DEMONSTRATED_ADVANTAGE" tone="warn" />
            </div>
            <div className="h-60 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={stratEntries}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border-subtle)" />
                  <XAxis dataKey="strategy" interval={0} tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
                  <YAxis tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--bg-surface)",
                      borderColor: "var(--border-strong)",
                      borderRadius: "8px",
                      color: "var(--text-primary)",
                      fontSize: "12px",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "11px" }} />
                  <Bar dataKey="applicablePct" name="Applicable Edit Rate %" fill="#344B3C" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  <Bar dataKey="calls" name="Total Model Calls" fill="#C89576" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  <Bar dataKey="devCorrect" name="Dev Correctness Count" fill="#8A5316" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        </MotionPanel>
      )}

      {/* Dry-Run Campaign Planner */}
      <form onSubmit={handlePlan} className="surface-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-display text-sm font-semibold text-[var(--text-primary)] flex items-center gap-2">
              <CalendarCheck className="h-4 w-4 text-[var(--accent-primary)]" />
              Dry-Run Campaign Protocol Planner (Planning-Only)
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Computes frozen SHA-256 protocol digest and automatically excludes unsupported textual conflicts (e.g. MF-018). Executes 0 runs in Studio; run full campaigns via CLI.
            </p>
          </div>
          <EvidenceBadge status="PLANNING_ONLY" tone="info" />
        </div>

        <div className="flex flex-wrap gap-2">
          {["MF-001", "MF-010", "MF-012", "MF-016", "MF-018"].map((tid) => (
            <label
              key={tid}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-mono-code bg-[var(--bg-inset)] border border-[var(--border-strong)] cursor-pointer"
            >
              <input
                type="checkbox"
                checked={planTaskIds.includes(tid)}
                onChange={() => togglePlanTask(tid)}
              />
              {tid}
            </label>
          ))}
          <input
            type="text"
            aria-label="Campaign protocol ID"
            value={planProtocolId}
            onChange={(e) => setPlanProtocolId(e.target.value)}
            className="px-2.5 py-1.5 rounded-md text-xs font-mono-code bg-[var(--bg-inset)] border border-[var(--border-strong)]"
          />
          <button
            type="submit"
            disabled={planM.isPending}
            className="px-3.5 py-1.5 rounded-lg text-xs font-medium text-[var(--bg-surface)] bg-[var(--accent-primary)] hover:bg-[var(--accent-primary-hover)] transition-colors duration-150 cursor-pointer"
          >
            {planM.isPending ? "Freezing Plan..." : "Generate Frozen Dry-Run Plan"}
          </button>
        </div>

        {planErr && <ErrorState message={planErr} />}
        {planResult && (
          <div className="elevated-card p-4 space-y-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <EvidenceBadge status={`EXECUTED=${planResult.executed_runs}`} tone="pass" />
              <EvidenceBadge status={`PLANNED=${planResult.planned_runs_count}`} tone="info" />
              <span className="font-mono-code text-[var(--text-secondary)]">
                sha256: {planResult.protocol_sha256.slice(0, 16)}…
              </span>
            </div>
            {planResult.excluded_tasks.length > 0 && (
              <div className="p-2 rounded bg-[var(--status-warn-bg)] text-[var(--status-warn)] font-mono-code">
                Excluded: {planResult.excluded_tasks.map((ex) => `${ex.task_id} (${ex.reason})`).join(", ")}
              </div>
            )}
            <p className="text-[var(--text-secondary)]">{planResult.note}</p>
          </div>
        )}
      </form>

      {/* 18-Task Explorer */}
      <div className="space-y-3">
        <FilterToolbar>
          <select
            aria-label="Filter benchmark tasks by split"
            value={splitFilter}
            onChange={(e) => setSplitFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)]"
          >
            <option value="">All Splits (18 tasks)</option>
            <option value="development">development (6)</option>
            <option value="calibration">calibration (3)</option>
            <option value="held_out">held_out (9)</option>
          </select>
          <span className="text-xs text-[var(--text-muted)] ml-auto">
            Protected final specs excluded from UI/API
          </span>
        </FilterToolbar>
        <DataTable rows={tasks} columns={taskCols} rowKey={(t) => t.task_id} compact maxHeight="540px" />
      </div>
    </div>
  );
}
