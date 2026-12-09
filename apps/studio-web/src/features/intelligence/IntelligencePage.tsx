import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Background, Controls, MiniMap, ReactFlow, type Edge, type Node } from "@xyflow/react";
import { Eye, Map as MapIcon, Table2 } from "lucide-react";
import { api } from "../../api/client";
import { CodeViewer } from "../../components/CodeViewer";
import { EvidenceBadge } from "../../components/EvidenceBadge";
import { FilterToolbar } from "../../components/Utilities";
import { EmptyState, ErrorState, LoadingSkeleton, MotionPanel, PageHeader } from "../../components/Primitives";
import { ProvenanceLabel } from "../../components/ProvenanceLabel";
import type { GraphNode, SourceAnchor } from "../../types/api";

function resolveNodeTheme(gn: GraphNode): { bg: string; border: string; pill: string } {
  const b = gn.branches ?? [];
  if (b.includes("X") && b.includes("Y")) {
    return { bg: "var(--status-warn-bg)", border: "var(--terracotta)", pill: "var(--terracotta-strong)" };
  }
  if (b.includes("X")) {
    return { bg: "var(--branch-x-bg)", border: "var(--soft-sage)", pill: "var(--branch-x)" };
  }
  if (b.includes("Y")) {
    return { bg: "var(--branch-y-bg)", border: "var(--terracotta)", pill: "var(--terracotta-strong)" };
  }
  if (gn.node_type === "SQL_RESOURCE") {
    return { bg: "var(--status-warn-bg)", border: "var(--terracotta)", pill: "var(--terracotta-strong)" };
  }
  if (gn.node_type === "CACHE_RESOURCE" || gn.node_type === "SHARED_STATE") {
    return { bg: "var(--muted-lavender)", border: "var(--lavender-strong)", pill: "var(--lavender-strong)" };
  }
  return { bg: "var(--bg-surface)", border: "var(--warm-taupe)", pill: "var(--text-muted)" };
}

