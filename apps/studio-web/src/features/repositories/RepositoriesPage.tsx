import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitBranch, Lock, Play, Plus, Search, ShieldAlert } from "lucide-react";
import { api } from "../../api/client";
import { DataTable, type Column } from "../../components/DataTable";
import { EvidenceBadge } from "../../components/EvidenceBadge";
import { ErrorState, LoadingSkeleton, MotionPanel, PageHeader } from "../../components/Primitives";
import { FilterToolbar } from "../../components/Utilities";
import type { RepositorySummary } from "../../types/api";

export function RepositoriesPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<string>("bench:MF-001");
  const [search, setSearch] = useState("");
  const [repoName, setRepoName] = useState("");
  const [localPath, setLocalPath] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const reposQ = useQuery({ queryKey: ["repositories"], queryFn: () => api.repositories() });
  const repos = (reposQ.data ?? []).filter((r) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return `${r.name} ${r.repository_id} ${r.mode}`.toLowerCase().includes(q);
  });
  const selectedRepo = (reposQ.data ?? []).find((r) => r.repository_id === selectedId) ?? repos[0] ?? null;
  const activeRepoId = selectedRepo?.repository_id ?? null;

  const refsQ = useQuery({
    queryKey: ["repo-refs", activeRepoId],
    queryFn: () => api.repositoryRefs(activeRepoId!),
    enabled: Boolean(activeRepoId),
  });

  const registerM = useMutation({
    mutationFn: () => api.registerRepository(repoName.trim(), localPath.trim()),
    onSuccess: (created) => {
      setFormError(null);
      setRepoName("");
      setLocalPath("");
      setSelectedId(created.repository_id);
      void qc.invalidateQueries({ queryKey: ["repositories"] });
    },
    onError: (err) => setFormError(err instanceof Error ? err.message : "Failed to register repository."),
  });

  const analyzeM = useMutation({
    mutationFn: async () => {
      if (!selectedRepo || !refsQ.data) throw new Error("Select a repository first.");
      const isLocal = selectedRepo.mode === "AUTHORIZED_LOCAL_REPO";
      const baseRef = refsQ.data.revisions.B ?? (isLocal ? "main" : "base");
      const branchX = refsQ.data.revisions.X ?? "branch_x";
      const branchY = refsQ.data.revisions.Y ?? "branch_y";
      return api.startAnalysis(selectedRepo.repository_id, {
        base_ref: baseRef,
        branch_x_ref: branchX,
        branch_y_ref: branchY,
      });
    },
    onSuccess: (launched) => {
      setActionMsg(`CP2 Analysis started (${launched.analysis_id}). Polling job ${launched.job_id}...`);
      const timer = window.setInterval(async () => {
        try {
          const j = await api.job(launched.job_id);
          if (j.status === "COMPLETED") {
            window.clearInterval(timer);
            void qc.invalidateQueries({ queryKey: ["analyses"] });
            navigate(`/intelligence?analysis_id=${encodeURIComponent(launched.analysis_id)}`);
          } else if (j.status === "FAILED" || j.status === "CANCELLED" || j.status === "TIMED_OUT") {
            window.clearInterval(timer);
            setFormError(j.error_message || `Analysis ended with status ${j.status}`);
          }
        } catch {
          window.clearInterval(timer);
        }
      }, 450);
    },
    onError: (err) => setFormError(err instanceof Error ? err.message : "Analysis launch failed."),
  });

  if (reposQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (reposQ.error || !reposQ.data) {
    return (
      <ErrorState
        message={reposQ.error instanceof Error ? reposQ.error.message : "Failed to load repositories."}
        onRetry={() => void reposQ.refetch()}
      />
    );
  }

  const columns: Column<RepositorySummary>[] = [
    {
      key: "name",
      header: "Repository / Task",
      sortValue: (r) => r.name,
      render: (r) => (
        <div className="min-w-0">
          <div className="font-medium text-[var(--text-primary)]">{r.name}</div>
          <div className="text-[11px] font-mono-code text-[var(--text-muted)]">{r.repository_id}</div>
        </div>
      ),
    },
    {
      key: "mode",
      header: "Mode",
      sortValue: (r) => r.mode,
      render: (r) => (
        <EvidenceBadge
          status={r.mode}
          tone={r.mode === "CONTROLLED_BENCHMARK" ? "info" : "muted"}
        />
      ),
    },
    {
      key: "live",
      header: "Capabilities",
      render: (r) => (
        <div className="flex flex-wrap gap-1">
          <EvidenceBadge status="CP2_STATIC" tone={r.analysis_supported ? "pass" : "warn"} />
          <EvidenceBadge
            status={r.live_repair_supported ? "REPAIR_ELIGIBLE" : "READ_ONLY"}
            tone={r.live_repair_supported ? "pass" : "muted"}
          />
        </div>
      ),
    },
  ];

  const handleRegister = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    registerM.mutate();
  };

  const revs = refsQ.data?.revisions ?? {};

  return (
    <div className="space-y-6">
      <PageHeader
        title="Repositories"
        subtitle="Select a benchmark task or allowlisted local checkout to compare B, X, Y, and XY branches and start an analysis."
      />

      {formError && <ErrorState message={formError} />}
      {actionMsg && (
        <div className="surface-card p-3 text-xs font-mono-code text-[var(--accent-primary)] border-[var(--accent-primary)]/40">
          {actionMsg}
        </div>
      )}

      <FilterToolbar>
        <div className="relative flex-1 min-w-[220px]">
          <Search className="h-3.5 w-3.5 text-[var(--text-muted)] absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter repositories by ID, task title, or mode..."
            className="w-full pl-8 pr-3 py-1.5 rounded-md text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)] text-[var(--text-primary)]"
          />
        </div>
        <span className="text-xs font-mono-code text-[var(--text-muted)]">{repos.length} repositories</span>
      </FilterToolbar>

      <MotionPanel>
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          <div className="xl:col-span-7 space-y-4">
            <DataTable
              rows={repos}
              columns={columns}
              rowKey={(r) => r.repository_id}
              selectedKey={activeRepoId}
              onRowClick={(r) => setSelectedId(r.repository_id)}
              maxHeight="620px"
            />

            <form onSubmit={handleRegister} className="surface-card p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sm font-display font-semibold text-[var(--text-primary)]">
                  <Plus className="h-4 w-4 text-[var(--accent-primary)]" />
                  Register Authorized Local Git Repository
                </div>
                <span className="inline-flex items-center gap-1 text-[11px] font-mono-code text-[var(--text-muted)]">
                  <Lock className="h-3 w-3" /> Read-Only CP2 Only
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <input
                  type="text"
                  required
                  placeholder="Display Name (e.g. Sample Service)"
                  value={repoName}
                  onChange={(e) => setRepoName(e.target.value)}
                  className="px-3 py-2 rounded-md text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)] text-[var(--text-primary)]"
                />
                <input
                  type="text"
                  required
                  placeholder="Workspace-relative or allowlisted path"
                  value={localPath}
                  onChange={(e) => setLocalPath(e.target.value)}
                  className="sm:col-span-2 px-3 py-2 rounded-md text-xs font-mono-code bg-[var(--bg-inset)] border border-[var(--border-strong)] text-[var(--text-primary)]"
                />
              </div>
              <button
                type="submit"
                disabled={registerM.isPending}
                className="px-3.5 py-1.5 rounded-md text-xs font-semibold bg-[var(--bg-elevated)] border border-[var(--border-strong)] text-[var(--text-primary)] hover:border-[var(--accent-primary)] cursor-pointer disabled:opacity-50"
              >
                {registerM.isPending ? "Validating..." : "Register Local Repository"}
              </button>
            </form>
          </div>

          {/* Sticky Branch Convergence & Revision Inspector */}
          <div className="xl:col-span-5 surface-card p-5 space-y-4 xl:sticky xl:top-20">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-display text-sm font-semibold text-[var(--text-primary)] flex items-center gap-2">
                <GitBranch className="h-4 w-4 text-[var(--accent-primary)]" />
                Revision Inspector
              </h2>
              {selectedRepo && (
                <EvidenceBadge
                  status={selectedRepo.live_repair_supported ? "REPAIR_SUPPORTED" : "STATIC_ONLY"}
                  tone={selectedRepo.live_repair_supported ? "pass" : "warn"}
                />
              )}
            </div>

            {selectedRepo && (
              <>
                <div>
                  <div className="text-sm font-semibold text-[var(--text-primary)]">{selectedRepo.name}</div>
                  <div className="text-[11px] font-mono-code text-[var(--text-muted)] mt-0.5 break-all">
                    {selectedRepo.display_path}
                  </div>
                </div>

                {selectedRepo.unsupported_reason && (
                  <div className="p-2.5 rounded-lg text-xs flex items-start gap-2 bg-[var(--status-warn-bg)] text-[var(--status-warn)] border border-[var(--status-warn)]/35">
                    <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
                    <span>{selectedRepo.unsupported_reason}</span>
                  </div>
                )}

                {refsQ.isLoading ? (
                  <LoadingSkeleton rows={3} />
                ) : refsQ.data ? (
                  <div className="space-y-4 text-xs">
                    {/* Visual Branch Convergence Strip */}
                    <div className="rounded-xl p-3.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-2.5">
                      <div className="text-xs font-medium text-[var(--text-muted)]">
                        Revision Topology (B → X / Y → XY)
                      </div>
                      <div className="grid grid-cols-2 gap-2">
                        <div className="p-2.5 rounded-lg bg-[var(--bg-surface)] border border-[var(--border-subtle)]">
                          <div className="text-[11px] font-medium text-[var(--text-muted)]">Base (B)</div>
                          <div className="font-mono-code text-xs text-[var(--text-primary)]">
                            {revs.B?.slice(0, 10) ?? "—"}
                          </div>
                        </div>
                        <div className="p-2.5 rounded-lg bg-[var(--muted-lavender)]/45 border border-[var(--border-strong)]">
                          <div className="text-[11px] font-medium text-[var(--lavender-strong)]">Combined (XY)</div>
                          <div className="font-mono-code text-xs text-[var(--text-primary)]">
                            {revs.XY?.slice(0, 10) ?? "—"}
                          </div>
                        </div>
                        <div className="p-2.5 rounded-lg bg-[var(--branch-x-bg)] border border-[var(--soft-sage)]">
                          <div className="text-[11px] font-medium text-[var(--branch-x)]">Branch X</div>
                          <div className="font-mono-code text-xs text-[var(--text-primary)]">
                            {revs.X?.slice(0, 10) ?? "—"}
                          </div>
                        </div>
                        <div className="p-2.5 rounded-lg bg-[var(--branch-y-bg)] border border-[var(--terracotta)]/55">
                          <div className="text-[11px] font-medium text-[var(--terracotta-strong)]">Branch Y</div>
                          <div className="font-mono-code text-xs text-[var(--text-primary)]">
                            {revs.Y?.slice(0, 10) ?? "—"}
                          </div>
                        </div>
                      </div>
                    </div>

                    <div>
                      <div className="text-xs font-medium text-[var(--text-muted)] mb-1.5">
                        Changed Files Across Branches
                      </div>
                      {refsQ.data.changed_files_summary.length ? (
                        <ul className="space-y-1.5 font-mono-code text-[11px]">
                          {refsQ.data.changed_files_summary.map((cf) => (
                            <li
                              key={cf.path}
                              className="flex items-center justify-between gap-2 bg-[var(--bg-inset)] border border-[var(--border-subtle)] px-2.5 py-1.5 rounded-lg"
                            >
                              <span className="truncate text-[var(--text-primary)]">{cf.path}</span>
                              <span className="flex items-center gap-1 shrink-0">
                                {cf.in_x && (
                                  <span className="px-1.5 py-0.5 rounded bg-[var(--branch-x-bg)] text-[var(--branch-x)] font-bold">
                                    X
                                  </span>
                                )}
                                {cf.in_y && (
                                  <span className="px-1.5 py-0.5 rounded bg-[var(--branch-y-bg)] text-[var(--branch-y)] font-bold">
                                    Y
                                  </span>
                                )}
                              </span>
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-[var(--text-muted)]">Inspect via static analysis run.</p>
                      )}
                    </div>
                  </div>
                ) : null}

                <button
                  type="button"
                  disabled={!selectedRepo.analysis_supported || analyzeM.isPending}
                  onClick={() => analyzeM.mutate()}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-xs font-medium text-[var(--bg-surface)] bg-[var(--accent-primary)] hover:bg-[var(--accent-primary-hover)] transition-colors duration-150 disabled:opacity-40 cursor-pointer"
                >
                  <Play className="h-3.5 w-3.5" />
                  {analyzeM.isPending ? "Running ChangeIntelligenceEngine..." : "Run CP2 Change Intelligence"}
                </button>
              </>
            )}
          </div>
        </div>
      </MotionPanel>
    </div>
  );
}
