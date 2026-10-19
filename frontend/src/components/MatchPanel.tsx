import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toApiError } from "../hooks/useApi";
import { useElapsed } from "../hooks/useElapsed";
import { api, type ApiError } from "../services/api";
import type { EligibilityCheck, Importance, Match, SkillMatch } from "../types/api";
import { formatDate, formatDuration } from "../utils/format";
import { ErrorNotice } from "./ErrorNotice";
import { ScoreBadge } from "./ScoreBadge";

const IMPORTANCE: Record<Importance, string> = { required: "Required", preferred: "Preferred", mentioned: "Mentioned" };

const CHECK_LABEL: Record<EligibilityCheck["status"], string> = {
  met: "Met",
  partial: "Partly met",
  unmet: "Not met",
  unknown: "Unknown",
  check: "Check yourself",
};

const CHECK_KIND: Record<EligibilityCheck["kind"], string> = {
  education: "Education",
  experience: "Experience",
  work_authorisation: "Right to work",
  clearance: "Security clearance",
  language: "Language",
  certification: "Certification",
  location: "Location",
};

const SKILL_GROUPS: { status: SkillMatch["status"]; title: string }[] = [
  { status: "confirmed", title: "Shown in your resume" },
  { status: "partial", title: "Partly shown" },
  { status: "no_evidence", title: "No evidence in your profile" },
];

type State =
  | { phase: "loading" }
  | { phase: "ready"; match: Match }
  | { phase: "no_profile"; error: ApiError }
  | { phase: "error"; error: ApiError };

