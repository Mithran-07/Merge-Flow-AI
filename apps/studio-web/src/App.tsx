import { Suspense, lazy, useEffect, useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { api } from "./api/client";
import { AppShell } from "./components/AppShell";
import { LoadingSkeleton } from "./components/Primitives";
import { OverviewPage } from "./features/overview/OverviewPage";

const RepositoriesPage = lazy(() =>
  import("./features/repositories/RepositoriesPage").then((m) => ({ default: m.RepositoriesPage }))
);
const IntelligencePage = lazy(() =>
  import("./features/intelligence/IntelligencePage").then((m) => ({ default: m.IntelligencePage }))
);
const AgentsPage = lazy(() =>
  import("./features/agents/AgentsPage").then((m) => ({ default: m.AgentsPage }))
);
const RepairsPage = lazy(() =>
  import("./features/repairs/RepairsPage").then((m) => ({ default: m.RepairsPage }))
);
const PerformancePage = lazy(() =>
  import("./features/performance/PerformancePage").then((m) => ({ default: m.PerformancePage }))
);
const VerificationPage = lazy(() =>
  import("./features/verification/VerificationPage").then((m) => ({ default: m.VerificationPage }))
);
const BenchmarksPage = lazy(() =>
  import("./features/benchmarks/BenchmarksPage").then((m) => ({ default: m.BenchmarksPage }))
);
const EvidencePage = lazy(() =>
  import("./features/evidence/EvidencePage").then((m) => ({ default: m.EvidencePage }))
);
const SettingsPage = lazy(() =>
  import("./features/settings/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);

const THEME_PREF_KEY = "mergeflow_warm_theme";

function readInitialTheme(): "light" | "dark" {
  try {
    const saved = window.localStorage.getItem(THEME_PREF_KEY);
    if (saved === "dark") return "dark";
  } catch {
    // Ignore restricted storage
  }
  return "light";
}

function applyThemeClass(theme: "dark" | "light") {
  const root = document.documentElement;
  if (theme === "dark") {
    root.classList.remove("light");
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
    root.classList.add("light");
  }
}

export function StudioAppContent() {
  const [theme, setTheme] = useState<"dark" | "light">(() => readInitialTheme());

  useEffect(() => {
    applyThemeClass(theme);
    try {
      window.localStorage.setItem(THEME_PREF_KEY, theme);
    } catch {
      // Ignore storage quota errors
    }
  }, [theme]);

  const handleToggleTheme = () => {
    const next = theme === "light" ? "dark" : "light";
    setTheme(next);
    void api.updateSettings({ theme: next }).catch(() => {});
  };

  const syncTheme = (next: "dark" | "light") => {
    setTheme(next);
  };

  return (
    <AppShell theme={theme} onToggleTheme={handleToggleTheme}>
      <Suspense fallback={<LoadingSkeleton rows={6} />}>
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/repositories" element={<RepositoriesPage />} />
          <Route path="/intelligence" element={<IntelligencePage />} />
          <Route path="/agents" element={<AgentsPage />} />
          <Route path="/repairs" element={<RepairsPage />} />
          <Route path="/performance" element={<PerformancePage />} />
          <Route path="/verification" element={<VerificationPage />} />
          <Route path="/benchmarks" element={<BenchmarksPage />} />
          <Route path="/evidence" element={<EvidencePage />} />
          <Route path="/settings" element={<SettingsPage theme={theme} onThemeSync={syncTheme} />} />
        </Routes>
      </Suspense>
    </AppShell>
  );
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10000,
      refetchOnWindowFocus: false,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <StudioAppContent />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
