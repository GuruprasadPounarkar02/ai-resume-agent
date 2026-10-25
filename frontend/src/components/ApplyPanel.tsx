import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toApiError, useApi } from "../hooks/useApi";
import { useElapsed } from "../hooks/useElapsed";
import { api, type ApiError } from "../services/api";
import type { ApplicationDetail, FillReport, ResumeChoice } from "../types/api";
import { ErrorNotice } from "./ErrorNotice";
import { FillReportView } from "./FillReportView";
import { Loading } from "./Loading";

interface Props {
  app: ApplicationDetail;
  busy: boolean;
  onChange: (body: { resume_choice?: ResumeChoice; resume_version_id?: number | null }, message: string) => void;
  onSubmitted: () => void;
}

/** On an application: which resume to send, what's ready, and Open and fill. */
export function ApplyPanel({ app, busy, onChange, onSubmitted }: Props) {
  const pack = useApi(() => api.applyPack(app.id));
  const [filling, setFilling] = useState(false);
  const [report, setReport] = useState<FillReport | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const elapsed = useElapsed(filling);

  // The pack depends on the application (resume choice, approvals): refresh when it changes.
  const signature = `${app.resume_choice}-${app.resume_version?.id}-${app.resume_version?.status}-${app.cover_letter?.id}-${app.cover_letter?.status}-${app.status}-${app.apply_url}`;
  useEffect(() => {
    pack.reload();
  }, [signature]);

  const fill = async () => {
    setFilling(true);
    setError(null);
    setReport(null);
    try {
      setReport(await api.fillApplication(app.id));
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setFilling(false);
    }
  };

  const applied = app.readiness.state === "applied";
  const versions = app.resume_versions;
  const firstApproved = versions.find((v) => v.status === "approved") ?? versions[0];

  return (
    <section className="panel" aria-labelledby="apply-heading">
      <h2 id="apply-heading">Apply</h2>
      {app.job_id !== null && (
        <fieldset className="field field--tight resume-choice">
          <legend className="field__label">Resume to send</legend>
          <label className="check-label">
            <input
              type="radio"
              name="resume-choice"
              checked={app.resume_choice === "original"}
              disabled={busy || applied}
              onChange={() => onChange({ resume_choice: "original" }, "You'll send your original resume.")}
            />
            <span>
            My original resume <span className="muted">(as uploaded, unchanged)</span>
          </span>
          </label>
          <label className="check-label">
            <input
              type="radio"
              name="resume-choice"
              checked={app.resume_choice === "tailored"}
              disabled={busy || applied}
              onChange={() =>
                onChange(
                  { resume_choice: "tailored", resume_version_id: app.resume_version?.id ?? firstApproved?.id ?? null },
                  "You'll send a tailored resume.",
                )
              }
            />
            A tailored resume for this job
          </label>
          {app.resume_choice === "tailored" && versions.length === 0 && (
            <p className="field__help">
              No tailored resume yet. Create one on the <Link to={`/jobs/${app.job_id}`}>job page</Link>.
            </p>
          )}
        </fieldset>
      )}

      {pack.error ? (
        <ErrorNotice error={pack.error} onRetry={pack.reload} />
      ) : !pack.data ? (
        <Loading label="Checking what's ready…" />
      ) : (
        <>
          <ul className="plain-list ready-list">
            <li className={pack.data.resume.ready ? "is-ready" : "is-todo"}>
              <span aria-hidden="true">{pack.data.resume.ready ? "✓" : "•"}</span>
              Resume: {pack.data.resume.name || (pack.data.resume.kind === "original" ? "not uploaded" : "none linked")}
              {!pack.data.resume.ready && pack.data.resume.name && " (needs approval)"}
            </li>
            <li className={!pack.data.cover_letter || pack.data.cover_letter.ready ? "is-ready" : "is-todo"}>
              <span aria-hidden="true">{!pack.data.cover_letter || pack.data.cover_letter.ready ? "✓" : "•"}</span>
              Cover letter: {pack.data.cover_letter ? pack.data.cover_letter.name : "none (optional)"}
              {pack.data.cover_letter && !pack.data.cover_letter.ready && " (needs approval)"}
            </li>
          </ul>
          {!applied && pack.data.why_not.length > 0 && (
            <div className="notice notice--draft">
              <p className="notice__message">Before the assistant can fill the form:</p>
              <ul className="plain-list todo-list">
                {pack.data.why_not.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </div>
          )}
          {!applied && (
            <div className="button-row">
              <button type="button" className="button" disabled={!pack.data.can_fill || filling || busy} onClick={fill}>
                {filling ? `Opening the form… ${elapsed}s` : "Open and fill"}
              </button>
              <button type="button" className="button button--quiet" onClick={onSubmitted} disabled={busy}>
                I submitted it
              </button>
            </div>
          )}
          <p className="field__help">
            Opens the application page in a separate browser window on this computer, fills in your details and attaches
            your documents, then stops. You check it and press Submit yourself.
          </p>
          {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}
          {report && <FillReportView report={report} />}
          {pack.data.answers.length > 0 && (
            <details className="answer-sheet">
              <summary>What the assistant fills in, and what it leaves for you</summary>
              <dl className="facts">
                {pack.data.answers.map((a) => (
                  <div key={a.question}>
                    <dt>{a.question}</dt>
                    <dd>{a.answer}</dd>
                  </div>
                ))}
              </dl>
              <h4>Always left for you</h4>
              <ul className="plain-list">
                {pack.data.ask_yourself.map((a) => (
                  <li key={a.question}>
                    <strong>{a.question}</strong> <span className="muted">— {a.note}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </section>
  );
}
