import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toApiError, useApi } from "../hooks/useApi";
import { useElapsed } from "../hooks/useElapsed";
import { api, type ApiError } from "../services/api";
import { formatDate, formatDuration } from "../utils/format";
import { ErrorNotice } from "./ErrorNotice";

/** On a job page: this job's tailored resumes, and a button to make a new one. */
export function TailorPanel({ jobId }: { jobId: number }) {
  const versions = useApi(() => api.resumeVersions(jobId));
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const elapsed = useElapsed(creating);

  const create = async () => {
    setCreating(true);
    setError(null);
    try {
      const v = await api.optimiseResume(jobId, true);
      navigate(`/tailored/${v.id}`);
    } catch (err) {
      setError(toApiError(err));
      setCreating(false);
    }
  };

  const list = versions.data ?? [];
  return (
    <section className="panel" aria-labelledby="tailor-heading">
      <h2 id="tailor-heading">Tailored resume</h2>
      <p className="field__help">
        Reorders and rewords your resume for this job, using only what your resume and profile show. You review every
        change before downloading.
      </p>
      <button type="button" className="button" onClick={create} disabled={creating}>
        {creating ? "Tailoring…" : list.length ? "Create a new version" : "Create tailored resume"}
      </button>
      {creating && (
        <p className="progress" role="status">
          Your local model is rewording the relevant parts ({formatDuration(elapsed)}). This usually takes one to three
          minutes. Keep this tab open.
        </p>
      )}
      {error && (
        <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />
      )}
      {list.length > 0 && (
        <ul className="plain-list tailor-versions">
          {list.map((v) => (
            <li key={v.id}>
              <Link to={`/tailored/${v.id}`}>Version {v.version}</Link>{" "}
              <span className="muted">
                · {v.status === "approved" ? "approved" : "draft"} · {formatDate(v.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
