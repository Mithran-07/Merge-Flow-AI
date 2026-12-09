import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertCircle, ArrowRight, ChevronDown, ChevronUp, FlaskConical, GitBranch } from "lucide-react";
import { api } from "../../api/client";
import { EvidenceBadge, StatusIndicator } from "../../components/EvidenceBadge";
import { ErrorState, LoadingSkeleton, MetricCard } from "../../components/Primitives";
import { ProvenanceLabel } from "../../components/ProvenanceLabel";

export function OverviewPage() {
  const overviewQ = useQuery({ queryKey: ["overview"], queryFn: () => api.overview() });
  const activityQ = useQuery({ queryKey: ["activity"], queryFn: () => api.activity(8) });
  const [showBlockerDetails, setShowBlockerDetails] = useState(false);

  if (overviewQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (overviewQ.error || !overviewQ.data) {
    return (
      <ErrorState
        message={overviewQ.error instanceof Error ? overviewQ.error.message : "Failed to load overview."}
        onRetry={() => void overviewQ.refetch()}
      />
    );
  }

  const ov = overviewQ.data;
  const totalRuns = ov.historical_agent_runs_count + ov.studio_live_runs_count + ov.studio_mock_runs_count;

  return (
    <div className="space-y-6 wm-panel-enter">
      {/* Calm Editorial Overview Header + 2D Workflow Illustration */}
      <section className="surface-card p-6 sm:p-7 grid grid-cols-1 xl:grid-cols-12 gap-6 items-center">
        <div className="xl:col-span-7 space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <ProvenanceLabel provenance="HISTORICAL_BENCHMARK_RESULT" compact />
            <span className="text-xs text-[var(--text-muted)]">Local-first semantic integration workspace</span>
          </div>

          <h1 className="text-3xl sm:text-[32px] font-semibold tracking-tight text-[var(--text-primary)] leading-tight">
            Better code, together.
          </h1>

          <p className="text-sm sm:text-[15px] text-[var(--text-secondary)] max-w-2xl leading-relaxed">
            Analyze branch changes, discover integration interactions and independently verify AI-generated repairs.
          </p>

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <Link
              to="/repositories"
              className="px-4 py-2 rounded-lg text-xs font-medium text-[#FFFEFA] bg-[var(--accent-primary)] hover:bg-[var(--accent-primary-hover)] transition-colors duration-150 no-underline inline-flex items-center gap-1.5"
            >
              <GitBranch className="h-3.5 w-3.5" /> New analysis
            </Link>
            <Link
              to="/agents"
              className="px-4 py-2 rounded-lg text-xs font-medium bg-[var(--bg-surface)] border border-[var(--border-strong)] text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]/70 transition-colors duration-150 no-underline inline-flex items-center gap-1.5"
            >
              Run agent <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <Link
              to="/benchmarks"
              className="px-4 py-2 rounded-lg text-xs font-medium bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-elevated)] transition-colors duration-150 no-underline inline-flex items-center gap-1.5"
            >
              <FlaskConical className="h-3.5 w-3.5" /> Explore benchmarks
            </Link>
          </div>
        </div>

        {/* Restrained 2D Four-Revision Integration Illustration */}
        <div className="xl:col-span-5 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4">
          <svg
            viewBox="0 0 420 170"
            className="w-full h-auto"
            role="img"
            aria-label="Four-revision semantic integration workflow: Branch X and Branch Y converge into Change Intelligence and TrustedEvaluator verification"
          >
            <path d="M 98 46 C 142 46, 146 85, 176 85" fill="none" stroke="var(--branch-x)" strokeWidth="2.2" />
            <path d="M 98 124 C 142 124, 146 85, 176 85" fill="none" stroke="var(--terracotta)" strokeWidth="2.2" />
            <path d="M 282 85 H 316" fill="none" stroke="var(--border-strong)" strokeWidth="2" />

            <rect x="14" y="24" width="84" height="44" rx="10" fill="var(--branch-x-bg)" stroke="var(--soft-sage)" />
            <text x="56" y="43" textAnchor="middle" fill="var(--branch-x)" fontSize="11" fontWeight="600">
              Branch X
            </text>
            <text x="56" y="58" textAnchor="middle" fill="var(--text-muted)" fontSize="9.5">
              Read cache
            </text>

            <rect x="14" y="102" width="84" height="44" rx="10" fill="var(--branch-y-bg)" stroke="var(--terracotta)" />
            <text x="56" y="121" textAnchor="middle" fill="var(--terracotta-strong)" fontSize="11" fontWeight="600">
              Branch Y
            </text>
            <text x="56" y="136" textAnchor="middle" fill="var(--text-muted)" fontSize="9.5">
              Bulk writes
            </text>

            <rect x="176" y="57" width="106" height="56" rx="12" fill="var(--bg-surface)" stroke="var(--border-strong)" />
            <text x="229" y="81" textAnchor="middle" fill="var(--text-primary)" fontSize="11" fontWeight="600">
              Intelligence
            </text>
            <text x="229" y="98" textAnchor="middle" fill="var(--text-muted)" fontSize="9.5">
              AST &amp; SQL graph
            </text>

            <rect x="316" y="57" width="90" height="56" rx="12" fill="var(--status-pass-bg)" stroke="var(--soft-sage)" />
            <text x="361" y="81" textAnchor="middle" fill="var(--status-pass)" fontSize="11" fontWeight="600">
              Verified
            </text>
            <text x="361" y="98" textAnchor="middle" fill="var(--text-muted)" fontSize="9.5">
              TrustedEval
            </text>
          </svg>
        </div>
      </section>

      {/* Honest Empirical Framing Banner */}
      <section
        aria-label="Scientific Framing Banner"
        className="rounded-xl border p-4 flex items-start gap-3"
        style={{ backgroundColor: "var(--status-warn-bg)", borderColor: "var(--border-strong)" }}
      >
        <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" style={{ color: "var(--status-warn)" }} />
        <div className="space-y-1 text-xs sm:text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-[var(--text-primary)]">
              Scientific Status: Held-Out {ov.verified_held_out_repairs_historical}/{ov.held_out_repair_runs_total} — NO_DEMONSTRATED_ADVANTAGE
            </span>
            <EvidenceBadge status={ov.historical_repair_verdict} tone="fail" />
          </div>
          <p className="text-[var(--text-secondary)] leading-relaxed">
            {ov.provenance_note} Control detection accuracy: {ov.held_out_control_accuracy}.
            Studio keeps historical runs, controlled references, mock test doubles, and live inference clearly separated.
          </p>
        </div>
      </section>

      {/* Summary Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <MetricCard
          label="Historical Dev Verified"
          value={ov.verified_dev_repairs_historical}
          sublabel="CP5 MF-001 verified repairs (development split)"
          accent="pass"
        />
        <MetricCard
          label="Historical Held-Out Verified"
          value={`${ov.verified_held_out_repairs_historical} / ${ov.held_out_repair_runs_total}`}
          sublabel={`HYP-A..C: ${ov.hypothesis_verdicts["HYP-A"] ?? "NO_DEMONSTRATED_ADVANTAGE"}`}
          accent="warn"
        />
        <MetricCard
          label="Ingested & Live Agent Runs"
          value={totalRuns}
          sublabel={`${ov.historical_agent_runs_count} historical · ${ov.studio_live_runs_count} studio live · ${ov.studio_mock_runs_count} mock`}
        />
        <MetricCard
          label="Benchmark Tasks"
          value={`${ov.benchmark_tasks_validated} / ${ov.benchmark_tasks_total}`}
          sublabel={`${ov.benchmark_tasks_unsupported} unsupported textual conflict excluded`}
          accent="branch-y"
        />
      </div>

      {/* Execution Readiness & Held-Out Strategy Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="surface-card p-5 lg:col-span-5 flex flex-col justify-between gap-4">
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">Execution Readiness</h2>
              <EvidenceBadge
                status={ov.readiness.ready_for_live_execution ? "LIVE_READY" : "EXECUTION_UNAVAILABLE"}
                tone={ov.readiness.ready_for_live_execution ? "pass" : "fail"}
              />
            </div>

            <div className="divide-y divide-[var(--border-subtle)] rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/50">
              {ov.readiness.components.map((comp) => (
                <div key={comp.name} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs">
                  <div className="min-w-0">
                    <div className="font-medium text-[var(--text-primary)] capitalize truncate">
                      {comp.name.replace(/_/g, " ")}
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)] truncate" title={comp.detail}>
                      {comp.detail}
                    </div>
                  </div>
                  <StatusIndicator label={comp.status} ok={comp.ready} />
                </div>
              ))}
            </div>
          </div>

          {ov.readiness.blocker_reasons.length > 0 && (
            <div className="space-y-1.5">
              <button
                type="button"
                onClick={() => setShowBlockerDetails((v) => !v)}
                className="w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium cursor-pointer border border-[var(--border-subtle)]"
                style={{ color: "var(--status-fail)", backgroundColor: "var(--status-fail-bg)" }}
              >
                <span>{ov.readiness.blocker_reasons.length} runtime blocker(s) · host fallback disabled</span>
                {showBlockerDetails ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              </button>
              {showBlockerDetails && (
                <div className="p-3 rounded-lg text-[11px] font-mono-code bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] break-words">
                  {ov.readiness.blocker_reasons.join("; ")}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="surface-card p-5 lg:col-span-7 flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                CP5 Held-Out Strategy Comparison (24 Runs)
              </h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Applicable edit rate (%) vs. dev correctness counts (0/6 verified per strategy arm).
              </p>
            </div>
            <ProvenanceLabel provenance="HISTORICAL_BENCHMARK_RESULT" compact />
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={ov.strategy_summary.map((s) => ({
                  strategy: s.strategy_name,
                  applicablePct: Math.round(s.applicable_edit_rate * 100),
                  devCorrect: s.dev_correctness_successes,
                }))}
                margin={{ top: 8, right: 12, left: -12, bottom: 4 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border-subtle)" />
                <XAxis
                  dataKey="strategy"
                  interval={0}
                  tick={{ fill: "var(--text-secondary)", fontSize: 11 }}
                  tickFormatter={(v: string) => v.replace("sequential", "seq")}
                />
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
                <Bar dataKey="applicablePct" name="Applicable Edit %" fill="#344B3C" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                <Bar dataKey="devCorrect" name="Dev Correctness" fill="#C89576" radius={[4, 4, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Recent Activity */}
      <section className="surface-card p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[var(--text-primary)]">Recent Studio Activity</h2>
          <Link to="/evidence" className="text-xs font-medium text-[var(--accent-primary)] no-underline hover:underline">
            View all evidence
          </Link>
        </div>
        {activityQ.isLoading ? (
          <LoadingSkeleton rows={3} />
        ) : (
          <div className="divide-y divide-[var(--border-subtle)]">
            {(activityQ.data?.items ?? []).map((item) => (
              <div
                key={item.activity_id}
                className="py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <Link
                    to={item.target_route}
                    className="font-medium text-[var(--text-primary)] hover:text-[var(--accent-primary)] no-underline block truncate"
                  >
                    {item.title}
                  </Link>
                  <div className="text-[var(--text-muted)] text-[11px] truncate">{item.detail}</div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                  <ProvenanceLabel provenance={item.provenance} compact />
                  <EvidenceBadge status={item.status} />
                  <span className="font-mono-code text-[11px] text-[var(--text-muted)] tabular-nums">
                    {item.timestamp_utc}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
