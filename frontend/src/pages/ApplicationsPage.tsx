import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { StatusBadge } from "../components/StatusBadge";
import { toApiError } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { Application, ApplicationList, ApplicationSort, ApplicationStatus } from "../types/api";
import { STAGE_GROUPS, STATUS_LABELS, STATUS_ORDER } from "../utils/applicationLabels";
import { formatDay } from "../utils/format";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

const SORTS: [ApplicationSort, string][] = [
  ["updated", "Recently updated"],
  ["deadline", "Deadline (soonest)"],
  ["follow_up", "Follow-up date"],
  ["interview", "Interview date"],
  ["applied", "Date applied (newest)"],
  ["status", "Stage"],
  ["company", "Company (A–Z)"],
];

function DateCell({ label, iso, flag, time }: { label: string; iso: string | null; flag?: string; time?: boolean }) {
  if (!iso) return null;
  const text = time ? `${formatDay(iso)}, ${iso.slice(11, 16)}` : formatDay(iso);
  return (
    <span className={`app-row__date${flag ? " is-flagged" : ""}`}>
      <span className="muted">{label}</span> {text}
      {flag && <strong> · {flag}</strong>}
    </span>
  );
}

function Row({ app }: { app: Application }) {
  return (
    <li className="app-row">
      <div className="app-row__main">
        <Link to={`/applications/${app.id}`} className="app-row__title">
          {app.job_title}
        </Link>
        <p className="muted">
          {app.company}
          {app.location && ` · ${app.location}`}
          {app.job_id === null && " · added by you"}
          {app.job_status === "closed" && " · listing closed"}
        </p>
        <p className="app-row__dates">
          <DateCell label="Applied" iso={app.applied_on} />
          <DateCell
            label="Deadline"
            iso={app.deadline}
            flag={app.deadline_passed ? "passed" : app.deadline_soon ? "soon" : undefined}
          />
          <DateCell label="Follow up" iso={app.follow_up_on} flag={app.follow_up_due ? "due" : undefined} />
          <DateCell label="Interview" iso={app.interview_at} time />
        </p>
      </div>
      <div className="app-row__side">
        <StatusBadge status={app.status} />
        {app.match_score !== null && <span className="muted">{app.match_score}% match</span>}
      </div>
    </li>
  );
}

