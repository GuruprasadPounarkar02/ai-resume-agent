import { useId, useState, type FormEvent } from "react";
import type { Skill, SkillCategory } from "../types/api";

export const CATEGORY_LABELS: Record<SkillCategory, string> = {
  programming_language: "Languages",
  framework: "Frameworks & libraries",
  ml_ai: "AI & machine learning",
  data: "Data",
  cloud_devops: "Cloud & DevOps",
  database: "Databases",
  tool: "Tools & practices",
  soft: "Professional skills",
  other: "Other",
};
const ORDER = Object.keys(CATEGORY_LABELS) as SkillCategory[];

interface Props {
  skills: Skill[];
  onChange: (skills: Skill[]) => void;
}

export function SkillsEditor({ skills, onChange }: Props) {
  const nameId = useId();
  const categoryId = useId();
  const [name, setName] = useState("");
  const [category, setCategory] = useState<SkillCategory>("tool");
  const [showEvidence, setShowEvidence] = useState(false);

  const add = (event: FormEvent) => {
    event.preventDefault();
    const value = name.trim();
    if (!value || skills.some((s) => s.name.toLowerCase() === value.toLowerCase())) {
      setName("");
      return;
    }
    onChange([
      ...skills,
      {
        name: value,
        category,
        user_confirmed: true,
        origin: "user",
        verified: false,
        evidence: null,
        source_section: null,
        warnings: [],
        found_in_sections: [],
      },
    ]);
    setName("");
  };

  const update = (target: Skill, patch: Partial<Skill>) =>
    onChange(skills.map((s) => (s === target ? { ...s, ...patch } : s)));
  const remove = (target: Skill) => onChange(skills.filter((s) => s !== target));

  const groups = ORDER.map((cat) => ({ cat, items: skills.filter((s) => s.category === cat) })).filter(
    (g) => g.items.length,
  );

  return (
    <div>
      {skills.length === 0 && <p className="muted">No skills yet. Add the ones you can back up with experience.</p>}
      {groups.map(({ cat, items }) => (
        <div key={cat} className="skill-group">
          <h4 className="skill-group__title">{CATEGORY_LABELS[cat]}</h4>
          <ul className="skill-list">
            {items.map((skill) => {
              const unverified = !skill.verified && !skill.user_confirmed;
              const kind = skill.verified ? "verified" : skill.user_confirmed ? "confirmed" : "unverified";
              return (
                <li key={skill.name} className={`skill skill--${kind}`}>
                  <span className="skill__name">{skill.name}</span>
                  <span className="skill__state">
                    {skill.verified ? "In resume" : skill.user_confirmed ? "Added by you" : "Not in resume"}
                  </span>
                  {unverified && (
                    <button
                      type="button"
                      className="skill__action"
                      onClick={() => update(skill, { user_confirmed: true })}
                      aria-label={`Keep ${skill.name}: I have this skill`}
                    >
                      Keep
                    </button>
                  )}
                  <button
                    type="button"
                    className="skill__remove"
                    onClick={() => remove(skill)}
                    aria-label={`Remove ${skill.name}`}
                  >
                    ×
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      ))}

      <form className="skill-add" onSubmit={add}>
        <div className="skill-add__field">
          <label className="field__label" htmlFor={nameId}>
            Add a skill
          </label>
          <input id={nameId} className="input" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="skill-add__field">
          <label className="field__label" htmlFor={categoryId}>
            Category
          </label>
          <select
            id={categoryId}
            className="input"
            value={category}
            onChange={(e) => setCategory(e.target.value as SkillCategory)}
          >
            {ORDER.map((c) => (
              <option key={c} value={c}>
                {CATEGORY_LABELS[c]}
              </option>
            ))}
          </select>
        </div>
        <button type="submit" className="button button--quiet">
          Add skill
        </button>
      </form>
      <p className="field__help">
        Only add skills you can talk about in an interview. Skills you add are marked as yours, so they're never
        presented as coming from your resume.
      </p>

      {skills.length > 0 && (
        <div className="evidence-table">
          <button
            type="button"
            className="link-button"
            aria-expanded={showEvidence}
            onClick={() => setShowEvidence((v) => !v)}
          >
            {showEvidence ? "Hide where each skill appears" : "Show where each skill appears"}
          </button>
          {showEvidence && (
            <table>
              <thead>
                <tr>
                  <th scope="col">Skill</th>
                  <th scope="col">Sections</th>
                  <th scope="col">Example line</th>
                </tr>
              </thead>
              <tbody>
                {skills.map((s) => (
                  <tr key={s.name}>
                    <td>{s.name}</td>
                    <td>{s.found_in_sections.length ? s.found_in_sections.join(", ") : "—"}</td>
                    <td className="evidence-table__line">{s.evidence ?? "Not found in the resume text"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
}
