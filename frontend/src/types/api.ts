// Types mirror the FastAPI response schemas (see http://127.0.0.1:8000/docs).

export interface Health {
  status: "ok" | "degraded";
  app: string;
  version: string;
  environment: string;
  database_ok: boolean;
  time: string;
}

export interface OllamaStatus {
  base_url: string;
  reachable: boolean;
  ready: boolean;
  version: string | null;
  configured_model: string | null;
  model_available: boolean;
  available_models: string[];
  message: string;
  hint: string | null;
  runs_locally: boolean;
}

export interface OllamaTestResult {
  model: string;
  reply: string;
  seconds: number;
}

export type RoleLevel = "graduate" | "fresher" | "junior" | "entry_level" | "internship";
export type WorkMode = "remote" | "hybrid" | "onsite";

export interface JobPreferences {
  countries: string[];
  role_levels: RoleLevel[];
  role_categories: string[];
  keywords: string[];
  work_modes: WorkMode[];
  min_match_score: number;
}

export interface AppSettings {
  ollama: { base_url: string; model: string | null; timeout_seconds: number; note: string };
  job_preferences: JobPreferences;
  max_upload_size_mb: number;
  environment: string;
}

export interface SettingsOptions {
  role_levels: RoleLevel[];
  work_modes: WorkMode[];
  role_categories: string[];
  countries: string[];
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    hint?: string;
    details?: { field: string; message: string }[];
  };
}
