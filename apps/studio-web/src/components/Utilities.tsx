import { CheckCircle2, Download, MinusCircle, XCircle } from "lucide-react";
import type { ReactNode } from "react";
import { api } from "../api/client";

export function FilterToolbar({ children }: { children: ReactNode }) {
  return (
    <div className="surface-card p-3 mb-4 flex flex-wrap items-center gap-3">{children}</div>
  );
}

export function VerificationCondition({
  label,
  passed,
  detail,
}: {
  label: string;
  passed: boolean | null;
  detail?: string;
}) {
  return (
    <div className="flex items-start justify-between gap-3 py-2 border-b border-[var(--border-subtle)] last:border-b-0 text-xs">
      <div className="flex items-center gap-2 min-w-0">
        {passed === true ? (
          <CheckCircle2 className="h-4 w-4 shrink-0" style={{ color: "var(--status-pass)" }} />
        ) : passed === false ? (
          <XCircle className="h-4 w-4 shrink-0" style={{ color: "var(--status-fail)" }} />
        ) : (
          <MinusCircle className="h-4 w-4 shrink-0 text-[var(--text-muted)]" />
        )}
        <span className="font-medium text-[var(--text-primary)]">{label}</span>
      </div>
      <span className="font-mono-code text-[11px] text-[var(--text-secondary)] text-right">
        {detail ?? (passed === true ? "PASS" : passed === false ? "FAIL" : "MISSING / N/A")}
      </span>
    </div>
  );
}

export function ArtifactDownload({
  artifactId,
  label = "Download Sanitized Copy",
}: {
  artifactId: string;
  label?: string;
}) {
  return (
    <a
      href={api.artifactDownloadUrl(artifactId)}
      download
      className="inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium bg-[var(--bg-elevated)] text-[var(--text-primary)] border border-[var(--border-strong)] hover:border-[var(--accent-primary)] no-underline"
    >
      <Download className="h-3.5 w-3.5" />
      {label}
    </a>
  );
}
