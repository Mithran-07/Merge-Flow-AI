import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { RunEvent } from "../types/api";
import type { StreamStatus } from "../hooks/useEventStream";
import { EvidenceBadge } from "./EvidenceBadge";

function inferLogicalRole(eventType: string): { label: string; color: string; bg: string } {
  const t = eventType.toUpperCase();
  if (
    t.includes("CONTEXT") ||
    t.includes("HYPOTHESIS") ||
    t.includes("PROBE") ||
    t.includes("INVESTIGAT") ||
    t.includes("TOOL")
  ) {
    return { label: "Investigator", color: "var(--accent-primary)", bg: "var(--accent-primary-dim)" };
  }
  if (
    t.includes("CANDIDATE") ||
    t.includes("REPAIR") ||
    t.includes("PATCH") ||
    t.includes("MODEL") ||
    t.includes("PLAN")
  ) {
    return { label: "Joint Reconciler", color: "var(--terracotta-strong)", bg: "var(--branch-y-bg)" };
  }
  if (t.includes("EVAL") || t.includes("VERIF") || t.includes("RECEIPT")) {
    return { label: "TrustedEvaluator", color: "var(--status-pass)", bg: "var(--status-pass-bg)" };
  }
  return { label: "Controller", color: "var(--status-muted)", bg: "var(--status-muted-bg)" };
}

export function EventTimeline({
  events,
  streamStatus,
  filter = "all",
}: {
  events: RunEvent[];
  streamStatus: StreamStatus;
  filter?: string;
}) {
  const [expanded, setExpanded] = useState<Record<number, boolean>>({});
  const filtered =
    filter === "all"
      ? events
      : events.filter((e) => e.event_type.toLowerCase().includes(filter.toLowerCase()));

  return (
    <div className="surface-card overflow-hidden">
      <div className="px-4 py-2.5 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-semibold text-[var(--text-primary)]">
          Event Timeline ({filtered.length})
        </span>
        <EvidenceBadge
          status={`STREAM_${streamStatus.toUpperCase()}`}
          tone={
            streamStatus === "live"
              ? "pass"
              : streamStatus === "connecting" || streamStatus === "reconnecting"
                ? "info"
                : streamStatus === "error"
                  ? "fail"
                  : "muted"
          }
        />
      </div>
      <div className="divide-y divide-[var(--border-subtle)] max-h-[460px] overflow-y-auto">
        {!filtered.length ? (
          <div className="p-6 text-xs text-[var(--text-secondary)] text-center">
            No execution events recorded yet.
          </div>
        ) : (
          filtered.map((evt) => {
            const role = inferLogicalRole(evt.event_type);
            const hasPayload = Object.keys(evt.payload ?? {}).length > 0;
            const isOpen = Boolean(expanded[evt.sequence_number]);
            return (
              <div
                key={`${evt.sequence_number}-${evt.event_id}`}
                className="px-4 py-2.5 text-xs hover:bg-[var(--bg-elevated)]/45 transition-colors duration-150"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <span className="font-mono-code text-[11px] text-[var(--text-muted)] tabular-nums w-7">
                      #{evt.sequence_number}
                    </span>
                    <span
                      className="inline-flex items-center rounded px-1.5 py-0.5 text-[10px] font-medium"
                      style={{ color: role.color, backgroundColor: role.bg }}
                    >
                      {role.label}
                    </span>
                    <EvidenceBadge status={evt.event_type} />
                    <span className="font-mono-code text-[11px] text-[var(--text-secondary)]">
                      {evt.state}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono-code text-[10px] text-[var(--text-muted)] tabular-nums">
                      {evt.timestamp_utc}
                    </span>
                    {hasPayload && (
                      <button
                        type="button"
                        onClick={() =>
                          setExpanded((prev) => ({
                            ...prev,
                            [evt.sequence_number]: !prev[evt.sequence_number],
                          }))
                        }
                        aria-label={`Toggle payload for event ${evt.sequence_number}`}
                        className="p-0.5 rounded text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                      >
                        {isOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                      </button>
                    )}
                  </div>
                </div>
                {hasPayload && isOpen && (
                  <pre className="mt-2 p-2.5 rounded-lg bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[11px] font-mono-code text-[var(--text-secondary)] overflow-x-auto">
                    {JSON.stringify(evt.payload, null, 2)}
                  </pre>
                )}
                {hasPayload && !isOpen && (
                  <div className="mt-1 pl-9 text-[11px] font-mono-code text-[var(--text-muted)] truncate">
                    {JSON.stringify(evt.payload)}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
