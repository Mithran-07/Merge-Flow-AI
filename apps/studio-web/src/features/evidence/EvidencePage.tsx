import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCheck, FileKey2, Search } from "lucide-react";
import { api } from "../../api/client";
import { DataTable, type Column } from "../../components/DataTable";
import { EvidenceBadge } from "../../components/EvidenceBadge";
import { ErrorState, LoadingSkeleton, MotionPanel, PageHeader } from "../../components/Primitives";
import { ProvenanceLabel } from "../../components/ProvenanceLabel";
import { ArtifactDownload, FilterToolbar } from "../../components/Utilities";
import type { ArtifactRecord, ReceiptRecord, ReceiptVerification } from "../../types/api";

export function EvidencePage() {
  const qc = useQueryClient();
  const [queryText, setQueryText] = useState("");
  const [selectedArtId, setSelectedArtId] = useState<string | null>(null);
  const [verifyRes, setVerifyRes] = useState<ReceiptVerification | null>(null);

  const receiptsQ = useQuery({ queryKey: ["receipts"], queryFn: () => api.receipts() });
  const artifactsQ = useQuery({
    queryKey: ["artifacts", queryText],
    queryFn: () => api.artifacts({ query: queryText.trim() || undefined, limit: 100 }),
  });

  const artDetailQ = useQuery({
    queryKey: ["artifact-detail", selectedArtId],
    queryFn: () => api.artifact(selectedArtId!),
    enabled: Boolean(selectedArtId),
  });

  const verifyM = useMutation({
    mutationFn: (receiptId: string) => api.verifyReceipt(receiptId),
    onSuccess: (res) => {
      setVerifyRes(res);
      void qc.invalidateQueries({ queryKey: ["receipts"] });
    },
  });

  const receiptCols: Column<ReceiptRecord>[] = [
    {
      key: "id",
      header: "Receipt ID",
      sortValue: (r) => r.receipt_id,
      render: (r) => (
        <div className="min-w-0">
          <div className="font-mono-code text-xs font-semibold text-[var(--text-primary)]">{r.receipt_id}</div>
          <div className="text-[11px] font-mono-code text-[var(--text-muted)]">
            {r.scenario_id} · digest {r.receipt_digest.slice(0, 12)}…
          </div>
        </div>
      ),
    },
    {
      key: "provenance",
      header: "Provenance",
      render: (r) => <ProvenanceLabel provenance={r.provenance} compact />,
    },
    {
      key: "verdict",
      header: "Scope Verdict",
      render: (r) => <EvidenceBadge status={r.final_verdict} />,
    },
    {
      key: "action",
      header: "Integrity",
      align: "right",
      render: (r) => (
        <button
          type="button"
          onClick={() => verifyM.mutate(r.receipt_id)}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-semibold bg-[var(--bg-elevated)] border border-[var(--border-strong)] hover:border-[var(--accent-primary)] text-[var(--text-primary)] cursor-pointer"
        >
          <CheckCheck className="h-3.5 w-3.5 text-[var(--accent-primary)]" />
          Verify Receipt
        </button>
      ),
    },
  ];

  const artCols: Column<ArtifactRecord>[] = [
    {
      key: "title",
      header: "Artifact",
      sortValue: (a) => a.title,
      render: (a) => (
        <div className="min-w-0 max-w-[190px]">
          <div className="text-xs font-medium text-[var(--text-primary)] truncate">{a.title}</div>
          <div className="text-[11px] font-mono-code text-[var(--text-muted)] truncate" title={a.rel_path}>
            {a.rel_path}
          </div>
        </div>
      ),
    },
    {
      key: "type",
      header: "Type",
      sortValue: (a) => a.artifact_type,
      render: (a) => <EvidenceBadge status={a.artifact_type} tone="info" />,
    },
    {
      key: "prov",
      header: "Provenance",
      render: (a) => <ProvenanceLabel provenance={a.provenance} compact />,
    },
    {
      key: "size",
      header: "Bytes",
      align: "right",
      sortValue: (a) => a.size_bytes,
      render: (a) => <span className="font-mono-code tabular-nums">{a.size_bytes.toLocaleString()}</span>,
    },
  ];

  if (receiptsQ.isLoading || artifactsQ.isLoading) return <LoadingSkeleton rows={6} />;
  if (receiptsQ.error || artifactsQ.error) {
    return <ErrorState message="Failed to load receipts or evidence catalog." />;
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Evidence"
        subtitle="Verify canonical SHA-256 verification receipts on disk and inspect sanitized checkpoint artifacts."
      />

      {verifyRes && (
        <section
          aria-label="Receipt Verification Result"
          className="rounded-xl p-4 border space-y-2 text-xs"
          style={{
            backgroundColor: verifyRes.valid ? "var(--status-pass-bg)" : "var(--status-fail-bg)",
            borderColor: verifyRes.valid ? "var(--status-pass)" : "var(--status-fail)",
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-mono-code font-semibold text-sm text-[var(--text-primary)] inline-flex items-center gap-2">
              <FileKey2 className="h-4 w-4 text-[var(--accent-primary)]" />
              {verifyRes.receipt_id}
            </span>
            <EvidenceBadge status={verifyRes.status} tone={verifyRes.valid ? "pass" : "fail"} />
          </div>
          <div className="font-mono-code text-[11px] text-[var(--text-secondary)]">
            expected: {verifyRes.expected_digest.slice(0, 24)}… · computed: {verifyRes.computed_digest.slice(0, 24)}…
          </div>
          <p className="text-[var(--text-secondary)]">{verifyRes.signature_disclaimer}</p>
        </section>
      )}

      <MotionPanel>
        <section className="space-y-3">
          <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
            Verification Receipts ({receiptsQ.data?.length ?? 0})
          </h2>
          <DataTable rows={receiptsQ.data ?? []} columns={receiptCols} rowKey={(r) => r.receipt_id} compact />
        </section>
      </MotionPanel>

      <MotionPanel delay={0.06}>
        <section className="space-y-3">
          <h2 className="font-display text-sm font-semibold text-[var(--text-primary)]">
            Sanitized Artifact Catalog ({artifactsQ.data?.total ?? 0})
          </h2>
          <FilterToolbar>
            <div className="relative flex-1 min-w-[220px]">
              <Search className="h-3.5 w-3.5 absolute left-2.5 top-2.5 text-[var(--text-muted)]" />
              <input
                type="search"
                placeholder="Search artifacts by path, scenario, or title..."
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                className="w-full pl-8 pr-3 py-1.5 rounded text-xs bg-[var(--bg-inset)] border border-[var(--border-strong)] text-[var(--text-primary)]"
              />
            </div>
          </FilterToolbar>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        <div className="xl:col-span-7 min-w-0">
          <DataTable
            rows={artifactsQ.data?.items ?? []}
            columns={artCols}
            rowKey={(a) => a.artifact_id}
            selectedKey={selectedArtId}
            onRowClick={(a) => setSelectedArtId(a.artifact_id)}
            compact
            maxHeight="540px"
          />
        </div>
            <div className="xl:col-span-5 surface-card p-4 space-y-3 xl:sticky xl:top-20">
              <h3 className="font-display text-sm font-semibold text-[var(--text-primary)]">
                Sanitized Artifact Preview
              </h3>
              {artDetailQ.data ? (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono-code text-xs text-[var(--accent-primary)] break-all">
                      {artDetailQ.data.artifact.rel_path}
                    </span>
                    <ArtifactDownload artifactId={artDetailQ.data.artifact.artifact_id} />
                  </div>
                  <pre className="p-3 rounded-lg bg-[var(--bg-canvas)] border border-[var(--border-subtle)] text-[11px] font-mono-code overflow-auto max-h-[420px] text-[var(--text-primary)]">
                    {artDetailQ.data.text_preview.slice(0, 6000)}
                  </pre>
                </>
              ) : (
                <p className="text-xs text-[var(--text-secondary)]">
                  Select any artifact from the catalog to preview its path-sanitized contents and download a safe copy.
                </p>
              )}
            </div>
          </div>
        </section>
      </MotionPanel>
    </div>
  );
}
