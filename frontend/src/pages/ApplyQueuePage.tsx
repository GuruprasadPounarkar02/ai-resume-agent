import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { FillReportView } from "../components/FillReportView";
import { Loading } from "../components/Loading";
import { StatusBadge } from "../components/StatusBadge";
import { SubmittedConfirm } from "../components/SubmittedConfirm";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { toApiError } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { Application, ExperienceLevel, FillReport, PrepCriteria, PrepPreview, PrepRun } from "../types/api";
import { formatDay } from "../utils/format";
import { LEVEL_LABELS } from "../utils/jobLabels";

const LEVELS: ExperienceLevel[] = ["internship", "graduate", "entry_level", "junior", "mid"];
const DEFAULT_CRITERIA: PrepCriteria = {
  min_score: 70,
  limit: 10,
  levels: [],
  resume_mode: "tailored",
  cover_letter: true,
  use_ai: true,
};
const POLL_MS = 2500;
const ACTIVE = ["running", "stopping"];

const ITEM_LABELS: Record<string, string> = {
  pending: "Waiting",
  working: "Working",
  done: "Prepared",
  skipped: "Skipped",
  failed: "Failed",
};

// ----------------------------------------------------------------------------- prepare form

/** A rough guide: a 7B model on a laptop takes a few minutes per tailored resume and about one per letter. */
export function estimate(count: number, c: PrepCriteria): string {
  if (!c.use_ai) return "Without the local model this takes a few seconds per job.";
  const perJob = (c.resume_mode === "tailored" ? 2.5 : 0) + (c.cover_letter ? 1 : 0);
  if (perJob === 0) return "This needs no model and takes a few seconds.";
  const minutes = Math.max(1, Math.round(count * perJob));
  return `With a 7B model this takes roughly ${minutes} minute${minutes === 1 ? "" : "s"}. Keep CareerPilot and Ollama running; you can leave this page.`;
}

