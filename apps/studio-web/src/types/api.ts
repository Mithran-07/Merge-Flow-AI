// Typed contracts mirroring MergeFlow Studio API v1 (src/mergeflow/studio/schemas.py + services).

export type Provenance =
  | "HISTORICAL_LIVE_MODEL_RUN"
  | "NEW_LIVE_MODEL_RUN"
  | "CONTROLLED_REFERENCE_RUN"
  | "MOCK_TEST_RUN"
  | "STATIC_ANALYSIS_RESULT"
  | "HISTORICAL_BENCHMARK_RESULT";

export type RepositoryMode = "CONTROLLED_BENCHMARK" | "AUTHORIZED_LOCAL_REPO";

export type JobState =
  | "QUEUED"
  | "STARTING"
  | "RUNNING"
  | "CANCELLING"
  | "CANCELLED"
  | "COMPLETED"
  | "FAILED"
  | "TIMED_OUT"
  | "INTERRUPTED";

export const ACTIVE_JOB_STATES: readonly JobState[] = ["QUEUED", "STARTING", "RUNNING", "CANCELLING"];

export type JsonValue = string | number | boolean | null | JsonValue[] | { [key: string]: JsonValue };
export type JsonObject = { [key: string]: JsonValue };

export interface ErrorEnvelope {
  error: { code: string; message: string; request_id: string; details?: JsonObject };
}

export interface SessionResponse {
  authenticated: boolean;
  csrf_token: string;
  mode: string;
  checkpoint: string;
  api_version: string;
}

export interface HealthResponse {
  status: string;
  app_name: string;
  subtitle: string;
  package_version: string;
  api_version: string;
  checkpoint: string;
  uptime_seconds: number;
}

export interface ReadinessComponent {
  name: string;
  ready: boolean;
  status: string;
  detail: string;
}

export interface ReadinessResponse {
  ready_for_live_execution: boolean;
  ready_for_static_analysis: boolean;
  hardened_execution_mandatory: boolean;
  allow_host_fallback: boolean;
  docker_ready: boolean;
  ollama_ready: boolean;
  worker_ready: boolean;
  database_ready: boolean;
  blocker_reasons: string[];
  components: ReadinessComponent[];
}

export interface RuntimeModelsResponse {
  ollama_available: boolean;
  ollama_version: string | null;
  installed_models: string[];
  recommended_model: string | null;
  mock_available: boolean;
  simulated_unavailable: boolean;
}

export interface RuntimeCapabilitiesResponse {
  python_version: string;
  mergeflow_version: string;
  api_version: string;
  active_checkpoint: string;
  execution_backend: string;
  hardened_image: string;
  max_concurrent_heavy_jobs: number;
  active_heavy_jobs: number;
  database_path: string;
  database_size_bytes: number;
  evidence_artifacts_count: number;
  docker_version: string | null;
  docker_daemon_running: boolean;
  ollama_version: string | null;
  ollama_available: boolean;
  installed_models: string[];
  allowed_roots_count: number;
  limitations: string[];
}

export interface StrategySummary {
  strategy_name: string;
  verified_repairs: number;
  scheduled_tasks: number;
  applicable_edit_rate: number;
  dev_correctness_successes: number;
  total_model_calls: number;
  total_charged_units: number;
}

export interface OverviewResponse {
  registered_repositories_count: number;
  benchmark_tasks_total: number;
  benchmark_tasks_validated: number;
  benchmark_tasks_unsupported: number;
  historical_agent_runs_count: number;
  studio_live_runs_count: number;
  studio_mock_runs_count: number;
  verified_dev_repairs_historical: number;
  verified_held_out_repairs_historical: number;
  held_out_repair_runs_total: number;
  held_out_control_accuracy: string;
  hypothesis_verdicts: Record<string, string>;
  active_jobs_count: number;
  readiness: ReadinessResponse;
  historical_cp5_verdict: string;
  historical_repair_verdict: string;
  provenance_note: string;
  strategy_summary: StrategySummary[];
  outcome_distribution: Record<string, number>;
}

