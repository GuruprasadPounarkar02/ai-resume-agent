import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApplyPanel } from "../components/ApplyPanel";
import { ErrorNotice } from "../components/ErrorNotice";
import { StatusBadge } from "../components/StatusBadge";
import { toApiError, useApi } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { ApplicationDetail, ApplicationStatus, ApplicationUpdate } from "../types/api";
import { STAGE_GROUPS, STATUS_LABELS, needsConfirmation, statusTone } from "../utils/applicationLabels";
import { formatDate } from "../utils/format";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useUnsavedChanges } from "../hooks/useUnsavedChanges";

interface DatesForm {
  applied_on: string;
  deadline: string;
  interview_at: string;
  follow_up_on: string;
  notes: string;
}

function datesOf(app: ApplicationDetail): DatesForm {
  return {
    applied_on: app.applied_on ?? "",
    deadline: app.deadline ?? "",
    interview_at: app.interview_at ? app.interview_at.slice(0, 16) : "",
    follow_up_on: app.follow_up_on ?? "",
    notes: app.notes,
  };
}

export function localToday(now: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function ApplicationPage() {
  const { id } = useParams();
  const applicationId = Number(id);
  const navigate = useNavigate();
  const state = useApi(() => api.application(applicationId));
  useDocumentTitle(state.data ? `${state.data.job_title} · Application` : "Application");
  const [app, setApp] = useState<ApplicationDetail | null>(null);
  const [form, setForm] = useState<DatesForm | null>(null);
  const [pending, setPending] = useState<ApplicationStatus | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [appliedOn, setAppliedOn] = useState(localToday());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);

  useEffect(() => {
    if (state.data) {
      setApp(state.data);
      setForm(datesOf(state.data));
    }
  }, [state.data]);

  useUnsavedChanges(!!app && !!form && JSON.stringify(datesOf(app)) !== JSON.stringify(form));

  if (state.error) {
    return (
      <div className="page">
        <p className="back-link">
          <Link to="/applications">← Applications</Link>
        </p>
        <ErrorNotice error={state.error} onRetry={state.reload} />
      </div>
    );
  }
  if (!app || !form) {
    return (
      <div className="page">
        <Loading />
      </div>
    );
  }

  const send = async (body: ApplicationUpdate, message: string) => {
    setBusy(true);
    setError(null);
    setSaved("");
    try {
      const next = await api.updateApplication(app.id, body);
      setApp(next);
      setForm(datesOf(next));
      setPending(null);
      setConfirmed(false);
      setSaved(message);
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const choose = (status: ApplicationStatus) => {
    if (status === app.status) return;
    if (needsConfirmation(app.status, status, app.applied_on)) {
      setPending(status);
      setConfirmed(false);
      setAppliedOn(localToday());
      return;
    }
    void send({ status }, `Moved to ${STATUS_LABELS[status]}.`);
  };

  const saved_ = datesOf(app);
  const dirty = (Object.keys(saved_) as (keyof DatesForm)[]).some((k) => saved_[k] !== form[k]);
  const saveDates = () => {
    const body: ApplicationUpdate = {};
    if (form.deadline !== saved_.deadline) body.deadline = form.deadline || null;
    if (form.follow_up_on !== saved_.follow_up_on) body.follow_up_on = form.follow_up_on || null;
    if (form.interview_at !== saved_.interview_at) body.interview_at = form.interview_at || null;
    if (form.applied_on !== saved_.applied_on) body.applied_on = form.applied_on || null;
    if (form.notes !== saved_.notes) body.notes = form.notes;
    void send(body, "Saved.");
  };

  const remove = async () => {
    try {
      await api.deleteApplication(app.id);
      navigate("/applications");
    } catch (err) {
      setError(toApiError(err));
    }
  };

  const submittedBefore = !!app.applied_on;

  return (
    <div className="page page--wide">
      <p className="back-link">
        <Link to="/applications">← Applications</Link>
      </p>
      <header className="page__header app-header">
        <div>
          <h1>{app.job_title}</h1>
          <p className="lede">
            {app.company}
            {app.location && ` · ${app.location}`}
          </p>
        </div>
        <StatusBadge status={app.status} />
      </header>

      <div className="version-bar">
        <span className="muted">
          Tracking since {formatDate(app.created_at)}
          {app.job_id === null && " · added by you"}
          {app.match_score !== null && ` · ${app.match_score}% match`}
          {app.job_status === "closed" && " · the listing looks closed"}
        </span>
        <div className="version-bar__actions">
          {app.job_id !== null && (
            <Link className="button button--quiet" to={`/jobs/${app.job_id}`}>
              View job
            </Link>
          )}
          {app.apply_url && (
            <a className="button button--quiet" href={app.apply_url} target="_blank" rel="noopener noreferrer">
              Open listing ↗
            </a>
          )}
          {!confirmDelete ? (
            <button type="button" className="button button--quiet button--danger" onClick={() => setConfirmDelete(true)}>
              Stop tracking
            </button>
          ) : (
            <span className="confirm-inline" role="alert">
              Remove this application and its history? The job, resumes and letters are kept.{" "}
              <button type="button" className="button button--small button--danger-solid" onClick={remove}>
                Remove
              </button>{" "}
              <button type="button" className="button button--small button--quiet" onClick={() => setConfirmDelete(false)}>
                Cancel
              </button>
            </span>
          )}
        </div>
      </div>

      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}
      {saved && !error && (
        <p className="notice notice--success" role="status">
          {saved}
        </p>
      )}
      {app.suggestion && (
        <div className="notice notice--draft" role="status">
          <p className="notice__message">{app.suggestion.reason}</p>
          <button
            type="button"
            className="button button--small"
            disabled={busy}
            onClick={() => choose(app.suggestion!.status)}
          >
            Move to {STATUS_LABELS[app.suggestion.status]}
          </button>
        </div>
      )}

      <div className="app-layout">
        <div className="app-column">
          <ApplyPanel
            app={app}
            busy={busy}
            onChange={(body, message) => send(body, message)}
            onSubmitted={() => {
              choose("applied");
              document.getElementById("stage-heading")?.scrollIntoView({ block: "start" });
            }}
          />
          <section className="panel" aria-labelledby="stage-heading">
            <h2 id="stage-heading">Stage</h2>
            <div className="stage-picker">
              {STAGE_GROUPS.map((group) => (
                <div key={group.label} className="stage-picker__group" role="group" aria-label={group.label}>
                  <h3>{group.label}</h3>
                  {group.statuses.map((s) => (
                    <button
                      key={s}
                      type="button"
                      className={`stage stage--${statusTone(s)}${app.status === s ? " is-current" : ""}${pending === s ? " is-pending" : ""}`}
                      aria-pressed={app.status === s}
                      disabled={busy}
                      onClick={() => choose(s)}
                    >
                      {STATUS_LABELS[s]}
                    </button>
                  ))}
                </div>
              ))}
            </div>

            {pending && (
              <div className="confirm-applied" role="alertdialog" aria-labelledby="confirm-title">
                <p id="confirm-title" className="notice__message">
                  Mark as {STATUS_LABELS[pending]}?
                </p>
                <p className="field__help">
                  CareerPilot never submits applications. Only confirm if you have sent this one yourself.
                </p>
                <label className="check-label">
                  <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
                  I have submitted this application
                </label>
                <div className="field field--tight">
                  <label className="field__label" htmlFor="confirm-date">
                    Date applied
                  </label>
                  <input
                    id="confirm-date"
                    type="date"
                    className="input"
                    value={appliedOn}
                    max={localToday()}
                    onChange={(e) => setAppliedOn(e.target.value)}
                  />
                </div>
                <div className="button-row">
                  <button
                    type="button"
                    className="button"
                    disabled={!confirmed || busy}
                    onClick={() =>
                      send(
                        { status: pending, confirm_applied: true, applied_on: appliedOn || null },
                        `Moved to ${STATUS_LABELS[pending]}.`,
                      )
                    }
                  >
                    Confirm
                  </button>
                  <button type="button" className="button button--quiet" onClick={() => setPending(null)}>
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </section>

          <section className="panel" aria-labelledby="docs-heading">
            <h2 id="docs-heading">Documents sent</h2>
            {app.job_id === null ? (
              <p className="field__help">
                Tailored resumes and cover letters are made from jobs in your list, so they can't be linked to a job
                added by hand.
              </p>
            ) : (
              <>
                <DocSelect
                  id="link-resume"
                  label="Tailored resume"
                  current={app.resume_version?.id ?? null}
                  options={app.resume_versions}
                  disabled={busy}
                  onChange={(v) => send({ resume_version_id: v }, v ? "Tailored resume linked." : "Tailored resume unlinked.")}
                  openPath={(docId) => `/tailored/${docId}`}
                />
                <DocSelect
                  id="link-letter"
                  label="Cover letter"
                  current={app.cover_letter?.id ?? null}
                  options={app.cover_letters}
                  disabled={busy}
                  onChange={(v) => send({ cover_letter_id: v }, v ? "Cover letter linked." : "Cover letter unlinked.")}
                  openPath={(docId) => `/letters/${docId}`}
                />
                {app.resume_versions.length === 0 && app.cover_letters.length === 0 && (
                  <p className="field__help">
                    Create a tailored resume or cover letter on the <Link to={`/jobs/${app.job_id}`}>job page</Link>.
                  </p>
                )}
              </>
            )}
          </section>
        </div>

        <div className="app-column">
          <section className="panel" aria-labelledby="dates-heading">
            <h2 id="dates-heading">Dates and notes</h2>
            <div className="dates-grid">
              <DateField
                id="deadline"
                label="Application deadline"
                value={form.deadline}
                onChange={(v) => setForm({ ...form, deadline: v })}
                flag={app.deadline_passed ? "Passed" : app.deadline_soon ? "Soon" : undefined}
              />
              <DateField
                id="follow-up"
                label="Follow up on"
                value={form.follow_up_on}
                onChange={(v) => setForm({ ...form, follow_up_on: v })}
                flag={app.follow_up_due ? "Due" : undefined}
              />
              <DateField
                id="interview"
                label="Interview"
                type="datetime-local"
                value={form.interview_at}
                onChange={(v) => setForm({ ...form, interview_at: v })}
              />
              {(submittedBefore || form.applied_on) && (
                <DateField
                  id="applied-on"
                  label="Date applied"
                  value={form.applied_on}
                  onChange={(v) => setForm({ ...form, applied_on: v })}
                />
              )}
            </div>
            <div className="field field--tight">
              <label className="field__label" htmlFor="notes">
                Notes
              </label>
              <textarea
                id="notes"
                className="input"
                rows={6}
                maxLength={10000}
                value={form.notes}
                onChange={(e) => setForm({ ...form, notes: e.target.value })}
              />
              <p className="field__help">Contacts, what was discussed, what to prepare. Stays on this computer.</p>
            </div>
            <div className="button-row">
              <button type="button" className="button" disabled={!dirty || busy} onClick={saveDates}>
                {busy && dirty ? "Saving…" : "Save"}
              </button>
              {dirty && (
                <button type="button" className="button button--quiet" onClick={() => setForm(saved_)}>
                  Undo changes
                </button>
              )}
            </div>
          </section>

          <section className="panel" aria-labelledby="history-heading">
            <h2 id="history-heading">History</h2>
            <ol className="plain-list history">
              {app.events.map((e) => (
                <li key={e.id} className={`history__item history__item--${e.kind}`}>
                  <span>
                    {e.kind === "created"
                      ? e.message
                      : e.kind === "status" && e.to_status
                        ? `Moved to ${STATUS_LABELS[e.to_status]}${/ \(applied [^)]+\)$/.exec(e.message)?.[0] ?? ""}`
                        : e.message}
                  </span>
                  <span className="muted">{formatDate(e.created_at)}</span>
                </li>
              ))}
            </ol>
          </section>
        </div>
      </div>
    </div>
  );
}

function DateField({
  id,
  label,
  value,
  onChange,
  type = "date",
  flag,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: "date" | "datetime-local";
  flag?: string;
}) {
  return (
    <div className="field field--tight">
      <label className="field__label" htmlFor={id}>
        {label} {flag && <span className="date-flag">{flag}</span>}
      </label>
      <div className="date-input">
        <input id={id} type={type} className="input" value={value} onChange={(e) => onChange(e.target.value)} />
        {value && (
          <button type="button" className="button button--small button--quiet" onClick={() => onChange("")} aria-label={`Clear ${label.toLowerCase()}`}>
            Clear
          </button>
        )}
      </div>
    </div>
  );
}

function DocSelect({
  id,
  label,
  current,
  options,
  disabled,
  onChange,
  openPath,
}: {
  id: string;
  label: string;
  current: number | null;
  options: { id: number; version: number; status: string }[];
  disabled: boolean;
  onChange: (value: number | null) => void;
  openPath: (id: number) => string;
}) {
  if (options.length === 0) return null;
  return (
    <div className="field field--tight">
      <label className="field__label" htmlFor={id}>
        {label}
      </label>
      <div className="date-input">
        <select
          id={id}
          className="input"
          value={current ?? ""}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">None</option>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              Version {o.version} · {o.status === "approved" ? "approved" : "draft"}
            </option>
          ))}
        </select>
        {current && (
          <Link className="button button--small button--quiet" to={openPath(current)}>
            Open
          </Link>
        )}
      </div>
    </div>
  );
}
