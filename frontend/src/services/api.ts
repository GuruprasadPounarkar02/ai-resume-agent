import type {
  AppSettings,
  ApiErrorBody,
  Health,
  JobPreferences,
  OllamaStatus,
  OllamaTestResult,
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
      headers: init?.body ? { "Content-Type": "application/json", ...init.headers } : init?.headers,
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
};