export interface ActivityItem {
  activity_id: string;
  category: string;
  title: string;
  status: string;
  provenance: Provenance;
  checkpoint: string | null;
  timestamp_utc: string;
  target_route: string;
  detail: string;
}

export interface ActivityResponse {
  items: ActivityItem[];
  total: number;
}

export interface RepositorySummary {
  repository_id: string;
  name: string;
  mode: RepositoryMode;
  task_id: string | null;
  display_path: string;
  default_base_ref: string | null;
  default_branch_x_ref: string | null;
  default_branch_y_ref: string | null;
  analysis_supported: boolean;
  live_repair_supported: boolean;
  unsupported_reason: string;
  registered_utc: string;
  metadata: JsonObject;
}

export interface RepositoryRefs {
  repository_id: string;
  mode: RepositoryMode;
  branches: { name: string; sha: string }[];
  revisions: Record<string, string | null>;
  changed_files_summary: { path: string; in_x?: boolean; in_y?: boolean }[];
  merge_base: string | null;
  merge_clean: boolean | null;
  unsupported_conditions: string[];
}

export interface AnalysisLaunchResponse {
  analysis_id: string;
  job_id: string;
  status: JobState;
  repository_id: string;
}

export interface AnalysisSummary {
  analysis_id: string;
  repository_id: string;
  scenario_id: string | null;
  provenance: Provenance;
  checkpoint: string;
  status: string;
  created_utc: string;
  revisions: Record<string, string | null>;
  summary: {
    nodes_count?: number;
    edges_count?: number;
    interactions_count?: number;
    changed_files_count?: number;
    bundle_dir?: string;
  };
  artifact_id: string | null;
  job_id: string | null;
}

export interface GraphNode {
  node_id: string;
  node_type: string;
  label: string;
  revisions: string[];
  branches: string[];
  path: string | null;
  location: JsonObject | null;
  resolution_status: string;
  uncertainty: string;
  metadata: JsonObject;
}

export interface GraphEdge {
  edge_id: string;
  source_id: string;
  target_id: string;
  edge_type: string;
  provenance: string;
  resolution_status: string;
  branches: string[];
  removed_in_branches: string[];
  uncertainty: string;
}

