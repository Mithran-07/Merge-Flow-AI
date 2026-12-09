import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, resetSession } from "../api/client";
import { BudgetMeter } from "../components/BudgetMeter";
import { DiffViewer } from "../components/DiffViewer";
import { EvidenceBadge } from "../components/EvidenceBadge";
import { ProvenanceLabel } from "../components/ProvenanceLabel";
import { AgentsPage } from "../features/agents/AgentsPage";
import { BenchmarksPage } from "../features/benchmarks/BenchmarksPage";
import { EvidencePage } from "../features/evidence/EvidencePage";
import { OverviewPage } from "../features/overview/OverviewPage";
import { SettingsPage } from "../features/settings/SettingsPage";

function wrap(ui: ReactElement, route = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("MergeFlow Studio Frontend Components & Workflows", () => {
  beforeEach(() => {
    resetSession();
    vi.restoreAllMocks();
  });

  it("attaches X-MergeFlow-Token CSRF header on mutating API calls", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/session")) {
        return new Response(
          JSON.stringify({
            authenticated: true,
            csrf_token: "csrf-test-token",
            mode: "local_loopback",
            checkpoint: "CP6",
            api_version: "1.0.0",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      const headers = init?.headers as Record<string, string>;
      expect(headers["X-MergeFlow-Token"]).toBe("csrf-test-token");
      return new Response(JSON.stringify({ theme: "light" }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    vi.stubGlobal("fetch", fetchMock);

    await api.updateSettings({ theme: "light" });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("renders strict provenance badges, status badges, diff lines, and budget meters", () => {
    render(
      <div>
        <ProvenanceLabel provenance="HISTORICAL_LIVE_MODEL_RUN" />
        <ProvenanceLabel provenance="NEW_LIVE_MODEL_RUN" />
        <ProvenanceLabel provenance="MOCK_TEST_RUN" />
        <EvidenceBadge status="VERIFIED_FOR_SCOPE" />
        <DiffViewer diffText={"--- a/store.py\n+++ b/store.py\n-old\n+new"} />
        <BudgetMeter modelCalls={2} maxModelCalls={6} chargedUnits={3} maxUnits={8} />
      </div>
    );
    expect(screen.getByText("Historical Live-Model Run")).toBeInTheDocument();
    expect(screen.getByText("New Live-Model Run")).toBeInTheDocument();
    expect(screen.getByText("Mock Test Run")).toBeInTheDocument();
    expect(screen.getByText("VERIFIED_FOR_SCOPE")).toBeInTheDocument();
    expect(screen.getByText("+new")).toBeInTheDocument();
    expect(screen.getByText("2 / 6")).toBeInTheDocument();
  });

  it("displays Overview 0/24 held-out scientific framing and dev repairs accurately", async () => {
    vi.spyOn(api, "overview").mockResolvedValue({
      registered_repositories_count: 18,
      benchmark_tasks_total: 18,
      benchmark_tasks_validated: 17,
      benchmark_tasks_unsupported: 1,
      historical_agent_runs_count: 55,
      studio_live_runs_count: 0,
      studio_mock_runs_count: 0,
      verified_dev_repairs_historical: 2,
      verified_held_out_repairs_historical: 0,
      held_out_repair_runs_total: 24,
      held_out_control_accuracy: "1.0",
      hypothesis_verdicts: { "HYP-A": "NO_DEMONSTRATED_ADVANTAGE" },
      active_jobs_count: 0,
      readiness: {
        ready_for_live_execution: true,
        ready_for_static_analysis: true,
        hardened_execution_mandatory: true,
        allow_host_fallback: false,
        docker_ready: true,
        ollama_ready: true,
        worker_ready: true,
        database_ready: true,
        blocker_reasons: [],
        components: [{ name: "docker", ready: true, status: "READY", detail: "Docker 29.6.1" }],
      },
      historical_cp5_verdict: "CP5 PASS (Engineering) / LIVE_REPAIR_FAILED (Held-Out)",
      historical_repair_verdict: "LIVE_REPAIR_FAILED",
      provenance_note: "Historical CP5 evidence records 2 dev repairs and 0/24 held-out.",
      strategy_summary: [
        {
          strategy_name: "graph-joint",
          verified_repairs: 0,
          scheduled_tasks: 6,
          applicable_edit_rate: 0.4667,
          dev_correctness_successes: 0,
          total_model_calls: 20,
          total_charged_units: 14,
        },
      ],
      outcome_distribution: { BUDGET_EXHAUSTED: 29, VERIFIED_FOR_SCOPE: 2 },
    });
    vi.spyOn(api, "activity").mockResolvedValue({ items: [], total: 0 });

    wrap(<OverviewPage />);
    expect(await screen.findByText(/Held-Out 0\/24 — NO_DEMONSTRATED_ADVANTAGE/)).toBeInTheDocument();
    expect(screen.getByText("0 / 24")).toBeInTheDocument();
  });

  it("blocks live Ollama launch when runtime readiness is unavailable on AgentsPage", async () => {
    vi.spyOn(api, "agentRuns").mockResolvedValue([]);
    vi.spyOn(api, "readiness").mockResolvedValue({
      ready_for_live_execution: false,
      ready_for_static_analysis: true,
      hardened_execution_mandatory: true,
      allow_host_fallback: false,
      docker_ready: false,
      ollama_ready: false,
      worker_ready: false,
      database_ready: true,
      blocker_reasons: ["Simulated unavailable Docker/Ollama runtime"],
      components: [],
    });
    vi.spyOn(api, "models").mockResolvedValue({
      ollama_available: false,
      ollama_version: null,
      installed_models: [],
      recommended_model: null,
      mock_available: true,
      simulated_unavailable: true,
    });
    vi.spyOn(api, "tasks").mockResolvedValue([
      {
        task_id: "MF-001",
        title: "Product Price Cache",
        mechanism_summary: "Cache invalidation",
        task_family: "cache",
        difficulty_label: "medium",
        dataset_split: "development",
        scenario_classification: "COMBINED",
        is_repair_eligible: true,
        is_negative_control: false,
        authorized_production_paths: ["app/store.py"],
        execution_adapter: "builtin_mf001_store",
        validation_status: "VALIDATED",
        eligible_for_primary_benchmark: true,
        exclusion_reason: "",
        development_resource_budget: 6,
      },
    ]);

    wrap(<AgentsPage />);
    expect(await screen.findByText(/Live Ollama Execution Unavailable/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Launch Agent Run/i }));
    const startBtn = await screen.findByRole("button", { name: /Start Bounded Run/i });
    expect(startBtn).toBeDisabled();
  });

  it("runs dry-run campaign planner on BenchmarksPage without executing live runs", async () => {
    vi.spyOn(api, "dataset").mockResolvedValue({
      dataset_id: "mergeflow-bench",
      dataset_version: "1.0.0",
      dataset_sha256: "abc",
      release_scope: "18 tasks",
      total_tasks: 18,
      split_counts: { development: 6, calibration: 3, held_out: 9 },
      validation_status_counts: { VALIDATED: 17, UNSUPPORTED: 1 },
      eligible_primary_repair_count: 13,
      validated_control_count: 4,
      unsupported_count: 1,
      honest_blindness_note: "Local controlled benchmark",
      protected_exclusion_all_clean: true,
    });
    vi.spyOn(api, "tasks").mockResolvedValue([]);
    vi.spyOn(api, "campaigns").mockResolvedValue([]);
    const planSpy = vi.spyOn(api, "planCampaign").mockResolvedValue({
      planning_only: true,
      executed_runs: 0,
      protocol_id: "cp6-exploratory-plan",
      protocol_sha256: "deadbeef1234567890abcdef",
      split: "held_out",
      planned_runs_count: 4,
      excluded_tasks: [{ task_id: "MF-018", reason: "UNSUPPORTED_TEXTUAL_CONFLICT" }],
      estimated_wall_clock_minutes: [12, 24],
      note: "Planning-only schedule.",
      schedule: [],
    });

    wrap(<BenchmarksPage />);
    const planBtn = await screen.findByRole("button", { name: /Generate Frozen Dry-Run Plan/i });
    fireEvent.click(planBtn);
    await waitFor(() => expect(planSpy).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/EXECUTED=0/)).toBeInTheDocument();
    expect(screen.getByText(/MF-018 \(UNSUPPORTED_TEXTUAL_CONFLICT\)/)).toBeInTheDocument();
  });

  it("verifies cryptographic receipt on EvidencePage and updates theme on SettingsPage", async () => {
    vi.spyOn(api, "receipts").mockResolvedValue([
      {
        receipt_id: "rcpt-001",
        run_id: "run-001",
        scenario_id: "MF-001",
        strategy_name: "graph-joint",
        provenance: "HISTORICAL_LIVE_MODEL_RUN",
        checkpoint: "CP5",
        verified_for_scope: true,
        final_verdict: "VERIFIED_FOR_SCOPE",
        receipt_digest: "aaabbbccc111222",
        rel_path: "checkpoints/CP5/receipt.json",
        last_verified_status: null,
        last_verified_utc: null,
        summary: {},
      },
    ]);
    vi.spyOn(api, "artifacts").mockResolvedValue({ items: [], total: 0, limit: 100, offset: 0 });
    vi.spyOn(api, "verifyReceipt").mockResolvedValue({
      receipt_id: "rcpt-001",
      status: "RECEIPT_VALID",
      valid: true,
      schema_version: "cp4-verification-receipt-v1",
      expected_digest: "aaabbbccc111222",
      computed_digest: "aaabbbccc111222",
      recomputed_verified_for_scope: true,
      stored_verified_for_scope: true,
      failures: [],
      verified_at_utc: "2026-12-03T13:50:00Z",
      signature_disclaimer: "Canonical SHA-256 verification.",
    });

    wrap(<EvidencePage />);
    fireEvent.click(await screen.findByRole("button", { name: /Verify Receipt/i }));
    expect(await screen.findByText("RECEIPT_VALID")).toBeInTheDocument();

    vi.spyOn(api, "settings").mockResolvedValue({
      theme: "dark",
      default_model: "qwen2.5-coder:7b",
      default_strategy: "graph-joint",
      default_repair_representation: "ast-guided-v1",
      default_max_candidates: 2,
      default_wall_clock_seconds: 240,
      compact_tables: false,
      default_event_filter: "all",
    });
    vi.spyOn(api, "capabilities").mockResolvedValue({
      python_version: "3.11.15",
      mergeflow_version: "0.1.0",
      api_version: "1.0.0",
      active_checkpoint: "CP5",
      execution_backend: "hardened_trusted_evaluator",
      hardened_image: "python:3.11-slim",
      max_concurrent_heavy_jobs: 1,
      active_heavy_jobs: 0,
      database_path: "studio.db",
      database_size_bytes: 1024,
      evidence_artifacts_count: 10,
      docker_version: "29.6.1",
      docker_daemon_running: true,
      ollama_version: "0.40.19",
      ollama_available: true,
      installed_models: ["qwen2.5-coder:7b"],
      allowed_roots_count: 1,
      limitations: ["Loopback only"],
    });
    vi.spyOn(api, "readiness").mockResolvedValue({
      ready_for_live_execution: true,
      ready_for_static_analysis: true,
      hardened_execution_mandatory: true,
      allow_host_fallback: false,
      docker_ready: true,
      ollama_ready: true,
      worker_ready: true,
      database_ready: true,
      blocker_reasons: [],
      components: [],
    });
    vi.spyOn(api, "jobs").mockResolvedValue([]);
    const patchSpy = vi.spyOn(api, "updateSettings").mockResolvedValue({
      theme: "light",
      default_model: "qwen2.5-coder:7b",
      default_strategy: "graph-joint",
      default_repair_representation: "ast-guided-v1",
      default_max_candidates: 2,
      default_wall_clock_seconds: 240,
      compact_tables: false,
      default_event_filter: "all",
    });
    const onThemeSync = vi.fn();
    wrap(<SettingsPage onThemeSync={onThemeSync} />);
    const themeSel = await screen.findByLabelText("Color Theme");
    fireEvent.change(themeSel, { target: { value: "light" } });
    await waitFor(() => expect(patchSpy).toHaveBeenCalledWith({ theme: "light" }));
    expect(onThemeSync).toHaveBeenCalledWith("light");
  });
});
