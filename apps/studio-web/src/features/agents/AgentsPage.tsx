import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Cpu, Play, SearchCheck, ShieldOff, Wrench } from "lucide-react";
import { api } from "../../api/client";
import { BudgetMeter } from "../../components/BudgetMeter";
import { ConfirmationDialog } from "../../components/ConfirmationDialog";
import { DataTable, type Column } from "../../components/DataTable";
import { EvidenceBadge } from "../../components/EvidenceBadge";
import { EventTimeline } from "../../components/EventTimeline";
import { ErrorState, LoadingSkeleton, MotionPanel, PageHeader } from "../../components/Primitives";
import { ProvenanceLabel } from "../../components/ProvenanceLabel";
import { FilterToolbar } from "../../components/Utilities";
import { useEventStream } from "../../hooks/useEventStream";
import { ACTIVE_JOB_STATES, type AgentRunSummary } from "../../types/api";

export function AgentsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const qc = useQueryClient();

  const [provFilter, setProvFilter] = useState("");
  const [strategyFilter, setStrategyFilter] = useState("");
  const [showLaunch, setShowLaunch] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);

  const [taskId, setTaskId] = useState("MF-001");
  const [providerName, setProviderName] = useState<"ollama" | "mock">("ollama");
  const [modelId, setModelId] = useState("qwen2.5-coder:7b");
  const [strategyName, setStrategyName] = useState("graph-joint");
  const [representation, setRepresentation] = useState("ast-guided-v1");
  const [maxCandidates, setMaxCandidates] = useState(2);
  const [maxModelCalls, setMaxModelCalls] = useState(6);
  const [wallClockSeconds, setWallClockSeconds] = useState(240);

  const runsQ = useQuery({
    queryKey: ["agent-runs", provFilter, strategyFilter],
    queryFn: () =>
      api.agentRuns({
        provenance: provFilter || undefined,
        strategy_name: strategyFilter || undefined,
      }),
    refetchInterval: 4000,
  });

  const readinessQ = useQuery({ queryKey: ["readiness"], queryFn: () => api.readiness(false) });
  const modelsQ = useQuery({ queryKey: ["runtime-models"], queryFn: () => api.models() });
  const tasksQ = useQuery({ queryKey: ["bench-tasks"], queryFn: () => api.tasks() });

  const runs = runsQ.data ?? [];
  const paramRunId = searchParams.get("run_id");
  const selectedRunId =
    (paramRunId && runs.some((r) => r.run_id === paramRunId) ? paramRunId : runs[0]?.run_id) ?? null;

  const detailQ = useQuery({
    queryKey: ["agent-run-detail", selectedRunId],
    queryFn: () => api.agentRun(selectedRunId!),
    enabled: Boolean(selectedRunId),
    refetchInterval: (q) => {
      const st = q.state.data?.job?.status;
      return st && ACTIVE_JOB_STATES.includes(st) ? 1500 : false;
    },
  });

  const hypQ = useQuery({
    queryKey: ["agent-run-hypotheses", selectedRunId],
    queryFn: () => api.hypotheses(selectedRunId!),
    enabled: Boolean(selectedRunId),
  });

  const activeJobStatus = detailQ.data?.job?.status;
  const isRunActive =
    Boolean(activeJobStatus && ACTIVE_JOB_STATES.includes(activeJobStatus)) ||
    detailQ.data?.run.outcome === "IN_PROGRESS";

  const stream = useEventStream({
    kind: "agent",
    targetId: selectedRunId,
    active: Boolean(isRunActive),
    onTerminal: () => {
      void qc.invalidateQueries({ queryKey: ["agent-runs"] });
      void qc.invalidateQueries({ queryKey: ["agent-run-detail", selectedRunId] });
    },
  });

  const launchM = useMutation({
    mutationFn: () =>
      api.launchAgentRun({
        task_id: taskId,
        provider_name: providerName,
        model_id: providerName === "mock" ? "mock-deterministic-v1" : modelId,
        strategy_name: strategyName,
        repair_representation: representation,
        max_candidates: maxCandidates,
        max_model_calls: maxModelCalls,
        wall_clock_seconds: wallClockSeconds,
        protocol_label: "cp6-studio-demo-v1",
      }),
    onSuccess: (launched) => {
      setLaunchError(null);
      setShowLaunch(false);
      setSearchParams({ run_id: launched.run_id });
      void qc.invalidateQueries({ queryKey: ["agent-runs"] });
    },
    onError: (err) => setLaunchError(err instanceof Error ? err.message : "Failed to start run."),
  });

  const cancelM = useMutation({
    mutationFn: () => api.cancelAgentRun(selectedRunId!),
    onSuccess: () => {
      setCancelOpen(false);
      void qc.invalidateQueries({ queryKey: ["agent-run-detail", selectedRunId] });
      void qc.invalidateQueries({ queryKey: ["agent-runs"] });
    },
  });

  const liveReady = Boolean(readinessQ.data?.ready_for_live_execution);
  const repairTasks = (tasksQ.data ?? []).filter((t) => t.execution_adapter !== "unsupported_textual_conflict");

  const columns: Column<AgentRunSummary>[] = [
    {
      key: "run_id",
      header: "Run & Provenance",
      sortValue: (r) => r.run_id,
      render: (r) => (
        <div className="min-w-0 max-w-[230px] space-y-1">
          <div className="font-mono-code text-xs font-semibold text-[var(--text-primary)] truncate" title={r.run_id}>
            {r.run_id}
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
            <span>{r.scenario_id} · {r.strategy_name}</span>
            <ProvenanceLabel provenance={r.provenance} compact />
          </div>
        </div>
      ),
    },
    {
      key: "outcome",
      header: "Outcome",
      align: "right",
      sortValue: (r) => r.outcome,
      render: (r) => <EvidenceBadge status={r.outcome} />,
    },
  ];

  const handleLaunch = (e: FormEvent) => {
    e.preventDefault();
    setLaunchError(null);
    launchM.mutate();
  };

  if (runsQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (runsQ.error) {
    return (
      <ErrorState
        message={runsQ.error instanceof Error ? runsQ.error.message : "Failed to load agent runs."}
        onRetry={() => void runsQ.refetch()}
      />
    );
  }

  const bc = detailQ.data?.budget_consumption;
  const budgetCfg = detailQ.data?.config?.budget;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Agent Runs"
        subtitle="Inspect recorded CP3–CP5 agent runs or launch a bounded local run isolated inside Docker."
        actions={
          <button
            type="button"
            onClick={() => setShowLaunch(!showLaunch)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium text-[var(--bg-surface)] bg-[var(--accent-primary)] hover:bg-[var(--accent-primary-hover)] transition-colors duration-150 cursor-pointer"
          >
            <Play className="h-3.5 w-3.5" />
            {showLaunch ? "Close Launcher" : "Launch Agent Run"}
          </button>
        }
      />

      {/* Logical Controller Roles Clarifier */}
      <MotionPanel>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
          <div className="surface-card p-3.5 flex items-center gap-3 border-l-4" style={{ borderLeftColor: "var(--agent-investigator)" }}>
            <div className="p-2 rounded-lg bg-[var(--accent-primary-dim)] text-[var(--agent-investigator)]">
              <SearchCheck className="h-4 w-4" />
            </div>
            <div>
              <div className="font-display font-semibold text-[var(--text-primary)]">
                Logical Role 1 · Investigator
              </div>
              <div className="text-[var(--text-secondary)]">
                Inspects B/X/Y/XY slices, tracks AST hypotheses, and runs diagnostic probes.
              </div>
            </div>
          </div>
          <div className="surface-card p-3.5 flex items-center gap-3 border-l-4" style={{ borderLeftColor: "var(--agent-reconciler)" }}>
            <div className="p-2 rounded-lg bg-[var(--branch-y-bg)] text-[var(--agent-reconciler)]">
              <Cpu className="h-4 w-4" />
            </div>
            <div>
              <div className="font-display font-semibold text-[var(--text-primary)]">
                Logical Role 2 · Joint Reconciler
              </div>
              <div className="text-[var(--text-secondary)]">
                Alternates within the same bounded controller to synthesize AST patches under query budgets.
              </div>
            </div>
          </div>
        </div>
      </MotionPanel>

      {!liveReady && (
        <div
          role="status"
          className="rounded-xl p-4 border flex items-start gap-3 text-xs"
          style={{ backgroundColor: "var(--status-fail-bg)", borderColor: "var(--status-fail)" }}
        >
          <ShieldOff className="h-5 w-5 shrink-0" style={{ color: "var(--status-fail)" }} />
          <div>
            <div className="font-semibold text-[var(--text-primary)]">
              Live Ollama Execution Unavailable — Host Fallback Disabled
            </div>
            <div className="text-[var(--text-secondary)] mt-0.5">
              {(readinessQ.data?.blocker_reasons ?? ["Docker or Ollama prerequisites unavailable."]).join("; ")}
            </div>
          </div>
        </div>
      )}

      {showLaunch && (
        <form onSubmit={handleLaunch} className="surface-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
              Launch Bounded Controlled Agent Run
            </h2>
            <ProvenanceLabel
              provenance={providerName === "mock" ? "MOCK_TEST_RUN" : "NEW_LIVE_MODEL_RUN"}
            />
          </div>
          {launchError && <ErrorState message={launchError} />}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Benchmark Task</span>
              <select
                value={taskId}
                onChange={(e) => setTaskId(e.target.value)}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)]"
              >
                {repairTasks.map((t) => (
                  <option key={t.task_id} value={t.task_id}>
                    {t.task_id} ({t.dataset_split})
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Provider</span>
              <select
                value={providerName}
                onChange={(e) => setProviderName(e.target.value as "ollama" | "mock")}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)]"
              >
                <option value="ollama">ollama (Local Live Model)</option>
                <option value="mock">mock (Deterministic Test Double)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Model</span>
              <select
                value={modelId}
                disabled={providerName === "mock"}
                onChange={(e) => setModelId(e.target.value)}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)] disabled:opacity-50"
              >
                {(modelsQ.data?.installed_models.length
                  ? modelsQ.data.installed_models
                  : ["qwen2.5-coder:7b", "qwen2.5:3b-instruct"]
                ).map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Strategy</span>
              <select
                value={strategyName}
                onChange={(e) => setStrategyName(e.target.value)}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)]"
              >
                <option value="graph-joint">graph-joint</option>
                <option value="graph-sequential">graph-sequential</option>
                <option value="diff-joint">diff-joint</option>
                <option value="diff-sequential">diff-sequential</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Representation</span>
              <select
                value={representation}
                onChange={(e) => setRepresentation(e.target.value)}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)]"
              >
                <option value="ast-guided-v1">ast-guided-v1</option>
                <option value="structured_edits">structured_edits</option>
                <option value="unified_diff">unified_diff</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Max Candidates</span>
              <input
                type="number"
                min={1}
                max={4}
                value={maxCandidates}
                onChange={(e) => setMaxCandidates(Number(e.target.value))}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)] tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Max Model Calls</span>
              <input
                type="number"
                min={1}
                max={12}
                value={maxModelCalls}
                onChange={(e) => setMaxModelCalls(Number(e.target.value))}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)] tabular-nums"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Wall-Clock Cap (s)</span>
              <input
                type="number"
                min={30}
                max={360}
                value={wallClockSeconds}
                onChange={(e) => setWallClockSeconds(Number(e.target.value))}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)] tabular-nums"
              />
            </label>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <span className="text-[11px] text-[var(--text-muted)]">
              Max 1 heavy job concurrent · Hardened Docker evaluation enforced · No held-out auto campaigns.
            </span>
            <button
              type="submit"
              disabled={(providerName === "ollama" && !liveReady) || launchM.isPending}
              className="px-4 py-2 rounded-lg text-xs font-medium text-[var(--bg-surface)] bg-[var(--accent-primary)] hover:bg-[var(--accent-primary-hover)] transition-colors duration-150 disabled:opacity-40 cursor-pointer"
            >
              {launchM.isPending ? "Starting Worker..." : "Start Bounded Run"}
            </button>
          </div>
        </form>
      )}

      <FilterToolbar>
        <select
          aria-label="Filter by provenance"
          value={provFilter}
          onChange={(e) => setProvFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)]"
        >
          <option value="">All Provenances</option>
          <option value="NEW_LIVE_MODEL_RUN">New Live-Model Runs</option>
          <option value="HISTORICAL_LIVE_MODEL_RUN">Historical Live-Model Runs</option>
          <option value="MOCK_TEST_RUN">Mock Test Runs</option>
        </select>
        <select
          aria-label="Filter by strategy"
          value={strategyFilter}
          onChange={(e) => setStrategyFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)]"
        >
          <option value="">All Strategies</option>
          <option value="graph-joint">graph-joint</option>
          <option value="graph-sequential">graph-sequential</option>
          <option value="diff-joint">diff-joint</option>
          <option value="diff-sequential">diff-sequential</option>
        </select>
        <span className="text-xs font-mono-code text-[var(--text-muted)] ml-auto">{runs.length} runs displayed</span>
      </FilterToolbar>

      {/* Fixed-Height Scrollable Master-Detail Workbench (Eliminates 10k-px empty void) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        <div className="xl:col-span-5">
          <DataTable
            rows={runs}
            columns={columns}
            rowKey={(r) => r.run_id}
            selectedKey={selectedRunId}
            onRowClick={(r) => setSearchParams({ run_id: r.run_id })}
            compact
            maxHeight="580px"
          />
        </div>

        <div className="xl:col-span-7 space-y-4">
          {detailQ.data && (
            <>
              <div className="surface-card p-4 flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono-code text-sm font-semibold text-[var(--text-primary)]">
                      {detailQ.data.run.run_id}
                    </span>
                    <ProvenanceLabel provenance={detailQ.data.run.provenance} compact />
                    <EvidenceBadge status={detailQ.data.run.outcome} />
                  </div>
                  <div className="text-xs font-mono-code text-[var(--text-secondary)]">
                    {detailQ.data.run.scenario_id} · {detailQ.data.run.strategy_name} · {detailQ.data.run.repair_representation} · {detailQ.data.run.model_id}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Link
                    to={`/repairs?run_id=${encodeURIComponent(detailQ.data.run.run_id)}`}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium bg-[var(--bg-elevated)] border border-[var(--border-strong)] text-[var(--text-primary)] hover:border-[var(--accent-primary)] no-underline"
                  >
                    <Wrench className="h-3.5 w-3.5" /> Inspect Repairs &amp; Diffs
                  </Link>
                  {isRunActive && (
                    <button
                      type="button"
                      onClick={() => setCancelOpen(true)}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold text-white bg-rose-700 hover:bg-rose-600 cursor-pointer"
                    >
                      <Ban className="h-3.5 w-3.5" /> Cancel Run
                    </button>
                  )}
                </div>
              </div>

              <BudgetMeter
                modelCalls={bc?.model_calls ?? detailQ.data.run.model_calls}
                maxModelCalls={budgetCfg?.max_model_calls ?? 12}
                candidates={bc?.candidate_proposals ?? detailQ.data.run.candidate_attempts}
                maxCandidates={budgetCfg?.max_candidates ?? 4}
                chargedUnits={bc?.total_units_charged ?? detailQ.data.run.charged_units}
                maxUnits={budgetCfg?.max_total_units ?? 8}
                toolCalls={bc?.tool_calls ?? detailQ.data.run.tool_calls}
                maxToolCalls={budgetCfg?.max_tool_calls ?? 24}
                elapsedSeconds={bc?.elapsed_seconds ?? detailQ.data.run.wall_clock_seconds ?? 0}
                maxWallClockSeconds={budgetCfg?.max_wall_clock_seconds ?? 240}
              />

              {hypQ.data && hypQ.data.hypotheses.length > 0 && (
                <div className="surface-card p-4 space-y-2.5">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                    Investigation Hypotheses ({hypQ.data.hypotheses.length})
                  </h3>
                  {hypQ.data.hypotheses.map((h) => (
                    <div key={h.hypothesis_id} className="elevated-card p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono-code font-semibold text-[var(--accent-primary)]">
                          {h.hypothesis_id}
                        </span>
                        <EvidenceBadge status={h.evidence_state} tone="info" />
                      </div>
                      <p className="text-[var(--text-primary)]">{h.expected_failure_mechanism}</p>
                      <p className="text-[var(--text-muted)]">{h.uncertainty_statement}</p>
                    </div>
                  ))}
                </div>
              )}

              <EventTimeline events={stream.events} streamStatus={stream.status} />
            </>
          )}
        </div>
      </div>

      <ConfirmationDialog
        open={cancelOpen}
        title="Cancel Active Agent Run?"
        message="Cancellation preserves partial events, stops any worker subprocess, and cleans up Docker containers owned by this job."
        confirmLabel="Cancel Run"
        danger
        onConfirm={() => cancelM.mutate()}
        onCancel={() => setCancelOpen(false)}
      />
    </div>
  );
}
