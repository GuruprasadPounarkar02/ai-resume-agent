import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { toApiError, useApi } from "../hooks/useApi";
import { useElapsed } from "../hooks/useElapsed";
import { api, type ApiError } from "../services/api";
import { formatDate, formatDuration } from "../utils/format";
import { ErrorNotice } from "./ErrorNotice";

/** On a job page: this job's cover letters, and buttons to draft a new one. */
export function CoverLetterPanel({ jobId }: { jobId: number }) {
  const letters = useApi(() => api.coverLetters(jobId));
  const navigate = useNavigate();
  const [creating, setCreating] = useState<"ai" | "template" | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const elapsed = useElapsed(creating === "ai");

  const create = async (useAi: boolean) => {
    setCreating(useAi ? "ai" : "template");
    setError(null);
    try {
      const letter = await api.createCoverLetter(jobId, useAi);
      navigate(`/letters/${letter.id}`);
    } catch (err) {
      setError(toApiError(err));
      setCreating(null);
    }
  };

  const list = letters.data ?? [];
  return (
    <section className="panel" aria-labelledby="letter-heading">
      <h2 id="letter-heading">Cover letter</h2>
      <p className="field__help">
        Drafted from your resume and this listing. Sentences your resume doesn't support are taken out. You edit it,
        approve it and send it yourself.
      </p>
      <div className="button-row">
        <button type="button" className="button" onClick={() => create(true)} disabled={creating !== null}>
          {creating === "ai" ? "Drafting…" : list.length ? "Draft another" : "Draft cover letter"}
        </button>
        <button
          type="button"
          className="button button--quiet"
          onClick={() => create(false)}
          disabled={creating !== null}
        >
          Start from a template
        </button>
      </div>
      {creating === "ai" && (
        <p className="progress" role="status">
          Your local model is writing a draft ({formatDuration(elapsed)}). This usually takes under two minutes. Keep
          this tab open.
        </p>
      )}
      {error && (
        <>
          <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />
          {error.code.startsWith("ollama") || error.code.startsWith("model") || error.code.startsWith("llm") ? (
            <p className="field__help">You can still start from a template, which doesn't need the local model.</p>
          ) : null}
        </>
      )}
      {list.length > 0 && (
        <ul className="plain-list tailor-versions">
          {list.map((l) => (
            <li key={l.id}>
              <Link to={`/letters/${l.id}`}>Letter {l.version}</Link>{" "}
              <span className="muted">
                · {l.status === "approved" ? "approved" : "draft"} · {formatDate(l.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
