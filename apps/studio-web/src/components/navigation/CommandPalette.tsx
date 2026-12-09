import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Bot,
  FileArchive,
  FlaskConical,
  GitBranch,
  Home,
  Moon,
  Network,
  Search,
  Settings,
  ShieldCheck,
  Sun,
  Wrench,
} from "lucide-react";
import { api } from "../../api/client";

interface CommandItem {
  id: string;
  group: string;
  title: string;
  subtitle: string;
  keywords: string;
  icon: typeof Home;
  action: () => void;
}

export function CommandPalette({
  open,
  onClose,
  theme,
  onToggleTheme,
}: {
  open: boolean;
  onClose: () => void;
  theme: "dark" | "light";
  onToggleTheme: () => void;
}) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const tasksQ = useQuery({ queryKey: ["bench-tasks"], queryFn: () => api.tasks(), enabled: open, staleTime: 60000 });
  const runsQ = useQuery({ queryKey: ["cmd-runs"], queryFn: () => api.agentRuns({}), enabled: open, staleTime: 30000 });
  const analysesQ = useQuery({ queryKey: ["analyses"], queryFn: () => api.analyses(), enabled: open, staleTime: 30000 });
  const receiptsQ = useQuery({ queryKey: ["receipts"], queryFn: () => api.receipts(), enabled: open, staleTime: 60000 });

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
      const t = window.setTimeout(() => inputRef.current?.focus(), 20);
      return () => window.clearTimeout(t);
    }
  }, [open]);

  const items = useMemo<CommandItem[]>(() => {
    const navItems: CommandItem[] = [
      { id: "nav-overview", group: "Pages", title: "Overview", subtitle: "Summary metrics, readiness & activity", keywords: "home overview", icon: Home, action: () => navigate("/") },
      { id: "nav-repos", group: "Pages", title: "Repositories", subtitle: "Branch comparisons & static analysis", keywords: "git repo branch", icon: GitBranch, action: () => navigate("/repositories") },
      { id: "nav-intel", group: "Pages", title: "Intelligence", subtitle: "Change-Impact Graph & revision viewer", keywords: "ast graph sql cache", icon: Network, action: () => navigate("/intelligence") },
      { id: "nav-agents", group: "Pages", title: "Agent Runs", subtitle: "Bounded execution runs & timelines", keywords: "agents ollama sse trace", icon: Bot, action: () => navigate("/agents") },
      { id: "nav-repairs", group: "Pages", title: "Repairs", subtitle: "Candidate diffs & refinement lineage", keywords: "diff patch candidate", icon: Wrench, action: () => navigate("/repairs") },
      { id: "nav-perf", group: "Pages", title: "Performance", subtitle: "Paired latency & query benchmarks", keywords: "benchmark latency bootstrap", icon: Activity, action: () => navigate("/performance") },
      { id: "nav-verify", group: "Pages", title: "Verification", subtitle: "Acceptance checks & human review", keywords: "verify gate receipt", icon: ShieldCheck, action: () => navigate("/verification") },
      { id: "nav-bench", group: "Pages", title: "Benchmarks", subtitle: "18 tasks, held-out results & planner", keywords: "bench dataset held-out", icon: FlaskConical, action: () => navigate("/benchmarks") },
      { id: "nav-evidence", group: "Pages", title: "Evidence", subtitle: "Receipt verification & artifacts", keywords: "receipt sha256 artifacts", icon: FileArchive, action: () => navigate("/evidence") },
      { id: "nav-settings", group: "Pages", title: "Settings", subtitle: "Appearance, defaults & runtime status", keywords: "settings runtime docker ollama", icon: Settings, action: () => navigate("/settings") },
    ];

    const quickActions: CommandItem[] = [
      {
        id: "act-theme",
        group: "Appearance",
        title: `Switch to ${theme === "light" ? "Stone Dark" : "Warm Cream"} theme`,
        subtitle: "Updates Studio color appearance",
        keywords: "theme dark light cream",
        icon: theme === "light" ? Moon : Sun,
        action: onToggleTheme,
      },
    ];

    const tasks: CommandItem[] = (tasksQ.data ?? []).slice(0, 18).map((t) => ({
      id: `task-${t.task_id}`,
      group: "Tasks",
      title: `${t.task_id} — ${t.title}`,
      subtitle: `${t.dataset_split} · ${t.task_family} · ${t.validation_status}`,
      keywords: `${t.task_id} ${t.task_family} ${t.dataset_split}`,
      icon: FlaskConical,
      action: () => navigate(`/repositories`),
    }));

    const analyses: CommandItem[] = (analysesQ.data ?? []).slice(0, 8).map((a) => ({
      id: `anl-${a.analysis_id}`,
      group: "Analyses",
      title: `${a.analysis_id} (${a.scenario_id ?? a.repository_id})`,
      subtitle: `${a.summary.nodes_count ?? 0} nodes · ${a.summary.edges_count ?? 0} edges · ${a.summary.interactions_count ?? 0} interactions`,
      keywords: `${a.analysis_id} ${a.repository_id} ${a.scenario_id ?? ""} analysis graph`,
      icon: Network,
      action: () => navigate(`/intelligence?analysis_id=${encodeURIComponent(a.analysis_id)}`),
    }));

    const runs: CommandItem[] = (runsQ.data ?? []).slice(0, 20).map((r) => ({
      id: `run-${r.run_id}`,
      group: "Runs",
      title: `${r.scenario_id} · ${r.strategy_name} (${r.outcome})`,
      subtitle: `${r.run_id} · ${r.model_id}`,
      keywords: `${r.run_id} ${r.scenario_id} ${r.strategy_name} ${r.outcome}`,
      icon: Bot,
      action: () => navigate(`/agents?run_id=${encodeURIComponent(r.run_id)}`),
    }));

    const receipts: CommandItem[] = (receiptsQ.data ?? []).map((rc) => ({
      id: `rcpt-${rc.receipt_id}`,
      group: "Receipts",
      title: rc.receipt_id,
      subtitle: `${rc.scenario_id} · ${rc.final_verdict} · ${rc.receipt_digest.slice(0, 12)}…`,
      keywords: `${rc.receipt_id} ${rc.scenario_id} receipt`,
      icon: FileArchive,
      action: () => navigate(`/evidence`),
    }));

    return [...navItems, ...quickActions, ...analyses, ...tasks, ...runs, ...receipts];
  }, [navigate, theme, onToggleTheme, tasksQ.data, analysesQ.data, runsQ.data, receiptsQ.data]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items.slice(0, 18);
    return items
      .filter((it) => `${it.title} ${it.subtitle} ${it.keywords} ${it.group}`.toLowerCase().includes(q))
      .slice(0, 24);
  }, [items, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIndex((i) => (filtered.length ? (i + 1) % filtered.length : 0));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIndex((i) => (filtered.length ? (i - 1 + filtered.length) % filtered.length : 0));
      } else if (e.key === "Enter" && filtered[activeIndex]) {
        e.preventDefault();
        filtered[activeIndex].action();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose, filtered, activeIndex]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-[12vh] px-4"
      role="dialog"
      aria-modal="true"
      aria-label="Search Workspace"
    >
      <div className="fixed inset-0 bg-[#292c27]/30 backdrop-blur-[2px]" onClick={onClose} />
      <div
        className="relative z-10 w-full max-w-xl surface-card wm-panel-enter overflow-hidden"
        style={{ boxShadow: "var(--shadow-md)", borderColor: "var(--border-strong)" }}
      >
        <div className="flex items-center gap-3 px-4 py-3 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)]">
          <Search className="h-4 w-4 text-[var(--accent-primary)] shrink-0" aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search pages, tasks (e.g. MF-001), agent runs, analyses, or receipts..."
            aria-label="Command palette search"
            className="flex-1 bg-transparent text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:outline-none"
          />
          <kbd className="px-1.5 py-0.5 rounded text-[10px] font-mono-code bg-[var(--bg-surface)] border border-[var(--border-strong)] text-[var(--text-muted)]">
            Esc
          </kbd>
        </div>
        <div className="max-h-[54vh] overflow-y-auto p-2 space-y-1">
          {filtered.length === 0 ? (
            <div className="py-10 text-center text-xs text-[var(--text-muted)]">
              No matching items for “{query}”.
            </div>
          ) : (
            filtered.map((item, idx) => {
              const Icon = item.icon;
              const active = idx === activeIndex;
              return (
                <button
                  key={item.id}
                  type="button"
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => {
                    item.action();
                    onClose();
                  }}
                  className={`w-full text-left flex items-center justify-between gap-3 px-3 py-2 rounded-lg transition-colors duration-150 cursor-pointer ${
                    active
                      ? "bg-[var(--accent-primary-dim)]"
                      : "hover:bg-[var(--bg-elevated)]/65"
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <Icon
                      className="h-4 w-4 shrink-0"
                      style={{ color: active ? "var(--accent-primary)" : "var(--text-muted)" }}
                    />
                    <div className="min-w-0">
                      <div className="text-sm font-medium text-[var(--text-primary)] truncate">
                        {item.title}
                      </div>
                      <div className="text-xs text-[var(--text-muted)] truncate">{item.subtitle}</div>
                    </div>
                  </div>
                  <span className="shrink-0 text-[11px] px-2 py-0.5 rounded bg-[var(--bg-inset)] text-[var(--text-muted)]">
                    {item.group}
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
