import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Info } from "lucide-react";
import { api } from "../../api/client";
import { DataTable, type Column } from "../../components/DataTable";
import { EvidenceBadge } from "../../components/EvidenceBadge";
import { ErrorState, LoadingSkeleton, MetricCard, MotionPanel, PageHeader } from "../../components/Primitives";
import { ProvenanceLabel } from "../../components/ProvenanceLabel";
import type { PerformanceComparison, PerformanceSample } from "../../types/api";

function nsToMs(ns: number | undefined | null): string {
  if (ns === undefined || ns === null) return "—";
  return `${(ns / 1_000_000).toFixed(2)} ms`;
}

export function PerformancePage() {
  const compsQ = useQuery({ queryKey: ["perf-comparisons"], queryFn: () => api.comparisons() });
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const comps = compsQ.data ?? [];
  const active = comps.find((c) => c.comparison_id === selectedId) ?? comps[0] ?? null;

  const samplesQ = useQuery({
    queryKey: ["perf-samples", active?.comparison_id],
    queryFn: () => api.comparisonSamples(active!.comparison_id),
    enabled: Boolean(active?.comparison_id),
  });

  if (compsQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (compsQ.error) {
    return (
      <ErrorState
        message={compsQ.error instanceof Error ? compsQ.error.message : "Failed to load performance benchmarks."}
        onRetry={() => void compsQ.refetch()}
      />
    );
  }

  const sampleCols: Column<PerformanceSample>[] = [
    { key: "pair", header: "Pair", sortValue: (s) => s.pair_index, render: (s) => `#${s.pair_index}` },
    { key: "order", header: "Order", render: (s) => <span className="font-mono-code">{s.execution_order}</span> },
    {
      key: "ref_ns",
      header: "Reference (ms)",
      align: "right",
      sortValue: (s) => s.reference_measured_ns,
      render: (s) => <span className="font-mono-code tabular-nums">{nsToMs(s.reference_measured_ns)}</span>,
    },
    {
      key: "cand_ns",
      header: "Candidate (ms)",
      align: "right",
      sortValue: (s) => s.candidate_measured_ns,
      render: (s) => <span className="font-mono-code tabular-nums">{nsToMs(s.candidate_measured_ns)}</span>,
    },
    {
      key: "queries",
      header: "SQL Queries (Ref → Cand)",
      render: (s) => (
        <span className="font-mono-code">
          {s.reference_query_cost ?? "—"} → {s.candidate_query_cost ?? "—"}
        </span>
      ),
    },
    {
      key: "valid",
      header: "Pair Valid",
      render: (s) => <EvidenceBadge status={s.reference_valid && s.candidate_valid ? "VALID" : "INVALID"} />,
    },
  ];

  const chartData = comps.map((c) => ({
    scenario: c.scenario_id,
    refQueries: c.reference_query_cost ?? 0,
    candQueries: c.candidate_query_cost ?? 0,
  }));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Performance"
        subtitle="Controlled CP4 interleaved AB/BA benchmarks measuring SQLite query reduction and hardened-container latency."
        badge={<ProvenanceLabel provenance="CONTROLLED_REFERENCE_RUN" />}
      />

      <div
        className="rounded-xl p-3.5 border border-[var(--border-strong)] flex items-start gap-2.5 text-xs"
        style={{ backgroundColor: "var(--status-warn-bg)" }}
      >
        <Info className="h-4 w-4 shrink-0 mt-0.5" style={{ color: "var(--status-warn)" }} />
        <span className="text-[var(--text-secondary)]">
          These measurements compare human-authored naive vs. efficient reference implementations under controlled conditions (`CONTROLLED_REFERENCE_RUN`), not autonomously discovered LLM optimizations.
        </span>
      </div>

      {/* Top Comparison Selector Cards */}
      <MotionPanel>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {comps.map((c: PerformanceComparison) => {
            const pct = c.median_paired_relative_change !== null ? `${(c.median_paired_relative_change * 100).toFixed(2)}%` : "—";
            const selected = active?.comparison_id === c.comparison_id;
            return (
              <button
                key={c.comparison_id}
                type="button"
                onClick={() => setSelectedId(c.comparison_id)}
                className={`text-left p-4 rounded-xl border transition-all cursor-pointer space-y-2 ${
                  selected
                    ? "bg-[var(--accent-primary-dim)] border-[var(--accent-primary)] shadow-sm"
                    : "surface-card hover:border-[var(--border-strong)]"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-display font-bold text-sm text-[var(--text-primary)]">{c.scenario_id}</span>
                  <EvidenceBadge status={c.statistical_verdict} tone="pass" />
                </div>
                <div className="font-display text-2xl font-bold tabular-nums text-[var(--status-pass)]">
                  {pct} median Δ
                </div>
                <div className="text-xs font-mono-code text-[var(--text-secondary)]">
                  SQL queries: {c.reference_query_cost ?? "—"} → {c.candidate_query_cost ?? "—"} · {c.valid_pairs}/{c.total_pairs} pairs
                </div>
                <div className="pt-1">
                  <ProvenanceLabel provenance={c.provenance} compact />
                </div>
              </button>
            );
          })}
        </div>
      </MotionPanel>

      {/* Query Cost Reduction Chart */}
      <MotionPanel delay={0.05}>
        <div className="surface-card p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
              Broker SQLite Query Cost: Reference vs Optimized Candidate
            </h2>
            <span className="text-xs font-mono-code text-[var(--text-muted)]">cp4-broker-query-count-v1</span>
          </div>
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-subtle)" />
                <XAxis dataKey="scenario" tick={{ fill: "var(--text-secondary)", fontSize: 12 }} />
                <YAxis tick={{ fill: "var(--text-secondary)", fontSize: 12 }} />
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
                <Bar dataKey="refQueries" name="Reference Queries (Naive)" fill="#C89576" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                <Bar dataKey="candQueries" name="Candidate Queries (Efficient)" fill="#344B3C" radius={[4, 4, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </MotionPanel>

      {/* Selected Statistical Details & Samples */}
      {active && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <MetricCard
              label="Reference Median Latency"
              value={nsToMs(active.reference_stats?.median_ns)}
              sublabel={`IQR ${nsToMs(active.reference_stats?.iqr_ns)} · CV ${(active.reference_stats?.relative_variability_cv ?? 0).toFixed(3)}`}
            />
            <MetricCard
              label="Candidate Median Latency"
              value={nsToMs(active.candidate_stats?.median_ns)}
              sublabel={`IQR ${nsToMs(active.candidate_stats?.iqr_ns)} · CV ${(active.candidate_stats?.relative_variability_cv ?? 0).toFixed(3)}`}
              accent="pass"
            />
            <MetricCard
              label="Paired Bootstrap 95% CI"
              value={
                active.rel_change_bootstrap_ci
                  ? `[${(active.rel_change_bootstrap_ci.ci_low * 100).toFixed(1)}%, ${(active.rel_change_bootstrap_ci.ci_high * 100).toFixed(1)}%]`
                  : "—"
              }
              sublabel={`${active.rel_change_bootstrap_ci?.resamples ?? 0} resamples`}
              accent="info"
            />
            <MetricCard
              label="Query Cost Delta"
              value={`${active.reference_query_cost ?? "?"} → ${active.candidate_query_cost ?? "?"}`}
              sublabel={active.label}
              accent="pass"
            />
          </div>

          <div className="space-y-2">
            <h3 className="font-display text-sm font-semibold text-[var(--text-primary)]">
              Paired AB/BA Raw Samples ({samplesQ.data?.samples.length ?? 0})
            </h3>
            {samplesQ.isLoading ? (
              <LoadingSkeleton rows={4} />
            ) : (
              <DataTable
                rows={samplesQ.data?.samples ?? []}
                columns={sampleCols}
                rowKey={(s) => String(s.pair_index)}
                compact
                maxHeight="420px"
              />
            )}
          </div>
        </div>
      )}
    </div>
  );
}
