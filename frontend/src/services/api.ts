import type {
  AppSettings,
  ApiErrorBody,
  Health,
  JobPreferences,
  OllamaStatus,
  OllamaTestResult,
  ParseResult,
  Profile,
  ProfileData,
  ResumeDetail,
  ResumeSummary,
  SettingsOptions,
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
  saveJobPreferences: (job_preferences: JobPreferences) =>
    request<AppSettings>("/api/settings", {
      method: "PUT",
      body: JSON.stringify({ job_preferences }),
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
};
