import type { Application, ApplicationDetail, ApplicationList, Dashboard } from "../types/api";

export function application(overrides: Partial<Application> = {}): Application {
  return {
    id: 3,
    job_id: 1,
    job_title: "Graduate Python Developer",
    company: "Harbour Analytics",
    location: "London, United Kingdom",
    apply_url: "https://example.com/apply",
    status: "shortlisted",
    status_label: "Shortlisted",
    applied_on: null,
    deadline: "2026-11-30",
    interview_at: null,
    follow_up_on: null,
    notes: "",
    resume_version: null,
    cover_letter: null,
    resume_choice: "original",
    readiness: { state: "ready", resume: "ready", letter: "none", todo: [] },
    prep_run_id: null,
    job_status: "active",
    match_score: 82,
    follow_up_due: false,
    deadline_soon: false,
    deadline_passed: false,
    created_at: "2026-10-18T10:00:00Z",
    updated_at: "2026-10-18T10:00:00Z",
    ...overrides,
  };
}

export function applicationDetail(overrides: Partial<ApplicationDetail> = {}): ApplicationDetail {
  return {
    ...application(),
    events: [
      {
        id: 1,
        kind: "created",
        from_status: null,
        to_status: "shortlisted",
        message: "Started tracking as Shortlisted",
        created_at: "2026-10-18T10:00:00Z",
      },
    ],
    suggestion: null,
    resume_versions: [],
    cover_letters: [],
    ...overrides,
  };
}

export function applicationList(items: Application[]): ApplicationList {
  const counts = {
    discovered: 0,
    shortlisted: 0,
    resume_generated: 0,
    ready_to_review: 0,
    applied: 0,
    assessment: 0,
    interview: 0,
    offer: 0,
    rejected: 0,
    withdrawn: 0,
  };
  for (const i of items) counts[i.status] += 1;
  return { items, total: items.length, counts };
}

export function dashboard(overrides: Partial<Dashboard> = {}): Dashboard {
  return {
    has_profile: true,
    jobs: { total: 48, new_this_week: 12, shortlisted: 5 },
    applications: {
      tracked: 4,
      by_status: {
        discovered: 0,
        shortlisted: 1,
        resume_generated: 0,
        ready_to_review: 0,
        applied: 1,
        assessment: 0,
        interview: 1,
        offer: 0,
        rejected: 1,
        withdrawn: 0,
      },
      submitted: 3,
      interviews: 2,
      offers: 0,
      active: 3,
    },
    queue: { needs_review: 2, ready: 1, run_status: null, run_done: 0, run_total: 0 },
    upcoming: [
      {
        application_id: 3,
        job_title: "Graduate Python Developer",
        company: "Harbour Analytics",
        kind: "interview",
        date: "2026-10-22",
        time: "14:30",
        overdue: false,
      },
      {
        application_id: 4,
        job_title: "Junior Data Engineer",
        company: "Contoso",
        kind: "follow_up",
        date: "2026-10-16",
        time: null,
        overdue: true,
      },
    ],
    activity: [
      { kind: "application", at: "2026-10-18T10:00:00Z", text: "Graduate Python Developer at Harbour Analytics: now Interview", link: "/applications/3" },
      { kind: "search", at: "2026-10-17T10:00:00Z", text: "Job search: 30 matching listings, 12 new", link: "/jobs" },
    ],
    ...overrides,
  };
}

export function prepRun(overrides: Partial<import("../types/api").PrepRun> = {}): import("../types/api").PrepRun {
  return {
    id: 1,
    status: "running",
    criteria: { min_score: 70, limit: 3, levels: [], resume_mode: "tailored", cover_letter: true, use_ai: true },
    message: "",
    counts: { pending: 1, working: 1, done: 1, skipped: 0, failed: 0 },
    total: 3,
    current: {
      id: 2,
      position: 1,
      job_id: 2,
      job_title: "Junior Backend Engineer",
      company: "Contoso",
      match_score: 81,
      status: "working",
      step: "Tailoring your resume",
      message: "",
      application_id: null,
      started_at: "2026-10-25T12:00:00Z",
      finished_at: null,
    },
    items: [
      { id: 1, position: 0, job_id: 1, job_title: "Graduate Python Developer", company: "Harbour Analytics", match_score: 90, status: "done", step: "", message: "Ready to review: tailored resume v1 and cover letter v1.", application_id: 3, started_at: null, finished_at: null },
      { id: 2, position: 1, job_id: 2, job_title: "Junior Backend Engineer", company: "Contoso", match_score: 81, status: "working", step: "Tailoring your resume", message: "", application_id: null, started_at: null, finished_at: null },
      { id: 3, position: 2, job_id: 3, job_title: "Python Developer Intern", company: "Fabrikam", match_score: 75, status: "pending", step: "", message: "", application_id: null, started_at: null, finished_at: null },
    ],
    can_continue: false,
    created_at: "2026-10-25T12:00:00Z",
    started_at: "2026-10-25T12:00:00Z",
    finished_at: null,
    ...overrides,
  };
}

export const preview = {
  jobs: [
    { job_id: 1, job_title: "Graduate Python Developer", company: "Harbour Analytics", match_score: 90, experience_level: "graduate" },
    { job_id: 2, job_title: "Junior Backend Engineer", company: "Contoso", match_score: 81, experience_level: "junior" },
  ],
  skipped_tracked: 1,
  total_matching: 3,
};

export const applyPack = {
  resume: { kind: "original" as const, name: "cv.pdf", ready: true },
  cover_letter: null,
  answers: [{ question: "Email", answer: "alex.morgan@example.com" }],
  ask_yourself: [{ question: "Right to work and visa sponsorship", note: "Only you can answer this." }],
  apply_url: "https://boards.greenhouse.io/acme/jobs/1",
  assistant_available: true,
  assistant_message: "Ready.",
  can_fill: true,
  why_not: [] as string[],
};

export const fillReport = {
  url: "https://boards.greenhouse.io/acme/jobs/1",
  form_found: true,
  filled: [{ label: "Email", what: "Email" }],
  uploaded: [{ label: "Resume/CV", what: "Resume: cv.pdf" }],
  needs_you: [{ label: "Will you require visa sponsorship?", reason: "Answer this yourself." }],
  optional_left: 2,
  message: "Filled 2 fields. 1 needs you (outlined in orange). Check everything, then press Submit yourself.",
};
