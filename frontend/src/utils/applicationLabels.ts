import type { ApplicationStatus } from "../types/api";

export const STATUS_ORDER: ApplicationStatus[] = [
  "discovered",
  "shortlisted",
  "resume_generated",
  "ready_to_review",
  "applied",
  "assessment",
  "interview",
  "offer",
  "rejected",
  "withdrawn",
];

export const STATUS_LABELS: Record<ApplicationStatus, string> = {
  discovered: "Discovered",
  shortlisted: "Shortlisted",
  resume_generated: "Resume generated",
  ready_to_review: "Ready to review",
  applied: "Applied",
  assessment: "Assessment",
  interview: "Interview",
  offer: "Offer",
  rejected: "Rejected",
  withdrawn: "Withdrawn",
};

/** Saying one of these means you've applied, which CareerPilot never assumes. */
export const SUBMITTED: ApplicationStatus[] = ["applied", "assessment", "interview", "offer"];

export const STAGE_GROUPS: { label: string; statuses: ApplicationStatus[] }[] = [
  { label: "Preparing", statuses: ["discovered", "shortlisted", "resume_generated", "ready_to_review"] },
  { label: "In progress", statuses: ["applied", "assessment", "interview"] },
  { label: "Outcome", statuses: ["offer", "rejected", "withdrawn"] },
];

export type StatusTone = "prep" | "sent" | "live" | "go" | "fault" | "muted";

export function statusTone(status: ApplicationStatus): StatusTone {
  if (status === "applied") return "sent";
  if (status === "assessment" || status === "interview") return "live";
  if (status === "offer") return "go";
  if (status === "rejected") return "fault";
  if (status === "withdrawn") return "muted";
  return "prep";
}

/** Matches the backend rule: asked once, when first moving to a submitted stage. */
export function needsConfirmation(from: ApplicationStatus, to: ApplicationStatus, appliedOn: string | null): boolean {
  return SUBMITTED.includes(to) && !SUBMITTED.includes(from) && !appliedOn;
}