function PreparePanel({ disabled, onStarted }: { disabled: boolean; onStarted: (run: PrepRun) => void }) {
  const [criteria, setCriteria] = useState<PrepCriteria>(DEFAULT_CRITERIA);
  const [preview, setPreview] = useState<PrepPreview | null>(null);
  const [previewError, setPreviewError] = useState<ApiError | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const requestId = useRef(0);

  useEffect(() => {
    const id = ++requestId.current;
    const timer = window.setTimeout(async () => {
      try {
        const result = await api.prepPreview(criteria);
        if (id === requestId.current) {
          setPreview(result);
          setPreviewError(null);
        }
      } catch (err) {
        if (id === requestId.current) setPreviewError(toApiError(err));
      }
    }, 300);
    return () => window.clearTimeout(timer);
  }, [criteria, disabled]);

  const set = <K extends keyof PrepCriteria>(key: K, value: PrepCriteria[K]) => setCriteria((c) => ({ ...c, [key]: value }));
  const toggleLevel = (level: ExperienceLevel) =>
    set("levels", criteria.levels.includes(level) ? criteria.levels.filter((l) => l !== level) : [...criteria.levels, level]);

  const start = async () => {
    setStarting(true);
    setError(null);
    try {
      onStarted(await api.startPrepRun(criteria));
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setStarting(false);
    }
  };

  const count = preview?.jobs.length ?? 0;
  return (
    <section className="panel" aria-labelledby="prepare-heading">
      <h2 id="prepare-heading">Prepare applications</h2>
      <p className="field__help">
        CareerPilot picks your best-matching jobs and gets each one ready in the background: it adds it to your tracker and
        makes the resume and cover letter for you to review. It never submits anything.
      </p>
      <div className="prepare-grid">
        <div className="field field--tight">
          <label className="field__label" htmlFor="prep-score">
            Minimum match score: {criteria.min_score}
          </label>
          <input
            id="prep-score"
            type="range"
            min={0}
            max={100}
            step={5}
            value={criteria.min_score}
            onChange={(e) => set("min_score", Number(e.target.value))}
          />
        </div>
        <div className="field field--tight">
          <label className="field__label" htmlFor="prep-limit">
            Most jobs to prepare
          </label>
          <input
            id="prep-limit"
            type="number"
            className="input input--narrow"
            min={1}
            max={25}
            value={criteria.limit}
            onChange={(e) => set("limit", Math.max(1, Math.min(25, Number(e.target.value) || 1)))}
          />
        </div>
      </div>

      <fieldset className="field field--tight">
        <legend className="field__label">Levels</legend>
        <div className="chips">
          {LEVELS.map((level) => (
            <label key={level} className="chip">
              <input type="checkbox" checked={criteria.levels.includes(level)} onChange={() => toggleLevel(level)} />
              <span>{LEVEL_LABELS[level]}</span>
            </label>
          ))}
        </div>
        <p className="field__help">{criteria.levels.length ? "Only these levels." : "None ticked: any level."}</p>
      </fieldset>

      <fieldset className="field field--tight resume-choice">
        <legend className="field__label">Resume to send</legend>
        <label className="check-label">
          <input
            type="radio"
            name="prep-resume"
            checked={criteria.resume_mode === "tailored"}
            onChange={() => set("resume_mode", "tailored")}
          />
          <span>
          A tailored resume for each job <span className="muted">(you review the changes for each one)</span>
        </span>
        </label>
        <label className="check-label">
          <input
            type="radio"
            name="prep-resume"
            checked={criteria.resume_mode === "original"}
            onChange={() => set("resume_mode", "original")}
          />
          <span>
          My original resume <span className="muted">(as uploaded, unchanged; quicker)</span>
        </span>
        </label>
      </fieldset>

      <div className="field field--tight prepare-options">
        <label className="check-label">
          <input type="checkbox" checked={criteria.cover_letter} onChange={(e) => set("cover_letter", e.target.checked)} />
          Write a cover letter for each job
        </label>
        <label className="check-label">
          <input type="checkbox" checked={criteria.use_ai} onChange={(e) => set("use_ai", e.target.checked)} />
          <span>
          Use my local AI <span className="muted">(off: letters start from the template and resumes are only reordered)</span>
        </span>
        </label>
      </div>

      {previewError ? (
        <ErrorNotice error={previewError} onRetry={() => setCriteria({ ...criteria })} />
      ) : !preview ? (
        <Loading label="Finding matching jobs…" />
      ) : (
        <div className="prepare-preview" aria-live="polite">
          <p>
            <strong>
              {count} job{count === 1 ? "" : "s"}
            </strong>{" "}
            will be prepared
            {preview.skipped_tracked > 0 && `, leaving out ${preview.skipped_tracked} already in your tracker`}.
          </p>
          {count > 0 && (
            <ol className="prepare-preview__list">
              {preview.jobs.map((j) => (
                <li key={j.job_id}>
                  <Link to={`/jobs/${j.job_id}`}>{j.job_title}</Link>
                  <span className="muted">
                    {" "}
                    · {j.company} · {j.match_score}%
                  </span>
                </li>
              ))}
            </ol>
          )}
          {count > 0 && <p className="field__help">{estimate(count, criteria)}</p>}
        </div>
      )}
      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}
      <button type="button" className="button" onClick={start} disabled={disabled || starting || count === 0}>
        {starting ? "Starting…" : count ? `Prepare ${count} application${count === 1 ? "" : "s"}` : "Prepare applications"}
      </button>
      {disabled && <p className="field__help">Another run is in progress. Stop it or wait for it to finish.</p>}
    </section>
  );
}

// ----------------------------------------------------------------------------- run progress

