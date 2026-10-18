import type { ExperienceLevel, Job, RunStatus } from "../types/api";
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
