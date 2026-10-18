import { useEffect, useId, useMemo, useState, type ReactNode } from "react";
import { toApiError } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type {
  Certification,
  Education,
  Evidence,
  Experience,
  Language,
  Profile,
  ProfileData,
  Project,
} from "../types/api";
import { formatDate } from "../utils/format";
import { EvidenceNote } from "./EvidenceNote";
import { SkillsEditor } from "./SkillsEditor";
import { TagInput } from "./TagInput";

const NO_EVIDENCE: Evidence = { verified: false, evidence: null, source_section: null, warnings: [] };

const blankExperience = (): Experience => ({
  ...NO_EVIDENCE,
  employer: "",
  job_title: "",
  location: "",
  start_date: "",
  end_date: "",
  technologies: [],
  highlights: [],
});
const blankEducation = (): Education => ({
  ...NO_EVIDENCE,
  institution: "",
  qualification: "",
  field_of_study: "",
  location: "",
  start_date: "",
  end_date: "",
  grade: "",
  highlights: [],
});
const blankProject = (): Project => ({
  ...NO_EVIDENCE,
  name: "",
  start_date: "",
  end_date: "",
  description: "",
  technologies: [],
  highlights: [],
  link: "",
});
const blankCertification = (): Certification => ({ ...NO_EVIDENCE, name: "", issuer: "", date: "" });

/** Drop blank lines and empty items before saving. */
function clean(data: ProfileData): ProfileData {
  const lines = (values: string[]) => values.map((v) => v.trim()).filter(Boolean);
  return {
    ...data,
    experience: data.experience
      .map((x) => ({ ...x, highlights: lines(x.highlights) }))
      .filter((x) => x.employer.trim() || x.job_title.trim()),
    education: data.education
      .map((x) => ({ ...x, highlights: lines(x.highlights) }))
      .filter((x) => x.institution.trim() || x.qualification.trim()),
    projects: data.projects
      .map((x) => ({ ...x, highlights: lines(x.highlights) }))
      .filter((x) => x.name.trim() || x.description.trim()),
    certifications: data.certifications.filter((x) => x.name.trim()),
    achievements: lines(data.achievements),
    languages: data.languages.filter((x) => x.language.trim()),
  };
}

type SaveState = { phase: "idle" } | { phase: "saving" } | { phase: "saved" } | { phase: "failed"; error: ApiError };

