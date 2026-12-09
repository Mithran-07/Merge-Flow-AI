import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { api } from "../../api/client";
import { DataTable, type Column } from "../../components/DataTable";
import { EvidenceBadge } from "../../components/EvidenceBadge";
import { ErrorState, LoadingSkeleton, MotionPanel, PageHeader } from "../../components/Primitives";
import { ProvenanceLabel } from "../../components/ProvenanceLabel";
import { FilterToolbar, VerificationCondition } from "../../components/Utilities";
import type { VerificationResult } from "../../types/api";

export function VerificationPage() {
  const qc = useQueryClient();
  const listQ = useQuery({ queryKey: ["verification-results"], queryFn: () => api.verificationResults() });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [splitFilter, setSplitFilter] = useState("");
  const [verdictFilter, setVerdictFilter] = useState("");
  const [noteInput, setNoteInput] = useState("");
  const [savedBanner, setSavedBanner] = useState<string | null>(null);

  const items = (listQ.data ?? []).filter((v) => {
    if (splitFilter && (v.dataset_split ?? "") !== splitFilter) return false;
    if (verdictFilter === "VERIFIED" && !v.verified_for_scope) return false;
    if (verdictFilter === "NOT_VERIFIED" && v.verified_for_scope) return false;
    return true;
  });

  const active = items.find((v) => v.verification_id === selectedId) ?? items[0] ?? null;

  const reviewM = useMutation({
    mutationFn: ({ id, reviewed, note }: { id: string; reviewed: boolean; note: string }) =>
      api.reviewVerification(id, reviewed, note),
    onSuccess: () => {
      setSavedBanner("Human review marker saved locally to Studio SQLite.");
      void qc.invalidateQueries({ queryKey: ["verification-results"] });
    },
  });

  if (listQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (listQ.error) {
    return (
      <ErrorState
        message={listQ.error instanceof Error ? listQ.error.message : "Failed to load verification results."}
        onRetry={() => void listQ.refetch()}
      />
    );
  }

  const columns: Column<VerificationResult>[] = [
    {
      key: "scenario",
      header: "Task, Split & Provenance",
      sortValue: (v) => v.scenario_id,
      render: (v) => (
        <div className="min-w-0 max-w-[260px] space-y-1">
          <div className="flex items-center gap-2">
            <span className="font-mono-code font-semibold text-xs text-[var(--text-primary)]">{v.scenario_id}</span>
            <span className="font-mono-code text-[10px] px-1.5 py-0.5 rounded bg-[var(--bg-inset)] text-[var(--text-muted)]">
              {v.dataset_split ?? "control"}
            </span>
          </div>
          <div className="text-[11px] font-mono-code text-[var(--text-muted)] truncate" title={v.run_id}>
            {v.run_id}
          </div>
          <ProvenanceLabel provenance={v.provenance} compact />
        </div>
      ),
    },
    {
      key: "verdict",
      header: "Verdict & Review",
      align: "right",
      sortValue: (v) => v.final_outcome,
      render: (v) => (
        <div className="flex flex-col items-end gap-1">
          <EvidenceBadge status={v.final_outcome} />
          <EvidenceBadge
            status={v.human_review?.reviewed ? "REVIEWED" : "UNREVIEWED"}
            tone={v.human_review?.reviewed ? "pass" : "muted"}
          />
        </div>
      ),
    },
  ];

  const handleReviewSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!active) return;
    setSavedBanner(null);
    reviewM.mutate({ id: active.verification_id, reviewed: true, note: noteInput });
  };

  const acc = active?.structured_acceptance as Record<string, unknown> | null;
  const checks = (acc?.conditions as Record<string, boolean | null> | undefined) ?? null;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Verification"
        subtitle="Inspect four-revision acceptance checks, host SQLite broker measurements, and mandatory human review sign-off."
      />

      <FilterToolbar>
        <select
          aria-label="Filter verification split"
          value={splitFilter}
          onChange={(e) => setSplitFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)]"
        >
          <option value="">All Splits</option>
          <option value="development">development</option>
          <option value="held_out">held_out</option>
        </select>
        <select
          aria-label="Filter verification verdict"
          value={verdictFilter}
          onChange={(e) => setVerdictFilter(e.target.value)}
          className="px-2.5 py-1.5 rounded text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)]"
        >
          <option value="">All Verdicts</option>
          <option value="VERIFIED">Verified for Scope</option>
          <option value="NOT_VERIFIED">Not Verified</option>
        </select>
        <span className="text-xs font-mono-code text-[var(--text-muted)] ml-auto">{items.length} verification records</span>
      </FilterToolbar>

      <MotionPanel>
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          <div className="xl:col-span-7">
            <DataTable
              rows={items}
              columns={columns}
              rowKey={(v) => v.verification_id}
              selectedKey={active?.verification_id}
              onRowClick={(v) => {
                setSelectedId(v.verification_id);
                setNoteInput(v.human_review?.reviewer_note ?? "");
                setSavedBanner(null);
              }}
              compact
              maxHeight="680px"
            />
          </div>

          <div className="xl:col-span-5 space-y-4">
            {active && (
              <>
                <div className="surface-card p-5 space-y-4">
                  <div className="space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono-code font-semibold text-xs text-[var(--text-primary)] break-all">
                        {active.verification_id}
                      </span>
                      <EvidenceBadge status={active.final_outcome} />
                    </div>
                    <div>
                      <ProvenanceLabel provenance={active.provenance} compact />
                    </div>
                    <div className="grid grid-cols-2 gap-2.5 text-xs font-mono-code pt-1">
                      <div className="p-2.5 rounded-lg bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
                        <span className="text-[var(--text-muted)] block text-[11px]">Dev Query Cost</span>
                        <span className="text-[var(--text-primary)] font-semibold">{active.measured_dev_cost ?? "—"}</span>
                      </div>
                      <div className="p-2.5 rounded-lg bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
                        <span className="text-[var(--text-muted)] block text-[11px]">Final Query Cost</span>
                        <span className="text-[var(--text-primary)] font-semibold">{active.measured_final_cost ?? "—"}</span>
                      </div>
                    </div>
                  </div>

                  <div className="p-2.5 rounded-lg bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[11px] text-[var(--text-secondary)] flex items-start gap-2">
                    <ShieldCheck className="h-4 w-4 shrink-0 mt-0.5 text-[var(--accent-primary)]" />
                    <span>
                      <strong>VERIFIED_FOR_SCOPE</strong> indicates satisfaction of executed suite gates only, not general proof of correctness. Human review remains mandatory.
                    </span>
                  </div>

                  <div className="pt-2 border-t border-[var(--border-subtle)]">
                    <div className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-2">
                      Verification Condition Matrix
                    </div>
                    {checks ? (
                      Object.entries(checks).map(([k, val]) => (
                        <VerificationCondition key={k} label={k} passed={typeof val === "boolean" ? val : null} />
                      ))
                    ) : (
                      <>
                        <VerificationCondition
                          label="Scoped Verification Outcome"
                          passed={active.verified_for_scope}
                          detail={active.final_outcome}
                        />
                        <VerificationCondition
                          label="Cryptographic Receipt Attached"
                          passed={active.receipt_id ? true : null}
                          detail={active.receipt_id ?? "No final candidate receipt"}
                        />
                      </>
                    )}
                  </div>
                </div>

                <form onSubmit={handleReviewSubmit} className="surface-card p-5 space-y-3">
                  <div className="flex items-center justify-between">
                    <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
                      Local Human Review Sign-off
                    </h2>
                    <EvidenceBadge
                      status={active.human_review?.reviewed ? "REVIEWED" : "PENDING"}
                      tone={active.human_review?.reviewed ? "pass" : "warn"}
                    />
                  </div>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Saves local Studio review status in SQLite (no automated Git merge or push).
                  </p>
                  {savedBanner && (
                    <div className="text-xs p-2.5 rounded-lg bg-[var(--status-pass-bg)] text-[var(--status-pass)]">
                      {savedBanner}
                    </div>
                  )}
                  <textarea
                    rows={3}
                    placeholder="Enter reviewer verification notes..."
                    value={noteInput}
                    onChange={(e) => setNoteInput(e.target.value)}
                    className="w-full p-2.5 rounded-lg text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)] text-[var(--text-primary)]"
                  />
                  {active.human_review?.reviewer_note && (
                    <div className="text-xs text-[var(--text-muted)]">
                      Persisted note: {active.human_review.reviewer_note}
                    </div>
                  )}
                  <button
                    type="submit"
                    disabled={reviewM.isPending}
                    className="px-4 py-2 rounded-lg text-xs font-medium text-[var(--bg-surface)] bg-[var(--accent-primary)] hover:bg-[var(--accent-primary-hover)] transition-colors duration-150 cursor-pointer disabled:opacity-50"
                  >
                    {reviewM.isPending ? "Saving..." : "Save Human Review Marker"}
                  </button>
                </form>
              </>
            )}
          </div>
        </div>
      </MotionPanel>
    </div>
  );
}
