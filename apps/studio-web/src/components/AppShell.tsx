import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Bot,
  ChevronLeft,
  ChevronRight,
  FileArchive,
  FlaskConical,
  GitBranch,
  Home,
  Menu,
  Moon,
  Network,
  Search,
  Settings,
  ShieldCheck,
  Sun,
  Wrench,
  X,
} from "lucide-react";
import { api } from "../api/client";
import { ACTIVE_JOB_STATES } from "../types/api";
import { MergeFlowMark } from "./brand/MergeFlowMark";
import { StatusIndicator } from "./EvidenceBadge";
import { CommandPalette } from "./navigation/CommandPalette";

interface NavItem {
  to: string;
  label: string;
  icon: typeof Home;
}

const NAV_GROUPS: readonly { heading: string; items: readonly NavItem[] }[] = [
  {
    heading: "Workspace",
    items: [
      { to: "/", label: "Overview", icon: Home },
      { to: "/repositories", label: "Repositories", icon: GitBranch },
      { to: "/intelligence", label: "Intelligence", icon: Network },
    ],
  },
  {
    heading: "Analysis & Runs",
    items: [
      { to: "/agents", label: "Agent Runs", icon: Bot },
      { to: "/repairs", label: "Repairs", icon: Wrench },
      { to: "/performance", label: "Performance", icon: Activity },
    ],
  },
  {
    heading: "Assurance",
    items: [
      { to: "/verification", label: "Verification", icon: ShieldCheck },
      { to: "/benchmarks", label: "Benchmarks", icon: FlaskConical },
      { to: "/evidence", label: "Evidence", icon: FileArchive },
      { to: "/settings", label: "Settings", icon: Settings },
    ],
  },
];

