import type { DuplicateListing, ExperienceLevel, Job, RunStatus } from "../types/api";
import type { StatusKind } from "../components/StatusMark";

export const LEVEL_LABELS: Record<ExperienceLevel, string> = {
  internship: "Internship",
  graduate: "Graduate",
  entry_level: "Entry-level",
  junior: "Junior",
  mid: "Mid-level",
  senior: "Senior",
  unknown: "Level not stated",
};

export const WORK_MODE_LABELS: Record<string, string> = {
  remote: "Remote",
  hybrid: "Hybrid",
  onsite: "On-site",
  "": "Work mode not stated",
};

export const RUN_STATUS: Record<RunStatus, { kind: StatusKind; label: string }> = {
  ok: { kind: "go", label: "Searched" },
  partial: { kind: "caution", label: "Partly searched" },
  error: { kind: "fault", label: "Failed" },
  skipped: { kind: "idle", label: "Not searched" },
  not_configured: { kind: "idle", label: "Needs a key" },
  disabled: { kind: "idle", label: "Turned off" },
};

export function workModeText(job: Pick<Job, "work_mode" | "remote_scope">): string {
  if (job.work_mode === "remote") {
    if (job.remote_scope === "europe") return "Remote (Europe)";
    if (job.remote_scope === "worldwide") return "Remote (worldwide)";
  }
  return WORK_MODE_LABELS[job.work_mode] ?? job.work_mode;
}

/** Splits a job's other listings into copies on other sites and the same advert posted for other towns. */
export function otherListings(job: Pick<Job, "source" | "also_listed_on">): {
  otherSites: string[];
  otherLocations: DuplicateListing[];
} {
  const otherSites = [
    ...new Set(job.also_listed_on.filter((d) => d.source !== job.source).map((d) => d.source_name)),
  ];
  const otherLocations = job.also_listed_on.filter((d) => d.source === job.source);
  return { otherSites, otherLocations };
}
