import type {
  AgentInfo,
  AgentRun,
  AgentRunSummary,
  AppSettings,
  ApiErrorBody,
  ApplicationCreate,
  ApplicationDetail,
  ApplicationList,
  ApplicationListParams,
  ApplicationUpdate,
  ApplyPack,
  CoverLetterDetail,
  CoverLetterSummary,
  CoverLetterText,
  Dashboard,
  DataSummary,
  DeleteResult,
  DeleteScope,
  FillReport,
  Health,
  JobCheck,
  JobDetail,
  JobList,
  JobListParams,
  JobPreferences,
  JobSearchRequest,
  JobSources,
  JobSourceSettings,
  Match,
  MatchWeights,
  OllamaStatus,
  OllamaTestResult,
  PrepCriteria,
  PrepPreview,
  PrepRun,
  ParseResult,
  Profile,
  ProfileData,
  ResumeDetail,
  ResumeSummary,
  ResumeVersionDetail,
  ResumeVersionSummary,
  SearchResult,
  SettingsOptions,
  UserState,
} from "../types/api";

const BASE = import.meta.env.VITE_API_BASE_URL ?? "";

/** An error with a message that is safe to show, as returned by the backend. */
export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
    public readonly code: string,
    public readonly hint?: string,
    public readonly details: { field: string; message: string }[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function query(params: object): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "" || value === false) continue;
    for (const item of Array.isArray(value) ? value : [value]) search.append(key, String(item));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      ...init,
      // JSON bodies are strings; FormData (file uploads) sets its own Content-Type.
      headers:
        typeof init?.body === "string" ? { "Content-Type": "application/json", ...init.headers } : init?.headers,
    });
  } catch {
    throw new ApiError(
      "Can't reach the CareerPilot backend.",
      0,
      "backend_unreachable",
      "Start it from the backend folder with: uvicorn app.main:app --reload",
    );
  }

  if (!response.ok) {
    let body: Partial<ApiErrorBody> | null = null;
    try {
      body = (await response.json()) as ApiErrorBody;
    } catch {
      // Not JSON — e.g. the dev proxy reporting the backend is down.
    }
    if (body?.error) {
      const { message, code, hint, details } = body.error;
      throw new ApiError(message, response.status, code, hint, details ?? []);
    }
    if (response.status === 502 || response.status === 504) {
      throw new ApiError(
        "Can't reach the CareerPilot backend.",
        response.status,
        "backend_unreachable",
        "Start it from the backend folder with: uvicorn app.main:app --reload",
      );
    }
    throw new ApiError(`Request failed (HTTP ${response.status}).`, response.status, "http_error");
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  health: () => request<Health>("/api/health"),
  ollamaStatus: () => request<OllamaStatus>("/api/health/ollama"),
  ollamaTest: () => request<OllamaTestResult>("/api/health/ollama/test", { method: "POST" }),
  settings: () => request<AppSettings>("/api/settings"),
  settingsOptions: () => request<SettingsOptions>("/api/settings/options"),
  saveJobPreferences: (job_preferences: JobPreferences, match_weights?: MatchWeights) =>
    request<AppSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(match_weights ? { job_preferences, match_weights } : { job_preferences }),
    }),

  resumes: () => request<ResumeSummary[]>("/api/resumes"),
  resume: (id: number) => request<ResumeDetail>(`/api/resumes/${id}`),
  uploadResume: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<ResumeDetail>("/api/resumes/upload", { method: "POST", body: form });
  },
  parseResume: (id: number) => request<ParseResult>(`/api/resumes/${id}/parse`, { method: "POST" }),
  makeMaster: (id: number) => request<ResumeSummary>(`/api/resumes/${id}/make-master`, { method: "POST" }),
  deleteResume: (id: number) => request<void>(`/api/resumes/${id}`, { method: "DELETE" }),
  resumeFileUrl: (id: number) => `${BASE}/api/resumes/${id}/file`,

  profile: () => request<Profile>("/api/profile"),
  saveProfile: (data: ProfileData) =>
    request<Profile>("/api/profile", { method: "PUT", body: JSON.stringify({ data }) }),
  replaceProfileFromResume: (id: number) =>
    request<Profile>(`/api/profile/from-resume/${id}`, { method: "POST" }),

  jobs: (params: JobListParams = {}) => request<JobList>(`/api/jobs${query(params)}`),
  job: (id: number) => request<JobDetail>(`/api/jobs/${id}`),
  searchJobs: (body: JobSearchRequest = {}) =>
    request<SearchResult>("/api/jobs/search", { method: "POST", body: JSON.stringify(body) }),
  latestSearch: () => request<SearchResult | null>("/api/jobs/searches/latest"),
  setJobState: (id: number, user_state: UserState) =>
    request<JobDetail>(`/api/jobs/${id}`, { method: "PATCH", body: JSON.stringify({ user_state }) }),
  checkJob: (id: number) => request<JobCheck>(`/api/jobs/${id}/check`, { method: "POST" }),
  optimiseResume: (jobId: number, use_ai = true) =>
    request<ResumeVersionDetail>(`/api/jobs/${jobId}/optimise-resume`, {
      method: "POST",
      body: JSON.stringify({ use_ai }),
    }),
  resumeVersions: (jobId?: number) =>
    request<ResumeVersionSummary[]>(`/api/resume-versions${jobId ? `?job_id=${jobId}` : ""}`),
  resumeVersion: (id: number) => request<ResumeVersionDetail>(`/api/resume-versions/${id}`),
  decideChanges: (id: number, decisions: Record<string, boolean>) =>
    request<ResumeVersionDetail>(`/api/resume-versions/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ decisions }),
    }),
  approveResumeVersion: (id: number) =>
    request<ResumeVersionDetail>(`/api/resume-versions/${id}/approve`, { method: "POST" }),
  deleteResumeVersion: (id: number) => request<void>(`/api/resume-versions/${id}`, { method: "DELETE" }),
  resumeVersionDownloadUrl: (id: number) => `${BASE}/api/resume-versions/${id}/download`,
  createCoverLetter: (jobId: number, use_ai = true) =>
    request<CoverLetterDetail>(`/api/jobs/${jobId}/cover-letter`, {
      method: "POST",
      body: JSON.stringify({ use_ai }),
    }),
  coverLetters: (jobId?: number) =>
    request<CoverLetterSummary[]>(`/api/cover-letters${jobId ? `?job_id=${jobId}` : ""}`),
  coverLetter: (id: number) => request<CoverLetterDetail>(`/api/cover-letters/${id}`),
  saveCoverLetter: (id: number, text: CoverLetterText) =>
    request<CoverLetterDetail>(`/api/cover-letters/${id}`, { method: "PATCH", body: JSON.stringify(text) }),
  approveCoverLetter: (id: number, confirm_unsupported = false) =>
    request<CoverLetterDetail>(`/api/cover-letters/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ confirm_unsupported }),
    }),
  deleteCoverLetter: (id: number) => request<void>(`/api/cover-letters/${id}`, { method: "DELETE" }),
  coverLetterDownloadUrl: (id: number) => `${BASE}/api/cover-letters/${id}/download`,
  applications: (params: ApplicationListParams = {}) =>
    request<ApplicationList>(`/api/applications${query(params)}`),
  application: (id: number) => request<ApplicationDetail>(`/api/applications/${id}`),
  createApplication: (body: ApplicationCreate) =>
    request<ApplicationDetail>("/api/applications", { method: "POST", body: JSON.stringify(body) }),
  updateApplication: (id: number, body: ApplicationUpdate) =>
    request<ApplicationDetail>(`/api/applications/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteApplication: (id: number) => request<void>(`/api/applications/${id}`, { method: "DELETE" }),
  dashboard: () => request<Dashboard>("/api/dashboard"),
  applyPack: (id: number) => request<ApplyPack>(`/api/applications/${id}/apply-pack`),
  fillApplication: (id: number) => request<FillReport>(`/api/applications/${id}/fill`, { method: "POST" }),
  prepPreview: (criteria: PrepCriteria) =>
    request<PrepPreview>("/api/prep-runs/preview", { method: "POST", body: JSON.stringify(criteria) }),
  startPrepRun: (criteria: PrepCriteria) =>
    request<PrepRun>("/api/prep-runs", { method: "POST", body: JSON.stringify(criteria) }),
  currentPrepRun: () => request<PrepRun | null>("/api/prep-runs/current"),
  stopPrepRun: (id: number) => request<PrepRun>(`/api/prep-runs/${id}/stop`, { method: "POST" }),
  continuePrepRun: (id: number) => request<PrepRun>(`/api/prep-runs/${id}/continue`, { method: "POST" }),
  agentInfo: () => request<AgentInfo>("/api/agent"),
  startAgent: (goal: string, previousRunId?: number, confirmChanges = true) =>
    request<AgentRun>("/api/agent/runs", {
      method: "POST",
      body: JSON.stringify(
        previousRunId
          ? { goal, previous_run_id: previousRunId, confirm_changes: confirmChanges }
          : { goal, confirm_changes: confirmChanges },
      ),
    }),
  confirmAgent: (id: number) => request<AgentRun>(`/api/agent/runs/${id}/confirm`, { method: "POST" }),
  currentAgentRun: () => request<AgentRun | null>("/api/agent/runs/current"),
  agentRun: (id: number) => request<AgentRun>(`/api/agent/runs/${id}`),
  agentRuns: () => request<AgentRunSummary[]>("/api/agent/runs"),
  stopAgent: (id: number) => request<AgentRun>(`/api/agent/runs/${id}/stop`, { method: "POST" }),
  dataSummary: () => request<DataSummary>("/api/data/summary"),
  dataExportUrl: () => `${BASE}/api/data/export`,
  deleteData: (scope: DeleteScope, confirm: string) =>
    request<DeleteResult>("/api/data/delete", { method: "POST", body: JSON.stringify({ scope, confirm }) }),
  jobMatch: (id: number) => request<Match>(`/api/jobs/${id}/match`),
  rematchJob: (id: number, use_ai: boolean) =>
    request<Match>(`/api/jobs/${id}/match`, { method: "POST", body: JSON.stringify({ use_ai }) }),
  jobSources: () => request<JobSources>("/api/jobs/sources"),
  saveJobSources: (value: JobSourceSettings) =>
    request<JobSources>("/api/jobs/sources", { method: "PUT", body: JSON.stringify(value) }),
};
