import type {
  ActivityResponse,
  AgentRunDetail,
  AgentRunSummary,
  AnalysisLaunchResponse,
  AnalysisSummary,
  ArtifactDetail,
  ArtifactListResponse,
  BenchmarkTask,
  CampaignPlan,
  CampaignPlanRequest,
  CampaignResults,
  CampaignStatistics,
  CampaignSummary,
  CandidateDiff,
  CandidateRecord,
  CandidatesResponse,
  ChangeImpactGraph,
  ChangesResponse,
  CreateAgentRunRequest,
  DatasetSummary,
  ErrorEnvelope,
  EventsHistoryResponse,
  HealthResponse,
  HypothesesResponse,
  InteractionsResponse,
  JobRecord,
  JsonObject,
  LineageResponse,
  OverviewResponse,
  PerformanceComparison,
  PerformanceSamplesResponse,
  ReadinessResponse,
  ReceiptRecord,
  ReceiptVerification,
  RepositoryRefs,
  RepositorySummary,
  RunLaunchResponse,
  RuntimeCapabilitiesResponse,
  RuntimeModelsResponse,
  SessionResponse,
  SourceResponse,
  StudioSettings,
  VerificationResult,
} from "../types/api";

export const API_PREFIX = "/api/v1";

/** Structured client-side error derived from the Studio ErrorEnvelope. */
export class StudioApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string;

  constructor(status: number, code: string, message: string, requestId = "") {
    super(message);
    this.name = "StudioApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

let sessionPromise: Promise<SessionResponse> | null = null;

export function resetSession(): void {
  sessionPromise = null;
}

export function getSession(): Promise<SessionResponse> {
  if (!sessionPromise) {
    sessionPromise = fetch(`${API_PREFIX}/session`, { credentials: "same-origin" }).then(async (res) => {
      if (!res.ok) {
        sessionPromise = null;
        throw await toApiError(res);
      }
      return (await res.json()) as SessionResponse;
    });
  }
  return sessionPromise;
}

async function toApiError(res: Response): Promise<StudioApiError> {
  try {
    const body = (await res.json()) as Partial<ErrorEnvelope>;
    if (body.error) {
      return new StudioApiError(res.status, body.error.code, body.error.message, body.error.request_id);
    }
  } catch {
    // fall through to generic error
  }
  return new StudioApiError(res.status, `HTTP_${res.status}`, res.statusText || "Request failed");
}

type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

export async function request<T>(method: Method, path: string, body?: unknown, retry = true): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") {
    const session = await getSession();
    headers["X-MergeFlow-Token"] = session.csrf_token;
  }
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(`${API_PREFIX}${path}`, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 403 && method !== "GET" && retry) {
    const err = await toApiError(res);
    if (err.code.startsWith("CSRF") || err.code.startsWith("SESSION") || err.code === "HTTP_403") {
      resetSession();
      return request<T>(method, path, body, false);
    }
    throw err;
  }
  if (!res.ok) throw await toApiError(res);
  return (await res.json()) as T;
}

const enc = encodeURIComponent;

