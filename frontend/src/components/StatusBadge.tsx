import type { ApplicationStatus } from "../types/api";
import { STATUS_LABELS, statusTone } from "../utils/applicationLabels";

export function StatusBadge({ status, prefix }: { status: ApplicationStatus; prefix?: string }) {
  return (
    <span className={`status-badge status-badge--${statusTone(status)}`}>
      {prefix && <span className="status-badge__prefix">{prefix} ·</span>}{prefix && " "}
      {STATUS_LABELS[status]}
    </span>
  );
}
