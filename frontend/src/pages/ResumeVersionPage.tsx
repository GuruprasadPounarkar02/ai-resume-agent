import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AtsReportView } from "../components/AtsReportView";
import { ChangeCard } from "../components/ChangeCard";
import { ErrorNotice } from "../components/ErrorNotice";
import { ResumePreview } from "../components/ResumePreview";
import { toApiError, useApi } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { ResumeChange, ResumeVersionDetail } from "../types/api";
import { formatDate } from "../utils/format";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

type Tab = "changes" | "preview" | "ats";

export function ResumeVersionPage() {
  const { id } = useParams();
  const versionId = Number(id);
  const navigate = useNavigate();
  const state = useApi(() => api.resumeVersion(versionId));
  useDocumentTitle(state.data ? `Tailored resume v${state.data.version} · ${state.data.job_title}` : "Tailored resume");
  const [version, setVersion] = useState<ResumeVersionDetail | null>(null);
  const [tab, setTab] = useState<Tab>("changes");
  const [showMaster, setShowMaster] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    if (state.data) setVersion(state.data);
  }, [state.data]);

  if (state.error) {
    return (
      <div className="page">
        <p className="back-link">
          <Link to="/tailored">← Tailored resumes</Link>
        </p>
        <ErrorNotice error={state.error} onRetry={state.reload} />
      </div>
    );
  }
  if (!version) {
    return (
      <div className="page">
        <Loading />
      </div>
    );
  }

  const run = async (action: () => Promise<ResumeVersionDetail>) => {
    setBusy(true);
    setError(null);
    try {
      setVersion(await action());
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const decide = (decisions: Record<string, boolean>) => run(() => api.decideChanges(version.id, decisions));
  const toggle = (change: ResumeChange, accepted: boolean) => decide({ [change.id]: accepted });
  const allowed = version.changes.filter((c) => c.problems.length === 0);
  const blocked = version.changes.length - allowed.length;

  const remove = async () => {
    try {
      await api.deleteResumeVersion(version.id);
      navigate(version.job_id ? `/jobs/${version.job_id}` : "/tailored");
    } catch (err) {
      setError(toApiError(err));
    }
  };

  const approved = version.status === "approved";

  return (
    <div className="page page--wide">
      <p className="back-link">
        {version.job_id ? <Link to={`/jobs/${version.job_id}`}>← Back to the job</Link> : <Link to="/tailored">← Tailored resumes</Link>}
      </p>
      <header className="page__header">
        <h1>
          Tailored resume <span className="muted">v{version.version}</span>
        </h1>
        <p className="lede">
          For {version.job_title}
          {version.company && ` at ${version.company}`}. Your master resume and profile are never changed.
        </p>
      </header>

      <div className="version-bar">
        <span className={`badge${approved ? "" : " badge--muted"}`}>{approved ? "Approved" : "Draft"}</span>
        <span className="muted">
          Created {formatDate(version.created_at)}
          {version.model ? ` · wording by ${version.model}` : " · no AI wording"}
          {version.approved_at && ` · approved ${formatDate(version.approved_at)}`}
        </span>
        <div className="version-bar__actions">
          {approved ? (
            <a className="button" href={api.resumeVersionDownloadUrl(version.id)} download>
              Download DOCX
            </a>
          ) : (
            <button type="button" className="button" disabled={busy} onClick={() => run(() => api.approveResumeVersion(version.id))}>
              Approve
            </button>
          )}
          {!confirmDelete ? (
            <button type="button" className="button button--quiet button--danger" onClick={() => setConfirmDelete(true)}>
              Delete
            </button>
          ) : (
            <span className="confirm-inline" role="alert">
              Delete this version?{" "}
              <button type="button" className="button button--small button--danger-solid" onClick={remove}>
                Delete version
              </button>{" "}
              <button type="button" className="button button--small button--quiet" onClick={() => setConfirmDelete(false)}>
                Cancel
              </button>
            </span>
          )}
        </div>
      </div>
      {!approved && (
        <p className="field__help">Review the changes, then approve. You can download the DOCX once it's approved.</p>
      )}

      {version.generation === "partial" && version.generation_note && (
        <div className="notice notice--warn" role="status">
          <p className="notice__message">Only part of the tailoring was done.</p>
          <p className="notice__hint">{version.generation_note}</p>
        </div>
      )}
      {version.profile_changed_since && (
        <div className="notice notice--draft" role="status">
          <p className="notice__message">Your profile has changed since this version was made.</p>
          <p className="notice__hint">It still uses the profile from {formatDate(version.based_on_profile_at)}. Create a new version to use the latest.</p>
        </div>
      )}
      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}

      <div className="tabs" role="tablist" aria-label="Tailored resume">
        {(
          [
            ["changes", `Changes (${version.changes_accepted} of ${version.changes_total} used)`],
            ["preview", "Preview"],
            ["ats", `ATS check · ${version.keyword_coverage}% keywords`],
          ] as [Tab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            id={`tab-${key}`}
            aria-selected={tab === key}
            aria-controls={`panel-${key}`}
            className={`tab${tab === key ? " tab--active" : ""}`}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="tab-panel">
        {tab === "changes" && (
          <>
            {version.changes.length === 0 ? (
              <p className="muted">No changes were needed for this job.</p>
            ) : (
              <div className="changes-toolbar">
                <p>
                  {allowed.length} change{allowed.length === 1 ? "" : "s"} you can use
                  {blocked > 0 && `, ${blocked} blocked because ${blocked === 1 ? "it claims" : "they claim"} something your resume doesn't support`}.
                </p>
                <div>
                  <button
                    type="button"
                    className="button button--small button--quiet"
                    disabled={busy}
                    onClick={() => decide(Object.fromEntries(allowed.map((c) => [c.id, true])))}
                  >
                    Use all allowed
                  </button>{" "}
                  <button
                    type="button"
                    className="button button--small button--quiet"
                    disabled={busy}
                    onClick={() => decide(Object.fromEntries(allowed.map((c) => [c.id, false])))}
                  >
                    Use none
                  </button>
                </div>
              </div>
            )}
            {version.omissions.length > 0 && (
              <div className="notice notice--draft">
                <p className="notice__message">Left out of this resume</p>
                <ul className="plain-list">
                  {version.omissions.map((o) => (
                    <li key={o.item}>
                      <strong>{o.item}</strong>: {o.reason}
                    </li>
                  ))}
                </ul>
                <p className="notice__hint">
                  If you have one of these, confirm it on the <Link to="/profile">Resume profile</Link> page and create a
                  new version.
                </p>
              </div>
            )}
            <div className="changes">
              {version.changes.map((c) => (
                <ChangeCard key={c.id} change={c} busy={busy} onToggle={toggle} />
              ))}
            </div>
          </>
        )}

        {tab === "preview" && (
          <>
            <div className="segmented" role="group" aria-label="Which resume to show">
              <button type="button" aria-pressed={!showMaster} className={!showMaster ? "is-on" : ""} onClick={() => setShowMaster(false)}>
                Tailored
              </button>
              <button type="button" aria-pressed={showMaster} className={showMaster ? "is-on" : ""} onClick={() => setShowMaster(true)}>
                Master
              </button>
            </div>
            <p className="field__help">
              {showMaster
                ? "Your master resume as read into your profile, in the same template."
                : "The tailored resume with the changes you've chosen. The DOCX uses the same content."}
            </p>
            <ResumePreview
              doc={showMaster ? version.master_document : version.document}
              label={showMaster ? "Master resume" : "Tailored resume"}
            />
          </>
        )}

        {tab === "ats" && <AtsReportView report={version.ats} />}
      </div>
    </div>
  );
}
