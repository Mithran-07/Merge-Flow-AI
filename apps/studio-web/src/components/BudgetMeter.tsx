function MeterRow({ label, used, limit }: { label: string; used: number; limit: number }) {
  const safeLimit = Math.max(limit, 1);
  const pct = Math.min(100, Math.round((used / safeLimit) * 100));
  const tone = pct >= 95 ? "var(--status-fail)" : pct >= 75 ? "var(--status-warn)" : "var(--accent-primary)";
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs">
        <span className="text-[var(--text-secondary)]">{label}</span>
        <span className="font-mono-code tabular-nums text-[var(--text-primary)]">
          {used} / {limit}
        </span>
      </div>
      <div className="h-2 rounded-full bg-[var(--bg-inset)] overflow-hidden border border-[var(--border-subtle)]">
        <div className="h-full transition-all" style={{ width: `${pct}%`, backgroundColor: tone }} />
      </div>
    </div>
  );
}

export function BudgetMeter({
  modelCalls = 0,
  maxModelCalls = 6,
  candidates = 0,
  maxCandidates = 2,
  chargedUnits = 0,
  maxUnits = 8,
  toolCalls = 0,
  maxToolCalls = 16,
  elapsedSeconds = 0,
  maxWallClockSeconds = 240,
}: {
  modelCalls?: number;
  maxModelCalls?: number;
  candidates?: number;
  maxCandidates?: number;
  chargedUnits?: number;
  maxUnits?: number;
  toolCalls?: number;
  maxToolCalls?: number;
  elapsedSeconds?: number;
  maxWallClockSeconds?: number;
}) {
  return (
    <div className="surface-card p-4 space-y-3">
      <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
        Bounded Resource Budget
      </h3>
      <MeterRow label="Model Calls" used={modelCalls} limit={maxModelCalls} />
      <MeterRow label="Candidate Proposals" used={candidates} limit={maxCandidates} />
      <MeterRow label="Charged Eval Units" used={chargedUnits} limit={maxUnits} />
      <MeterRow label="Tool Calls" used={toolCalls} limit={maxToolCalls} />
      <MeterRow
        label="Wall-Clock Seconds"
        used={Math.round(elapsedSeconds)}
        limit={Math.round(maxWallClockSeconds)}
      />
    </div>
  );
}