export function IntelligencePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const analysesQ = useQuery({ queryKey: ["analyses"], queryFn: () => api.analyses() });
  const analyses = analysesQ.data ?? [];

  const paramId = searchParams.get("analysis_id");
  const activeId =
    (paramId && analyses.some((a) => a.analysis_id === paramId) ? paramId : analyses[0]?.analysis_id) ?? null;

  const [nodeFilter, setNodeFilter] = useState("ALL");
  const [viewMode, setViewMode] = useState<"2d" | "table">("2d");
  const [showMinimap, setShowMinimap] = useState(false);
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [revision, setRevision] = useState("XY");
  const [activeAnchor, setActiveAnchor] = useState<SourceAnchor | null>(null);

  const graphQ = useQuery({
    queryKey: ["analysis-graph", activeId],
    queryFn: () => api.graph(activeId!),
    enabled: Boolean(activeId),
  });
  const interactionsQ = useQuery({
    queryKey: ["analysis-interactions", activeId],
    queryFn: () => api.interactions(activeId!),
    enabled: Boolean(activeId),
  });
  const changesQ = useQuery({
    queryKey: ["analysis-changes", activeId],
    queryFn: () => api.changes(activeId!),
    enabled: Boolean(activeId),
  });
  const sourceQ = useQuery({
    queryKey: ["analysis-source", activeId, revision],
    queryFn: () => api.source(activeId!, revision),
    enabled: Boolean(activeId),
    retry: false,
  });

  const rawNodes = useMemo(() => graphQ.data?.nodes ?? [], [graphQ.data]);
  const rawEdges = useMemo(() => graphQ.data?.edges ?? [], [graphQ.data]);
  const filteredNodes = useMemo(
    () => (nodeFilter === "ALL" ? rawNodes : rawNodes.filter((n) => n.node_type === nodeFilter)),
    [rawNodes, nodeFilter],
  );
  const filteredEdges = useMemo(() => {
    const visibleIds = new Set(filteredNodes.map((n) => n.node_id));
    return rawEdges.filter((e) => visibleIds.has(e.source_id) && visibleIds.has(e.target_id)).slice(0, 90);
  }, [filteredNodes, rawEdges]);

  const { flowNodes, flowEdges, nodeTypes } = useMemo(() => {
    const types = Array.from(new Set(rawNodes.map((n) => n.node_type))).sort();
    const byType = new Map<string, GraphNode[]>();
    for (const n of filteredNodes) {
      const bucket = byType.get(n.node_type) ?? [];
      bucket.push(n);
      byType.set(n.node_type, bucket);
    }

    const nodes: Node[] = [];
    let rowIdx = 0;
    for (const [ntype, group] of Array.from(byType.entries())) {
      group.forEach((gn, colIdx) => {
        const theme = resolveNodeTheme(gn);
        const isSelected = selectedNode?.node_id === gn.node_id;
        nodes.push({
          id: gn.node_id,
          position: { x: (colIdx % 4) * 255, y: rowIdx * 112 + Math.floor(colIdx / 4) * 86 },
          data: {
            label: (
              <div className="text-left space-y-0.5">
                <div className="flex items-center justify-between gap-1 text-[10px] font-mono-code" style={{ color: theme.pill }}>
                  <span>{ntype.replace("_RESOURCE", "")}</span>
                  <span>{gn.branches.join("/") || "core"}</span>
                </div>
                <div className="font-mono-code text-[11px] font-semibold truncate text-[var(--text-primary)]">{gn.label}</div>
              </div>
            ),
          },
          style: {
            background: isSelected ? "var(--accent-primary-dim)" : theme.bg,
            color: "var(--text-primary)",
            border: `${isSelected ? 2 : 1.25}px solid ${isSelected ? "var(--accent-primary)" : theme.border}`,
            borderRadius: "10px",
            padding: "8px 11px",
            width: 230,
            boxShadow: "var(--shadow-sm)",
          },
        });
      });
      rowIdx += Math.max(1, Math.ceil(group.length / 4));
    }

    const edges: Edge[] = filteredEdges.map((e) => {
      const unresolved = e.resolution_status !== "resolved";
      const isHighlight =
        selectedNode && (selectedNode.node_id === e.source_id || selectedNode.node_id === e.target_id);
      return {
        id: e.edge_id,
        source: e.source_id,
        target: e.target_id,
        label: isHighlight ? e.edge_type : undefined,
        animated: false,
        style: {
          stroke: isHighlight ? "var(--accent-primary)" : unresolved ? "var(--status-fail)" : "#9C988D",
          strokeDasharray: unresolved ? "4 3" : undefined,
          strokeWidth: isHighlight ? 2 : 1.2,
        },
        labelStyle: { fill: "var(--text-primary)", fontSize: 10 },
        labelBgStyle: { fill: "var(--bg-surface)", fillOpacity: 0.94 },
      };
    });

    return { flowNodes: nodes, flowEdges: edges, nodeTypes: types };
  }, [rawNodes, filteredNodes, filteredEdges, selectedNode]);

  if (analysesQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (analysesQ.error) {
    return (
      <ErrorState
        message={analysesQ.error instanceof Error ? analysesQ.error.message : "Failed to load analyses."}
        onRetry={() => void analysesQ.refetch()}
      />
    );
  }
  if (!activeId) {
    return (
      <EmptyState
        title="No Static Analyses Available"
        description="Run CP2 Change Intelligence from the Repositories workspace to explore graphs and interactions."
      />
    );
  }

  const activeAnalysis = analyses.find((a) => a.analysis_id === activeId);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Change Intelligence"
        subtitle="Inspect revision-aware 2D dependency graphs, AST anchors, and branch interaction candidates."
        badge={<ProvenanceLabel provenance={activeAnalysis?.provenance ?? "STATIC_ANALYSIS_RESULT"} compact />}
      />

      <FilterToolbar>
        <label className="text-xs text-[var(--text-secondary)] flex items-center gap-2">
          <span>Analysis:</span>
          <select
            aria-label="Select analysis"
            value={activeId}
            onChange={(e) => {
              setSelectedNode(null);
              setSearchParams({ analysis_id: e.target.value });
            }}
            className="px-2.5 py-1.5 rounded-md text-xs font-mono-code bg-[var(--bg-inset)] border border-[var(--border-strong)] text-[var(--text-primary)]"
          >
            {analyses.map((a) => (
              <option key={a.analysis_id} value={a.analysis_id}>
                {a.analysis_id} ({a.checkpoint} · {a.scenario_id ?? a.repository_id})
              </option>
            ))}
          </select>
        </label>

        <label className="text-xs text-[var(--text-secondary)] flex items-center gap-2">
          <span>Node Type:</span>
          <select
            aria-label="Filter graph node type"
            value={nodeFilter}
            onChange={(e) => setNodeFilter(e.target.value)}
            className="px-2.5 py-1.5 rounded-md text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)] text-[var(--text-primary)]"
          >
            <option value="ALL">All Types ({rawNodes.length})</option>
            {nodeTypes.map((nt) => (
              <option key={nt} value={nt}>
                {nt}
              </option>
            ))}
          </select>
        </label>

        {/* Visualization Mode Switcher */}
        <div
          className="ml-auto flex items-center gap-1 p-1 rounded-lg bg-[var(--bg-inset)] border border-[var(--border-subtle)]"
          role="group"
          aria-label="Graph visualization mode"
        >
          <button
            type="button"
            onClick={() => setViewMode("2d")}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium cursor-pointer transition-colors duration-150 ${
              viewMode === "2d"
                ? "bg-[var(--bg-surface)] text-[var(--accent-primary)] shadow-xs"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            <Eye className="h-3.5 w-3.5" /> 2D Flow
          </button>
          <button
            type="button"
            onClick={() => setViewMode("table")}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium cursor-pointer transition-colors duration-150 ${
              viewMode === "table"
                ? "bg-[var(--bg-surface)] text-[var(--accent-primary)] shadow-xs"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            <Table2 className="h-3.5 w-3.5" /> Accessible Table
          </button>
        </div>
      </FilterToolbar>

      {/* 2D Graph + Node Inspector */}
      <MotionPanel>
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
          <div className="surface-card xl:col-span-8 overflow-hidden flex flex-col">
            <div className="px-4 py-2.5 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-[var(--text-primary)]">
                  Change-Impact Graph ({filteredNodes.length} nodes · {filteredEdges.length} edges)
                </span>
                <span className="text-[11px] text-[var(--text-muted)]">
                  Static overlap ≠ proven interference
                </span>
              </div>
              {viewMode === "2d" && (
                <button
                  type="button"
                  onClick={() => setShowMinimap((m) => !m)}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <MapIcon className="h-3 w-3" /> {showMinimap ? "Hide Minimap" : "Minimap"}
                </button>
              )}
            </div>

            <div className="h-[430px] w-full bg-[var(--bg-canvas)]">
              {graphQ.isLoading ? (
                <LoadingSkeleton rows={5} />
              ) : viewMode === "table" ? (
                <div className="h-full overflow-y-auto p-3">
                  <table className="w-full text-xs border-collapse">
                    <thead>
                      <tr className="border-b border-[var(--border-subtle)] text-[11px] text-[var(--text-muted)] text-left">
                        <th className="py-2 px-2">Label</th>
                        <th className="py-2 px-2">Type</th>
                        <th className="py-2 px-2">Branches</th>
                        <th className="py-2 px-2">Resolution</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-subtle)]">
                      {filteredNodes.map((n) => (
                        <tr
                          key={n.node_id}
                          onClick={() => setSelectedNode(n)}
                          className={`cursor-pointer hover:bg-[var(--bg-elevated)]/60 ${
                            selectedNode?.node_id === n.node_id ? "bg-[var(--accent-primary-dim)]" : ""
                          }`}
                        >
                          <td className="py-2 px-2 font-mono-code text-[var(--text-primary)]">{n.label}</td>
                          <td className="py-2 px-2 font-mono-code">{n.node_type}</td>
                          <td className="py-2 px-2 font-mono-code">{n.branches.join(", ") || "—"}</td>
                          <td className="py-2 px-2"><EvidenceBadge status={n.resolution_status} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <ReactFlow
                  nodes={flowNodes}
                  edges={flowEdges}
                  fitView
                  onNodeClick={(_, n) => {
                    const raw = rawNodes.find((gn) => gn.node_id === n.id) ?? null;
                    setSelectedNode(raw);
                  }}
                >
                  <Background color="rgba(111,114,103,0.16)" gap={20} />
                  <Controls />
                  {showMinimap && (
                    <MiniMap
                      style={{
                        backgroundColor: "var(--bg-surface)",
                        border: "1px solid var(--border-subtle)",
                      }}
                      nodeColor="#A8B9A3"
                      maskColor="rgba(247, 244, 237, 0.72)"
                    />
                  )}
                </ReactFlow>
              )}
            </div>
          </div>

          <div className="surface-card p-4 xl:col-span-4 space-y-3 flex flex-col justify-between max-h-[480px] overflow-y-auto">
            <div className="space-y-3">
              <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
                Graph Node Inspector
              </h2>
              {selectedNode ? (
                <div className="space-y-2.5 text-xs">
                  <div className="font-mono-code font-semibold text-[var(--accent-primary)] break-all">
                    {selectedNode.label}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <EvidenceBadge status={selectedNode.node_type} tone="info" />
                    <EvidenceBadge status={selectedNode.resolution_status} />
                  </div>
                  <div className="flex flex-wrap gap-1.5 items-center text-[var(--text-secondary)]">
                    <span>Branches:</span>
                    {selectedNode.branches.length ? (
                      selectedNode.branches.map((br) => (
                        <span
                          key={br}
                          className="px-1.5 py-0.5 rounded font-mono-code text-[11px] font-semibold"
                          style={{
                            color: br === "X" ? "var(--branch-x)" : br === "Y" ? "var(--branch-y)" : "var(--text-primary)",
                            backgroundColor:
                              br === "X" ? "var(--branch-x-bg)" : br === "Y" ? "var(--branch-y-bg)" : "var(--bg-inset)",
                          }}
                        >
                          {br}
                        </span>
                      ))
                    ) : (
                      <span>—</span>
                    )}
                  </div>
                  {selectedNode.path && (
                    <div className="font-mono-code text-[11px] text-[var(--text-muted)]">
                      Path: {selectedNode.path}
                    </div>
                  )}
                  {selectedNode.uncertainty && (
                    <div className="p-2 rounded bg-[var(--status-warn-bg)] text-[var(--status-warn)]">
                      {selectedNode.uncertainty}
                    </div>
                  )}
                </div>
              ) : (
                <p className="text-xs text-[var(--text-secondary)]">
                  Click any node in 2D Flow or Accessible Table to inspect its AST and Git provenance.
                </p>
              )}
            </div>

            {changesQ.data && (
              <div className="pt-3 border-t border-[var(--border-subtle)] space-y-2">
                <div className="text-xs font-semibold text-[var(--text-primary)]">
                  Changed Files ({changesQ.data.changed_files.length}) &amp; Symbols ({changesQ.data.selected_symbols.length})
                </div>
                <div className="space-y-1 max-h-48 overflow-y-auto text-[11px] font-mono-code">
                  {changesQ.data.selected_symbols.map((sym, i) => (
                    <div
                      key={`${sym.qualified_name}-${i}`}
                      className="px-2.5 py-1.5 rounded-lg bg-[var(--bg-inset)] border border-[var(--border-subtle)] flex justify-between gap-2"
                    >
                      <span className="truncate text-[var(--text-primary)]">{sym.qualified_name}</span>
                      <span
                        className="shrink-0 font-semibold"
                        style={{
                          color: sym.branch === "X" ? "var(--branch-x)" : sym.branch === "Y" ? "var(--branch-y)" : "var(--accent-primary)",
                        }}
                      >
                        {sym.branch} · {sym.change_kind}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </MotionPanel>

      {/* Heuristic Interactions */}
      <MotionPanel delay={0.05}>
        <section className="surface-card p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
              Detected Interaction Candidates ({interactionsQ.data?.interactions.length ?? 0})
            </h2>
            <EvidenceBadge
              status={interactionsQ.data?.priority_label ?? "heuristic_priority_score (non-probabilistic)"}
              tone="warn"
            />
          </div>
          {interactionsQ.data?.interactions.length ? (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {interactionsQ.data.interactions.map((intr, idx) => (
                <div key={intr.interaction_id ?? idx} className="elevated-card p-3.5 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-code font-semibold text-[var(--accent-primary)]">
                      {intr.interaction_id ?? `INT-${idx + 1}`} · {intr.category ?? "interaction"}
                    </span>
                    {intr.heuristic_priority_score !== undefined && (
                      <EvidenceBadge status={`score=${intr.heuristic_priority_score}`} tone="info" />
                    )}
                  </div>
                  <p className="text-[var(--text-secondary)] leading-relaxed">
                    {String(intr.summary ?? intr.description ?? "Cross-branch resource/call interaction detected.")}
                  </p>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-[var(--text-secondary)]">
              Zero cross-branch heuristic interactions flagged for this snapshot.
            </p>
          )}
        </section>
      </MotionPanel>

      {/* Safe Revision Source Viewer */}
      <MotionPanel delay={0.08}>
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
              Safe Revision Source Viewer
            </h2>
            <div className="flex items-center gap-1.5" role="group" aria-label="Source revision selector">
              {["B", "X", "Y", "XY"].map((rev) => (
                <button
                  key={rev}
                  type="button"
                  onClick={() => {
                    setActiveAnchor(null);
                    setRevision(rev);
                  }}
                  className={`px-3 py-1 rounded-md text-xs font-mono-code border cursor-pointer ${
                    revision === rev
                      ? "bg-[var(--accent-primary-dim)] border-[var(--accent-primary)] text-[var(--text-primary)] font-semibold"
                      : "bg-[var(--bg-elevated)] border-[var(--border-subtle)] text-[var(--text-secondary)]"
                  }`}
                >
                  {rev}
                </button>
              ))}
            </div>
          </div>
          {sourceQ.isLoading ? (
            <LoadingSkeleton rows={4} />
          ) : sourceQ.data ? (
            <CodeViewer
              content={sourceQ.data.content}
              path={sourceQ.data.path}
              revision={sourceQ.data.revision}
              anchors={sourceQ.data.anchors}
              highlightAnchor={activeAnchor}
              onSelectAnchor={setActiveAnchor}
            />
          ) : (
            <ErrorState
              message={sourceQ.error instanceof Error ? sourceQ.error.message : "Source unavailable for selected revision."}
            />
          )}
        </section>
      </MotionPanel>
    </div>
  );
}
