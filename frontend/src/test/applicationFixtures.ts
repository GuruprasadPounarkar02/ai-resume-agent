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
