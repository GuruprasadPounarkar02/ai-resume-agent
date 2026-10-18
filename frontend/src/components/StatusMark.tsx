export type StatusKind = "go" | "caution" | "fault" | "pending" | "idle";

const LABELS: Record<StatusKind, string> = {
  go: "Working",
  caution: "Needs attention",
  fault: "Not working",
  pending: "Checking",
  idle: "Not run yet",
};

/** Status glyph that never relies on colour alone: each state has its own shape. */
export function StatusMark({ kind, label }: { kind: StatusKind; label?: string }) {
  return (
    <span className={`status-mark status-mark--${kind}`} role="img" aria-label={label ?? LABELS[kind]}>
      <svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">
        {kind === "go" && (
          <>
            <circle cx="10" cy="10" r="9" />
            <path d="M5.8 10.4l2.8 2.8 5.6-6" fill="none" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
          </>
        )}
        {kind === "caution" && (
          <>
            <path d="M10 1.6l8.8 15.6H1.2z" />
            <path d="M10 7v4.6M10 14.3v.2" fill="none" strokeWidth="2.2" strokeLinecap="round" />
          </>
        )}
        {kind === "fault" && (
          <>
            <rect x="1.5" y="1.5" width="17" height="17" rx="4" />
            <path d="M6.6 6.6l6.8 6.8M13.4 6.6l-6.8 6.8" fill="none" strokeWidth="2.2" strokeLinecap="round" />
          </>
        )}
        {kind === "pending" && <circle className="status-mark__spin" cx="10" cy="10" r="7.5" fill="none" strokeWidth="2.5" />}
        {kind === "idle" && <circle cx="10" cy="10" r="7.5" fill="none" strokeWidth="2" strokeDasharray="3 3" />}
      </svg>
    </span>
  );
}
