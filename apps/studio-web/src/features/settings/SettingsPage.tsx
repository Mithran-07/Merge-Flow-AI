import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, RefreshCw, ShieldAlert } from "lucide-react";
import { api } from "../../api/client";
import { DataTable, type Column } from "../../components/DataTable";
import { EvidenceBadge, StatusIndicator } from "../../components/EvidenceBadge";
import { ErrorState, LoadingSkeleton, PageHeader } from "../../components/Primitives";
import { ACTIVE_JOB_STATES, type JobRecord, type StudioSettings } from "../../types/api";

const REDUCED_MOTION_KEY = "mergeflow_reduce_motion";

export function SettingsPage({
  theme = "light",
  onThemeSync,
}: {
  theme?: "dark" | "light";
  onThemeSync: (theme: "dark" | "light") => void;
}) {
  const qc = useQueryClient();
  const [reduceMotion, setReduceMotion] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(REDUCED_MOTION_KEY) === "true";
    } catch {
      return false;
    }
  });

  const settingsQ = useQuery({ queryKey: ["settings"], queryFn: () => api.settings() });
  const capQ = useQuery({ queryKey: ["capabilities"], queryFn: () => api.capabilities() });
  const readinessQ = useQuery({ queryKey: ["readiness"], queryFn: () => api.readiness(false) });
  const jobsQ = useQuery({
    queryKey: ["jobs-poll"],
    queryFn: () => api.jobs(),
    refetchInterval: 3000,
  });

  const patchM = useMutation({
    mutationFn: (patch: Partial<StudioSettings>) => api.updateSettings(patch),
    onSuccess: (updated) => {
      onThemeSync(updated.theme);
      void qc.invalidateQueries({ queryKey: ["settings"] });
    },
  });

  const refreshM = useMutation({
    mutationFn: () => api.readiness(true),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["readiness"] });
      void qc.invalidateQueries({ queryKey: ["capabilities"] });
    },
  });

  const cancelJobM = useMutation({
    mutationFn: (jobId: string) => api.cancelJob(jobId),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["jobs-poll"] }),
  });

  const handleReduceMotionChange = (next: boolean) => {
    setReduceMotion(next);
    try {
      window.localStorage.setItem(REDUCED_MOTION_KEY, String(next));
    } catch {
      // Ignore storage quota errors
    }
  };

  if (settingsQ.isLoading || capQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (settingsQ.error || capQ.error || !settingsQ.data || !capQ.data) {
    return <ErrorState message="Failed to load settings or runtime capabilities." />;
  }

  const st = settingsQ.data;
  const cap = capQ.data;

  const jobCols: Column<JobRecord>[] = [
    {
      key: "job",
      header: "Job ID",
      render: (j) => (
        <div>
          <div className="font-mono-code text-xs font-medium text-[var(--text-primary)]">{j.job_id}</div>
          <div className="text-[11px] text-[var(--text-muted)]">
            {j.job_type} · {j.target_id}
          </div>
        </div>
      ),
    },
    { key: "status", header: "Status", render: (j) => <EvidenceBadge status={j.status} /> },
    { key: "created", header: "Created", render: (j) => <span className="font-mono-code text-xs">{j.created_utc}</span> },
    {
      key: "act",
      header: "Control",
      align: "right",
      render: (j) =>
        ACTIVE_JOB_STATES.includes(j.status) ? (
          <button
            type="button"
            onClick={() => cancelJobM.mutate(j.job_id)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-xs font-medium text-[#FFFEFA] bg-[var(--status-fail)] cursor-pointer"
          >
            <Ban className="h-3 w-3" /> Cancel
          </button>
        ) : (
          <span className="text-[11px] font-mono-code text-[var(--text-muted)]">{j.error_code ?? "—"}</span>
        ),
    },
  ];

  return (
    <div className="space-y-6 wm-panel-enter">
      <PageHeader
        title="Settings"
        subtitle="Manage appearance, default model and strategy preferences, and verify local runtime boundaries."
        actions={
          <button
            type="button"
            onClick={() => refreshM.mutate()}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-medium bg-[var(--bg-surface)] border border-[var(--border-strong)] hover:bg-[var(--bg-elevated)]/60 transition-colors duration-150 cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh Runtime Probes
          </button>
        }
      />

      {!readinessQ.data?.ready_for_live_execution && (
        <div
          className="rounded-xl p-4 border border-[var(--border-strong)] flex items-start gap-3 text-xs"
          style={{ backgroundColor: "var(--status-fail-bg)" }}
        >
          <ShieldAlert className="h-5 w-5 shrink-0" style={{ color: "var(--status-fail)" }} />
          <div>
            <div className="font-semibold text-[var(--text-primary)]">Runtime Prerequisites Degraded</div>
            <p className="text-[var(--text-secondary)] mt-0.5">
              {(readinessQ.data?.blocker_reasons ?? ["Live execution prerequisites unavailable."]).join("; ")}
            </p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="surface-card p-5 space-y-4 text-xs">
          <h2 className="text-sm font-semibold text-[var(--text-primary)]">
            Appearance &amp; Execution Defaults
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Color Theme</span>
              <select
                aria-label="Color Theme"
                value={theme}
                onChange={(e) => {
                  const next = e.target.value as "dark" | "light";
                  onThemeSync(next);
                  patchM.mutate({ theme: next });
                }}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)]"
              >
                <option value="light">Warm Cream (Default)</option>
                <option value="dark">Warm Stone (Optional Dark)</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Default Strategy</span>
              <select
                aria-label="Default Strategy"
                value={st.default_strategy}
                onChange={(e) => patchM.mutate({ default_strategy: e.target.value })}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)]"
              >
                <option value="graph-joint">graph-joint</option>
                <option value="graph-sequential">graph-sequential</option>
                <option value="diff-joint">diff-joint</option>
                <option value="diff-sequential">diff-sequential</option>
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Default Model</span>
              <select
                aria-label="Default Model"
                value={st.default_model}
                onChange={(e) => patchM.mutate({ default_model: e.target.value })}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)]"
              >
                {(cap.installed_models.length ? cap.installed_models : [st.default_model]).map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-muted)]">Table Density</span>
              <select
                aria-label="Compact Tables"
                value={String(st.compact_tables)}
                onChange={(e) => patchM.mutate({ compact_tables: e.target.value === "true" })}
                className="w-full px-2.5 py-2 rounded bg-[var(--bg-inset)] border border-[var(--border-strong)]"
              >
                <option value="false">Comfortable</option>
                <option value="true">Compact</option>
              </select>
            </label>
          </div>
          <label className="flex items-center gap-2 pt-1 text-xs text-[var(--text-secondary)] cursor-pointer">
            <input
              type="checkbox"
              aria-label="Minimize UI transitions"
              checked={reduceMotion}
              onChange={(e) => handleReduceMotionChange(e.target.checked)}
            />
            <span>Minimize subtle CSS transitions (follows system reduced-motion setting automatically)</span>
          </label>
        </section>

        <section className="surface-card p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">
              Authorized Execution &amp; Security Posture
            </h2>
            <StatusIndicator
              label={cap.docker_daemon_running && cap.ollama_available ? "HARDENED_READY" : "UNAVAILABLE"}
              ok={cap.docker_daemon_running && cap.ollama_available}
            />
          </div>
          <dl className="grid grid-cols-1 sm:grid-cols-2 gap-y-2.5 gap-x-4 font-mono-code text-[11px]">
            <div>
              <dt className="text-[var(--text-muted)]">Execution Backend</dt>
              <dd className="text-[var(--text-primary)]">{cap.execution_backend}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Hardened Image</dt>
              <dd className="text-[var(--text-primary)]">{cap.hardened_image}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Docker Engine</dt>
              <dd className="text-[var(--text-primary)]">{cap.docker_version ?? "Unavailable"}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Ollama Daemon</dt>
              <dd className="text-[var(--text-primary)]">{cap.ollama_version ?? "Unavailable"}</dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Concurrency Cap</dt>
              <dd className="text-[var(--text-primary)]">
                {cap.active_heavy_jobs} / {cap.max_concurrent_heavy_jobs}
              </dd>
            </div>
            <div>
              <dt className="text-[var(--text-muted)]">Evidence Artifacts</dt>
              <dd className="text-[var(--text-primary)]">{cap.evidence_artifacts_count}</dd>
            </div>
          </dl>
          <div className="pt-2 border-t border-[var(--border-subtle)] space-y-1 text-[11px] text-[var(--text-muted)]">
            {cap.limitations.map((l) => (
              <div key={l}>• {l}</div>
            ))}
          </div>
        </section>
      </div>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-[var(--text-primary)]">
          Background Subprocess Jobs ({jobsQ.data?.length ?? 0})
        </h2>
        <DataTable rows={jobsQ.data ?? []} columns={jobCols} rowKey={(j) => j.job_id} compact maxHeight="360px" />
      </section>
    </div>
  );
}
