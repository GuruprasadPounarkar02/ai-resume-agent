import { useEffect, useState, type FormEvent } from "react";
import { ChipToggleGroup } from "../components/ChipToggleGroup";
import { DataPanel } from "../components/DataPanel";
import { ErrorNotice } from "../components/ErrorNotice";
import { JobSourcesPanel } from "../components/JobSourcesPanel";
import { TagInput } from "../components/TagInput";
import { toApiError, useApi } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { JobPreferences, MatchWeights, RoleLevel, WorkMode } from "../types/api";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

const LEVEL_LABELS: Record<RoleLevel, string> = {
  graduate: "Graduate",
  fresher: "Fresher",
  junior: "Junior",
  entry_level: "Entry-level",
  internship: "Internship",
};

const MODE_LABELS: Record<WorkMode, string> = { remote: "Remote", hybrid: "Hybrid", onsite: "On-site" };

const DEFAULT_WEIGHTS: MatchWeights = { skills: 40, experience: 30, role_fit: 20, location: 10 };
const WEIGHT_FIELDS: { key: keyof MatchWeights; label: string; help: string }[] = [
  { key: "skills", label: "Skills", help: "Skills the listing names that your resume shows" },
  { key: "experience", label: "Experience and projects", help: "Where those skills appear, and years of experience" },
  { key: "role_fit", label: "Role and level", help: "Job title and seniority against your targets" },
  { key: "location", label: "Location and work mode", help: "Country, remote region and work mode" },
];

type SaveState = { phase: "idle" } | { phase: "saving" } | { phase: "saved" } | { phase: "failed"; error: ApiError };

export function SettingsPage() {
  useDocumentTitle("Settings");
  const settings = useApi(api.settings);
  const options = useApi(api.settingsOptions);
  const ollama = useApi(api.ollamaStatus);
  const [prefs, setPrefs] = useState<JobPreferences | null>(null);
  const [weights, setWeights] = useState<MatchWeights>(DEFAULT_WEIGHTS);
  const [save, setSave] = useState<SaveState>({ phase: "idle" });

  useEffect(() => {
    if (settings.data) {
      setPrefs(settings.data.job_preferences);
      if (settings.data.match_weights) setWeights(settings.data.match_weights);
    }
  }, [settings.data]);

  const weightTotal = weights.skills + weights.experience + weights.role_fit + weights.location;
  const setWeight = (key: keyof MatchWeights, value: number) => {
    setWeights((w) => ({ ...w, [key]: Number.isFinite(value) ? Math.max(0, Math.min(100, Math.round(value))) : 0 }));
    setSave({ phase: "idle" });
  };

  const update = <K extends keyof JobPreferences>(key: K, value: JobPreferences[K]) => {
    setPrefs((p) => (p ? { ...p, [key]: value } : p));
    setSave({ phase: "idle" });
  };

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!prefs || weightTotal !== 100) return;
    setSave({ phase: "saving" });
    try {
      const saved = await api.saveJobPreferences(prefs, weights);
      setPrefs(saved.job_preferences);
      if (saved.match_weights) setWeights(saved.match_weights);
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
        <p className="lede">
          Choose what CareerPilot searches for, where it looks and which local model it uses, and manage the data it
          keeps on this computer.
        </p>
      </header>

      <div className="settings-grid">
        <section className="panel" aria-labelledby="ai-heading">
          <h2 id="ai-heading">Local AI</h2>
          {!ai ? (
            <Loading />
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
            <Loading />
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

              <fieldset className="field weights">
                <legend className="field__label">How the match score is weighted</legend>
                <p className="field__help">
                  Each part is scored 0–100 and counts for the share you set here. The parts must add up to 100. These
                  are starting points, not a proven measure of hiring success.
                </p>
                <div className="weights__grid">
                  {WEIGHT_FIELDS.map((f) => (
                    <div key={f.key} className="weights__item">
                      <label htmlFor={`w-${f.key}`}>{f.label}</label>
                      <div className="weights__input">
                        <input
                          id={`w-${f.key}`}
                          className="input"
                          type="number"
                          min={0}
                          max={100}
                          step={5}
                          value={weights[f.key]}
                          aria-describedby={`w-${f.key}-help`}
                          onChange={(e) => setWeight(f.key, Number(e.target.value))}
                        />
                        <span aria-hidden="true">%</span>
                      </div>
                      <span id={`w-${f.key}-help`} className="weights__help">
                        {f.help}
                      </span>
                    </div>
                  ))}
                </div>
                <p className={`weights__total${weightTotal === 100 ? "" : " weights__total--bad"}`} role="status">
                  Total: {weightTotal}%{weightTotal === 100 ? "" : " — must be 100%"}
                </p>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => {
                    setWeights(DEFAULT_WEIGHTS);
                    setSave({ phase: "idle" });
                  }}
                >
                  Reset to 40 / 30 / 20 / 10
                </button>
              </fieldset>

              {save.phase === "failed" && (
                <div className="notice notice--fault" role="alert">
                  <p className="notice__message">{save.error.message}</p>
                  {save.error.details.length > 0 && (
                    <ul className="plain-list">
                      {save.error.details.map((d) => (
                        <li key={d.field + d.message}>
                          {d.field.replace("job_preferences.", "").replace("match_weights", "weights")}:{" "}
                          {d.message.replace(/^Value error, /, "")}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              <div className="form-actions">
                <button type="submit" className="button" disabled={save.phase === "saving" || weightTotal !== 100}>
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
        <DataPanel />
      </div>
    </div>
  );
}
