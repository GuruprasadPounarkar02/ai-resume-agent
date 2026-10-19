import { Link } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { useApi } from "../hooks/useApi";
import { api } from "../services/api";
import { formatDate } from "../utils/format";

export function CoverLettersPage() {
  const state = useApi(() => api.coverLetters());
  return (
    <div className="page page--wide">
      <header className="page__header">
        <h1>Cover letters</h1>
        <p className="lede">Each letter is written for one job. CareerPilot never sends them; you do.</p>
      </header>
      {state.error ? (
        <ErrorNotice error={state.error} onRetry={state.reload} />
      ) : !state.data ? (
        <p className="muted">Loading…</p>
      ) : state.data.length === 0 ? (
        <div className="empty">
          <p>No cover letters yet. Open a job and choose “Draft cover letter”.</p>
          <Link className="button button--quiet" to="/jobs">
            Go to Jobs
          </Link>
        </div>
      ) : (
        <ul className="version-list">
          {state.data.map((l) => (
            <li key={l.id} className="version-item">
              <div>
                <Link to={`/letters/${l.id}`} className="version-item__title">
                  {l.job_title}
                  {l.company && ` · ${l.company}`} <span className="muted">v{l.version}</span>
                </Link>
                <p className="muted">
                  {formatDate(l.created_at)} · {l.word_count} words ·{" "}
                  {l.method === "ai" ? `drafted by ${l.model ?? "your local model"}` : "from the template"}
                </p>
              </div>
              <span className={`badge${l.status === "approved" ? "" : " badge--muted"}`}>
                {l.status === "approved" ? "Approved" : "Draft"}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