/** Match score, how it was worked out, and what to do next — for one job. */
export function MatchPanel({ jobId, onUpdated }: { jobId: number; onUpdated?: (m: Match) => void }) {
  const [state, setState] = useState<State>({ phase: "loading" });
  const [reading, setReading] = useState(false);
  const [aiError, setAiError] = useState<ApiError | null>(null);
  const elapsed = useElapsed(reading);

  useEffect(() => {
    let cancelled = false;
    setState({ phase: "loading" });
    api
      .jobMatch(jobId)
      .then((match) => {
        if (!cancelled) setState({ phase: "ready", match });
      })
      .catch((err) => {
        if (cancelled) return;
        const error = toApiError(err);
        setState(error.code === "no_profile" ? { phase: "no_profile", error } : { phase: "error", error });
      });
    return () => {
      cancelled = true;
    };
  }, [jobId]);

  const readWithAi = async () => {
    setReading(true);
    setAiError(null);
    try {
      const match = await api.rematchJob(jobId, true);
      setState({ phase: "ready", match });
      onUpdated?.(match);
    } catch (err) {
      setAiError(toApiError(err));
    } finally {
      setReading(false);
    }
  };

  if (state.phase === "loading") {
    return (
      <section className="panel match-panel" aria-labelledby="match-heading">
        <h2 id="match-heading">How you match</h2>
        <p className="muted">Comparing this job with your profile…</p>
      </section>
    );
  }
  if (state.phase === "no_profile") {
    return (
      <section className="panel match-panel" aria-labelledby="match-heading">
        <h2 id="match-heading">How you match</h2>
        <p>{state.error.message}</p>
        <p className="field__help">
          {state.error.hint} <Link to="/profile">Go to Resume profile</Link>
        </p>
      </section>
    );
  }
  if (state.phase === "error") {
    return (
      <section className="panel match-panel" aria-labelledby="match-heading">
        <h2 id="match-heading">How you match</h2>
        <ErrorNotice error={state.error} />
      </section>
    );
  }

  const m = state.match;
  const reqs = m.requirements;
  const usedAi = reqs.method === "rules+ai";

  return (
    <section className="panel match-panel" aria-labelledby="match-heading">
      <div className="match-head">
        <ScoreBadge score={m.overall_score} size="large" />
        <div className="match-head__text">
          <h2 id="match-heading">How you match</h2>
          <p className="match-head__counts">
            {m.counts.skills_total > 0
              ? `${m.counts.confirmed} of ${m.counts.skills_total} ${m.counts.skills_total === 1 ? "skill" : "skills"} shown in your resume` +
                (m.counts.required_total
                  ? ` · ${m.counts.required_confirmed} of ${m.counts.required_total} required`
                  : "")
              : "The listing names no specific skills"}
          </p>
          <p className="field__help">
            How well your resume lines up with what this listing asks for. It is not a prediction of being hired.
          </p>
        </div>
      </div>

      <p className={`match-confidence match-confidence--${m.confidence}`}>
        <strong>Confidence: {m.confidence}.</strong> {m.confidence_note}
      </p>

      <div className="match-ai">
        <p className="field__help">
          {usedAi
            ? `Requirements read with rules and ${reqs.model ?? "your local model"}${
                reqs.extracted_at ? ` on ${formatDate(reqs.extracted_at)}` : ""
              }.` +
              (reqs.ai_discarded
                ? ` ${reqs.ai_discarded} suggestion${reqs.ai_discarded === 1 ? " was" : "s were"} left out because ${
                    reqs.ai_discarded === 1 ? "it isn't" : "they aren't"
                  } in the listing.`
                : "")
            : "Requirements read with rules. Your local model can read the listing more thoroughly; everything it finds is checked against the listing."}
        </p>
        <button type="button" className="button button--quiet button--small" onClick={readWithAi} disabled={reading}>
          {reading ? "Reading…" : usedAi ? "Read again with AI" : "Read requirements with AI"}
        </button>
      </div>
      {reading && (
        <p className="progress" role="status">
          Your local model is reading the listing ({formatDuration(elapsed)}). This usually takes under a minute.
        </p>
      )}
      {aiError && <ErrorNotice error={aiError} />}

      {m.eligibility.length > 0 && (
        <div className="match-block">
          <h3>Requirements to check</h3>
          <p className="field__help">Kept separate from the score. A missing record isn't treated as a “no”.</p>
          <ul className="checks-list">
            {m.eligibility.map((c, i) => (
              <li key={`${c.kind}-${i}`} className={`check-item check-item--${c.status}`}>
                <span className="check-item__status">{CHECK_LABEL[c.status]}</span>
                <div>
                  <p className="check-item__kind">
                    {CHECK_KIND[c.kind]}
                    {c.importance !== "required" && <span className="muted"> ({IMPORTANCE[c.importance].toLowerCase()})</span>}
                  </p>
                  <q className="check-item__quote">{c.requirement}</q>
                  <p className="check-item__detail">{c.detail}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="match-block">
        <h3>How the score adds up</h3>
        <table className="components-table">
          <caption className="visually-hidden">Score components</caption>
          <thead>
            <tr>
              <th scope="col">Part</th>
              <th scope="col" className="num">
                Score
              </th>
              <th scope="col" className="num">
                Weight
              </th>
              <th scope="col" className="num">
                Points
              </th>
            </tr>
          </thead>
          <tbody>
            {m.components.map((c) => (
              <tr key={c.key}>
                <th scope="row">
                  <span className="components-table__label">{c.label}</span>
                  <span className="meter" aria-hidden="true">
                    <span className="meter__fill" style={{ width: `${c.score}%` }} />
                  </span>
                  <span className="components-table__why">{c.explanation}</span>
                </th>
                <td className="num">{c.score}</td>
                <td className="num">{c.weight}%</td>
                <td className="num">{c.points.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Overall</th>
              <td />
              <td />
              <td className="num">
                <strong>{m.overall_score}</strong>
              </td>
            </tr>
          </tfoot>
        </table>
        <p className="field__help">
          You can change the weights in <Link to="/settings">Settings</Link>.
        </p>
      </div>

      {m.skills.length > 0 && (
        <div className="match-block">
          <h3>Skills the listing names</h3>
          {SKILL_GROUPS.map((group) => {
            const list = m.skills.filter((s) => s.status === group.status);
            if (!list.length) return null;
            return (
              <div key={group.status} className={`skill-match-group skill-match-group--${group.status}`}>
                <h4>
                  {group.title} ({list.length})
                </h4>
                <ul className="skill-matches">
                  {list.map((s) => (
                    <li key={s.name} className="skill-match">
                      <div className="skill-match__head">
                        <span className="skill-match__name">{s.name}</span>
                        <span className={`importance importance--${s.importance}`}>{IMPORTANCE[s.importance]}</span>
                      </div>
                      <p className="skill-match__reason">{s.reason}</p>
                      {s.evidence && (
                        <p className="skill-match__evidence">
                          <span className="muted">{s.evidence_section ? `${s.evidence_section}: ` : ""}</span>
                          <q>{s.evidence}</q>
                        </p>
                      )}
                      {s.listing_quote && (
                        <p className="skill-match__listing">
                          <span className="muted">Listing: </span>
                          <q>{s.listing_quote}</q>
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      )}

      {m.reasons.length > 0 && (
        <div className="match-block">
          <h3>Why this score</h3>
          <ul className="bullets">
            {m.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      )}

      {m.actions.length > 0 && (
        <div className="match-block">
          <h3>What you could do</h3>
          <ul className="bullets">
            {m.actions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </div>
      )}

      {(reqs.responsibilities.length > 0 || reqs.other.length > 0) && (
        <details className="match-block match-more">
          <summary>More of what the listing asks for</summary>
          {reqs.responsibilities.length > 0 && (
            <>
              <h4>Responsibilities</h4>
              <ul className="bullets">
                {reqs.responsibilities.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </>
          )}
          {reqs.other.length > 0 && (
            <>
              <h4>Other requirements</h4>
              <ul className="bullets">
                {reqs.other.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </>
          )}
        </details>
      )}
    </section>
  );
}
