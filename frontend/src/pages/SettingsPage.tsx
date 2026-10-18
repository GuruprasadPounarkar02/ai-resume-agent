import { useEffect, useState, type FormEvent } from "react";
import { ChipToggleGroup } from "../components/ChipToggleGroup";
import { ErrorNotice } from "../components/ErrorNotice";
import { JobSourcesPanel } from "../components/JobSourcesPanel";
import { TagInput } from "../components/TagInput";
import { toApiError, useApi } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { JobPreferences, RoleLevel, WorkMode } from "../types/api";

const LEVEL_LABELS: Record<RoleLevel, string> = {
  graduate: "Graduate",
  fresher: "Fresher",
  junior: "Junior",
  entry_level: "Entry-level",
  internship: "Internship",
};

const MODE_LABELS: Record<WorkMode, string> = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" };

type SaveState = { phase: "idle" } | { phase: "saving" } | { phase: "saved" } | { phase: "failed"; error: ApiError };

export function SettingsPage() {
  const settings = useApi(api.settings);
  const options = useApi(api.settingsOptions);
  const ollama = useApi(api.ollamaStatus);
  const [prefs, setPrefs] = useState<JobPreferences | null>(null);
  const [save, setSave] = useState<SaveState>({ phase: "idle" });

  useEffect(() => {
    if (settings.data) setPrefs(settings.data.job_preferences);
  }, [settings.data]);

  const update = <K extends keyof JobPreferences>(key: K, value: JobPreferences[K]) => {
    setPrefs((p) => (p ? { ...p, [key]: value } : p));
    setSave({ phase: "idle" });
  };

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!prefs) return;
    setSave({ phase: "saving" });
    try {
      const saved = await api.saveJobPreferences(prefs);
      setPrefs(saved.job_preferences);
      setSave({ phase: "saved" });
    } catch (err) {
      setSave({ phase: "failed", error: toApiError(err) });
    }
  };

  if (settings.error) {
    return (
      <div className="page">
        <header className="page__header">
          <h1>Settings</h1>
        </header>
        <ErrorNotice error={settings.error} onRetry={settings.reload} />
      </div>
    );
  }

  const ai = settings.data?.ollama;
  const status = ollama.data;

  return (
    <div className="page">
      <header className="page__header">
        <h1>Settings</h1>
        <p className="lede">Choose what CareerPilot searches for, where it looks, and which local model it uses.</p>
      </header>

      <div className="settings-grid">
        <section className="panel" aria-labelledby="ai-heading">
          <h2 id="ai-heading">Local AI</h2>
          {!ai ? (
            <p className="muted">Loading…</p>
          ) : (
            <dl className="facts">
              <div>
                <dt>Ollama address</dt>
                <dd>{ai.base_url}</dd>
              </div>
              <div>
                <dt>Model</dt>
                <dd>{ai.model ?? <span className="muted">Not set</span>}</dd>
              </div>
              <div>
                <dt>Status</dt>
                <dd>{status ? status.message : ollama.error ? ollama.error.message : "Checking…"}</dd>
              </div>
              {status && status.available_models.length > 0 && (
                <div>
                  <dt>Installed models</dt>
                  <dd>
                    <ul className="plain-list">
                      {status.available_models.map((m) => (
                        <li key={m}>{m}</li>
                      ))}
                    </ul>
                  </dd>
                </div>
              )}
            </dl>
          )}
          <p className="field__help">
            These come from <code>backend/.env</code>. Change <code>OLLAMA_MODEL</code> there and restart the
            backend to switch models.
          </p>
        </section>

        <section className="panel panel--wide" aria-labelledby="prefs-heading">
          <h2 id="prefs-heading">Job preferences</h2>
          {!prefs || !options.data ? (
            <p className="muted">Loading…</p>
          ) : (
            <form onSubmit={onSubmit} noValidate>
              <TagInput
                label="Countries"
                values={prefs.countries}
                suggestions={options.data.countries}
                placeholder="Type a country and press Enter"
                onChange={(v) => update("countries", v)}
              />
              <ChipToggleGroup
                legend="Role levels"
                options={options.data.role_levels}
                selected={prefs.role_levels}
                labelFor={(v) => LEVEL_LABELS[v]}
                onChange={(v) => update("role_levels", v)}
              />
              <TagInput
                label="Roles"
                values={prefs.role_categories}
                suggestions={options.data.role_categories}
                placeholder="Type a job title and press Enter"
                onChange={(v) => update("role_categories", v)}
              />
              <ChipToggleGroup
                legend="Work modes"
                options={options.data.work_modes}
                selected={prefs.work_modes}
                labelFor={(v) => MODE_LABELS[v]}
                onChange={(v) => update("work_modes", v)}
              />
              <TagInput
                label="Keywords"
                values={prefs.keywords}
                placeholder="e.g. FastAPI, LLM, PyTorch"
                help="Extra terms to include when searching for jobs."
                onChange={(v) => update("keywords", v)}
              />
              <div className="field">
                <label className="field__label" htmlFor="min-score">
                  Hide jobs scoring below {prefs.min_match_score}
                </label>
                <input
                  id="min-score"
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={prefs.min_match_score}
                  onChange={(e) => update("min_match_score", Number(e.target.value))}
                />
                <p className="field__help">
                  Match scores show how well your resume lines up with a job. They are not a prediction of being
                  hired.
                </p>
              </div>

              {save.phase === "failed" && (
                <div className="notice notice--fault" role="alert">
                  <p className="notice__message">{save.error.message}</p>
                  {save.error.details.length > 0 && (
                    <ul className="plain-list">
                      {save.error.details.map((d) => (
                        <li key={d.field + d.message}>
                          {d.field.replace("job_preferences.", "")}: {d.message}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              <div className="form-actions">
                <button type="submit" className="button" disabled={save.phase === "saving"}>
                  {save.phase === "saving" ? "Saving…" : "Save preferences"}
                </button>
                <span className="form-actions__status" role="status">
                  {save.phase === "saved" ? "Preferences saved" : ""}
                </span>
              </div>
            </form>
          )}
        </section>

        <JobSourcesPanel />
      </div>
    </div>
  );
}
