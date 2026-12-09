import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { AppShell } from "../components/AppShell";
import { IntelligencePage } from "../features/intelligence/IntelligencePage";
import { OverviewPage } from "../features/overview/OverviewPage";
import { RepairsPage } from "../features/repairs/RepairsPage";
import { SettingsPage } from "../features/settings/SettingsPage";
import { VerificationPage } from "../features/verification/VerificationPage";

function wrapWithProviders(ui: ReactElement, route = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Warm Minimalism MergeFlow Studio Tests", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("opens Search Command Palette with Cmd+K, filters tasks, and closes on Escape", async () => {
    vi.spyOn(api, "readiness").mockResolvedValue({
      ready_for_live_execution: false,
      ready_for_static_analysis: true,
      hardened_execution_mandatory: true,
      allow_host_fallback: false,
      docker_ready: false,
      ollama_ready: false,
      worker_ready: false,
      database_ready: true,
      blocker_reasons: [],
      components: [],
    });
    vi.spyOn(api, "jobs").mockResolvedValue([]);
    vi.spyOn(api, "tasks").mockResolvedValue([
      {
        task_id: "MF-001",
        title: "Product Price Cache and Bulk Price Updates",
        mechanism_summary: "Cache invalidation",
        task_family: "cache_consistency",
        difficulty_label: "medium",
        dataset_split: "development",
        scenario_classification: "COMBINED",
        is_repair_eligible: true,
        is_negative_control: false,
        authorized_production_paths: ["app/store.py"],
        execution_adapter: "builtin",
        validation_status: "VALIDATED",
        eligible_for_primary_benchmark: true,
        exclusion_reason: "",
        development_resource_budget: 6,
      },
    ]);
    vi.spyOn(api, "agentRuns").mockResolvedValue([]);
    vi.spyOn(api, "analyses").mockResolvedValue([]);
    vi.spyOn(api, "receipts").mockResolvedValue([]);

    wrapWithProviders(
      <AppShell theme="light" onToggleTheme={vi.fn()}>
        <div>Workspace Child</div>
      </AppShell>,
    );

    fireEvent.keyDown(window, { key: "k", metaKey: true });
    const searchInput = await screen.findByLabelText("Command palette search");
    fireEvent.change(searchInput, { target: { value: "MF-001" } });
    expect(await screen.findByText(/MF-001 — Product Price Cache/)).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByLabelText("Command palette search")).not.toBeInTheDocument();
    });
  });

  it("renders Warm Minimalism Overview with clear actions and 2D workflow SVG", async () => {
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
        ready_for_live_execution: false,
        ready_for_static_analysis: true,
        hardened_execution_mandatory: true,
        allow_host_fallback: false,
        docker_ready: false,
        ollama_ready: false,
        worker_ready: false,
        database_ready: true,
        blocker_reasons: [],
        components: [],
      },
      historical_cp5_verdict: "LIVE_REPAIR_FAILED",
      historical_repair_verdict: "LIVE_REPAIR_FAILED",
      provenance_note: "Historical CP5 evidence records 2 dev repairs and 0/24 held-out.",
      strategy_summary: [],
      outcome_distribution: {},
    });
    vi.spyOn(api, "activity").mockResolvedValue({ items: [], total: 0 });

    wrapWithProviders(<OverviewPage />);
    expect(await screen.findByRole("heading", { name: "Better code, together." })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /New analysis/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Run agent/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Explore benchmarks/i })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Four-revision semantic integration workflow/i })).toBeInTheDocument();
  });

  it("switches Change Intelligence between 2D Flow and Accessible Table mode without 3D clutter", async () => {
    vi.spyOn(api, "analyses").mockResolvedValue([
      {
        analysis_id: "anl-test-001",
        repository_id: "bench:MF-001",
        scenario_id: "MF-001",
        provenance: "STATIC_ANALYSIS_RESULT",
        checkpoint: "CP6",
        status: "COMPLETED",
        created_utc: "2026-12-03T14:00:00Z",
        revisions: { B: "b1", X: "x1", Y: "y1", XY: "xy1" },
        summary: { nodes_count: 2, edges_count: 1, interactions_count: 1 },
        artifact_id: null,
        job_id: null,
      },
    ]);
    vi.spyOn(api, "graph").mockResolvedValue({
      schema_version: "cp2-graph-v1",
      summary: { node_count: 2, edge_count: 1 },
      nodes: [
        {
          node_id: "node-x",
          node_type: "SYMBOL",
          label: "app.store.ProductStore.get_price",
          revisions: ["X", "XY"],
          branches: ["X"],
          path: "app/store.py",
          location: null,
          resolution_status: "resolved",
          uncertainty: "",
          metadata: {},
        },
        {
          node_id: "node-sql",
          node_type: "SQL_RESOURCE",
          label: "sql_table:products",
          revisions: ["X", "Y", "XY"],
          branches: ["X", "Y"],
          path: null,
          location: null,
          resolution_status: "resolved",
          uncertainty: "",
          metadata: {},
        },
      ],
      edges: [
        {
          edge_id: "e1",
          source_id: "node-x",
          target_id: "node-sql",
          edge_type: "READS_SQL_TABLE",
          provenance: "X",
          resolution_status: "resolved",
          branches: ["X"],
          removed_in_branches: [],
          uncertainty: "direct",
        },
      ],
    });
    vi.spyOn(api, "interactions").mockResolvedValue({
      analysis_id: "anl-test-001",
      priority_label: "heuristic_priority_score (non-probabilistic)",
      interactions: [
        {
          interaction_id: "INT-001",
          category: "cache_consistency",
          heuristic_priority_score: 0.95,
          summary: "Stale cache interaction",
        },
      ],
      hypotheses: [],
      diagnostics: [],
    });
    vi.spyOn(api, "changes").mockResolvedValue({
      analysis_id: "anl-test-001",
      revisions: { B: "b1", X: "x1", Y: "y1", XY: "xy1" },
      changed_files: [{ path: "app/store.py", branch: "X", change_type: "modified" }],
      selected_symbols: [
        {
          qualified_name: "app.store.ProductStore.get_price",
          kind: "method",
          branch: "X",
          change_kind: "modified",
          path: "app/store.py",
          start_line: 1,
          end_line: 10,
        },
      ],
    });
    vi.spyOn(api, "source").mockResolvedValue({
      analysis_id: "anl-test-001",
      revision: "XY",
      revision_sha: "xy1234",
      path: "app/store.py",
      available_paths: ["app/store.py"],
      content: "class ProductStore:\n    pass\n",
      line_count: 2,
      anchors: [],
    });

    wrapWithProviders(<IntelligencePage />);
    expect(await screen.findByText(/Change-Impact Graph \(2 nodes · 1 edges\)/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /3D Spatial/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Accessible Table/i }));
    const nodeRow = await screen.findByText("sql_table:products");
    fireEvent.click(nodeRow);
    expect(screen.getByText(/Graph Node Inspector/)).toBeInTheDocument();
  });

  it("renders RepairsPage candidate diffs and VerificationPage review persistence cleanly", async () => {
    const mockRun = {
      run_id: "run-mf001-verified",
      scenario_id: "MF-001",
      provenance: "HISTORICAL_LIVE_MODEL_RUN" as const,
      checkpoint: "CP5",
      protocol_version: "cp5-prompts-v1.2.0",
      strategy_name: "graph-joint",
      repair_representation: "ast-guided-v1",
      provider_name: "ollama",
      model_id: "qwen2.5-coder:7b",
      final_state: "VERIFIED_FOR_SCOPE",
      outcome: "VERIFIED_FOR_SCOPE",
      termination_reason: "verified",
      verified_for_scope: true,
      is_mock_run: false,
      is_control: false,
      model_calls: 3,
      tool_calls: 1,
      candidate_attempts: 1,
      charged_units: 2,
      wall_clock_seconds: 12,
      measured_dev_cost: 5,
      measured_final_cost: 10,
      dataset_split: "development",
      created_utc: "2026-12-03T12:00:00Z",
      receipt_id: "rcpt-001",
      job_id: null,
    };
    vi.spyOn(api, "agentRuns").mockResolvedValue([mockRun]);
    vi.spyOn(api, "agentRun").mockResolvedValue({
      run: mockRun,
      config: {},
      budget_consumption: {},
      context_summary: null,
      lineage_summary: null,
      job: null,
    });
    vi.spyOn(api, "candidates").mockResolvedValue({
      run_id: "run-mf001-verified",
      candidates: [
        {
          candidate_id: "cand-1",
          attempt_index: 1,
          parent_candidate_id: null,
          repair_action_mode: "new_from_xy",
          repair_representation: "ast-guided-v1",
          proposed_hypothesis: "Invalidate mutated price IDs selectively",
          modified_files: ["app/store.py"],
          validation_passed: true,
          validation_errors: [],
          rejected_reason: "",
          correctness_passed: true,
          workload_valid: true,
          query_cost: 5,
          dev_eligible: true,
          selected_for_final: true,
          final_outcome: "VERIFIED_FOR_SCOPE",
          stage_status: "VERIFIED_FOR_SCOPE",
          patch_hash: "abcdef1234567890",
          content_hash: "fedcba0987654321",
          performance_feedback: null,
        },
      ],
    });
    vi.spyOn(api, "lineage").mockResolvedValue({
      run_id: "run-mf001-verified",
      nodes: [{ id: "cand-1", label: "cand-1", node_type: "CANDIDATE", status: "VERIFIED_FOR_SCOPE" }],
      edges: [],
      candidates: [],
    });
    vi.spyOn(api, "candidateDiff").mockResolvedValue({
      run_id: "run-mf001-verified",
      candidate_id: "cand-1",
      validation_passed: true,
      validation_errors: [],
      rejected_reason: "",
      patch_hash: "abcdef1234567890",
      content_hash: "fedcba0987654321",
      modified_files: ["app/store.py"],
      patch_diff: "--- a/app/store.py\n+++ b/app/store.py\n+    self._price_cache.pop(pid, None)",
      incremental_diff: "",
    });

    wrapWithProviders(<RepairsPage />);
    expect(await screen.findByText(/self\._price_cache\.pop/)).toBeInTheDocument();

    vi.spyOn(api, "verificationResults").mockResolvedValue([
      {
        verification_id: "ver-001",
        run_id: "run-mf001-verified",
        scenario_id: "MF-001",
        candidate_id: "cand-1",
        provenance: "HISTORICAL_LIVE_MODEL_RUN",
        checkpoint: "CP5",
        dataset_split: "development",
        verified_for_scope: true,
        final_outcome: "VERIFIED_FOR_SCOPE",
        measured_dev_cost: 5,
        measured_final_cost: 10,
        receipt_id: "rcpt-001",
        structured_acceptance: null,
        human_review: { reviewed: false, reviewer_note: "" },
      },
    ]);
    const reviewSpy = vi.spyOn(api, "reviewVerification").mockResolvedValue({ reviewed: true });
    wrapWithProviders(<VerificationPage />);
    const noteBox = await screen.findByPlaceholderText(/Enter reviewer verification notes/i);
    fireEvent.change(noteBox, { target: { value: "Reviewed diff & receipt" } });
    fireEvent.click(screen.getByRole("button", { name: /Save Human Review Marker/i }));
    await waitFor(() => expect(reviewSpy).toHaveBeenCalledTimes(1));
  });

  it("persists reduced transition toggle cleanly and removes 3D settings", async () => {
    vi.spyOn(api, "settings").mockResolvedValue({
      theme: "light",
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
      mergeflow_version: "0.1.0rc3",
      api_version: "1.0.0",
      active_checkpoint: "FINAL-CORRECTIONS",
      execution_backend: "hardened_trusted_evaluator",
      hardened_image: "python:3.11-slim",
      max_concurrent_heavy_jobs: 1,
      active_heavy_jobs: 0,
      database_path: "studio.db",
      database_size_bytes: 1024,
      evidence_artifacts_count: 10,
      docker_version: null,
      docker_daemon_running: false,
      ollama_version: null,
      ollama_available: false,
      installed_models: [],
      allowed_roots_count: 1,
      limitations: [],
    });
    vi.spyOn(api, "readiness").mockResolvedValue({
      ready_for_live_execution: false,
      ready_for_static_analysis: true,
      hardened_execution_mandatory: true,
      allow_host_fallback: false,
      docker_ready: false,
      ollama_ready: false,
      worker_ready: false,
      database_ready: true,
      blocker_reasons: [],
      components: [],
    });
    vi.spyOn(api, "jobs").mockResolvedValue([]);

    wrapWithProviders(<SettingsPage onThemeSync={vi.fn()} />);
    const checkbox = await screen.findByLabelText("Minimize UI transitions");
    expect(screen.queryByLabelText("3D WebGL Rendering")).not.toBeInTheDocument();
    fireEvent.click(checkbox);
    expect(window.localStorage.getItem("mergeflow_reduce_motion")).toBe("true");
  });
});
