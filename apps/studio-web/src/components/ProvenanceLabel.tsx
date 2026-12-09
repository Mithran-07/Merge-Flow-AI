import { Activity, Cpu, Database, FlaskConical, History, Terminal } from "lucide-react";
import type { Provenance } from "../types/api";

const PROVENANCE_CONFIG: Record<
  Provenance,
  { label: string; short: string; color: string; bg: string; desc: string; icon: typeof History }
> = {
  HISTORICAL_LIVE_MODEL_RUN: {
    label: "Historical Live-Model Run",
    short: "Historical Live",
    color: "var(--status-info)",
    bg: "var(--status-info-bg)",
    desc: "Imported immutable CP3–CP5 Ollama run artifact on disk.",
    icon: History,
  },
  NEW_LIVE_MODEL_RUN: {
    label: "New Live-Model Run",
    short: "New Live Run",
    color: "var(--accent-primary)",
    bg: "var(--accent-primary-dim)",
    desc: "Executed live inside MergeFlow Studio via local Ollama + hardened Docker.",
    icon: Cpu,
  },
  CONTROLLED_REFERENCE_RUN: {
    label: "Controlled Reference Run",
    short: "Reference Baseline",
    color: "var(--status-warn)",
    bg: "var(--status-warn-bg)",
    desc: "Human-authored CP4 reference/candidate paired benchmark measurement.",
    icon: Activity,
  },
  MOCK_TEST_RUN: {
    label: "Mock Test Run",
    short: "Mock Test",
    color: "var(--status-muted)",
    bg: "var(--status-muted-bg)",
    desc: "Deterministic test double; not live AI model inference.",
    icon: Terminal,
  },
  STATIC_ANALYSIS_RESULT: {
    label: "Static Analysis Result",
    short: "Static Analysis",
    color: "var(--status-pass)",
    bg: "var(--status-pass-bg)",
    desc: "Deterministic read-only Git/AST/Change-Impact Graph output.",
    icon: Database,
  },
  HISTORICAL_BENCHMARK_RESULT: {
    label: "Historical Benchmark Result",
    short: "Historical Benchmark",
    color: "var(--lavender-strong)",
    bg: "var(--muted-lavender)",
    desc: "Ingested historical CP4/CP5 campaign scorecard or statistical report.",
    icon: FlaskConical,
  },
};

export function ProvenanceLabel({
  provenance,
  compact = false,
}: {
  provenance: Provenance | string;
  compact?: boolean;
}) {
  const cfg = PROVENANCE_CONFIG[provenance as Provenance] ?? {
    label: provenance,
    short: provenance,
    color: "var(--status-muted)",
    bg: "var(--status-muted-bg)",
    desc: "Verified backend provenance marker.",
    icon: History,
  };
  const Icon = cfg.icon;

  return (
    <span
      title={cfg.desc}
      data-provenance={provenance}
      className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium tracking-tight whitespace-nowrap shrink-0 border"
      style={{ color: cfg.color, backgroundColor: cfg.bg, borderColor: "var(--border-subtle)" }}
    >
      <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
      {compact ? cfg.short : cfg.label}
    </span>
  );
}
