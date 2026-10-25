import type { FillReport } from "../types/api";

/** What the browser assistant did on the application page. */
export function FillReportView({ report }: { report: FillReport }) {
  return (
    <div className={`fill-report notice ${report.form_found ? "notice--success" : "notice--warn"}`} role="status">
      <p className="notice__message">{report.message}</p>
      {report.form_found && (
        <div className="fill-report__cols">
          {(report.filled.length > 0 || report.uploaded.length > 0) && (
            <div>
              <h4>Filled in</h4>
              <ul className="plain-list">
                {report.uploaded.map((f, n) => (
                  <li key={`u${n}`}>{f.what}</li>
                ))}
                {report.filled.map((f, n) => (
                  <li key={`f${n}`}>
                    {f.what} <span className="muted">({f.label})</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {report.needs_you.length > 0 && (
            <div>
              <h4>Left for you</h4>
              <ul className="plain-list">
                {report.needs_you.map((n, i) => (
                  <li key={`n${i}`}>
                    <strong>{n.label}</strong> <span className="muted">— {n.reason}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
      <p className="notice__hint">
        The form is open in the assistant's browser window. Nothing has been sent. Check every field, then press the
        site's Submit button yourself.
      </p>
    </div>
  );
}
