import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useElapsed } from "../hooks/useElapsed";
import { toApiError } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type {
  AgentInfo,
  AgentIntent,
  AgentLink,
  AgentRun,
  AgentRunStatus,
  AgentRunSummary,
  AgentStep,
} from "../types/api";
import { formatAge } from "../utils/format";

const POLL_MS = 1500;
const ACTIVE: AgentRunStatus[] = ["running", "stopping"];

const EXAMPLES = [
  "Find graduate Python roles I match well and prepare the best two for my review.",
  "Search for new jobs, then add anything scoring over 80 to my tracker.",
  "Which of my saved jobs am I the strongest match for, and why?",
  "What's waiting in my tracker, and what should I do next?",
];

const RUN_LABELS: Record<AgentRunStatus, string> = {
  running: "Working",
  stopping: "Stopping",
  stopped: "Stopped",
  completed: "Done",
  failed: "Failed",
  waiting: "Waiting for you",
  question: "Question for you",
};
const RUN_TONES: Record<AgentRunStatus, string> = {
  running: "live",
  stopping: "live",
  stopped: "muted",
  completed: "go",
  failed: "fault",
  waiting: "sent",
  question: "sent",
};
const CONFIRM_KEY = "careerpilot.agent.confirmChanges";

/** "Ask me before it makes changes", remembered in this browser (on unless turned off). */
function useConfirmChanges(): [boolean, (value: boolean) => void] {
  const [value, setValue] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(CONFIRM_KEY) !== "false";
    } catch {
      return true;
    }
  });
  const update = (next: boolean) => {
    setValue(next);
    try {
      window.localStorage.setItem(CONFIRM_KEY, String(next));
    } catch {
      // Not remembered; it still applies to this request.
    }
  };
  return [value, update];
}

/** The filters as plain words: "titles with “AI” · in London · scoring 70+". */
function filterWords(filters: AgentIntent["filters"]): string[] {
  const out: string[] = [];
  if (filters.roles?.length)
    out.push(`titles with ${filters.roles.map((r) => `“${r}”`).join(" or ")}`);
  if (filters.location) out.push(`in ${filters.location}`);
  if (filters.countries?.length) out.push(`in ${filters.countries.join(", ")}`);
  if (filters.min_score !== undefined)
    out.push(`scoring ${filters.min_score}+`);
  if (filters.posted_within_days !== undefined)
    out.push(
      filters.posted_within_days === 1
        ? "posted in the last day"
        : `posted in the last ${filters.posted_within_days} days`,
    );
  if (filters.levels?.length)
    out.push(
      `levels: ${filters.levels.map((l) => l.replace("_", " ")).join(", ")}`,
    );
  return out;
}
const STEP_LABELS: Record<AgentStep["status"], string> = {
  ok: "Done",
  error: "Failed",
  refused: "Refused",
  repeat: "Reused",
};

function linkTo(link: AgentLink): string {
  switch (link.kind) {
    case "job":
      return `/jobs/${link.id}`;
    case "resume":
      return `/tailored/${link.id}`;
    case "letter":
      return `/letters/${link.id}`;
    case "application":
      return `/applications/${link.id}`;
  }
}

/** Text with **bold** marks shown as bold (small models often answer in Markdown). */
function withBold(text: string) {
  return text
    .split(/(\*\*[^*\n]+\*\*)/g)
    .map((part, i) =>
      part.startsWith("**") && part.endsWith("**") && part.length > 4 ? (
        <strong key={i}>{part.slice(2, -2)}</strong>
      ) : (
        part
      ),
    );
}