export interface ChangeImpactGraph {
  schema_version: string;
  summary: {
    node_count?: number;
    edge_count?: number;
    nodes_by_type?: Record<string, number>;
    edges_by_type?: Record<string, number>;
    edges_by_provenance?: Record<string, number>;
  };
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface InteractionCandidate {
  interaction_id?: string;
  category?: string;
  heuristic_priority_score?: number;
  status?: string;
  summary?: string;
  description?: string;
  involved_symbols?: string[];
  [key: string]: JsonValue | undefined;
}

export interface InteractionsResponse {
  analysis_id: string;
  priority_label: string;
  interactions: InteractionCandidate[];
  hypotheses: JsonObject[];
  diagnostics: JsonObject[];
}

export interface ChangedFile {
  branch: string;
  path: string;
  old_path?: string | null;
  change_type: string;
  is_binary?: boolean;
  hunk_count?: number;
}

export interface SelectedSymbol {
  branch: string;
  qualified_name: string;
  kind: string;
  change_kind: string;
  path: string;
  start_line: number;
  end_line: number;
}

export interface ChangesResponse {
  analysis_id: string;
  revisions: Record<string, string | null>;
  changed_files: ChangedFile[];
  selected_symbols: SelectedSymbol[];
  truncated?: boolean;
}

export interface SourceAnchor {
  anchor_id: string;
  symbol: string;
  kind: string;
  start_line: number;
  end_line: number;
  source_sha256_prefix: string;
}

export interface SourceResponse {
  analysis_id: string;
  path: string;
  revision: string;
  revision_sha: string | null;
  available_paths: string[];
  anchors: SourceAnchor[];
  content: string;
  line_count: number;
}

export interface AgentRunSummary {
  run_id: string;
  scenario_id: string;
  strategy_name: string;
  provider_name: string;
  model_id: string;
  provenance: Provenance;
  checkpoint: string;
  protocol_version: string;
  dataset_split: string | null;
  repair_representation: string;
  final_state: string;
  outcome: string;
  termination_reason: string;
  verified_for_scope: boolean;
  is_mock_run: boolean;
  is_control: boolean;
  created_utc: string;
  model_calls: number;
  tool_calls: number;
  candidate_attempts: number;
  charged_units: number;
  wall_clock_seconds: number | null;
  measured_dev_cost: number | null;
  measured_final_cost: number | null;
  receipt_id: string | null;
  job_id: string | null;
}

export interface BudgetConsumption {
  model_calls: number;
  validation_retries: number;
  candidate_proposals: number;
  unique_accepted_patches: number;
  correctness_runs: number;
  diagnostic_runs: number;
  workload_runs: number;
  total_units_charged: number;
  tool_calls: number;
  duplicate_proposals: number;
  elapsed_seconds: number | null;
  exhausted: boolean;
  exhaustion_reason: string;
}

export interface AgentBudget {
  name?: string;
  max_candidates: number;
  max_model_calls: number;
  max_correctness_runs: number;
  max_workload_runs: number;
  max_total_units: number;
  max_diagnostic_runs: number;
  max_tool_calls: number;
  max_wall_clock_seconds: number;
}

export interface JobRecord {
  job_id: string;
  job_type: string;
  target_id: string;
  status: JobState;
  worker_pid: number | null;
  provenance: Provenance;
  config: JsonObject;
  created_utc: string;
  started_utc: string | null;
  finished_utc: string | null;
  timeout_seconds: number;
  cancel_requested: boolean;
  error_code: string | null;
  error_message: string | null;
  result_ref: string | null;
}

export interface AgentRunDetail {
  run: AgentRunSummary;
  job: JobRecord | null;
  budget_consumption: Partial<BudgetConsumption> | null;
  context_summary: JsonObject | null;
  lineage_summary: JsonObject | null;
  config: (JsonObject & { budget?: AgentBudget }) | null;
  final_evaluation?: JsonValue;
  structured_acceptance?: JsonValue;
  recommendation?: JsonObject | null;
  recommendation_markdown?: string | null;
}

export interface RunEvent {
  run_id: string;
  event_id: string;
  sequence_number: number;
  event_type: string;
  state: string;
  timestamp_utc: string;
  artifact_refs: string[];
  payload: JsonObject;
}

export interface EventsHistoryResponse {
  run_id?: string;
  job_id?: string;
  events: RunEvent[];
}

export interface Hypothesis {
  hypothesis_id: string;
  expected_failure_mechanism: string;
  affected_symbols: string[];
  suspected_resources: string[];
  evidence_state: string;
  uncertainty_statement: string;
  requested_probe?: string | null;
}

export interface HypothesesResponse {
  run_id: string;
  investigation_summary: { summary_text?: string; static_inferences?: string[]; runtime_observations?: string[] } | null;
  hypotheses: Hypothesis[];
}

export interface PerformanceFeedback {
  validity: string;
  metric_name: string;
  observed_value: number | null;
  dev_budget: number | null;
  delta_from_budget: number | null;
  bottleneck_summary: string;
}

export interface CandidateRecord {
  attempt_index: number;
  candidate_id: string;
  parent_candidate_id: string | null;
  repair_action_mode: string;
  repair_representation: string;
  proposed_hypothesis: string | null;
  mechanism_signature?: string;
  mechanism_tags?: string[];
  modified_files: string[];
  validation_passed: boolean;
  validation_errors: string[];
  rejected_reason: string;
  diversity_status?: string;
  correctness_passed: boolean | null;
  workload_valid: boolean | null;
  query_cost: number | null;
  dev_eligible: boolean | null;
  selected_for_final: boolean;
  final_outcome: string | null;
  stage_status: string;
  patch_hash: string;
  content_hash: string;
  performance_feedback: PerformanceFeedback | null;
}

export interface CandidatesResponse {
  run_id: string;
  candidates: CandidateRecord[];
}

export interface CandidateDiff {
  run_id: string;
  candidate_id: string;
  validation_passed: boolean;
  validation_errors: string[];
  rejected_reason: string;
  patch_hash: string;
  content_hash: string;
  modified_files: string[];
  patch_diff: string;
  incremental_diff: string;
}

export interface LineageResponse {
  run_id: string;
  nodes: { id: string; label: string; node_type: string; status: string }[];
  edges: { id: string; source: string; target: string; label: string }[];
  candidates: CandidateRecord[];
}

export interface RunLaunchResponse {
  job_id: string;
  run_id: string;
  status: JobState;
  provenance: Provenance;
  protocol_label: string;
  stream_url: string;
}

export interface CreateAgentRunRequest {
  task_id: string;
  provider_name: "ollama" | "mock";
  model_id: string;
  strategy_name: string;
  repair_representation: string;
  max_candidates: number;
  max_model_calls: number;
  wall_clock_seconds: number;
  protocol_label: string;
}

export interface BootstrapCI {
  estimator: string;
  point_estimate: number;
  ci_low: number;
  ci_high: number;
  confidence_level: number;
  resamples: number;
  valid: boolean;
  note: string;
}

export interface TimingStats {
  sample_count: number;
  valid_count: number;
  median_ns: number;
  mean_ns: number;
  min_ns: number;
  max_ns: number;
  stdev_ns: number;
  iqr_ns: number;
  relative_variability_cv: number;
}

export interface PerformanceComparison {
  comparison_id: string;
  scenario_id: string;
  reference_id: string;
  candidate_id: string;
  provenance: Provenance;
  checkpoint: string;
  label: string;
  protocol_version: string;
  measurement_convention: string;
  comparable_correctness_verified: boolean;
  statistical_verdict: string;
  reference_query_cost: number | null;
  candidate_query_cost: number | null;
  median_paired_relative_change: number | null;
  ratio_of_aggregate_medians: number | null;
  rel_change_bootstrap_ci: BootstrapCI | null;
  diff_bootstrap_ci: BootstrapCI | null;
  reference_stats: TimingStats | null;
  candidate_stats: TimingStats | null;
  valid_pairs: number;
  total_pairs: number;
  sample_count: number;
}

export interface PerformanceSample {
  pair_index: number;
  execution_order: string;
  reference_valid: boolean;
  candidate_valid: boolean;
  reference_measured_ns: number;
  candidate_measured_ns: number;
  reference_query_cost: number | null;
  candidate_query_cost: number | null;
  exclusion_reason: string;
}

export interface PerformanceSamplesResponse {
  comparison_id: string;
  scenario_id: string;
  provenance: Provenance;
  spec: JsonObject;
  samples: PerformanceSample[];
}

export interface HumanReview {
  reviewed: boolean;
  reviewer_note: string;
  reviewed_utc?: string;
}

export interface VerificationResult {
  verification_id: string;
  run_id: string;
  scenario_id: string;
  candidate_id: string | null;
  provenance: Provenance;
  checkpoint: string;
  dataset_split: string | null;
  verified_for_scope: boolean;
  final_outcome: string;
  measured_dev_cost: number | null;
  measured_final_cost: number | null;
  receipt_id: string | null;
  structured_acceptance: JsonObject | null;
  human_review: HumanReview | null;
}

export interface DatasetSummary {
  dataset_id: string;
  dataset_version: string;
  dataset_sha256: string;
  release_scope: string;
  total_tasks: number;
  split_counts: Record<string, number>;
  validation_status_counts: Record<string, number>;
  eligible_primary_repair_count: number;
  validated_control_count: number;
  unsupported_count: number;
  honest_blindness_note: string;
  protected_exclusion_all_clean: boolean;
}

export interface BenchmarkTask {
  task_id: string;
  title: string;
  mechanism_summary: string;
  task_family: string;
  difficulty_label: string;
  dataset_split: string;
  scenario_classification: string;
  is_repair_eligible: boolean;
  is_negative_control: boolean;
  authorized_production_paths: string[];
  execution_adapter: string;
  validation_status: string;
  eligible_for_primary_benchmark: boolean;
  exclusion_reason: string;
  development_resource_budget: number | null;
}

export interface CampaignSummary {
  campaign_id: string;
  protocol_id: string;
  protocol_sha256: string;
  dataset_sha256: string;
  split: string;
  provenance: Provenance;
  checkpoint: string;
  status: string;
  created_utc: string;
  summary: {
    scheduled_total?: number;
    completed_valid_total?: number;
    cumulative_wall_clock_seconds?: number;
    cumulative_charged_units?: number;
    control_accuracy?: number;
    verified_repairs_total?: number;
  };
}

export interface StrategyCampaignResult {
  scheduled_tasks: number;
  completed_valid_runs: number;
  independently_verified_repairs: number;
  completed_valid_success_rate: number;
  dev_correctness_successes: number;
  total_candidate_proposals: number;
  applicable_proposals: number;
  applicable_edit_rate: number;
  total_charged_units: number;
  total_model_calls: number;
  total_wall_clock_seconds: number;
}

export interface CampaignResults {
  campaign_id: string;
  protocol_sha256: string;
  scheduled_total: number;
  completed_valid_total: number;
  strategies: Record<string, StrategyCampaignResult>;
  control_accuracy: number;
}

export interface CampaignStatistics {
  campaign_id: string;
  statistical_analysis: {
    primary_hypothesis_test?: {
      comparison: string;
      matched_pairs: number;
      rate_s4: number;
      rate_s1: number;
      absolute_rate_diff: number;
      mcnemar_exact?: { p_value?: number | null; undefined_zero_discordant?: boolean; note?: string };
    };
    statistical_limitations?: string[];
  };
}

export interface CampaignPlanRequest {
  split: string;
  task_ids: string[];
  strategies: string[];
  model_id: string;
  protocol_id: string;
  seed: number;
  confirm_execution: boolean;
}

export interface CampaignPlan {
  planning_only: boolean;
  executed_runs: number;
  protocol_id: string;
  protocol_sha256: string;
  split: string;
  planned_runs_count: number;
  excluded_tasks: { task_id: string; reason: string }[];
  estimated_wall_clock_minutes: number[];
  note: string;
  schedule: { run_id: string; task_id: string; task_family: string; strategy_name: string; run_seed: number; status: string }[];
}

export interface ArtifactRecord {
  artifact_id: string;
  artifact_type: string;
  title: string;
  checkpoint: string;
  provenance: Provenance;
  rel_path: string;
  sha256: string;
  size_bytes: number;
  related_run_id: string | null;
  related_campaign_id: string | null;
  created_utc: string;
}

export interface ArtifactListResponse {
  items: ArtifactRecord[];
  total: number;
  limit: number;
  offset: number;
}

export interface ArtifactDetail {
  artifact: ArtifactRecord;
  content_type: string;
  sanitized_derived_view: boolean;
  parsed_json: JsonValue;
  text_preview: string;
}

export interface ReceiptRecord {
  receipt_id: string;
  run_id: string;
  scenario_id: string;
  strategy_name: string;
  provenance: Provenance;
  checkpoint: string;
  verified_for_scope: boolean;
  final_verdict: string;
  receipt_digest: string;
  rel_path: string;
  last_verified_status: string | null;
  last_verified_utc: string | null;
  summary: JsonObject;
}

export interface ReceiptVerification {
  receipt_id: string;
  status: string;
  valid: boolean;
  schema_version: string;
  expected_digest: string;
  computed_digest: string;
  recomputed_verified_for_scope: boolean;
  stored_verified_for_scope: boolean;
  failures: string[];
  verified_at_utc: string;
  signature_disclaimer: string;
}

export interface StudioSettings {
  theme: "dark" | "light";
  default_model: string;
  default_strategy: string;
  default_repair_representation: string;
  default_max_candidates: number;
  default_wall_clock_seconds: number;
  compact_tables: boolean;
  default_event_filter: string;
}
