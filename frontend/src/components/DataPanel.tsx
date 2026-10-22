import { useState } from "react";
import { toApiError, useApi } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { DataSummary, DeleteScope } from "../types/api";
import { formatBytes } from "../utils/format";
import { ErrorNotice } from "./ErrorNotice";
import { Loading } from "./Loading";

interface Action {
  scope: DeleteScope;
  title: string;
  detail: (d: DataSummary) => string;
  count: (d: DataSummary) => number;
  danger?: boolean;
}

const ACTIONS: Action[] = [
  {
    scope: "generated_files",
    title: "Delete generated DOCX files",
    detail: (d) =>
      `${d.generated.files} file${d.generated.files === 1 ? "" : "s"} (${formatBytes(d.generated.bytes)}). ` +
      "Tailored resumes and cover letters stay; their DOCX is made again when you download it.",
    count: (d) => d.generated.files,
  },
  {
    scope: "untracked_jobs",
    title: "Delete job listings you haven't acted on",
    detail: (d) =>
      `${d.jobs_untracked} of ${d.jobs} listings. Keeps shortlisted jobs, tracked jobs and jobs with a tailored resume or cover letter. You can search again any time.`,
    count: (d) => d.jobs_untracked,
  },
  {
    scope: "applications",
    title: "Delete all applications",
    detail: (d) => `${d.applications} tracked, with their notes and history. Jobs and documents stay.`,
    count: (d) => d.applications,
  },
  {
    scope: "documents",
    title: "Delete all tailored resumes and cover letters",
    detail: (d) =>
      `${d.tailored_resumes} tailored resume${d.tailored_resumes === 1 ? "" : "s"} and ${d.cover_letters} cover letter${d.cover_letters === 1 ? "" : "s"}, with their files. Your master resume stays.`,
    count: (d) => d.tailored_resumes + d.cover_letters,
  },
  {
    scope: "everything",
    title: "Delete everything",
    detail: () =>
      "Resumes and their files, your profile, jobs, tailored resumes, cover letters, applications and saved settings. CareerPilot goes back to how it was when first installed. API keys in backend/.env aren't touched.",
    count: (d) => d.resumes + d.jobs + d.applications + d.tailored_resumes + d.cover_letters + (d.has_profile ? 1 : 0),
    danger: true,
  },
];

/** Settings → Your data: what's stored, export, and deletion. */
export function DataPanel() {
  const summary = useApi(api.dataSummary);
  const [open, setOpen] = useState<DeleteScope | null>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [done, setDone] = useState("");

  const run = async (action: Action) => {
    setBusy(true);
    setError(null);
    try {
      const result = await api.deleteData(action.scope, "DELETE");
      const rows = Object.values(result.rows).reduce((a, b) => a + b, 0);
      setDone(
        `${action.title.replace(/^Delete/, "Deleted")}: ${rows} record${rows === 1 ? "" : "s"}` +
          (result.files ? ` and ${result.files} file${result.files === 1 ? "" : "s"}` : "") +
          " removed.",
      );
      setOpen(null);
      setTyped("");
      summary.reload();
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const d = summary.data;
  return (
    <section className="panel panel--full" aria-labelledby="data-heading">
      <h2 id="data-heading">Your data</h2>
      <p className="field__help">
        Everything is stored on this computer only, in the data folder below. Nothing here is sent anywhere.
      </p>
      {summary.error ? (
        <ErrorNotice error={summary.error} onRetry={summary.reload} />
      ) : !d ? (
        <Loading label="Counting what's stored…" />
      ) : (
        <>
          <dl className="facts data-facts">
            <div>
              <dt>Data folder</dt>
              <dd>
                <code>{d.data_folder}</code>
              </dd>
            </div>
            <div>
              <dt>Resumes</dt>
              <dd>
                {d.resumes} uploaded ({formatBytes(d.uploads.bytes)}){d.has_profile && ", with your profile"}
              </dd>
            </div>
            <div>
              <dt>Jobs</dt>
              <dd>{d.jobs} listings</dd>
            </div>
            <div>
              <dt>Documents</dt>
              <dd>
                {d.tailored_resumes} tailored resumes, {d.cover_letters} cover letters ({d.generated.files} DOCX files,{" "}
                {formatBytes(d.generated.bytes)})
              </dd>
            </div>
            <div>
              <dt>Applications</dt>
              <dd>{d.applications} tracked</dd>
            </div>
            {d.database_bytes !== null && (
              <div>
                <dt>Database</dt>
                <dd>{formatBytes(d.database_bytes)}</dd>
              </div>
            )}
          </dl>

          <h3 className="data-subheading">Export</h3>
          <p className="field__help">
            A JSON file with your profile, settings, resume text, applications (with notes and history), tailored
            resumes, cover letters and the jobs you've acted on. It doesn't include the uploaded files or API keys.
            Keep it somewhere private.
          </p>
          <a className="button button--quiet" href={api.dataExportUrl()} download>
            Download my data (JSON)
          </a>

          <h3 className="data-subheading">Delete</h3>
          <p className="field__help">Deleting can't be undone. Export first if you might want it back.</p>
          {done && (
            <p className="notice notice--success" role="status">
              {done}
            </p>
          )}
          {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}
          <ul className="plain-list data-actions">
            {ACTIONS.map((action) => {
              const count = action.count(d);
              const isOpen = open === action.scope;
              return (
                <li key={action.scope} className={`data-action${action.danger ? " data-action--danger" : ""}`}>
                  <div>
                    <p className="data-action__title">{action.title}</p>
                    <p className="field__help">{action.detail(d)}</p>
                  </div>
                  {!isOpen ? (
                    <button
                      type="button"
                      className={`button button--small ${action.danger ? "button--danger-solid" : "button--quiet button--danger"}`}
                      disabled={count === 0 || busy}
                      onClick={() => {
                        setOpen(action.scope);
                        setTyped("");
                        setDone("");
                      }}
                    >
                      {count === 0 ? "Nothing to delete" : "Delete…"}
                    </button>
                  ) : (
                    <form
                      className="data-confirm"
                      onSubmit={(e) => {
                        e.preventDefault();
                        if (typed === "DELETE") void run(action);
                      }}
                    >
                      <label htmlFor={`confirm-${action.scope}`}>
                        Type <strong>DELETE</strong> to confirm
                      </label>
                      <input
                        id={`confirm-${action.scope}`}
                        className="input"
                        value={typed}
                        autoComplete="off"
                        autoFocus
                        onChange={(e) => setTyped(e.target.value)}
                      />
                      <div className="button-row">
                        <button type="submit" className="button button--small button--danger-solid" disabled={typed !== "DELETE" || busy}>
                          {busy ? "Deleting…" : "Delete"}
                        </button>
                        <button type="button" className="button button--small button--quiet" onClick={() => setOpen(null)}>
                          Cancel
                        </button>
                      </div>
                    </form>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}
