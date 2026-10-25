import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { ApplicationPanel } from "../components/ApplicationPanel";
import { CoverLetterPanel } from "../components/CoverLetterPanel";
import { MatchPanel } from "../components/MatchPanel";
import { TailorPanel } from "../components/TailorPanel";
import { toApiError, useApi } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { JobCheck, JobDetail, UserState } from "../types/api";
import { formatAge, formatDate, formatDay } from "../utils/format";
import { LEVEL_LABELS, otherListings, workModeText } from "../utils/jobLabels";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

export function JobDetailPage() {
  const { id } = useParams();
  const jobId = Number(id);
  const state = useApi(() => api.job(jobId));
  useDocumentTitle(state.data ? `${state.data.title}${state.data.company ? ` at ${state.data.company}` : ""}` : "Job");
  const [job, setJob] = useState<JobDetail | null>(null);
  const [check, setCheck] = useState<JobCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [actionError, setActionError] = useState<ApiError | null>(null);

  useEffect(() => {
    if (state.data) setJob(state.data);
  }, [state.data]);

  if (state.error) {
    return (
      <div className="page">
        <p className="back-link">
          <Link to="/jobs">← All jobs</Link>
        </p>
        <ErrorNotice error={state.error} onRetry={state.reload} />
      </div>
    );
  }
  if (!job) {
    return (
      <div className="page">
        <Loading />
      </div>
    );
  }

  const setUserState = async (next: UserState) => {
    setActionError(null);
    try {
      setJob(await api.setJobState(job.id, next));
    } catch (err) {
      setActionError(toApiError(err));
    }
  };

  const runCheck = async () => {
    setChecking(true);
    setActionError(null);
    try {
      const result = await api.checkJob(job.id);
      setCheck(result);
      setJob(result.job);
    } catch (err) {
      setActionError(toApiError(err));
    } finally {
      setChecking(false);
    }
  };

  const closed = job.status === "closed";
  const { otherSites, otherLocations } = otherListings(job);
  const shortlisted = job.user_state === "shortlisted";
  const dismissed = job.user_state === "dismissed";
  const sourceShort = job.source_name.replace(/ boards$/, "");

  const facts: [string, ReactNode][] = [
    ["Location", job.location || <span className="muted">Not stated</span>],
    ["Country", job.country || <span className="muted">Not stated</span>],
    ["Work mode", workModeText(job)],
    [
      "Level",
      <>
        {LEVEL_LABELS[job.experience_level]}
        {job.level_reason && <span className="muted"> ({job.level_reason})</span>}
      </>,
    ],
    ["Employment type", job.employment_type || <span className="muted">Not stated</span>],
    ["Salary", job.salary_text || <span className="muted">Not stated</span>],
    ["Posted", job.posted_at ? formatDay(job.posted_at) : <span className="muted">Not given by the source</span>],
  ];
  if (job.closing_date) facts.push(["Closing date", formatDay(job.closing_date)]);
  if (job.source_updated_at && !job.posted_at) facts.push(["Updated by the company", formatDay(job.source_updated_at)]);

  return (
    <div className="page page--wide job-detail">
      <p className="back-link">
        <Link to="/jobs">← All jobs</Link>
      </p>
      <header className="page__header">
        <h1>{job.title}</h1>
        <p className="lede">{job.company || "Company not stated"}</p>
      </header>

      {closed && (
        <div className="notice notice--warn" role="status">
          <p className="notice__message">This job looks closed.</p>
          {job.status_note && <p className="notice__hint">{job.status_note}</p>}
        </div>
      )}
      {check && check.result !== "closed" && (
        <div className={`notice ${check.result === "open" ? "notice--success" : "notice--draft"}`} role="status">
          <p className="notice__message">{check.message}</p>
        </div>
      )}
      {actionError && <ErrorNotice error={actionError} />}

      <div className="job-detail__grid">
        <div className="job-detail__main">
          <MatchPanel jobId={job.id} />
          {job.visa_mentions.length > 0 && (
            <section className="panel visa-panel" aria-labelledby="visa-heading">
              <h2 id="visa-heading">What the listing says about visas</h2>
              <ul className="plain-list">
                {job.visa_mentions.map((m) => (
                  <li key={m}>
                    <blockquote>{m}</blockquote>
                  </li>
                ))}
              </ul>
              <p className="field__help">
                Quoted from the listing. CareerPilot doesn't guess whether a job offers sponsorship; check with the
                employer.
              </p>
            </section>
          )}

          <section className="panel" aria-labelledby="desc-heading">
            <h2 id="desc-heading">Description</h2>
            {job.description_is_snippet && (
              <p className="notice notice--draft notice__message">
                {job.source_name} only shares a short extract.{" "}
                {job.can_check ? "Use “Check if still open” to load the full text, or " : ""}
                <a href={job.source_url || job.apply_url} target="_blank" rel="noopener noreferrer">
                  read the full listing
                </a>
                .
              </p>
            )}
            {job.description ? (
              <div className="job-description">{job.description}</div>
            ) : (
              <p className="muted">The source didn't include a description.</p>
            )}
            {job.tags.length > 0 && (
              <ul className="job-tags" aria-label="Tags from the listing">
                {job.tags.map((t) => (
                  <li key={t} className="job-tag">
                    {t}
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>

        <aside className="job-detail__side">
          <section className="panel" aria-labelledby="actions-heading">
            <h2 id="actions-heading" className="visually-hidden">
              Actions
            </h2>
            <div className="job-detail__actions">
              {job.apply_url && (
                <a className="button" href={job.apply_url} target="_blank" rel="noopener noreferrer">
                  Apply on {sourceShort} <span aria-hidden="true">↗</span>
                  <span className="visually-hidden"> (opens in a new tab)</span>
                </a>
              )}
              <button
                type="button"
                className="button button--quiet"
                aria-pressed={shortlisted}
                onClick={() => setUserState(shortlisted ? "new" : "shortlisted")}
              >
                {shortlisted ? "Remove from shortlist" : "Shortlist"}
              </button>
              <button
                type="button"
                className="button button--quiet"
                onClick={() => setUserState(dismissed ? "new" : "dismissed")}
              >
                {dismissed ? "Restore" : "Not interested"}
              </button>
              {job.can_check ? (
                <button type="button" className="button button--quiet" onClick={runCheck} disabled={checking}>
                  {checking ? "Checking…" : "Check if still open"}
                </button>
              ) : null}
            </div>
            <p className="field__help">CareerPilot never submits applications. You apply on the original site.</p>
          </section>

          <ApplicationPanel jobId={job.id} application={job.application ?? null} />
          <TailorPanel jobId={job.id} />
          <CoverLetterPanel jobId={job.id} />

          <section className="panel" aria-labelledby="facts-heading">
            <h2 id="facts-heading">Details</h2>
            <dl className="facts">
              {facts.map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section className="panel" aria-labelledby="fresh-heading">
            <h2 id="fresh-heading">Where this came from</h2>
            <dl className="facts">
              <div>
                <dt>Source</dt>
                <dd>
                  <a href={job.source_url || job.apply_url} target="_blank" rel="noopener noreferrer">
                    {job.attribution}
                  </a>
                </dd>
              </div>
              {otherSites.length > 0 && (
                <div>
                  <dt>Also listed on</dt>
                  <dd>
                    <ul className="plain-list">
                      {job.also_listed_on
                        .filter((d) => d.source !== job.source)
                        .map((d) => (
                          <li key={d.id}>
                            <a href={d.source_url} target="_blank" rel="noopener noreferrer">
                              {d.source_name}
                            </a>
                          </li>
                        ))}
                    </ul>
                  </dd>
                </div>
              )}
              {otherLocations.length > 0 && (
                <div>
                  <dt>Same advert, other locations</dt>
                  <dd>
                    <ul className="plain-list">
                      {otherLocations.map((d) => (
                        <li key={d.id}>
                          <a href={d.source_url} target="_blank" rel="noopener noreferrer">
                            {d.location || d.source_name}
                          </a>
                        </li>
                      ))}
                    </ul>
                  </dd>
                </div>
              )}
              <div>
                <dt>First found</dt>
                <dd>{formatDate(job.first_seen_at)}</dd>
              </div>
              <div>
                <dt>Last seen in search results</dt>
                <dd>
                  {formatDate(job.last_seen_at)} ({formatAge(job.last_seen_at)})
                </dd>
              </div>
              <div>
                <dt>Last checked with the source</dt>
                <dd>
                  {job.last_checked_at ? (
                    formatDate(job.last_checked_at)
                  ) : job.can_check ? (
                    <span className="muted">Not checked yet</span>
                  ) : (
                    <span className="muted">{job.source_name} can't confirm single jobs; open the listing</span>
                  )}
                </dd>
              </div>
            </dl>
          </section>
        </aside>
      </div>
    </div>
  );
}
