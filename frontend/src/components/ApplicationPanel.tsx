import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toApiError } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { ApplicationRef } from "../types/api";
import { ErrorNotice } from "./ErrorNotice";
import { StatusBadge } from "./StatusBadge";

/** On a job page: whether you're tracking this job, and a button to start. */
export function ApplicationPanel({ jobId, application }: { jobId: number; application: ApplicationRef | null }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  const track = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await api.createApplication({ job_id: jobId, status: "shortlisted" });
      navigate(`/applications/${created.id}`);
    } catch (err) {
      setError(toApiError(err));
      setBusy(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="application-heading">
      <h2 id="application-heading">Application</h2>
      {application ? (
        <>
          <p className="application-panel__status">
            <StatusBadge status={application.status} />
          </p>
          <Link className="button button--quiet" to={`/applications/${application.id}`}>
            Open in tracker
          </Link>
        </>
      ) : (
        <>
          <p className="field__help">
            Track this job to record its deadline, follow-ups, interviews and notes. You set each stage yourself.
          </p>
          <button type="button" className="button" onClick={track} disabled={busy}>
            {busy ? "Adding…" : "Track this job"}
          </button>
        </>
      )}
      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}
    </section>
  );
}
