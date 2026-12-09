import { AlertTriangle, CheckCircle2, Clock, Info, XCircle } from "lucide-react";

type BadgeTone = "pass" | "fail" | "warn" | "info" | "muted";

function resolveTone(status: string): BadgeTone {
  const s = status.toUpperCase();
  if (
    s.includes("VERIFIED") ||
    (s.includes("VALID") && !s.includes("INVALID")) ||
    s === "COMPLETED" ||
    s === "PASSED" ||
    s === "PASS" ||
    s === "READY" ||
    s === "SUPPORTED" ||
    s.includes("IMPROVEMENT_SUPPORTED")
  ) {
    return "pass";
  }
  if (
    s.includes("FAIL") ||
    s.includes("INVALID") ||
    s.includes("TAMPER") ||
    s.includes("REJECT") ||
    s.includes("ERROR") ||
    s.includes("EXHAUSTED") ||
    s === "BLOCKED" ||
    s === "UNAVAILABLE" ||
    s === "TIMED_OUT" ||
    s === "UNSUPPORTED"
  ) {
    return "fail";
  }
  if (
    s.includes("NO_DEMONSTRATED") ||
    s.includes("WARN") ||
    s.includes("NO_FEASIBLE") ||
    s.includes("CANCEL") ||
    s.includes("INTERRUPT") ||
    s === "CANCELLING"
  ) {
    return "warn";
  }
  if (s === "RUNNING" || s === "STARTING" || s === "IN_PROGRESS" || s === "ACTIVE") {
    return "info";
  }
  return "muted";
}

const TONE_STYLES: Record<BadgeTone, { color: string; bg: string }> = {
  pass: { color: "var(--status-pass)", bg: "var(--status-pass-bg)" },
  fail: { color: "var(--status-fail)", bg: "var(--status-fail-bg)" },
  warn: { color: "var(--status-warn)", bg: "var(--status-warn-bg)" },
  info: { color: "var(--status-info)", bg: "var(--status-info-bg)" },
  muted: { color: "var(--status-muted)", bg: "var(--status-muted-bg)" },
};

function ToneIcon({ tone }: { tone: BadgeTone }) {
  const cls = "h-3 w-3 shrink-0";
  if (tone === "pass") return <CheckCircle2 className={cls} aria-hidden="true" />;
  if (tone === "fail") return <XCircle className={cls} aria-hidden="true" />;
  if (tone === "warn") return <AlertTriangle className={cls} aria-hidden="true" />;
  if (tone === "info") return <Clock className={cls} aria-hidden="true" />;
  return <Info className={cls} aria-hidden="true" />;
}

export function EvidenceBadge({ status, tone }: { status: string; tone?: BadgeTone }) {
  const resolved = tone ?? resolveTone(status);
  const style = TONE_STYLES[resolved];
  return (
    <span
      title={status}
      className="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium font-mono-code tracking-tight whitespace-nowrap shrink-0"
      style={{
        color: style.color,
        backgroundColor: style.bg,
        border: "1px solid var(--border-subtle)",
      }}
    >
      <ToneIcon tone={resolved} />
      {status}
    </span>
  );
}

export function StatusIndicator({ label, ok }: { label: string; ok: boolean }) {
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap border"
      style={{
        color: ok ? "var(--status-pass)" : "var(--status-fail)",
        backgroundColor: ok ? "var(--status-pass-bg)" : "var(--status-fail-bg)",
        borderColor: "var(--border-subtle)",
      }}
    >
      <span
        className="h-1.5 w-1.5 rounded-full shrink-0"
        style={{ backgroundColor: ok ? "var(--status-pass)" : "var(--status-fail)" }}
      />
      {label}
    </span>
  );
}
