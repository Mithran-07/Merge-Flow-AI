import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Background, Controls, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { GitCommitHorizontal } from "lucide-react";
import { api } from "../../api/client";
import { DiffViewer } from "../../components/DiffViewer";
import { EvidenceBadge } from "../../components/EvidenceBadge";
import { EmptyState, ErrorState, LoadingSkeleton, MotionPanel, PageHeader } from "../../components/Primitives";
import { ProvenanceLabel } from "../../components/ProvenanceLabel";
import { FilterToolbar } from "../../components/Utilities";

export function RepairsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const runsQ = useQuery({ queryKey: ["agent-runs"], queryFn: () => api.agentRuns() });
  const runs = runsQ.data ?? [];

  const paramRunId = searchParams.get("run_id");
  const preferredRun = runs.find((r) => r.verified_for_scope) ?? runs[0];
  const activeRunId =
    (paramRunId && runs.some((r) => r.run_id === paramRunId) ? paramRunId : preferredRun?.run_id) ?? null;

  const [selectedCandId, setSelectedCandId] = useState<string | null>(null);
  const [diffMode, setDiffMode] = useState<"patch" | "incremental">("patch");

  const runDetailQ = useQuery({
    queryKey: ["agent-run-detail", activeRunId],
    queryFn: () => api.agentRun(activeRunId!),
    enabled: Boolean(activeRunId),
  });
  const candidatesQ = useQuery({
    queryKey: ["run-candidates", activeRunId],
    queryFn: () => api.candidates(activeRunId!),
    enabled: Boolean(activeRunId),
  });
  const lineageQ = useQuery({
    queryKey: ["run-lineage", activeRunId],
    queryFn: () => api.lineage(activeRunId!),
    enabled: Boolean(activeRunId),
  });

  const candidates = candidatesQ.data?.candidates ?? [];
  const activeCand =
    candidates.find((c) => c.candidate_id === selectedCandId) ??
    candidates.find((c) => c.selected_for_final) ??
    candidates[0] ??
    null;

  const diffQ = useQuery({
    queryKey: ["candidate-diff", activeRunId, activeCand?.candidate_id],
    queryFn: () => api.candidateDiff(activeRunId!, activeCand!.candidate_id),
    enabled: Boolean(activeRunId && activeCand?.candidate_id),
  });

  const { flowNodes, flowEdges } = useMemo(() => {
    const lin = lineageQ.data;
    if (!lin) return { flowNodes: [] as Node[], flowEdges: [] as Edge[] };
    const nodes: Node[] = lin.nodes.map((n, i) => {
      const accent =
        n.status === "VERIFIED_FOR_SCOPE"
          ? "var(--status-pass)"
          : n.node_type === "ROOT_XY"
            ? "var(--branch-x)"
            : n.status.includes("FAIL") || n.status.includes("REJECT")
              ? "var(--status-fail)"
              : "var(--status-warn)";
      const selected = n.id === activeCand?.candidate_id;
      return {
        id: n.id,
        position: { x: i * 260, y: (i % 2) * 78 },
        data: {
          label: (
            <div className="space-y-0.5 text-left">
              <div className="text-[9px] font-mono-code uppercase opacity-75">{n.node_type}</div>
              <div className="font-mono-code text-[11px] font-semibold truncate">{n.label}</div>
              <div className="text-[10px] font-mono-code" style={{ color: accent }}>
                {n.status}
              </div>
            </div>
          ),
        },
        style: {
          background: selected ? "var(--accent-primary-dim)" : "var(--bg-surface)",
          color: "var(--text-primary)",
          border: `${selected ? 2 : 1.25}px solid ${accent}`,
          borderRadius: "10px",
          padding: "8px 11px",
          width: 230,
          boxShadow: "var(--shadow-sm)",
        },
      };
    });
    const edges: Edge[] = lin.edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      label: e.label,
      animated: false,
      style: { stroke: "var(--accent-primary)", strokeWidth: 1.4 },
      labelStyle: { fill: "var(--text-primary)", fontSize: 10 },
      labelBgStyle: { fill: "var(--bg-surface)", fillOpacity: 0.94 },
    }));
    return { flowNodes: nodes, flowEdges: edges };
  }, [lineageQ.data, activeCand?.candidate_id]);

  if (runsQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (runsQ.error) {
    return (
      <ErrorState
        message={runsQ.error instanceof Error ? runsQ.error.message : "Failed to load repairs."}
        onRetry={() => void runsQ.refetch()}
      />
    );
  }
  if (!activeRunId) return <EmptyState title="No Agent Runs Found" description="Execute or ingest an agent run first." />;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Repairs"
        subtitle="Review candidate patch proposals, refinement lineage, and unified vs. incremental diffs."
        badge={runDetailQ.data && <ProvenanceLabel provenance={runDetailQ.data.run.provenance} compact />}
      />

      <FilterToolbar>
        <label className="text-xs text-[var(--text-secondary)] flex items-center gap-2">
          <span>Agent Run:</span>
          <select
            aria-label="Select run for repair inspection"
            value={activeRunId}
            onChange={(e) => {
              setSelectedCandId(null);
              setSearchParams({ run_id: e.target.value });
            }}
            className="px-2.5 py-1.5 rounded text-xs font-mono-code bg-[var(--bg-inset)] border border-[var(--border-strong)]"
          >
            {runs.map((r) => (
              <option key={r.run_id} value={r.run_id}>
                {r.run_id} [{r.outcome}]
              </option>
            ))}
          </select>
        </label>
        {runDetailQ.data && <EvidenceBadge status={runDetailQ.data.run.outcome} />}
      </FilterToolbar>

      {/* Lineage Graph */}
      <MotionPanel>
        <section className="surface-card overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] flex items-center justify-between text-xs font-semibold text-[var(--text-primary)]">
            <span className="inline-flex items-center gap-2 font-display">
              <GitCommitHorizontal className="h-4 w-4 text-[var(--accent-primary)]" />
              Candidate Refinement Lineage ({lineageQ.data?.nodes.length ?? 0} nodes)
            </span>
            <span className="font-mono-code text-[11px] text-[var(--text-muted)]">Click node to inspect patch</span>
          </div>
          <div className="h-[240px] w-full bg-[var(--bg-canvas)]">
            <ReactFlow
              nodes={flowNodes}
              edges={flowEdges}
              fitView
              onNodeClick={(_, n) => {
                if (n.id !== "XY") setSelectedCandId(n.id);
              }}
            >
              <Background color="rgba(111,114,103,0.16)" gap={20} />
              <Controls />
            </ReactFlow>
          </div>
        </section>
      </MotionPanel>

      {!candidates.length ? (
        <EmptyState
          title="No Candidate Patches Proposed"
          description="This run terminated prior to producing validated patch candidates (e.g., preexisting failure or budget exhaustion)."
        />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
          <div className="xl:col-span-4 space-y-2.5">
            <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
              Candidates ({candidates.length})
            </h2>
            {candidates.map((c) => {
              const selected = activeCand?.candidate_id === c.candidate_id;
              return (
                <button
                  key={c.candidate_id}
                  type="button"
                  onClick={() => setSelectedCandId(c.candidate_id)}
                  className={`w-full text-left p-3.5 rounded-xl border transition-colors cursor-pointer space-y-1.5 ${
                    selected
                      ? "bg-[var(--accent-primary-dim)] border-[var(--accent-primary)]"
                      : "surface-card hover:border-[var(--border-strong)]"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-code text-xs font-semibold text-[var(--text-primary)] truncate">
                      #{c.attempt_index} {c.candidate_id}
                    </span>
                    <EvidenceBadge status={c.stage_status} />
                  </div>
                  <div className="text-[11px] font-mono-code text-[var(--text-secondary)]">
                    mode={c.repair_action_mode} · rep={c.repair_representation}
                  </div>
                  <div className="flex flex-wrap gap-1.5 text-[11px] font-mono-code">
                    <EvidenceBadge
                      status={c.correctness_passed ? "DEV_CORRECT" : "DEV_FAIL"}
                      tone={c.correctness_passed ? "pass" : "fail"}
                    />
                    {c.query_cost !== null && <EvidenceBadge status={`cost=${c.query_cost}`} tone="info" />}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="xl:col-span-8 space-y-4">
            {activeCand && (
              <>
                <div className="surface-card p-4 space-y-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono-code font-semibold text-sm text-[var(--text-primary)]">
                      {activeCand.candidate_id} (patch {activeCand.patch_hash.slice(0, 12)})
                    </span>
                    <div className="flex gap-1.5">
                      <button
                        type="button"
                        onClick={() => setDiffMode("patch")}
                        className={`px-2.5 py-1 rounded-md text-xs font-medium cursor-pointer border ${
                          diffMode === "patch"
                            ? "border-[var(--accent-primary)] bg-[var(--accent-primary-dim)] text-[var(--accent-primary)]"
                            : "border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-secondary)]"
                        }`}
                      >
                        Full Patch vs XY
                      </button>
                      <button
                        type="button"
                        onClick={() => setDiffMode("incremental")}
                        className={`px-2.5 py-1 rounded-md text-xs font-medium cursor-pointer border ${
                          diffMode === "incremental"
                            ? "border-[var(--accent-primary)] bg-[var(--accent-primary-dim)] text-[var(--accent-primary)]"
                            : "border-[var(--border-subtle)] bg-[var(--bg-elevated)] text-[var(--text-secondary)]"
                        }`}
                      >
                        Incremental Diff
                      </button>
                    </div>
                  </div>
                  {activeCand.performance_feedback && (
                    <div className="p-2.5 rounded-lg bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)]">
                      {activeCand.performance_feedback.bottleneck_summary}
                    </div>
                  )}
                  {activeCand.rejected_reason && (
                    <div className="p-2.5 rounded-lg bg-[var(--status-fail-bg)] text-[var(--status-fail)]">
                      Rejection: {activeCand.rejected_reason}
                    </div>
                  )}
                </div>

                {diffQ.isLoading ? (
                  <LoadingSkeleton rows={4} />
                ) : diffQ.data ? (
                  <DiffViewer
                    diffText={
                      diffMode === "incremental" && diffQ.data.incremental_diff
                        ? diffQ.data.incremental_diff
                        : diffQ.data.patch_diff
                    }
                    title={diffMode === "incremental" ? "Incremental Refinement Diff" : "Unified Patch Diff (vs XY)"}
                  />
                ) : null}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
