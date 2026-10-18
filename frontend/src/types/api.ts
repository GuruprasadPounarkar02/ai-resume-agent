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

// ---------------------------------------------------------------- resumes & profile

export type ParseStatus = "not_started" | "parsed" | "partial" | "failed";

export interface ResumeSummary {
  id: number;
  original_filename: string;
  file_type: "pdf" | "docx";
  size_bytes: number;
  page_count: number | null;
  text_length: number;
  parse_status: ParseStatus;
  parse_error: string | null;
  parsed_model: string | null;
  parsed_at: string | null;
  is_master: boolean;
  created_at: string;
}

export interface ResumeDetail extends ResumeSummary {
  extracted_text: string;
  parsed_profile: ProfileData | null;
}

export interface ParseResult {
  resume: ResumeDetail;
  profile_updated: boolean;
  profile_note: string | null;
}

/** Server-computed provenance; ignored by the server when sent back. */
export interface Evidence {
  verified: boolean;
  evidence: string | null;
  source_section: string | null;
  warnings: string[];
}

export type SkillCategory =
  | "programming_language"
  | "framework"
  | "ml_ai"
  | "data"
  | "cloud_devops"
  | "database"
  | "tool"
  | "soft"
  | "other";

export interface Skill extends Evidence {
  name: string;
  category: SkillCategory;
  user_confirmed: boolean;
  origin: "resume" | "keyword" | "user";
  found_in_sections: string[];
}

export interface Contact {
  email: string;
  phone: string;
  location: string;
  linkedin: string;
  github: string;
  website: string;
}

export interface Education extends Evidence {
  institution: string;
  qualification: string;
  field_of_study: string;
  location: string;
  start_date: string;
  end_date: string;
  grade: string;
  highlights: string[];
}

export interface Experience extends Evidence {
  employer: string;
  job_title: string;
  location: string;
  start_date: string;
  end_date: string;
  technologies: string[];
  highlights: string[];
}

export interface Project extends Evidence {
  name: string;
  start_date: string;
  end_date: string;
  description: string;
  technologies: string[];
  highlights: string[];
  link: string;
}

export interface Certification extends Evidence {
  name: string;
  issuer: string;
  date: string;
}

export interface Language {
  language: string;
  proficiency: string;
}

export interface ProfileData {
  full_name: string;
  headline: string;
  summary: string;
  contact: Contact;
  skills: Skill[];
  education: Education[];
  experience: Experience[];
  projects: Project[];
  certifications: Certification[];
  achievements: string[];
  languages: Language[];
}

export interface NewerReading {
  resume_id: number;
  resume_filename: string;
  parsed_at: string;
  reason: "reread" | "different_master";
}

export interface Profile {
  exists: boolean;
  status: "none" | "draft" | "confirmed";
  source_resume_id: number | null;
  source_resume_filename: string | null;
  data: ProfileData;
  updated_at: string | null;
  unverified_skill_count: number;
  newer_reading?: NewerReading | null;
}

// ---------------------------------------------------------------- jobs

export type UserState = "new" | "shortlisted" | "dismissed";
export type ExperienceLevel = "internship" | "graduate" | "entry_level" | "junior" | "mid" | "senior" | "unknown";
export type RunStatus = "ok" | "partial" | "error" | "skipped" | "not_configured" | "disabled";

export interface JobSource {
  id: string;
  name: string;
  description: string;
  homepage: string;
  terms_url: string;
  attribution: string;
  coverage: string;
  requires_key: boolean;
  key_env_vars: string[];
  key_configured: boolean;
  enabled: boolean;
  can_check_single_job: boolean;
  daily_cap: number;
  min_interval_minutes: number;
  requests_last_24h: number;
  last_request_at: string | null;
}

export interface JobSources {
  sources: JobSource[];
  greenhouse_boards: string[];
  lever_sites: string[];
}

export interface JobSourceSettings {
  enabled: Record<string, boolean>;
  greenhouse_boards: string[];
  lever_sites: string[];
}

export interface DuplicateListing {
  id: number;
  source: string;
  source_name: string;
  source_url: string;
}

export interface Job {
  id: number;
  source: string;
  source_name: string;
  attribution: string;
  title: string;
  company: string;
  location: string;
  country: string;
  work_mode: "" | "remote" | "hybrid" | "onsite";
  remote_scope: string;
  employment_type: string;
  experience_level: ExperienceLevel;
  level_reason: string;
  years_required: number | null;
  salary_text: string;
  posted_at: string | null;
  first_seen_at: string;
  last_seen_at: string;
  last_checked_at: string | null;
  closing_date: string | null;
  status: "active" | "closed" | "unknown";
  status_note: string;
  apply_url: string;
  source_url: string;
  user_state: UserState;
  description_preview: string;
  has_visa_mention: boolean;
  also_listed_on: DuplicateListing[];
}

export interface JobDetail extends Job {
  description: string;
  description_is_snippet: boolean;
  tags: string[];
  visa_mentions: string[];
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string;
  salary_is_estimate: boolean;
  source_updated_at: string | null;
  source_board: string;
  can_check: boolean;
  duplicate_of_id: number | null;
}

export interface JobFacets {
  countries: Record<string, number>;
  sources: Record<string, number>;
  levels: Record<string, number>;
  work_modes: Record<string, number>;
}

export interface JobList {
  items: Job[];
  total: number;
  limit: number;
  offset: number;
  facets: JobFacets;
}

export interface JobListParams {
  q?: string;
  country?: string | string[];
  level?: string;
  work_mode?: string;
  source?: string;
  state?: "active" | "new" | "shortlisted" | "dismissed" | "all";
  include_closed?: boolean;
  posted_within_days?: number;
  found_since_run?: string;
  sort?: "posted" | "found";
  limit?: number;
  offset?: number;
}

export interface SourceRun {
  source: string;
  source_name: string;
  status: RunStatus;
  message: string;
  notes: string[];
  queries: string[];
  requests_made: number;
  fetched_count: number;
  kept_count: number;
  new_count: number;
  updated_count: number;
  closed_count: number;
}

export interface SearchResult {
  run_id: string;
  started_at: string;
  finished_at: string;
  roles: string[];
  countries: string[];
  sources: SourceRun[];
  total_new: number;
  total_kept: number;
}

export interface JobSearchRequest {
  sources?: string[];
  exclude_senior?: boolean;
  title_filter?: boolean;
}

export interface JobCheck {
  result: "open" | "closed" | "not_supported" | "error";
  message: string;
  job: JobDetail;
}
