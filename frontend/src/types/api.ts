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

export interface Profile {
  exists: boolean;
  status: "none" | "draft" | "confirmed";
  source_resume_id: number | null;
  source_resume_filename: string | null;
  data: ProfileData;
  updated_at: string | null;
  unverified_skill_count: number;
}