/** The tool's arguments as short "name: value" pairs, e.g. "job_id: 12 · min_score: 70". */
function argumentText(args: Record<string, unknown>): string {
  return Object.entries(args)
    .filter(
      ([, v]) =>
        v !== null && v !== "" && !(Array.isArray(v) && v.length === 0),
    )
    .map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : String(v)}`)
    .join(" · ");
}

// ----------------------------------------------------------------------------- asking

function GoalPanel({
  info,
  disabled,
  confirmChanges,
  onConfirmChanges,
  onStarted,
}: {
  info: AgentInfo | null;
  disabled: boolean;
  confirmChanges: boolean;
  onConfirmChanges: (value: boolean) => void;
  onStarted: (run: AgentRun) => void;
}) {
  const [goal, setGoal] = useState("");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  const start = async (event: React.FormEvent) => {
    event.preventDefault();
    setStarting(true);
    setError(null);
    try {
      onStarted(await api.startAgent(goal.trim(), undefined, confirmChanges));
      setGoal("");
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setStarting(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="goal-heading">
      <h2 id="goal-heading">Ask the agent</h2>
      <form onSubmit={start}>
        <div className="field">
          <label className="field__label" htmlFor="agent-goal">
            What should it do?
          </label>
          <textarea
            id="agent-goal"
            ref={box}
            className="input"
            rows={3}
            maxLength={1000}
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            placeholder="For example: find junior backend roles in London and prepare my top match."
          />
        </div>
        <div className="agent-examples" role="group" aria-label="Examples">
          {EXAMPLES.map((text) => (
            <button
              key={text}
              type="button"
              className="agent-example"
              onClick={() => {
                setGoal(text);
                box.current?.focus();
              }}
            >
              {text}
            </button>
          ))}
        </div>
        <label className="check-label agent-confirm">
          <input
            type="checkbox"
            checked={confirmChanges}
            onChange={(e) => onConfirmChanges(e.target.checked)}
          />
          <span>
            Ask me before it makes changes (tracker entries, tailored resumes,
            letters)
          </span>
        </label>
        {error && (
          <ErrorNotice
            error={error}
            onRetry={() => setError(null)}
            retryLabel="Dismiss"
          />
        )}
        <div className="button-row">
          <button
            type="submit"
            className="button"
            disabled={disabled || starting || goal.trim().length < 3}
          >
            {starting ? "Starting…" : "Start"}
          </button>
          {info?.model && (
            <span className="field__help">
              Runs on {info.model}, on this computer.
            </span>
          )}
        </div>
        {disabled && (
          <p className="field__help">
            The agent is working on a request. Stop it or wait for it to finish.
          </p>
        )}
      </form>
    </section>
  );
}

function AboutPanel({ info }: { info: AgentInfo | null }) {
  return (
    <section className="panel agent-about" aria-labelledby="about-heading">
      <h2 id="about-heading">How it works</h2>
      <p className="field__help">
        Your local model plans the steps and chooses which CareerPilot tools to
        use. CareerPilot checks every request before running it, and each step
        is shown below.
      </p>
      <h3>It can</h3>
      <ul className="agent-can">
        {(info?.tools ?? []).map((t) => (
          <li key={t.name} title={t.description}>
            {t.label}
            {info?.limits[t.name] !== undefined && (
              <span className="muted">
                {" "}
                (up to {info.limits[t.name]} per request)
              </span>
            )}
          </li>
        ))}
      </ul>
      <h3>It can't</h3>
      <ul className="agent-cannot">
        <li>Approve a resume or letter: you review every draft</li>
        <li>Apply, submit a form or mark a job as applied</li>
        <li>Delete anything or change your settings</li>
      </ul>
      {info && (
        <p className="field__help">
          At most {info.max_tool_calls} tool calls per request.
        </p>
      )}
    </section>
  );
}

// ----------------------------------------------------------------------------- a run

/** One click to track the jobs a find_jobs step listed: the way to finish when a small model
 * says it added jobs to the tracker but didn't. Nothing is applied for; they're shortlisted. */
function TrackJobsButton({ jobs }: { jobs: AgentLink[] }) {
  const [state, setState] = useState<"idle" | "adding" | "done">("idle");
  const [result, setResult] = useState({ added: 0, already: 0, failed: 0 });
  const add = async () => {
    setState("adding");
    const counts = { added: 0, already: 0, failed: 0 };
    for (const job of jobs) {
      try {
        await api.createApplication({ job_id: job.id });
        counts.added += 1;
      } catch (err) {
        if (toApiError(err).code === "application_exists") counts.already += 1;
        else counts.failed += 1;
      }
    }
    setResult(counts);
    setState("done");
  };
  if (state === "done") {
    return (
      <p className="agent-track-result" role="status">
        Added {result.added} to <Link to="/applications">your tracker</Link>
        {result.already > 0 &&
          `; ${result.already} ${result.already === 1 ? "was" : "were"} already there`}
        {result.failed > 0 && `; ${result.failed} couldn’t be added`}.
      </p>
    );
  }
  return (
    <button
      type="button"
      className="button button--small"
      onClick={add}
      disabled={state === "adding"}
    >
      {state === "adding"
        ? "Adding…"
        : `Add these jobs to your tracker (${jobs.length})`}
    </button>
  );
}

function StepItem({ step, finished }: { step: AgentStep; finished: boolean }) {
  if (step.kind === "thought") {
    return (
      <li className="agent-step agent-step--thought">
        <span className="agent-step__who">Agent’s note</span>
        <p>{step.summary}</p>
      </li>
    );
  }
  if (step.kind === "answer") return null;
  if (step.kind === "check") {
    return (
      <li className="agent-step agent-step--check">
        <span className="agent-step__who">CareerPilot check</span>
        <p>{step.summary}</p>
      </li>
    );
  }
  if (step.kind === "error") {
    return (
      <li className="agent-step agent-step--error">
        <span className="agent-step__who">Problem</span>
        <p>{step.summary}</p>
      </li>
    );
  }
  const args = argumentText(step.arguments);
  const jobLinks = step.links.filter((link) => link.kind === "job");
  return (
    <li className={`agent-step agent-step--${step.status}`}>
      <span className={`agent-step__status agent-step__status--${step.status}`}>
        {STEP_LABELS[step.status]}
      </span>
      <div className="agent-step__body">
        <p className="agent-step__title">
          <strong>{step.tool_label || step.tool}</strong>
          {args && <code className="agent-step__args">{args}</code>}
        </p>
        <p>{step.summary}</p>
        {step.links.length > 0 && (
          <ul className={`agent-links${step.links.some((l) => l.detail) ? " agent-links--detail" : ""}`}>
            {step.links.map((link) => (
              <li key={`${link.kind}-${link.id}`}>
                <Link to={linkTo(link)}>{link.label}</Link>
                {link.detail && <span className="muted"> · {link.detail}</span>}
              </li>
            ))}
          </ul>
        )}
        {finished &&
          step.tool === "find_jobs" &&
          step.status === "ok" &&
          jobLinks.length > 0 && <TrackJobsButton jobs={jobLinks} />}
      </div>
    </li>
  );
}

/** "Here's what I understood": the request as CareerPilot read it, before anything changes. */
function IntentCard({ intent }: { intent: AgentIntent }) {
  const looking = filterWords(intent.filters);
  const many = intent.how_many
    ? String(intent.how_many)
    : intent.all_matching
      ? "All that match"
      : null;
  const memory = intent.memory ?? {};
  const leftOut = [
    ...(memory.excluded ?? []).map((j) => j.label),
    ...(memory.exclude_words ?? []).map((w) => `titles with “${w}”`),
    ...(memory.exclude_levels ?? []).map((l) => `${l.replace("_", " ")} roles`),
  ];
  return (
    <div className="agent-intent" aria-labelledby="intent-heading">
      <h3 id="intent-heading">Here’s what I understood</h3>
      <p className="agent-intent__summary">{intent.summary}</p>
      <dl className="agent-intent__facts">
        {intent.task_labels.length > 0 && (
          <>
            <dt>To do</dt>
            <dd>{intent.task_labels.join(", ")}</dd>
          </>
        )}
        {looking.length > 0 && (
          <>
            <dt>Looking for</dt>
            <dd>{looking.join(" · ")}</dd>
          </>
        )}
        {many && (
          <>
            <dt>How many</dt>
            <dd>{many}</dd>
          </>
        )}
        {intent.jobs.length > 0 && !intent.question && (
          <>
            <dt>{intent.jobs.length === 1 ? "Job" : "Jobs"}</dt>
            <dd>
              {intent.jobs.map((j, i) => (
                <span key={j.id}>
                  {i > 0 && "; "}
                  <Link to={`/jobs/${j.id}`}>{j.label}</Link>
                </span>
              ))}
            </dd>
          </>
        )}
        {leftOut.length > 0 && (
          <>
            <dt>Leaving out</dt>
            <dd>{leftOut.join("; ")}</dd>
          </>
        )}
        {(memory.notes ?? []).length > 0 && (
          <>
            <dt>Keeping in mind</dt>
            <dd>{(memory.notes ?? []).join("; ")}</dd>
          </>
        )}
        <dt>Changes</dt>
        <dd>
          {intent.change_labels.length > 0
            ? `It may ${intent.change_labels.join(", ")}. Nothing is approved or sent.`
            : "None: it will only look and answer."}
        </dd>
      </dl>
      {intent.source === "words" && (
        <p className="field__help">
          Worked out from your words: your model couldn’t fill in the details.
        </p>
      )}
    </div>
  );
}

function FollowUp({
  run,
  confirmChanges,
  onStarted,
  label = "Reply to the agent",
  hint = "It remembers this request and what it did. For example: “yes, do that for the top two”.",
}: {
  run: AgentRun;
  confirmChanges: boolean;
  onStarted: (run: AgentRun) => void;
  label?: string;
  hint?: string;
}) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const reply = async (value: string) => {
    setSending(true);
    setError(null);
    try {
      onStarted(await api.startAgent(value, run.id, confirmChanges));
      setText("");
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setSending(false);
    }
  };
  const send = (event: React.FormEvent) => {
    event.preventDefault();
    void reply(text.trim());
  };
  const options = run.status === "question" ? (run.intent?.options ?? []) : [];
  return (
    <form className="agent-follow-up" onSubmit={send}>
      {options.length > 0 && (
        <div className="agent-examples" role="group" aria-label="Answers">
          {options.map((o) => (
            <button
              key={o}
              type="button"
              className="agent-example"
              disabled={sending}
              onClick={() => void reply(o)}
            >
              {o}
            </button>
          ))}
        </div>
      )}
      <label className="field__label" htmlFor="agent-follow-up">
        {label}
      </label>
      <p className="field__help">{hint}</p>
      <div className="agent-follow-up__row">
        <input
          id="agent-follow-up"
          className="input"
          maxLength={1000}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button
          type="submit"
          className="button"
          disabled={sending || !text.trim()}
        >
          {sending ? "Sending…" : "Send"}
        </button>
      </div>
      {error && (
        <ErrorNotice
          error={error}
          onRetry={() => setError(null)}
          retryLabel="Dismiss"
        />
      )}
    </form>
  );
}

function RunView({
  run,
  busy,
  confirmChanges,
  onStop,
  onConfirm,
  onFollowUp,
}: {
  run: AgentRun;
  busy: boolean;
  confirmChanges: boolean;
  onStop: () => void;
  onConfirm: () => void;
  onFollowUp: (run: AgentRun) => void;
}) {
  const active = ACTIVE.includes(run.status);
  const seconds = useElapsed(run.status === "running");
  const groups: [AgentLink["kind"], string][] = [
    ["resume", "Tailored resumes"],
    ["letter", "Cover letters"],
    ["application", "Tracker"],
  ];
  return (
    <section
      className="panel panel--full agent-run"
      aria-labelledby="run-heading"
    >
      <div className="run-panel__head">
        <div>
          <h2 id="run-heading">{active ? "Working on it" : "Last request"}</h2>
          {run.previous_run_id && (
            <p className="field__help">A reply to an earlier request.</p>
          )}
          <blockquote className="agent-goal">{run.goal}</blockquote>
        </div>
        <div className="button-row">
          <span
            className={`status-badge status-badge--${RUN_TONES[run.status]}`}
          >
            {RUN_LABELS[run.status]}
          </span>
          {run.status === "running" && (
            <button
              type="button"
              className="button button--danger-solid"
              onClick={onStop}
              disabled={busy}
            >
              Stop
            </button>
          )}
        </div>
      </div>
      <p className="field__help" aria-live="polite">
        {run.tool_calls} of {run.max_tool_calls} tool calls used
        {run.model && ` · ${run.model}`}
        {!active &&
          run.finished_at &&
          ` · finished ${formatAge(run.finished_at)}`}
        {run.message && !active && ` · ${run.message}`}
      </p>

      {run.intent && <IntentCard intent={run.intent} />}

      {run.status === "waiting" && (
        <div className="notice agent-confirm-box" role="status">
          <p className="notice__message">
            Check that this is what you want, then go ahead.
          </p>
          <p className="notice__hint">
            Nothing has been searched or changed yet. To change it, reply below
            (for example “only 3”).
          </p>
          <div className="button-row">
            <button
              type="button"
              className="button"
              onClick={onConfirm}
              disabled={busy}
            >
              Go ahead
            </button>
            <button
              type="button"
              className="button button--quiet"
              onClick={onStop}
              disabled={busy}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {run.status === "question" && (
        <div className="agent-question" role="status">
          <h3>A question first</h3>
          <p>{run.answer}</p>
        </div>
      )}

      {run.status === "completed" &&
        !run.steps.some((s) => s.kind === "tool") &&
        !run.intent?.direct &&
        !(run.intent && run.intent.tasks.every((t) => t === "chat")) && (
          <div className="notice notice--warn" role="status">
            <p className="notice__message">
              The agent answered without using any tools, so nothing was
              searched or made.
            </p>
            <p className="notice__hint">
              If you expected results, ask again more specifically. If its
              answer looks like code, your model isn’t calling tools properly: a
              general model such as qwen2.5:7b works better than coding models.
            </p>
          </div>
        )}

      <ol className="agent-steps">
        {run.steps.map((step) => (
          <StepItem key={step.id} step={step} finished={!active} />
        ))}
        {active && (
          <li className="agent-step agent-step--working">
            <span className="agent-step__status agent-step__status--working">
              {run.status === "stopping" ? "Stopping" : "Thinking"}
            </span>
            <p className="muted">
              {run.status === "stopping"
                ? "Stopping before the next step. Anything already made is kept."
                : `Your local model is deciding the next step${seconds >= 5 ? ` (${seconds}s)` : ""}…`}
            </p>
          </li>
        )}
      </ol>

      {run.answer && run.status !== "question" && (
        <div className="agent-answer">
          <h3>Answer</h3>
          <p>{withBold(run.answer)}</p>
          <p className="field__help">
            {run.intent?.direct
              ? "Written by CareerPilot, from your saved jobs."
              : "Written by your local model. The steps above show what it actually did."}
          </p>
        </div>
      )}

      {run.made.length > 0 && (
        <div className="agent-made">
          <h3>Waiting for your review</h3>
          <div className="agent-made__groups">
            {groups.map(([kind, label]) => {
              const items = run.made.filter((m) => m.kind === kind);
              if (!items.length) return null;
              return (
                <div key={kind}>
                  <h4>{label}</h4>
                  <ul className="plain-list">
                    {items.map((m) => (
                      <li key={m.id}>
                        <Link to={linkTo(m)}>{m.label}</Link>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
          <p className="field__help">
            Nothing has been approved or sent. Review each draft, then apply
            from the <Link to="/queue">apply queue</Link>.
          </p>
        </div>
      )}

      {!active && (
        <FollowUp
          run={run}
          confirmChanges={confirmChanges}
          onStarted={onFollowUp}
          {...(run.status === "question"
            ? { label: "Your answer", hint: "Pick one above or type your own." }
            : run.status === "waiting"
              ? {
                  label: "Change the request",
                  hint: "For example: “only 3”, “in London”, “skip the cover letters”.",
                }
              : {})}
        />
      )}
    </section>
  );
}

// ----------------------------------------------------------------------------- page

export function AgentPage() {
  useDocumentTitle("AI agent");
  const [info, setInfo] = useState<AgentInfo | null>(null);
  const [run, setRun] = useState<AgentRun | null | undefined>(undefined);
  const [recent, setRecent] = useState<AgentRunSummary[]>([]);
  const [error, setError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmChanges, setConfirmChanges] = useConfirmChanges();
  const viewing = useRef<number | null>(null);

  const loadRecent = useCallback(async () => {
    try {
      setRecent(await api.agentRuns());
    } catch {
      // The list is a convenience; the current run's error is shown instead.
    }
  }, []);

  const loadRun = useCallback(async () => {
    try {
      const next =
        viewing.current === null
          ? await api.currentAgentRun()
          : await api.agentRun(viewing.current);
      setRun(next);
    } catch (err) {
      setError(toApiError(err));
    }
  }, []);

  useEffect(() => {
    api.agentInfo().then(setInfo, (err: unknown) => setError(toApiError(err)));
    void loadRun();
    void loadRecent();
  }, [loadRun, loadRecent]);

  const active = !!run && ACTIVE.includes(run.status);
  useEffect(() => {
    if (!active) {
      void loadRecent();
      return;
    }
    const timer = window.setInterval(() => void loadRun(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [active, loadRun, loadRecent]);

  const stop = async () => {
    if (!run) return;
    setBusy(true);
    try {
      setRun(await api.stopAgent(run.id));
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const confirm = async () => {
    if (!run) return;
    setBusy(true);
    try {
      setRun(await api.confirmAgent(run.id));
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const show = (id: number) => {
    viewing.current = id;
    void loadRun();
  };

  return (
    <div className="page page--wide">
      <header className="page__header">
        <h1>AI agent</h1>
        <p className="lede">
          Tell it what you want. Your local model decides which tools to use,
          step by step: searching, matching, tailoring, writing and tracking.
          You see every step, and every draft waits for you.
        </p>
      </header>
      {error && (
        <ErrorNotice
          error={error}
          onRetry={() => setError(null)}
          retryLabel="Dismiss"
        />
      )}

      <div className="queue-top">
        <GoalPanel
          info={info}
          disabled={active}
          confirmChanges={confirmChanges}
          onConfirmChanges={setConfirmChanges}
          onStarted={(r) => {
            viewing.current = null;
            setRun(r);
          }}
        />
        <AboutPanel info={info} />
      </div>

      {run === undefined ? (
        <Loading />
      ) : run ? (
        <RunView
          run={run}
          busy={busy}
          confirmChanges={confirmChanges}
          onStop={stop}
          onConfirm={confirm}
          onFollowUp={(r) => {
            viewing.current = null;
            setRun(r);
          }}
        />
      ) : null}

      {recent.length > 0 && (
        <section className="panel panel--full" aria-labelledby="recent-heading">
          <h2 id="recent-heading">Recent requests</h2>
          <ul className="plain-list agent-recent">
            {recent.map((r) => (
              <li key={r.id}>
                <button
                  type="button"
                  className="link-button"
                  onClick={() => show(r.id)}
                  aria-current={run?.id === r.id ? "true" : undefined}
                >
                  {r.previous_run_id ? `↳ ${r.goal}` : r.goal}
                </button>
                <span className="muted">
                  {" "}
                  · {RUN_LABELS[r.status]} · {r.tool_calls} tool call
                  {r.tool_calls === 1 ? "" : "s"}
                  {r.made_count > 0 && ` · ${r.made_count} to review`} ·{" "}
                  {formatAge(r.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
