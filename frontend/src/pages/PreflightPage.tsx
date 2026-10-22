import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { StatusMark, type StatusKind } from "../components/StatusMark";
import { toApiError, useApi } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { OllamaTestResult } from "../types/api";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

interface Check {
  title: string;
  kind: StatusKind;
  detail: ReactNode;
  hint?: string | null;
  action?: ReactNode;
}

type TestState =
  | { phase: "idle" }
  | { phase: "running" }
  | { phase: "done"; result: OllamaTestResult }
  | { phase: "failed"; error: ApiError };

export function PreflightPage() {
  useDocumentTitle("Pre-flight check");
  const health = useApi(api.health);
  const ollama = useApi(api.ollamaStatus);
  const [test, setTest] = useState<TestState>({ phase: "idle" });

  const recheck = () => {
    health.reload();
    ollama.reload();
    setTest({ phase: "idle" });
  };

  const runTest = async () => {
    setTest({ phase: "running" });
    try {
      setTest({ phase: "done", result: await api.ollamaTest() });
    } catch (err) {
      setTest({ phase: "failed", error: toApiError(err) });
    }
  };

  const backendUp = !!health.data && !health.error;
  const status = ollama.error ? null : ollama.data;
  const checks: Check[] = [];

  // 1. Backend
  checks.push(
    health.loading && !health.data
      ? { title: "Backend", kind: "pending", detail: "Contacting the API…" }
      : health.error
        ? { title: "Backend", kind: "fault", detail: health.error.message, hint: health.error.hint }
        : {
            title: "Backend",
            kind: "go",
            detail: `${health.data!.app} ${health.data!.version} is running (${health.data!.environment}).`,
          },
  );

  // 2. Database
  checks.push(
    !backendUp
      ? { title: "Database", kind: "idle", detail: "Waiting for the backend." }
      : health.data!.database_ok
        ? { title: "Database", kind: "go", detail: "SQLite database is connected and migrated." }
        : {
            title: "Database",
            kind: "fault",
            detail: "The backend can't open its database.",
            hint: "Check DATABASE_URL in backend/.env, then run: alembic upgrade head",
          },
  );

  // 3. Ollama
  checks.push(
    !backendUp
      ? { title: "Ollama", kind: "idle", detail: "Waiting for the backend." }
      : ollama.loading && !ollama.data
        ? { title: "Ollama", kind: "pending", detail: "Looking for Ollama…" }
        : !status
          ? { title: "Ollama", kind: "fault", detail: ollama.error?.message ?? "Status unavailable." }
          : status.reachable
            ? {
                title: "Ollama",
                kind: "go",
                detail: `Running at ${status.base_url}${status.version ? ` (version ${status.version})` : ""}.`,
              }
            : { title: "Ollama", kind: "fault", detail: status.message, hint: status.hint },
  );

  // 4. Local model
  checks.push(
    !status?.reachable
      ? { title: "Local model", kind: "idle", detail: "Waiting for Ollama." }
      : !status.configured_model
        ? { title: "Local model", kind: "caution", detail: status.message, hint: status.hint }
        : status.model_available
          ? { title: "Local model", kind: "go", detail: `${status.configured_model} is installed.` }
          : { title: "Local model", kind: "fault", detail: status.message, hint: status.hint },
  );

  // 5. Test prompt
  const ready = !!status?.ready;
  const testButton = (
    <button
      type="button"
      className="button"
      onClick={runTest}
      disabled={!ready || test.phase === "running"}
    >
      {test.phase === "running" ? "Waiting for the model…" : test.phase === "idle" ? "Run test prompt" : "Run again"}
    </button>
  );
  checks.push(
    !ready
      ? { title: "Test prompt", kind: "idle", detail: "Available once the model is installed.", action: testButton }
      : test.phase === "running"
        ? {
            title: "Test prompt",
            kind: "pending",
            detail: "The first prompt can take a while as the model loads into memory.",
            action: testButton,
          }
        : test.phase === "done"
          ? {
              title: "Test prompt",
              kind: "go",
              detail: (
                <>
                  {test.result.model} replied in {test.result.seconds.toFixed(1)}s:{" "}
                  <q className="reply">{test.result.reply}</q>
                </>
              ),
              action: testButton,
            }
          : test.phase === "failed"
            ? {
                title: "Test prompt",
                kind: "fault",
                detail: test.error.message,
                hint: test.error.hint,
                action: testButton,
              }
            : {
                title: "Test prompt",
                kind: "idle",
                detail: "Send a short prompt to confirm the model answers.",
                action: testButton,
              },
  );

  const passing = checks.filter((c) => c.kind === "go").length;

  return (
    <div className="page">
      <header className="page__header">
        <h1>Pre-flight check</h1>
        <p className="lede">
          CareerPilot needs these five things working before it can read your resume and match jobs.
        </p>
      </header>

      <section className="checklist" aria-labelledby="checklist-summary">
        <div className="checklist__bar">
          <p id="checklist-summary" className="checklist__summary" aria-live="polite">
            {passing} of {checks.length} checks passing
          </p>
          <div className="gauge" aria-hidden="true">
            {checks.map((c, i) => (
              <span key={i} className={`gauge__seg gauge__seg--${c.kind}`} />
            ))}
          </div>
          <button type="button" className="button button--quiet" onClick={recheck}>
            Check again
          </button>
        </div>

        <ol className="checks">
          {checks.map((check, i) => (
            <li key={check.title} className={`check check--${check.kind}`}>
              <span className="check__num">{i + 1}</span>
              <StatusMark kind={check.kind} />
              <div className="check__body">
                <h2 className="check__title">{check.title}</h2>
                <p className="check__detail">{check.detail}</p>
                {check.hint && <p className="check__hint">{check.hint}</p>}
              </div>
              {check.action && <div className="check__action">{check.action}</div>}
            </li>
          ))}
        </ol>
      </section>

      <section className="next">
        <h2>Next up</h2>
        <p>
          Once all checks pass, upload your resume in <Link to="/profile">Resume profile</Link>. Then set the
          countries and roles you're targeting in <Link to="/settings">Settings</Link>, and find matching roles in{" "}
          <Link to="/jobs">Jobs</Link>.
        </p>
      </section>
    </div>
  );
}
