import type { ReactNode } from "react";
import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";

export function PageHeader({
  title,
  subtitle,
  actions,
  badge,
}: {
  title: string;
  subtitle: string;
  actions?: ReactNode;
  badge?: ReactNode;
  eyebrow?: string;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4 pb-5 border-b border-[var(--border-subtle)] mb-6">
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl sm:text-[26px] font-semibold tracking-tight text-[var(--text-primary)]">
            {title}
          </h1>
          {badge}
        </div>
        <p className="text-sm text-[var(--text-secondary)] max-w-2xl leading-relaxed">{subtitle}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function MetricCard({
  label,
  value,
  sublabel,
  accent,
}: {
  label: string;
  value: string | number;
  sublabel?: string;
  accent?: "pass" | "warn" | "fail" | "info" | "branch-x" | "branch-y";
}) {
  const valueColor =
    accent === "pass"
      ? "var(--status-pass)"
      : accent === "warn"
        ? "var(--status-warn)"
        : accent === "fail"
          ? "var(--status-fail)"
          : accent === "branch-y"
            ? "var(--terracotta-strong)"
            : "var(--text-primary)";

  return (
    <div className="surface-card p-5 flex flex-col justify-between gap-2">
      <span className="text-xs font-medium text-[var(--text-muted)]">{label}</span>
      <div className="text-2xl font-semibold tracking-tight tabular-nums" style={{ color: valueColor }}>
        {value}
      </div>
      {sublabel && <span className="text-xs text-[var(--text-secondary)] leading-snug">{sublabel}</span>}
    </div>
  );
}

export function MotionPanel({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
}) {
  return <div className={`wm-panel-enter ${className}`}>{children}</div>;
}

export function LoadingSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-12 rounded-xl bg-[var(--bg-elevated)] animate-pulse border border-[var(--border-subtle)]"
        />
      ))}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="surface-card p-8 text-center flex flex-col items-center justify-center gap-2">
      <Inbox className="h-7 w-7 text-[var(--text-muted)]" aria-hidden="true" />
      <h2 className="text-base font-semibold text-[var(--text-primary)]">{title}</h2>
      <p className="text-sm text-[var(--text-secondary)] max-w-md">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      className="rounded-xl border p-5 flex items-start justify-between gap-4"
      style={{
        backgroundColor: "var(--status-fail-bg)",
        borderColor: "var(--border-strong)",
      }}
      role="alert"
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="h-5 w-5 shrink-0 mt-0.5" style={{ color: "var(--status-fail)" }} />
        <div>
          <h3 className="text-sm font-semibold" style={{ color: "var(--status-fail)" }}>
            Unable to load workspace data
          </h3>
          <p className="text-xs text-[var(--text-secondary)] mt-1">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--bg-surface)] border border-[var(--border-strong)] hover:bg-[var(--bg-elevated)] inline-flex items-center gap-1.5 cursor-pointer"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Retry
        </button>
      )}
    </div>
  );
}