function RunPanel({
  run,
  onStop,
  onContinue,
  busy,
}: {
  run: PrepRun;
  onStop: () => void;
  onContinue: () => void;
  busy: boolean;
}) {
  const finished = run.counts.done + run.counts.skipped + run.counts.failed;
  const percent = run.total ? Math.round((finished / run.total) * 100) : 0;
  const active = ACTIVE.includes(run.status);
  return (
    <section className="panel run-panel" aria-labelledby="run-heading">
      <div className="run-panel__head">
        <h2 id="run-heading">
          {active ? "Preparing applications" : run.status === "completed" ? "Last run finished" : "Last run stopped"}
        </h2>
        <div className="button-row">
          {run.status === "running" && (
            <button type="button" className="button button--danger-solid" onClick={onStop} disabled={busy}>
              Stop
            </button>
          )}
          {run.status === "stopping" && (
            <button type="button" className="button" disabled>
              Stopping…
            </button>
          )}
          {run.can_continue && (
            <button type="button" className="button" onClick={onContinue} disabled={busy}>
              Continue ({run.counts.pending} left)
            </button>
          )}
        </div>
      </div>
      <div
        className="progress-bar"
        role="progressbar"
        aria-label="Applications prepared"
        aria-valuemin={0}
        aria-valuemax={run.total}
        aria-valuenow={finished}
      >
        <span style={{ width: `${percent}%` }} />
      </div>
      <p className="run-panel__summary" aria-live="polite">
        {finished} of {run.total} done · {run.counts.done} prepared
        {run.counts.skipped > 0 && ` · ${run.counts.skipped} skipped`}
        {run.counts.failed > 0 && ` · ${run.counts.failed} failed`}
        {run.current && (
          <>
            {" "}
            · now: <strong>{run.current.job_title}</strong> — {run.current.step || "starting"}
          </>
        )}
      </p>
      {run.message && <p className="field__help">{run.message}</p>}
      {run.status === "stopping" && (
        <p className="field__help">It stops before the next call to your local model. The job in progress is undone.</p>
      )}
      <details className="run-items" open={active}>
        <summary>Jobs in this run</summary>
        <ol className="plain-list">
          {run.items.map((item) => (
            <li key={item.id} className={`run-item run-item--${item.status}`}>
              <span className="run-item__status">{ITEM_LABELS[item.status]}</span>
              <span>
                {item.application_id ? <Link to={`/applications/${item.application_id}`}>{item.job_title}</Link> : item.job_title}
                <span className="muted"> · {item.company}</span>
                {item.status === "working" && item.step && <span className="muted"> — {item.step}</span>}
                {item.message && <span className="run-item__message">{item.message}</span>}
              </span>
            </li>
          ))}
        </ol>
      </details>
    </section>
  );
}

// ----------------------------------------------------------------------------- queue

function QueueCard({ app, onChanged }: { app: Application; onChanged: () => void }) {
  const [filling, setFilling] = useState(false);
  const [report, setReport] = useState<FillReport | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const r = app.readiness;

  const fill = async () => {
    setFilling(true);
    setError(null);
    try {
      setReport(await api.fillApplication(app.id));
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setFilling(false);
    }
  };
  const useOriginal = async () => {
    setBusy(true);
    try {
      await api.updateApplication(app.id, { resume_choice: "original" });
      onChanged();
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="queue-card">
      <div className="queue-card__head">
        <div>
          <Link to={`/applications/${app.id}`} className="queue-card__title">
            {app.job_title}
          </Link>
          <p className="muted">
            {app.company}
            {app.match_score !== null && ` · ${app.match_score}% match`}
            {app.deadline && ` · deadline ${formatDay(app.deadline)}`}
            {app.applied_on && ` · applied ${formatDay(app.applied_on)}`}
          </p>
        </div>
        <StatusBadge status={app.status} />
      </div>
      {r.state !== "applied" && r.state !== "closed" && (
        <ul className="plain-list ready-list">
          <li className={r.resume === "ready" ? "is-ready" : "is-todo"}>
            <span aria-hidden="true">{r.resume === "ready" ? "✓" : "•"}</span>
            {app.resume_choice === "original" ? "Original resume" : "Tailored resume"}
            {r.resume === "draft" && app.resume_version && (
              <>
                {" "}
                — <Link to={`/tailored/${app.resume_version.id}`}>review and approve</Link>
              </>
            )}
            {r.resume === "missing" && " — not available"}
          </li>
          <li className={r.letter === "draft" ? "is-todo" : "is-ready"}>
            <span aria-hidden="true">{r.letter === "draft" ? "•" : "✓"}</span>
            {r.letter === "none" ? "No cover letter" : "Cover letter"}
            {r.letter === "draft" && app.cover_letter && (
              <>
                {" "}
                — <Link to={`/letters/${app.cover_letter.id}`}>review and approve</Link>
              </>
            )}
          </li>
        </ul>
      )}
      <div className="button-row">
        {r.state === "ready" && (
          <button type="button" className="button button--small" onClick={fill} disabled={filling || !app.apply_url}>
            {filling ? "Opening…" : "Open and fill"}
          </button>
        )}
        {r.state === "needs_review" && app.resume_choice === "tailored" && r.resume !== "ready" && (
          <button type="button" className="button button--small button--quiet" onClick={useOriginal} disabled={busy}>
            Send my original resume instead
          </button>
        )}
        {(r.state === "ready" || r.state === "needs_review") && (
          <SubmittedConfirm applicationId={app.id} onDone={onChanged} />
        )}
      </div>
      {r.state === "ready" && !app.apply_url && <p className="field__help">No link to the application page.</p>}
      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}
      {report && <FillReportView report={report} />}
    </li>
  );
}

