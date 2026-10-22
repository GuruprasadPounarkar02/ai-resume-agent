import { Link } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { useApi } from "../hooks/useApi";
import { api } from "../services/api";
import { formatDate } from "../utils/format";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

export function TailoredResumesPage() {
  useDocumentTitle("Tailored resumes");
  const state = useApi(() => api.resumeVersions());
  return (
    <div className="page page--wide">
      <header className="page__header">
        <h1>Tailored resumes</h1>
        <p className="lede">
          Each version is made for one job from your reviewed profile. Your master resume is never changed.
        </p>
      </header>
      {state.error ? (
        <ErrorNotice error={state.error} onRetry={state.reload} />
      ) : !state.data ? (
        <Loading />
      ) : state.data.length === 0 ? (
        <div className="empty">
          <p>No tailored resumes yet. Open a job and choose “Create tailored resume”.</p>
          <Link className="button button--quiet" to="/jobs">
            Go to Jobs
          </Link>
        </div>
      ) : (
        <ul className="version-list">
          {state.data.map((v) => (
            <li key={v.id} className="version-item">
              <div>
                <Link to={`/tailored/${v.id}`} className="version-item__title">
                  {v.job_title}
                  {v.company && ` · ${v.company}`} <span className="muted">v{v.version}</span>
                </Link>
                <p className="muted">
                  {formatDate(v.created_at)} · {v.changes_accepted} of {v.changes_total} changes used ·{" "}
                  {v.keyword_coverage}% keyword coverage
                  {v.generation === "partial" && " · partly tailored"}
                </p>
              </div>
              <span className={`badge${v.status === "approved" ? "" : " badge--muted"}`}>
                {v.status === "approved" ? "Approved" : "Draft"}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
