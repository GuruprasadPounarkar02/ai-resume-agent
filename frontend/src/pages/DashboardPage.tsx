import { Link } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { useApi } from "../hooks/useApi";
import { api } from "../services/api";
import type { Dashboard } from "../types/api";
import { STATUS_LABELS, STAGE_GROUPS, statusTone } from "../utils/applicationLabels";
import { formatAge, formatDay } from "../utils/format";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

const UPCOMING_LABELS = { deadline: "Deadline", follow_up: "Follow up", interview: "Interview" } as const;

function Tile({ label, value, to, note }: { label: string; value: number; to?: string; note?: string }) {
  const body = (
    <>
      <span className="stat__value">{value}</span>
      <span className="stat__label">{label}</span>
      {note && <span className="stat__note">{note}</span>}
    </>
  );
  return <li className="stat">{to ? <Link to={to}>{body}</Link> : body}</li>;
}

function Pipeline({ data }: { data: Dashboard["applications"] }) {
  if (data.tracked === 0) return null;
  return (
    <section className="panel" aria-labelledby="pipeline-heading">
      <h2 id="pipeline-heading">Applications by stage</h2>
      <div className="pipeline-bar" aria-hidden="true">
        {STAGE_GROUPS.flatMap((g) => g.statuses)
          .filter((s) => data.by_status[s] > 0)
          .map((s) => (
            <span
              key={s}
              className={`pipeline-bar__seg status-fill--${statusTone(s)}`}
              style={{ flexGrow: data.by_status[s] }}
              title={`${STATUS_LABELS[s]}: ${data.by_status[s]}`}
            />
          ))}
      </div>
      <div className="pipeline-groups">
        {STAGE_GROUPS.map((group) => (
          <div key={group.label}>
            <h3>{group.label}</h3>
            <ul className="plain-list">
              {group.statuses.map((s) => (
                <li key={s} className={data.by_status[s] ? "" : "muted"}>
                  <Link to={`/applications?status=${s}`}>
                    <span className={`dot status-fill--${statusTone(s)}`} aria-hidden="true" />
                    {STATUS_LABELS[s]}
                  </Link>{" "}
                  <strong>{data.by_status[s]}</strong>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

function QueueSummary({ queue }: { queue: Dashboard["queue"] }) {
  const running = queue.run_status === "running" || queue.run_status === "stopping";
  if (!running && queue.needs_review === 0 && queue.ready === 0 && !queue.run_status) {
    return (
      <section className="panel queue-summary" aria-labelledby="queue-heading">
        <h2 id="queue-heading">Apply queue</h2>
        <p className="muted">
          Prepare several applications at once: tailored resumes and cover letters made in the background, ready for you
          to review.
        </p>
        <Link className="button button--quiet" to="/queue">
          Prepare applications
        </Link>
      </section>
    );
  }
  return (
    <section className="panel queue-summary" aria-labelledby="queue-heading">
      <h2 id="queue-heading">Apply queue</h2>
      {running && (
        <p role="status">
          Preparing applications: {queue.run_done} of {queue.run_total} done.
        </p>
      )}
      <p>
        <strong>{queue.needs_review}</strong> to review · <strong>{queue.ready}</strong> ready to apply
      </p>
      <Link className="button button--quiet" to="/queue">
        Open the apply queue
      </Link>
    </section>
  );
}

export function DashboardPage() {
  useDocumentTitle("Dashboard");
  const state = useApi(api.dashboard);
  const ollama = useApi(api.ollamaStatus);
  const data = state.data;

  return (
    <div className="page page--wide">
      <header className="page__header">
        <h1>Dashboard</h1>
        <p className="lede">Where your search stands. Every number is counted from what's saved on this computer.</p>
      </header>

      {ollama.data && !ollama.data.ready && (
        <div className="notice notice--warn" role="status">
          <p className="notice__message">Your local AI isn't ready: {ollama.data.message}</p>
          <p className="notice__hint">
            Job search and the tracker still work. See the <Link to="/preflight">pre-flight check</Link> for what to fix.
          </p>
        </div>
      )}

      {state.error ? (
        <ErrorNotice error={state.error} onRetry={state.reload} />
      ) : !data ? (
        <Loading />
      ) : (
        <>
          {!data.has_profile && (
            <section className="panel getting-started" aria-labelledby="start-heading">
              <h2 id="start-heading">Getting started</h2>
              <ol>
                <li>
                  Check your local AI on the <Link to="/preflight">pre-flight check</Link>.
                </li>
                <li>
                  Upload your resume and review your profile in <Link to="/profile">Resume profile</Link>.
                </li>
                <li>
                  Set your target countries and roles in <Link to="/settings">Settings</Link>, then search in{" "}
                  <Link to="/jobs">Jobs</Link>.
                </li>
              </ol>
            </section>
          )}

          <h2 className="section-title">Jobs</h2>
          <ul className="stats" aria-label="Jobs">
            <Tile label="Jobs found" value={data.jobs.total} to="/jobs" />
            <Tile label="New this week" value={data.jobs.new_this_week} to="/jobs" note="not yet shortlisted or dismissed" />
            <Tile label="Shortlisted" value={data.jobs.shortlisted} to="/jobs" />
          </ul>

          <h2 className="section-title">Applications</h2>
          <ul className="stats" aria-label="Applications">
            <Tile label="Tracked" value={data.applications.tracked} to="/applications" note={`${data.applications.active} still open`} />
            <Tile
              label="Applied"
              value={data.applications.submitted}
              to="/applications?status=applied&status=assessment&status=interview&status=offer&status=rejected"
              note="including later stages"
            />
            <Tile label="Interviews" value={data.applications.interviews} to="/applications?status=interview&status=offer" />
            <Tile label="Offers" value={data.applications.offers} to="/applications?status=offer" />
          </ul>

          <QueueSummary queue={data.queue} />

          <div className="dashboard-grid">
            <div className="dashboard-grid__main">
              <Pipeline data={data.applications} />
              <section className="panel" aria-labelledby="activity-heading">
                <h2 id="activity-heading">Recent activity</h2>
                {data.activity.length === 0 ? (
                  <p className="muted">Nothing yet. Searches, tailored resumes, cover letters and application changes show up here.</p>
                ) : (
                  <ul className="plain-list activity">
                    {data.activity.map((a, n) => (
                      <li key={`${a.at}-${n}`} className={`activity__item activity__item--${a.kind}`}>
                        {a.link ? <Link to={a.link}>{a.text}</Link> : a.text}
                        <span className="muted">{formatAge(a.at)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
            <section className="panel" aria-labelledby="upcoming-heading">
              <h2 id="upcoming-heading">Coming up</h2>
              {data.upcoming.length === 0 ? (
                <p className="muted">
                  No deadlines, follow-ups or interviews in the next two weeks. Add dates to an application in the{" "}
                  <Link to="/applications">tracker</Link>.
                </p>
              ) : (
                <ul className="plain-list upcoming">
                  {data.upcoming.map((u) => (
                    <li key={`${u.application_id}-${u.kind}`} className={u.overdue ? "upcoming__item is-overdue" : "upcoming__item"}>
                      <span className="upcoming__date">
                        {formatDay(u.date)}
                        {u.time && `, ${u.time}`}
                        {u.overdue && " · overdue"}
                      </span>
                      <span className={`upcoming__kind upcoming__kind--${u.kind}`}>{UPCOMING_LABELS[u.kind]}</span>
                      <Link to={`/applications/${u.application_id}`}>
                        {u.job_title}
                        {u.company && ` · ${u.company}`}
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