export function ProfileEditor({ profile, onSaved }: { profile: Profile; onSaved: (p: Profile) => void }) {
  const [draft, setDraft] = useState<ProfileData>(profile.data);
  const [save, setSave] = useState<SaveState>({ phase: "idle" });

  const dirty = useMemo(() => JSON.stringify(draft) !== JSON.stringify(profile.data), [draft, profile.data]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const set = <K extends keyof ProfileData>(key: K, value: ProfileData[K]) => {
    setDraft((d) => ({ ...d, [key]: value }));
    setSave({ phase: "idle" });
  };

  const onSave = async () => {
    setSave({ phase: "saving" });
    try {
      const saved = await api.saveProfile(clean(draft));
      setDraft(saved.data);
      setSave({ phase: "saved" });
      onSaved(saved);
    } catch (err) {
      setSave({ phase: "failed", error: toApiError(err) });
    }
  };

  const unverified = draft.skills.filter((s) => !s.verified && !s.user_confirmed).length;

  return (
    <div className="editor">
      {profile.status === "draft" ? (
        <div className="notice notice--draft">
          <p className="notice__message">This is an AI draft. Check each section, fix anything wrong, then save.</p>
          <p className="notice__hint">
            Nothing here is used for job matching or tailored resumes until you save it.
            {profile.source_resume_filename && ` Extracted from “${profile.source_resume_filename}”.`}
          </p>
        </div>
      ) : (
        <p className="muted editor__saved-at">
          Saved {formatDate(profile.updated_at)}
          {profile.source_resume_filename && ` · based on “${profile.source_resume_filename}”`}
        </p>
      )}

      <Section title="About you">
        <div className="grid-2">
          <TextField label="Full name" value={draft.full_name} onChange={(v) => set("full_name", v)} />
          <TextField label="Headline" value={draft.headline} onChange={(v) => set("headline", v)} />
          <TextField
            label="Email"
            type="email"
            value={draft.contact.email}
            onChange={(v) => set("contact", { ...draft.contact, email: v })}
          />
          <TextField
            label="Phone"
            value={draft.contact.phone}
            onChange={(v) => set("contact", { ...draft.contact, phone: v })}
          />
          <TextField
            label="Location"
            value={draft.contact.location}
            onChange={(v) => set("contact", { ...draft.contact, location: v })}
          />
          <TextField
            label="LinkedIn"
            value={draft.contact.linkedin}
            onChange={(v) => set("contact", { ...draft.contact, linkedin: v })}
          />
          <TextField
            label="GitHub"
            value={draft.contact.github}
            onChange={(v) => set("contact", { ...draft.contact, github: v })}
          />
          <TextField
            label="Website"
            value={draft.contact.website}
            onChange={(v) => set("contact", { ...draft.contact, website: v })}
          />
        </div>
        <TextArea label="Summary" rows={4} value={draft.summary} onChange={(v) => set("summary", v)} />
      </Section>

      <Section
        title="Skills"
        aside={unverified > 0 ? `${unverified} not found in your resume — keep or remove them` : undefined}
      >
        <SkillsEditor skills={draft.skills} onChange={(v) => set("skills", v)} />
      </Section>

      <Section title="Experience">
        <ItemList
          items={draft.experience}
          onChange={(v) => set("experience", v)}
          blank={blankExperience}
          addLabel="Add experience"
          titleFor={(x) => [x.job_title, x.employer].filter(Boolean).join(" at ") || "New role"}
          render={(x, patch) => (
            <>
              <div className="grid-2">
                <TextField label="Job title" value={x.job_title} onChange={(v) => patch({ job_title: v })} />
                <TextField label="Employer" value={x.employer} onChange={(v) => patch({ employer: v })} />
                <TextField label="Location" value={x.location} onChange={(v) => patch({ location: v })} />
                <div className="grid-2">
                  <TextField label="Start" value={x.start_date} onChange={(v) => patch({ start_date: v })} />
                  <TextField label="End" value={x.end_date} onChange={(v) => patch({ end_date: v })} />
                </div>
              </div>
              <TagInput
                label="Technologies"
                values={x.technologies}
                placeholder="Type a technology and press Enter"
                onChange={(v) => patch({ technologies: v })}
              />
              <LinesField label="Highlights" value={x.highlights} onChange={(v) => patch({ highlights: v })} />
            </>
          )}
        />
      </Section>

      <Section title="Education">
        <ItemList
          items={draft.education}
          onChange={(v) => set("education", v)}
          blank={blankEducation}
          addLabel="Add education"
          titleFor={(x) => [x.qualification, x.institution].filter(Boolean).join(", ") || "New qualification"}
          render={(x, patch) => (
            <>
              <div className="grid-2">
                <TextField
                  label="Qualification"
                  value={x.qualification}
                  onChange={(v) => patch({ qualification: v })}
                />
                <TextField
                  label="Field of study"
                  value={x.field_of_study}
                  onChange={(v) => patch({ field_of_study: v })}
                />
                <TextField label="Institution" value={x.institution} onChange={(v) => patch({ institution: v })} />
                <TextField label="Grade" value={x.grade} onChange={(v) => patch({ grade: v })} />
                <TextField label="Start" value={x.start_date} onChange={(v) => patch({ start_date: v })} />
                <TextField label="End" value={x.end_date} onChange={(v) => patch({ end_date: v })} />
              </div>
              <LinesField label="Highlights" value={x.highlights} onChange={(v) => patch({ highlights: v })} />
            </>
          )}
        />
      </Section>

      <Section title="Projects">
        <ItemList
          items={draft.projects}
          onChange={(v) => set("projects", v)}
          blank={blankProject}
          addLabel="Add project"
          titleFor={(x) => x.name || "New project"}
          render={(x, patch) => (
            <>
              <div className="grid-2">
                <TextField label="Name" value={x.name} onChange={(v) => patch({ name: v })} />
                <TextField label="Link" value={x.link} onChange={(v) => patch({ link: v })} />
                <TextField label="Start" value={x.start_date} onChange={(v) => patch({ start_date: v })} />
                <TextField label="End" value={x.end_date} onChange={(v) => patch({ end_date: v })} />
              </div>
              <TagInput
                label="Technologies"
                values={x.technologies}
                placeholder="Type a technology and press Enter"
                onChange={(v) => patch({ technologies: v })}
              />
              <TextArea label="Description" rows={2} value={x.description} onChange={(v) => patch({ description: v })} />
              <LinesField label="Highlights" value={x.highlights} onChange={(v) => patch({ highlights: v })} />
            </>
          )}
        />
      </Section>

      <Section title="Certifications">
        <ItemList
          items={draft.certifications}
          onChange={(v) => set("certifications", v)}
          blank={blankCertification}
          addLabel="Add certification"
          titleFor={(x) => x.name || "New certification"}
          render={(x, patch) => (
            <div className="grid-3">
              <TextField label="Name" value={x.name} onChange={(v) => patch({ name: v })} />
              <TextField label="Issuer" value={x.issuer} onChange={(v) => patch({ issuer: v })} />
              <TextField label="Date" value={x.date} onChange={(v) => patch({ date: v })} />
            </div>
          )}
        />
      </Section>

      <Section title="Achievements and languages">
        <LinesField
          label="Achievements"
          value={draft.achievements}
          onChange={(v) => set("achievements", v)}
          help="One per line."
        />
        <LanguagesField value={draft.languages} onChange={(v) => set("languages", v)} />
      </Section>

      <div className="save-bar">
        {save.phase === "failed" && (
          <div className="save-bar__error" role="alert">
            <p className="notice__message">{save.error.message}</p>
            {save.error.details.slice(0, 5).map((d) => (
              <p key={d.field + d.message} className="notice__hint">
                {d.field.replace(/^data\./, "")}: {d.message}
              </p>
            ))}
          </div>
        )}
        <span className="save-bar__status" role="status">
          {save.phase === "saved" ? "Profile saved" : dirty ? "Unsaved changes" : ""}
        </span>
        <button
          type="button"
          className="button"
          onClick={onSave}
          disabled={save.phase === "saving" || (!dirty && profile.status === "confirmed")}
        >
          {save.phase === "saving" ? "Saving…" : profile.status === "draft" ? "Save reviewed profile" : "Save changes"}
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------- pieces

function Section({ title, aside, children }: { title: string; aside?: string; children: ReactNode }) {
  return (
    <section className="editor-section">
      <div className="editor-section__head">
        <h3>{title}</h3>
        {aside && <p className="editor-section__aside">{aside}</p>}
      </div>
      {children}
    </section>
  );
}

function TextField({
  label,
  value,
  onChange,
  type = "text",
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: string;
}) {
  const id = useId();
  return (
    <div className="field field--tight">
      <label className="field__label" htmlFor={id}>
        {label}
      </label>
      <input id={id} className="input" type={type} value={value} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

function TextArea({
  label,
  value,
  onChange,
  rows = 3,
  help,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  rows?: number;
  help?: string;
}) {
  const id = useId();
  return (
    <div className="field field--tight">
      <label className="field__label" htmlFor={id}>
        {label}
      </label>
      <textarea id={id} className="input" rows={rows} value={value} onChange={(e) => onChange(e.target.value)} />
      {help && <p className="field__help">{help}</p>}
    </div>
  );
}

/** A list of strings edited as one line each. Blank lines are kept while typing. */
function LinesField({
  label,
  value,
  onChange,
  help = "One per line.",
}: {
  label: string;
  value: string[];
  onChange: (v: string[]) => void;
  help?: string;
}) {
  return (
    <TextArea
      label={label}
      rows={Math.min(Math.max(value.length + 1, 3), 10)}
      value={value.join("\n")}
      onChange={(v) => onChange(v.split("\n"))}
      help={help}
    />
  );
}

function ItemList<T extends Evidence>({
  items,
  onChange,
  blank,
  addLabel,
  titleFor,
  render,
}: {
  items: T[];
  onChange: (items: T[]) => void;
  blank: () => T;
  addLabel: string;
  titleFor: (item: T) => string;
  render: (item: T, patch: (p: Partial<T>) => void) => ReactNode;
}) {
  return (
    <div className="item-list">
      {items.length === 0 && <p className="muted">Nothing here yet.</p>}
      {items.map((item, index) => {
        const patch = (p: Partial<T>) => onChange(items.map((x, i) => (i === index ? { ...x, ...p } : x)));
        const title = titleFor(item);
        return (
          <article key={index} className={`item${item.warnings.length ? " item--warn" : ""}`}>
            <header className="item__head">
              <h4 className="item__title">{title}</h4>
              <button
                type="button"
                className="button button--quiet button--small"
                onClick={() => onChange(items.filter((_, i) => i !== index))}
                aria-label={`Remove ${title}`}
              >
                Remove
              </button>
            </header>
            <EvidenceNote item={item} />
            {render(item, patch)}
          </article>
        );
      })}
      <button type="button" className="button button--quiet" onClick={() => onChange([...items, blank()])}>
        {addLabel}
      </button>
    </div>
  );
}

function LanguagesField({ value, onChange }: { value: Language[]; onChange: (v: Language[]) => void }) {
  return (
    <fieldset className="field field--tight">
      <legend className="field__label">Languages</legend>
      {value.map((lang, i) => (
        <div key={i} className="lang-row">
          <input
            className="input"
            aria-label={`Language ${i + 1}`}
            placeholder="Language"
            value={lang.language}
            onChange={(e) => onChange(value.map((l, j) => (j === i ? { ...l, language: e.target.value } : l)))}
          />
          <input
            className="input"
            aria-label={`Proficiency ${i + 1}`}
            placeholder="Proficiency (e.g. fluent)"
            value={lang.proficiency}
            onChange={(e) => onChange(value.map((l, j) => (j === i ? { ...l, proficiency: e.target.value } : l)))}
          />
          <button
            type="button"
            className="tag__remove"
            aria-label={`Remove language ${lang.language || i + 1}`}
            onClick={() => onChange(value.filter((_, j) => j !== i))}
          >
            ×
          </button>
        </div>
      ))}
      <button
        type="button"
        className="link-button"
        onClick={() => onChange([...value, { language: "", proficiency: "" }])}
      >
        Add a language
      </button>
    </fieldset>
  );
}