function Column({ title, help, apps, onChanged, empty }: { title: string; help: string; apps: Application[]; onChanged: () => void; empty: string }) {
  return (
    <section className="queue-column" aria-label={title}>
      <h2>
        {title} <span className="muted">({apps.length})</span>
      </h2>
      <p className="field__help">{help}</p>
      {apps.length === 0 ? (
        <p className="muted queue-empty">{empty}</p>
      ) : (
        <ul className="plain-list queue-list">
          {apps.map((a) => (
            <QueueCard key={a.id} app={a} onChanged={onChanged} />
          ))}
        </ul>
      )}
    </section>
  );
}

// ----------------------------------------------------------------------------- page

export function ApplyQueuePage() {
  useDocumentTitle("Apply queue");
  const [run, setRun] = useState<PrepRun | null | undefined>(undefined);
  const [apps, setApps] = useState<Application[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const lastFinished = useRef(-1);

  const loadApps = useCallback(async () => {
    try {
      setApps((await api.applications({ sort: "updated" })).items);
    } catch (err) {
      setError(toApiError(err));
    }
  }, []);

  const loadRun = useCallback(async () => {
    try {
      const current = await api.currentPrepRun();
      setRun(current);
      const finished = current ? current.counts.done + current.counts.skipped + current.counts.failed : 0;
      if (finished !== lastFinished.current) {
        lastFinished.current = finished;
        void loadApps();
      }
    } catch (err) {
      setError(toApiError(err));
    }
  }, [loadApps]);

  useEffect(() => {
    void loadRun();
    void loadApps();
  }, [loadRun, loadApps]);

  const active = !!run && ACTIVE.includes(run.status);
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => void loadRun(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [active, loadRun]);

  const act = async (action: () => Promise<PrepRun>) => {
    setBusy(true);
    setError(null);
    try {
      setRun(await action());
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const open = (apps ?? []).filter((a) => a.readiness.state === "needs_review" || a.readiness.state === "ready");
  const review = open.filter((a) => a.readiness.state === "needs_review");
  const ready = open.filter((a) => a.readiness.state === "ready");
  const applied = (apps ?? []).filter((a) => a.readiness.state === "applied").slice(0, 10);

  return (
    <div className="page page--wide">
      <header className="page__header">
        <h1>Apply queue</h1>
        <p className="lede">
          Get many applications ready at once, review them when it suits you, then let the assistant fill each form while you
          check and submit it yourself.
        </p>
      </header>
      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}

      <div className="queue-top">
        <PreparePanel disabled={active} onStarted={(r) => setRun(r)} />
        {run === undefined ? (
          <Loading />
        ) : run ? (
          <RunPanel
            run={run}
            busy={busy}
            onStop={() => act(() => api.stopPrepRun(run.id))}
            onContinue={() => act(() => api.continuePrepRun(run.id))}
          />
        ) : (
          <section className="panel">
            <h2>How it works</h2>
            <ol className="how-it-works">
              <li>Choose your settings and press Prepare. You can leave the page; it carries on in the background.</li>
              <li>Press Stop at any time. The job in progress is undone, and Continue picks up where it stopped.</li>
              <li>Review each tailored resume and cover letter, and approve them.</li>
              <li>Press Open and fill. A browser window opens with the form filled in and your documents attached.</li>
              <li>Answer the questions left for you, press Submit on the site, then tell CareerPilot you submitted it.</li>
            </ol>
          </section>
        )}
      </div>

      {apps === null ? (
        <Loading label="Loading your queue…" />
      ) : (
        <div className="queue-board">
          <Column
            title="Needs your review"
            help="Approve the tailored resume and cover letter, or switch to your original resume."
            apps={review}
            onChanged={loadApps}
            empty="Nothing to review."
          />
          <Column
            title="Ready to apply"
            help="Open and fill, check the form, then submit it on the site yourself."
            apps={ready}
            onChanged={loadApps}
            empty="Nothing ready yet."
          />
          <Column
            title="Applied"
            help="The most recent ten. The full list is under Applications."
            apps={applied}
            onChanged={loadApps}
            empty="No applications sent yet."
          />
        </div>
      )}
    </div>
  );
}