export function AppShell({
  theme,
  onToggleTheme,
  children,
}: {
  theme: "dark" | "light";
  onToggleTheme: () => void;
  children: ReactNode;
}) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const qc = useQueryClient();
  const location = useLocation();

  const readinessQ = useQuery({
    queryKey: ["readiness"],
    queryFn: () => api.readiness(false),
    staleTime: 15000,
  });

  const jobsQ = useQuery({
    queryKey: ["jobs-poll"],
    queryFn: () => api.jobs(),
    refetchInterval: 4000,
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!drawerOpen) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [drawerOpen]);

  const activeJobs = (jobsQ.data ?? []).filter((j) => ACTIVE_JOB_STATES.includes(j.status));
  const currentTitle =
    NAV_GROUPS.flatMap((g) => g.items).find((item) =>
      item.to === "/" ? location.pathname === "/" : location.pathname.startsWith(item.to),
    )?.label ?? "Workspace";

  const renderLinks = (compact = false, onClickItem?: () => void) => (
    <nav aria-label="Primary Navigation" className="space-y-5">
      {NAV_GROUPS.map((group) => (
        <div key={group.heading} className="space-y-1">
          {!compact && (
            <div className="px-3 text-[11px] font-medium text-[var(--text-muted)]">
              {group.heading}
            </div>
          )}
          <div className="space-y-0.5">
            {group.items.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === "/"}
                title={compact ? label : undefined}
                onClick={onClickItem}
                className={({ isActive }) =>
                  `flex items-center ${compact ? "justify-center px-2" : "gap-2.5 px-3"} py-2 rounded-lg text-sm transition-colors duration-150 no-underline ${
                    isActive
                      ? "bg-[var(--accent-primary-dim)] text-[var(--accent-primary)] font-semibold"
                      : "text-[var(--text-secondary)] font-medium hover:bg-[var(--bg-elevated)]/70 hover:text-[var(--text-primary)]"
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" strokeWidth={1.75} aria-hidden="true" />
                {!compact && <span className="truncate">{label}</span>}
              </NavLink>
            ))}
          </div>
        </div>
      ))}
    </nav>
  );

  return (
    <div className="min-h-screen flex flex-col lg:flex-row bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        theme={theme}
        onToggleTheme={() => {
          onToggleTheme();
          void qc.invalidateQueries({ queryKey: ["settings"] });
        }}
      />

      {/* Warm Cream Sidebar */}
      <aside
        className={`hidden lg:flex lg:flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-sidebar)] p-4 justify-between transition-[width] duration-150 shrink-0 ${
          collapsed ? "lg:w-[74px]" : "lg:w-[244px]"
        }`}
      >
        <div className="space-y-6">
          <div className={`flex items-center ${collapsed ? "justify-center" : "justify-between gap-2"} px-1`}>
            <NavLink to="/" className="flex items-center gap-2.5 no-underline min-w-0">
              <MergeFlowMark size={28} className="shrink-0" />
              {!collapsed && (
                <div className="min-w-0">
                  <div className="text-sm font-semibold tracking-tight text-[var(--text-primary)] truncate">
                    MergeFlow
                  </div>
                  <div className="text-[11px] text-[var(--text-muted)] truncate">
                    Studio · v0.1.0-rc.3
                  </div>
                </div>
              )}
            </NavLink>
            {!collapsed && (
              <button
                type="button"
                aria-label="Collapse navigation sidebar"
                onClick={() => setCollapsed(true)}
                className="p-1 rounded-md text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-elevated)] cursor-pointer transition-colors duration-150"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
            )}
          </div>
          {collapsed && (
            <button
              type="button"
              aria-label="Expand navigation sidebar"
              onClick={() => setCollapsed(false)}
              className="mx-auto flex p-1.5 rounded-md border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-elevated)] cursor-pointer"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          )}

          {renderLinks(collapsed)}
        </div>

        <div className="pt-4 border-t border-[var(--border-subtle)] space-y-1.5 text-xs text-[var(--text-muted)]">
          {!collapsed ? (
            <>
              <div className="flex items-center justify-between">
                <span>Branch X</span>
                <span className="h-2 w-6 rounded-full" style={{ backgroundColor: "var(--branch-x)" }} />
              </div>
              <div className="flex items-center justify-between">
                <span>Branch Y</span>
                <span className="h-2 w-6 rounded-full" style={{ backgroundColor: "var(--terracotta)" }} />
              </div>
              <div className="pt-1 text-[11px] text-[var(--text-muted)]">
                Local loopback workspace
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center gap-1.5" title="Local loopback workspace">
              <span className="h-2 w-4 rounded-full" style={{ backgroundColor: "var(--branch-x)" }} />
              <span className="h-2 w-4 rounded-full" style={{ backgroundColor: "var(--terracotta)" }} />
            </div>
          )}
        </div>
      </aside>

      {/* Mobile slide-over drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div className="fixed inset-0 bg-[#292c27]/35" onClick={() => setDrawerOpen(false)} />
          <aside className="relative z-50 w-72 max-w-[82vw] bg-[var(--bg-sidebar)] border-r border-[var(--border-subtle)] p-4 flex flex-col gap-5 overflow-y-auto">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <MergeFlowMark size={26} />
                <span className="text-sm font-semibold">MergeFlow Studio</span>
              </div>
              <button
                type="button"
                aria-label="Close navigation menu"
                onClick={() => setDrawerOpen(false)}
                className="p-1.5 rounded-md hover:bg-[var(--bg-elevated)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderLinks(false, () => setDrawerOpen(false))}
          </aside>
        </div>
      )}

      {/* Main viewport */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-30 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 backdrop-blur-sm px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 flex-wrap">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setDrawerOpen(true)}
              className="lg:hidden p-1.5 rounded-md border border-[var(--border-strong)] bg-[var(--bg-surface)] cursor-pointer"
            >
              <Menu className="h-4 w-4" />
            </button>
            <span className="text-sm font-medium text-[var(--text-primary)] pr-3 border-r border-[var(--border-subtle)]">
              {currentTitle}
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              <StatusIndicator
                label={readinessQ.data?.ready_for_live_execution ? "Live Ready" : "Live Blocked"}
                ok={Boolean(readinessQ.data?.ready_for_live_execution)}
              />
              <StatusIndicator
                label={readinessQ.data?.docker_ready ? "Docker Ready" : "Docker Unavailable"}
                ok={Boolean(readinessQ.data?.docker_ready)}
              />
              <StatusIndicator
                label={readinessQ.data?.ollama_ready ? "Ollama Ready" : "Ollama Unavailable"}
                ok={Boolean(readinessQ.data?.ollama_ready)}
              />
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              aria-label="Open Command Palette"
              className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs border border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-elevated)]/60 transition-colors duration-150 cursor-pointer"
            >
              <Search className="h-3.5 w-3.5 text-[var(--accent-primary)]" />
              <span className="hidden sm:inline">Search</span>
              <kbd className="px-1.5 py-0.5 rounded text-[10px] font-mono-code bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-muted)]">
                ⌘K
              </kbd>
            </button>

            <NavLink
              to="/settings"
              className="px-2.5 py-1.5 rounded-lg text-xs bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] no-underline tabular-nums"
            >
              Jobs Active: {activeJobs.length}
            </NavLink>

            <button
              type="button"
              onClick={() => {
                onToggleTheme();
                void qc.invalidateQueries({ queryKey: ["settings"] });
              }}
              aria-label={`Switch to ${theme === "light" ? "dark" : "light"} theme`}
              className="p-1.5 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-surface)] text-[var(--text-primary)] hover:bg-[var(--bg-elevated)] transition-colors duration-150 cursor-pointer"
            >
              {theme === "light" ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-5 sm:p-8 max-w-[1440px] w-full mx-auto min-w-0">
          {children}
        </main>
      </div>
    </div>
  );
}
