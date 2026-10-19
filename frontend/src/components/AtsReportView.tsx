import type { AtsReport } from "../types/api";

const STATUS: Record<"pass" | "warn" | "fail", string> = { pass: "OK", warn: "Check", fail: "Problem" };

export function AtsReportView({ report }: { report: AtsReport }) {
  const k = report.keywords;
  const total = k.covered.length + k.missing_required.length + k.missing_other.length;
  return (
    <div className="ats">
      <p className="notice notice--draft notice__message">{report.note}</p>

      <section aria-labelledby="kw-heading" className="ats__block">
        <h3 id="kw-heading">Keyword coverage</h3>
        {total === 0 ? (
          <p className="muted">The listing names no specific skills to look for.</p>
        ) : (
          <>
            <p>
              <strong>{k.coverage_percent}%</strong> of the skills the listing names appear in this resume (
              {k.covered.length} of {total}).
            </p>
            <KeywordList title="In this resume" items={k.covered} kind="covered" />
            <KeywordList title="Required, not in your resume" items={k.missing_required} kind="missing" />
            <KeywordList title="Other skills not in your resume" items={k.missing_other} kind="other" />
            {k.missing_required.length + k.missing_other.length > 0 && (
              <p className="field__help">
                Only add a missing skill to your profile if you really have it, with a resume line that shows where.
                CareerPilot never adds skills to a tailored resume on its own.
              </p>
            )}
          </>
        )}
      </section>

      <section aria-labelledby="ats-heading" className="ats__block">
        <h3 id="ats-heading">Document checks</h3>
        <ul className="ats__checks">
          {report.checks.map((c) => (
            <li key={c.key} className={`ats-check ats-check--${c.status}`}>
              <span className="ats-check__status">{STATUS[c.status]}</span>
              <div>
                <p className="ats-check__label">{c.label}</p>
                <p className="ats-check__detail">{c.detail}</p>
                {c.items.length > 0 && (
                  <ul className="ats-check__items">
                    {c.items.map((i) => (
                      <li key={i}>{i}</li>
                    ))}
                  </ul>
                )}
              </div>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function KeywordList({ title, items, kind }: { title: string; items: string[]; kind: string }) {
  if (!items.length) return null;
  return (
    <div className="kw-list">
      <p className="change__label">{title}</p>
      <ul className={`kw-chips kw-chips--${kind}`}>
        {items.map((i) => (
          <li key={i}>{i}</li>
        ))}
      </ul>
    </div>
  );
}