function AddManual({ onAdded }: { onAdded: (id: number) => void }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ job_title: "", company: "", location: "", apply_url: "", deadline: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await api.createApplication({
        job_title: form.job_title,
        company: form.company,
        location: form.location,
        apply_url: form.apply_url,
        deadline: form.deadline || null,
        status: "shortlisted",
      });
      onAdded(created.id);
    } catch (err) {
      setError(toApiError(err));
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <button type="button" className="button button--quiet" onClick={() => setOpen(true)}>
        Add a job found elsewhere
      </button>
    );
  }
  const field = (key: keyof typeof form, label: string, props: Record<string, unknown> = {}) => (
    <div className="filters__field">
      <label htmlFor={`add-${key}`}>{label}</label>
      <input
        id={`add-${key}`}
        className="input"
        value={form[key]}
        onChange={(e) => setForm({ ...form, [key]: e.target.value })}
        {...props}
      />
    </div>
  );
  return (
    <form className="panel add-manual" onSubmit={submit} aria-labelledby="add-heading">
      <h2 id="add-heading">Add a job found elsewhere</h2>
      <p className="field__help">For roles you found outside CareerPilot, such as on LinkedIn or a company's own site.</p>
      <div className="add-manual__fields">
        {field("job_title", "Job title", { required: true, maxLength: 300 })}
        {field("company", "Company", { required: true, maxLength: 200 })}
        {field("location", "Location", { maxLength: 300 })}
        {field("apply_url", "Link to the listing", { type: "url", placeholder: "https://", maxLength: 1000 })}
        {field("deadline", "Deadline", { type: "date" })}
      </div>
      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}
      <div className="button-row">
        <button type="submit" className="button" disabled={busy}>
          {busy ? "Adding…" : "Add to tracker"}
        </button>
        <button type="button" className="button button--quiet" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export function ApplicationsPage() {
  useDocumentTitle("Applications");
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const statuses = params.getAll("status").filter((s): s is ApplicationStatus => STATUS_ORDER.includes(s as ApplicationStatus));
  const sort = (params.get("sort") as ApplicationSort) || "updated";
  const attention = params.get("attention") === "1";
  const q = params.get("q") ?? "";
  const [qDraft, setQDraft] = useState(q);
  const [data, setData] = useState<ApplicationList | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const requestId = useRef(0);
  const key = params.toString();

  const load = useCallback(async () => {
    const id = ++requestId.current;
    try {
      const result = await api.applications({ status: statuses, q, attention, sort });
      if (id === requestId.current) {
        setData(result);
        setError(null);
      }
    } catch (err) {
      if (id === requestId.current) setError(toApiError(err));
    }
  }, [key]);

  useEffect(() => {
    void load();
  }, [load]);

  // Search as you type, after a short pause.
  useEffect(() => {
    if (qDraft === q) return;
    const t = window.setTimeout(() => update({ q: qDraft || null }), 300);
    return () => window.clearTimeout(t);
  }, [qDraft]);

  const update = (changes: Record<string, string | string[] | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      next.delete(k);
      if (Array.isArray(v)) v.forEach((x) => next.append(k, x));
      else if (v) next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  const toggleStatus = (s: ApplicationStatus) =>
    update({ status: statuses.includes(s) ? statuses.filter((x) => x !== s) : [...statuses, s] });

  const filtered = statuses.length > 0 || attention || q;
  const tracked = data ? Object.values(data.counts).reduce((a, b) => a + b, 0) : 0;

  return (
    <div className="page page--wide">
      <header className="page__header">
        <h1>Applications</h1>
        <p className="lede">
          The jobs you're pursuing and where each one stands. You set every status; CareerPilot never applies for you.
        </p>
      </header>

      {error ? (
        <ErrorNotice error={error} onRetry={load} />
      ) : !data ? (
        <Loading />
      ) : (
        <>
          <div className="status-filter" role="group" aria-label="Filter by stage">
            {STAGE_GROUPS.map((group) => (
              <div key={group.label} className="status-filter__group">
                <span className="status-filter__label">{group.label}</span>
                <div className="chips">
                  {group.statuses.map((s) => (
                    <label key={s} className="chip">
                      <input type="checkbox" checked={statuses.includes(s)} onChange={() => toggleStatus(s)} />
                      <span>
                        {STATUS_LABELS[s]} <span className="chip__count">{data.counts[s]}</span>
                      </span>
                    </label>
                  ))}
                </div>
              </div>
            ))}
          </div>

          <form className="filters" role="search" onSubmit={(e) => e.preventDefault()}>
            <div className="filters__field filters__field--grow">
              <label htmlFor="app-q">Search roles, companies and notes</label>
              <input id="app-q" className="input" value={qDraft} onChange={(e) => setQDraft(e.target.value)} />
            </div>
            <div className="filters__field">
              <label htmlFor="app-sort">Sort by</label>
              <select id="app-sort" className="input" value={sort} onChange={(e) => update({ sort: e.target.value })}>
                {SORTS.map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
            <label className="check-label filters__check">
              <input type="checkbox" checked={attention} onChange={(e) => update({ attention: e.target.checked ? "1" : null })} />
              Needs attention
            </label>
            {filtered && (
              <button
                type="button"
                className="button button--small button--quiet filters__clear"
                onClick={() => {
                  setQDraft("");
                  update({ status: [], attention: null, q: null });
                }}
              >
                Clear filters
              </button>
            )}
          </form>

          <AddManual onAdded={(id) => navigate(`/applications/${id}`)} />

          {tracked === 0 ? (
            <div className="empty">
              <p>You aren't tracking any applications yet. Open a job and choose “Track this job”, or add one found elsewhere.</p>
              <Link className="button button--quiet" to="/jobs">
                Go to Jobs
              </Link>
            </div>
          ) : data.items.length === 0 ? (
            <p className="muted">No applications match these filters.</p>
          ) : (
            <>
              <p className="muted" aria-live="polite">
                {data.total} of {tracked} application{tracked === 1 ? "" : "s"}
              </p>
              <ul className="plain-list app-list">
                {data.items.map((app) => (
                  <Row key={app.id} app={app} />
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </div>
  );
}