function qs(params: Record<string, string | number | boolean | null | undefined>): string {
  const parts = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${enc(k)}=${enc(String(v))}`);
  return parts.length ? `?${parts.join("&")}` : "";
}

export const api = {
  // health / runtime
  health: () => request<HealthResponse>("GET", "/health"),
  readiness: (refresh = false) => request<ReadinessResponse>("GET", `/readiness${qs({ refresh: refresh || undefined })}`),
  models: () => request<RuntimeModelsResponse>("GET", "/runtime/models"),
  capabilities: () => request<RuntimeCapabilitiesResponse>("GET", "/runtime/capabilities"),
  // overview
  overview: () => request<OverviewResponse>("GET", "/overview"),
  activity: (limit = 20) => request<ActivityResponse>("GET", `/overview/activity${qs({ limit })}`),
  // repositories
  repositories: () => request<RepositorySummary[]>("GET", "/repositories"),
  registerRepository: (name: string, local_path: string) =>
    request<RepositorySummary>("POST", "/repositories", { name, local_path }),
  repositoryRefs: (id: string) => request<RepositoryRefs>("GET", `/repositories/${enc(id)}/refs`),
  startAnalysis: (id: string, body: { base_ref: string; branch_x_ref: string; branch_y_ref: string }) =>
    request<AnalysisLaunchResponse>("POST", `/repositories/${enc(id)}/analyses`, body),
  // intelligence
  analyses: () => request<AnalysisSummary[]>("GET", "/analyses"),
  analysis: (id: string) => request<AnalysisSummary>("GET", `/analyses/${enc(id)}`),
  graph: (id: string) => request<ChangeImpactGraph>("GET", `/analyses/${enc(id)}/graph`),
  interactions: (id: string) => request<InteractionsResponse>("GET", `/analyses/${enc(id)}/interactions`),
  changes: (id: string) => request<ChangesResponse>("GET", `/analyses/${enc(id)}/changes`),
  source: (id: string, revision: string, path?: string) =>
    request<SourceResponse>("GET", `/analyses/${enc(id)}/source${qs({ revision, path })}`),
  // agents
  agentRuns: (params: { scenario_id?: string; provenance?: string; strategy_name?: string } = {}) =>
    request<AgentRunSummary[]>("GET", `/agent-runs${qs({ limit: 500, ...params })}`),
  agentRun: (id: string) => request<AgentRunDetail>("GET", `/agent-runs/${enc(id)}`),
  launchAgentRun: (body: CreateAgentRunRequest) => request<RunLaunchResponse>("POST", "/agent-runs", body),
  cancelAgentRun: (id: string) => request<JsonObject>("POST", `/agent-runs/${enc(id)}/cancel`),
  runEventsHistory: (id: string) => request<EventsHistoryResponse>("GET", `/agent-runs/${enc(id)}/events/history?limit=2000`),
  hypotheses: (id: string) => request<HypothesesResponse>("GET", `/agent-runs/${enc(id)}/hypotheses`),
  candidates: (id: string) => request<CandidatesResponse>("GET", `/agent-runs/${enc(id)}/candidates`),
  candidate: (id: string, cid: string) =>
    request<CandidateRecord>("GET", `/agent-runs/${enc(id)}/candidates/${enc(cid)}`),
  candidateDiff: (id: string, cid: string) =>
    request<CandidateDiff>("GET", `/agent-runs/${enc(id)}/candidates/${enc(cid)}/diff`),
  lineage: (id: string) => request<LineageResponse>("GET", `/agent-runs/${enc(id)}/lineage`),
  // performance
  comparisons: () => request<PerformanceComparison[]>("GET", "/performance/comparisons"),
  comparisonSamples: (id: string) =>
    request<PerformanceSamplesResponse>("GET", `/performance/comparisons/${enc(id)}/samples`),
  // verification
  verificationResults: () => request<VerificationResult[]>("GET", "/verification/results"),
  reviewVerification: (id: string, reviewed: boolean, reviewer_note: string) =>
    request<JsonObject>("POST", `/verification/results/${enc(id)}/review`, { reviewed, reviewer_note }),
  // benchmarks
  dataset: () => request<DatasetSummary>("GET", "/benchmarks/dataset"),
  tasks: () => request<BenchmarkTask[]>("GET", "/benchmarks/tasks"),
  campaigns: () => request<CampaignSummary[]>("GET", "/benchmarks/campaigns"),
  campaignResults: (id: string) => request<CampaignResults>("GET", `/benchmarks/campaigns/${enc(id)}/results`),
  campaignStatistics: (id: string) =>
    request<CampaignStatistics>("GET", `/benchmarks/campaigns/${enc(id)}/statistics`),
  planCampaign: (body: CampaignPlanRequest) => request<CampaignPlan>("POST", "/benchmarks/plans", body),
  // evidence
  artifacts: (params: { query?: string; checkpoint?: string; limit?: number; offset?: number } = {}) =>
    request<ArtifactListResponse>("GET", `/evidence${qs({ limit: 50, ...params })}`),
  artifact: (id: string) => request<ArtifactDetail>("GET", `/evidence/artifacts/${enc(id)}`),
  artifactDownloadUrl: (id: string) => `${API_PREFIX}/evidence/artifacts/${enc(id)}/download`,
  receipts: () => request<ReceiptRecord[]>("GET", "/evidence/receipts"),
  verifyReceipt: (id: string) => request<ReceiptVerification>("POST", `/evidence/receipts/${enc(id)}/verify`),
  // jobs
  jobs: () => request<JobRecord[]>("GET", "/jobs?limit=50"),
  job: (id: string) => request<JobRecord>("GET", `/jobs/${enc(id)}`),
  cancelJob: (id: string) => request<JobRecord>("POST", `/jobs/${enc(id)}/cancel`),
  launchTestJob: (duration_seconds: number, label: string) =>
    request<JobRecord>("POST", "/jobs/controlled-test", { duration_seconds, label }),
  // settings
  settings: () => request<StudioSettings>("GET", "/settings"),
  updateSettings: (patch: Partial<StudioSettings>) => request<StudioSettings>("PATCH", "/settings", patch),
};
