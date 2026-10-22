import { useEffect, useState } from "react";
import { toApiError, useApi } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { JobSourceSettings } from "../types/api";
import { formatDate } from "../utils/format";
import { ErrorNotice } from "./ErrorNotice";
import { StatusMark } from "./StatusMark";
import { TagInput } from "./TagInput";
import { Loading } from "./Loading";

type SaveState = { phase: "idle" } | { phase: "saving" } | { phase: "saved" } | { phase: "failed"; error: ApiError };

/** Settings → Job sources: turn sources on/off, see key status and usage, choose company boards. */
export function JobSourcesPanel() {
  const state = useApi(api.jobSources);
  const [draft, setDraft] = useState<JobSourceSettings | null>(null);
  const [save, setSave] = useState<SaveState>({ phase: "idle" });

  useEffect(() => {
    if (state.data) {
      setDraft({
        enabled: Object.fromEntries(state.data.sources.map((s) => [s.id, s.enabled])),
        greenhouse_boards: state.data.greenhouse_boards,
        lever_sites: state.data.lever_sites,
      });
    }
  }, [state.data]);

  const loaded = Boolean(state.data);
  useEffect(() => {
    if (loaded && window.location.hash === "#job-sources") {
      document.getElementById("job-sources")?.scrollIntoView?.({ block: "start" });
    }
  }, [loaded]);

  const update = (next: Partial<JobSourceSettings>) => {
    setDraft((d) => (d ? { ...d, ...next } : d));
    setSave({ phase: "idle" });
  };

  const submit = async () => {
    if (!draft) return;
    setSave({ phase: "saving" });
    try {
      const saved = await api.saveJobSources(draft);
      setDraft({
        enabled: Object.fromEntries(saved.sources.map((s) => [s.id, s.enabled])),
        greenhouse_boards: saved.greenhouse_boards,
        lever_sites: saved.lever_sites,
      });
      setSave({ phase: "saved" });
    } catch (err) {
      setSave({ phase: "failed", error: toApiError(err) });
    }
  };

  return (
    <section className="panel panel--full" id="job-sources" aria-labelledby="sources-heading">
      <h2 id="sources-heading">Job sources</h2>
      <p className="field__help">
        CareerPilot only shows jobs these sources actually return. Keys for Adzuna and Reed are free; add them to{" "}
        <code>backend/.env</code> and restart the backend. Keys stay on your computer and are never shown here.
      </p>
      {state.error ? (
        <ErrorNotice error={state.error} onRetry={state.reload} />
      ) : !state.data || !draft ? (
        <Loading />
      ) : (
        <>
          <ul className="source-list">
            {state.data.sources.map((s) => {
              const ready = s.key_configured;
              return (
                <li key={s.id} className="source-item">
                  <label className="source-item__toggle">
                    <input
                      type="checkbox"
                      checked={draft.enabled[s.id] ?? true}
                      onChange={(e) => update({ enabled: { ...draft.enabled, [s.id]: e.target.checked } })}
                    />
                    <span className="source-item__name">{s.name}</span>
                  </label>
                  <div className="source-item__body">
                    <p>{s.description}</p>
                    <p className="source-item__meta">
                      {s.coverage} ·{" "}
                      <a href={s.terms_url || s.homepage} target="_blank" rel="noopener noreferrer">
                        terms of use
                      </a>
                    </p>
                    <p className="source-item__status">
                      {s.requires_key ? (
                        ready ? (
                          <>
                            <StatusMark kind="go" label="Key found" /> Key found in backend/.env
                          </>
                        ) : (
                          <>
                            <StatusMark kind="caution" label="Key missing" /> Needs{" "}
                            {s.key_env_vars.map((k, i) => (
                              <span key={k}>
                                {i > 0 && " and "}
                                <code>{k}</code>
                              </span>
                            ))}{" "}
                            in backend/.env
                          </>
                        )
                      ) : (
                        <>
                          <StatusMark kind="go" label="Ready" /> No key needed
                        </>
                      )}
                    </p>
                    <p className="source-item__meta">
                      {s.requests_last_24h} of {s.daily_cap} requests used in the last 24 hours
                      {s.last_request_at && ` · last asked ${formatDate(s.last_request_at)}`}
                    </p>
                  </div>
                </li>
              );
            })}
          </ul>

          <div className="grid-2 boards">
            <TagInput
              label="Greenhouse companies"
              values={draft.greenhouse_boards}
              placeholder="Board name or careers page link"
              help="The name after boards.greenhouse.io/ or job-boards.greenhouse.io/ in a company's careers page address."
              onChange={(v) => update({ greenhouse_boards: v })}
            />
            <TagInput
              label="Lever companies"
              values={draft.lever_sites}
              placeholder="Site name or careers page link"
              help="The name after jobs.lever.co/ in a company's careers page address."
              onChange={(v) => update({ lever_sites: v })}
            />
          </div>

          {save.phase === "failed" && (
            <div className="notice notice--fault" role="alert">
              <p className="notice__message">{save.error.message}</p>
              {save.error.details.length > 0 && (
                <ul className="plain-list">
                  {save.error.details.map((d) => (
                    <li key={d.field + d.message}>{d.message.replace(/^Value error, /, "")}</li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <div className="form-actions">
            <button type="button" className="button" onClick={submit} disabled={save.phase === "saving"}>
              {save.phase === "saving" ? "Saving…" : "Save job sources"}
            </button>
            <span className="form-actions__status" role="status">
              {save.phase === "saved" ? "Job sources saved" : ""}
            </span>
          </div>
        </>
      )}
    </section>
  );
}
