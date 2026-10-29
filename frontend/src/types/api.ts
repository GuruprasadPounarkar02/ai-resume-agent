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

export interface MatchWeights {
  skills: number;
  experience: number;
  role_fit: number;
  location: number;
}

export interface AppSettings {
  ollama: { base_url: string; model: string | null; timeout_seconds: number; note: string };
  job_preferences: JobPreferences;
  match_weights: MatchWeights;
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
  /** Where this copy is advertised (one advert can be posted for several towns). */
  location: string;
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
  match: MatchSummary | null;
  /** Set when you're tracking an application for this job. */
  application?: ApplicationRef | null;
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
  has_profile: boolean;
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
  sort?: "posted" | "found" | "match";
  min_score?: number;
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

// ---------------------------------------------------------------- matching

export type Importance = "required" | "preferred" | "mentioned";

export interface MatchSummary {
  overall_score: number;
  confirmed: number;
  skills_total: number;
  required_total: number;
  required_confirmed: number;
  has_unmet: boolean;
  needs_check: boolean;
  confidence: "low" | "medium" | "high";
}

export interface SkillRequirement {
  name: string;
  importance: Importance;
  quote: string;
}

export interface TextRequirement {
  importance: Importance;
  text: string;
  level: string;
  flexible: boolean;
  topic: string;
  language: string;
  inferred: boolean;
}

export interface JobRequirements {
  skills: SkillRequirement[];
  years_required: number | null;
  years_quote: string;
  years_importance: Importance;
  education: TextRequirement[];
  certifications: TextRequirement[];
  work_authorisation: TextRequirement[];
  location: TextRequirement[];
  languages: TextRequirement[];
  responsibilities: string[];
  other: string[];
  listing_language: string;
  method: "rules" | "rules+ai";
  model: string | null;
  extracted_at: string | null;
  ai_discarded: number;
}

export interface SkillMatch {
  name: string;
  importance: Importance;
  status: "confirmed" | "partial" | "no_evidence";
  reason: string;
  evidence: string | null;
  evidence_section: string | null;
  via: string | null;
  listing_quote: string;
}

export interface EligibilityCheck {
  kind: "education" | "experience" | "work_authorisation" | "clearance" | "language" | "certification" | "location";
  status: "met" | "partial" | "unmet" | "unknown" | "check";
  importance: Importance;
  requirement: string;
  detail: string;
}

export interface ComponentScore {
  key: "skills" | "experience" | "role_fit" | "location";
  label: string;
  score: number;
  weight: number;
  points: number;
  explanation: string;
  neutral: boolean;
}

export interface Match {
  job_id: number;
  overall_score: number;
  components: ComponentScore[];
  counts: {
    skills_total: number;
    confirmed: number;
    partial: number;
    no_evidence: number;
    required_total: number;
    required_confirmed: number;
  };
  skills: SkillMatch[];
  eligibility: EligibilityCheck[];
  reasons: string[];
  actions: string[];
  confidence: "low" | "medium" | "high";
  confidence_note: string;
  requirements: JobRequirements;
  has_unmet: boolean;
  needs_check: boolean;
  candidate_experience_months: number | null;
  profile_updated_at: string | null;
  computed_at: string;
}

// ---------------------------------------------------------------- tailored resumes

export type ChangeKind = "summary" | "bullet" | "bullet_order" | "skills_order" | "projects_order" | "section_order";

export interface ResumeChange {
  id: string;
  kind: ChangeKind;
  section: string;
  target: (string | number)[];
  original: string;
  proposed: string;
  original_order: unknown[];
  proposed_order: unknown[];
  reason: string;
  requirement: string;
  evidence: string;
  accepted: boolean;
  problems: string[];
  warnings: string[];
}

export interface SkillGroup {
  label: string;
  skills: string[];
}

export interface DocEntry {
  title: string;
  subtitle: string;
  dates: string;
  location: string;
  lines: string[];
  bullets: string[];
}

export interface DocSection {
  key: string;
  heading: string;
  text: string;
  groups: SkillGroup[];
  entries: DocEntry[];
  items: string[];
}

export interface ResumeDocument {
  name: string;
  headline: string;
  contact: string[];
  sections: DocSection[];
}

export interface AtsCheck {
  key: string;
  label: string;
  status: "pass" | "warn" | "fail";
  detail: string;
  items: string[];
}

export interface AtsReport {
  checks: AtsCheck[];
  keywords: { covered: string[]; missing_required: string[]; missing_other: string[]; coverage_percent: number };
  note: string;
}

export interface ResumeVersionSummary {
  id: number;
  job_id: number | null;
  job_title: string;
  company: string;
  version: number;
  status: "draft" | "approved";
  generation: "complete" | "partial";
  generation_note: string;
  model: string | null;
  changes_total: number;
  changes_accepted: number;
  keyword_coverage: number;
  created_at: string;
  approved_at: string | null;
}

export interface ResumeVersionDetail extends ResumeVersionSummary {
  changes: ResumeChange[];
  omissions: { item: string; reason: string }[];
  document: ResumeDocument;
  master_document: ResumeDocument;
  ats: AtsReport;
  profile_changed_since: boolean;
  based_on_profile_at: string | null;
}

// ----------------------------------------------------------------------------- cover letters

export interface LetterIssue {
  sentence: string;
  kind: "unsupported" | "placeholder" | "style";
  message: string;
}

export interface CoverLetterSummary {
  id: number;
  job_id: number | null;
  job_title: string;
  company: string;
  version: number;
  status: "draft" | "approved";
  method: "ai" | "template";
  model: string | null;
  resume_version_id: number | null;
  word_count: number;
  created_at: string;
  updated_at: string;
  approved_at: string | null;
}

export interface CoverLetterDetail extends CoverLetterSummary {
  greeting: string;
  body: string;
  closing: string;
  signature: string;
  contact: string[];
  issues: LetterIssue[];
  removed: { sentence: string; reasons: string[] }[];
  coverage: { mentioned: string[]; not_mentioned: string[] };
  edited: boolean;
  generation_note: string;
  employer_note: string;
}

export interface CoverLetterText {
  greeting: string;
  body: string;
  closing: string;
  signature: string;
}

// ----------------------------------------------------------------------------- applications

export type ApplicationStatus =
  | "discovered"
  | "shortlisted"
  | "resume_generated"
  | "ready_to_review"
  | "applied"
  | "assessment"
  | "interview"
  | "offer"
  | "rejected"
  | "withdrawn";

export interface ApplicationRef {
  id: number;
  status: ApplicationStatus;
  status_label: string;
}

export interface DocumentRef {
  id: number;
  version: number;
  status: "draft" | "approved";
}

export type ResumeChoice = "original" | "tailored";

export interface Readiness {
  state: "needs_review" | "ready" | "applied" | "closed";
  resume: "ready" | "draft" | "missing";
  letter: "ready" | "draft" | "none";
  todo: string[];
}

export interface Application {
  id: number;
  job_id: number | null;
  job_title: string;
  company: string;
  location: string;
  apply_url: string;
  status: ApplicationStatus;
  status_label: string;
  applied_on: string | null;
  deadline: string | null;
  interview_at: string | null;
  follow_up_on: string | null;
  notes: string;
  resume_version: DocumentRef | null;
  cover_letter: DocumentRef | null;
  resume_choice: ResumeChoice;
  readiness: Readiness;
  prep_run_id: number | null;
  job_status: string | null;
  match_score: number | null;
  follow_up_due: boolean;
  deadline_soon: boolean;
  deadline_passed: boolean;
  created_at: string;
  updated_at: string;
}

export interface ApplicationEvent {
  id: number;
  kind: "created" | "status" | "details";
  from_status: ApplicationStatus | null;
  to_status: ApplicationStatus | null;
  message: string;
  created_at: string;
}

export interface ApplicationDetail extends Application {
  events: ApplicationEvent[];
  suggestion: { status: ApplicationStatus; reason: string } | null;
  resume_versions: DocumentRef[];
  cover_letters: DocumentRef[];
}

export interface ApplicationList {
  items: Application[];
  total: number;
  counts: Record<ApplicationStatus, number>;
}

export type ApplicationSort =
  | "updated"
  | "created"
  | "deadline"
  | "follow_up"
  | "applied"
  | "interview"
  | "company"
  | "status";

export interface ApplicationListParams {
  status?: ApplicationStatus[];
  q?: string;
  attention?: boolean;
  sort?: ApplicationSort;
  order?: "asc" | "desc";
}

export interface ApplicationCreate {
  job_id?: number;
  job_title?: string;
  company?: string;
  location?: string;
  apply_url?: string;
  status?: ApplicationStatus;
  confirm_applied?: boolean;
  applied_on?: string | null;
  deadline?: string | null;
  follow_up_on?: string | null;
  notes?: string;
}

export interface ApplicationUpdate {
  status?: ApplicationStatus;
  confirm_applied?: boolean;
  applied_on?: string | null;
  deadline?: string | null;
  interview_at?: string | null;
  follow_up_on?: string | null;
  notes?: string;
  resume_version_id?: number | null;
  cover_letter_id?: number | null;
  resume_choice?: ResumeChoice;
  job_title?: string;
  company?: string;
  location?: string;
  apply_url?: string;
}

export interface Dashboard {
  has_profile: boolean;
  jobs: { total: number; new_this_week: number; shortlisted: number };
  applications: {
    tracked: number;
    by_status: Record<ApplicationStatus, number>;
    submitted: number;
    interviews: number;
    offers: number;
    active: number;
  };
  queue: { needs_review: number; ready: number; run_status: string | null; run_done: number; run_total: number };
  upcoming: {
    application_id: number;
    job_title: string;
    company: string;
    kind: "deadline" | "follow_up" | "interview";
    date: string;
    time: string | null;
    overdue: boolean;
  }[];
  activity: { kind: "application" | "search" | "resume" | "letter"; at: string; text: string; link: string | null }[];
}

// ----------------------------------------------------------------------------- your data

export type DeleteScope = "generated_files" | "untracked_jobs" | "applications" | "documents" | "everything";

export interface DataSummary {
  data_folder: string;
  resumes: number;
  has_profile: boolean;
  jobs: number;
  jobs_untracked: number;
  tailored_resumes: number;
  cover_letters: number;
  applications: number;
  uploads: { files: number; bytes: number };
  generated: { files: number; bytes: number };
  database_bytes: number | null;
}

export interface DeleteResult {
  scope: DeleteScope;
  rows: Record<string, number>;
  files: number;
}

// ----------------------------------------------------------------------------- prepare and apply

export interface PrepCriteria {
  min_score: number;
  limit: number;
  levels: ExperienceLevel[];
  resume_mode: ResumeChoice;
  cover_letter: boolean;
  use_ai: boolean;
}

export interface PrepPreview {
  jobs: { job_id: number; job_title: string; company: string; match_score: number; experience_level: string }[];
  skipped_tracked: number;
  total_matching: number;
}

export interface PrepItem {
  id: number;
  position: number;
  job_id: number | null;
  job_title: string;
  company: string;
  match_score: number | null;
  status: "pending" | "working" | "done" | "skipped" | "failed";
  step: string;
  message: string;
  application_id: number | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface PrepRun {
  id: number;
  status: "running" | "stopping" | "stopped" | "completed" | "failed";
  criteria: PrepCriteria;
  message: string;
  counts: { pending: number; working: number; done: number; skipped: number; failed: number };
  total: number;
  current: PrepItem | null;
  items: PrepItem[];
  can_continue: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ApplyPack {
  resume: { kind: "original" | "tailored" | "cover_letter"; name: string; ready: boolean };
  cover_letter: { kind: "original" | "tailored" | "cover_letter"; name: string; ready: boolean } | null;
  answers: { question: string; answer: string }[];
  ask_yourself: { question: string; note: string }[];
  apply_url: string;
  assistant_available: boolean;
  assistant_message: string;
  can_fill: boolean;
  why_not: string[];
}

export interface FillReport {
  url: string;
  form_found: boolean;
  filled: { label: string; what: string }[];
  uploaded: { label: string; what: string }[];
  needs_you: { label: string; reason: string }[];
  optional_left: number;
  message: string;
}

// ----------------------------------------------------------------------------- AI agent (Phase 10)

export type AgentRunStatus = "running" | "stopping" | "stopped" | "completed" | "failed" | "waiting" | "question";
export type AgentStepKind = "thought" | "tool" | "check" | "answer" | "error";
export type AgentStepStatus = "ok" | "error" | "refused" | "repeat";
export type AgentLinkKind = "job" | "resume" | "letter" | "application";

export interface AgentLink {
  /** Facts written by CareerPilot for jobs in a list: company, place, score, tracker stage. */
  detail?: string;
  kind: AgentLinkKind;
  id: number;
  label: string;
}

export interface AgentStep {
  id: number;
  position: number;
  kind: AgentStepKind;
  tool: string;
  tool_label: string;
  arguments: Record<string, unknown>;
  status: AgentStepStatus;
  summary: string;
  links: AgentLink[];
  created_at: string;
}

/** What CareerPilot understood the request to be, shown before (and while) it works. */
export interface AgentIntent {
  summary: string;
  tasks: string[];
  task_labels: string[];
  changes: string[];
  change_labels: string[];
  filters: {
    roles?: string[];
    location?: string;
    countries?: string[];
    min_score?: number;
    posted_within_days?: number;
    levels?: string[];
  };
  how_many: number | null;
  all_matching: boolean;
  jobs: { id: number; label: string }[];
  question: string;
  options: string[];
  source: string;
  direct: boolean;
  /** Working memory carried through replies: what's left out and what to keep in mind. */
  memory?: {
    excluded?: { id: number; label: string }[];
    exclude_words?: string[];
    exclude_levels?: string[];
    notes?: string[];
  };
}

export interface AgentRun {
  id: number;
  goal: string;
  status: AgentRunStatus;
  message: string;
  answer: string;
  model: string;
  tool_calls: number;
  max_tool_calls: number;
  previous_run_id: number | null;
  intent?: AgentIntent | null;
  steps: AgentStep[];
  made: AgentLink[];
  created_at: string;
  finished_at: string | null;
}

export interface AgentRunSummary {
  id: number;
  goal: string;
  previous_run_id: number | null;
  status: AgentRunStatus;
  message: string;
  tool_calls: number;
  made_count: number;
  created_at: string;
  finished_at: string | null;
}

export interface AgentTool {
  name: string;
  label: string;
  description: string;
}

export interface AgentInfo {
  model: string | null;
  tools: AgentTool[];
  max_tool_calls: number;
  limits: Record<string, number>;
}
