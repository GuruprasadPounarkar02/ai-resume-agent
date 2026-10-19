import type { ResumeChange } from "../types/api";
import { wordDiff } from "../utils/diff";

const KIND_LABEL: Record<ResumeChange["kind"], string> = {
  summary: "Summary wording",
  bullet: "Bullet wording",
  bullet_order: "Bullet order",
  skills_order: "Skills order",
  projects_order: "Project order",
  section_order: "Section order",
};

interface Props {
  change: ResumeChange;
  busy: boolean;
  onToggle: (change: ResumeChange, accepted: boolean) => void;
}

/** One proposed change: before and after, why, and the evidence behind it. */
export function ChangeCard({ change, busy, onToggle }: Props) {
  const blocked = change.problems.length > 0;
  const text = change.kind === "bullet" || change.kind === "summary";
  const state = blocked ? "blocked" : change.accepted ? "accepted" : "rejected";

  return (
    <article className={`change change--${state}`} aria-label={`${KIND_LABEL[change.kind]}: ${change.section}`}>
      <header className="change__head">
        <div>
          <p className="change__kind">{KIND_LABEL[change.kind]}</p>
          <h3 className="change__section">{change.section}</h3>
        </div>
        <label className={`change__toggle${blocked ? " change__toggle--disabled" : ""}`}>
          <input
            type="checkbox"
            checked={change.accepted && !blocked}
            disabled={blocked || busy}
            onChange={(e) => onToggle(change, e.target.checked)}
          />
          {blocked ? "Blocked" : "Use this change"}
        </label>
      </header>

      {text ? (
        <div className="change__compare">
          <div>
            <p className="change__label">Original</p>
            <p className="change__text">{change.original || <span className="muted">(none)</span>}</p>
          </div>
          <div>
            <p className="change__label">Proposed</p>
            <p className="change__text change__text--diff">
              {wordDiff(change.original, change.proposed).map((part, i) =>
                part.type === "same" ? (
                  <span key={i}>{part.text}</span>
                ) : part.type === "added" ? (
                  <ins key={i}>{part.text}</ins>
                ) : (
                  <del key={i}>{part.text}</del>
                ),
              )}
            </p>
          </div>
        </div>
      ) : (
        <div className="change__compare">
          <div>
            <p className="change__label">Original</p>
            <pre className="change__order">{change.original}</pre>
          </div>
          <div>
            <p className="change__label">Proposed</p>
            <pre className="change__order">{change.proposed}</pre>
          </div>
        </div>
      )}

      {blocked && (
        <div className="change__problems" role="note">
          <p className="change__label">Why it's blocked</p>
          <ul className="bullets">
            {change.problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
          <p className="field__help">Your original wording is kept.</p>
        </div>
      )}

      <dl className="change__facts">
        <div>
          <dt>Why</dt>
          <dd>{change.reason}</dd>
        </div>
        {change.requirement && (
          <div>
            <dt>Job requirement</dt>
            <dd>{change.requirement}</dd>
          </div>
        )}
        {change.evidence && (
          <div>
            <dt>Your evidence</dt>
            <dd className="change__evidence">{change.evidence}</dd>
          </div>
        )}
      </dl>
      {change.warnings.length > 0 && (
        <ul className="change__warnings">
          {change.warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      )}
    </article>
  );
}
