import type { ResumeDocument } from "../types/api";

/** A readable, on-screen rendering of the resume that will be written to DOCX. */
export function ResumePreview({ doc, label }: { doc: ResumeDocument; label: string }) {
  return (
    <article className="resume-preview" aria-label={label}>
      <header className="resume-preview__head">
        <h3 className="resume-preview__name">{doc.name}</h3>
        {doc.headline && <p className="resume-preview__headline">{doc.headline}</p>}
        {doc.contact.length > 0 && <p className="resume-preview__contact">{doc.contact.join(" | ")}</p>}
      </header>
      {doc.sections.map((s) => (
        <section key={s.key} className="resume-preview__section">
          <h4>{s.heading}</h4>
          {s.text && <p>{s.text}</p>}
          {s.groups.map((g) => (
            <p key={g.label}>
              <strong>{g.label}:</strong> {g.skills.join(", ")}
            </p>
          ))}
          {s.entries.map((e, i) => (
            <div key={`${e.title}-${i}`} className="resume-preview__entry">
              <p className="resume-preview__entry-head">
                <span>
                  <strong>{e.title}</strong>
                  {e.subtitle && `, ${e.subtitle}`}
                </span>
                {e.dates && <span className="resume-preview__dates">{e.dates}</span>}
              </p>
              {e.location && <p className="resume-preview__location">{e.location}</p>}
              {e.lines.map((line) => (
                <p key={line}>{line}</p>
              ))}
              {e.bullets.length > 0 && (
                <ul>
                  {e.bullets.map((b, j) => (
                    <li key={j}>{b}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}
          {s.items.length > 0 && (
            <ul>
              {s.items.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          )}
        </section>
      ))}
    </article>
  );
}
