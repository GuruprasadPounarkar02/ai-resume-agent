import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { toApiError, useApi } from "../hooks/useApi";
import { api, ApiError } from "../services/api";
import type { CoverLetterDetail, CoverLetterText, LetterIssue } from "../types/api";
import { formatDate } from "../utils/format";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";
import { useUnsavedChanges } from "../hooks/useUnsavedChanges";

const ISSUE_GROUPS: { kind: LetterIssue["kind"]; title: string; help: string }[] = [
  { kind: "placeholder", title: "To fill in", help: "Replace or delete the text in [brackets]." },
  {
    kind: "unsupported",
    title: "Not found in your resume",
    help: "Check each one is true. If it is, you can keep it and confirm when you approve.",
  },
  { kind: "style", title: "Style notes", help: "Suggestions only." },
];

/** One entry per sentence, with all its messages (a sentence can fail several checks). */
export function groupBySentence(issues: LetterIssue[]): { sentence: string; messages: string[] }[] {
  const out: { sentence: string; messages: string[] }[] = [];
  for (const issue of issues) {
    const existing = issue.sentence ? out.find((o) => o.sentence === issue.sentence) : undefined;
    if (existing) existing.messages.push(issue.message);
    else out.push({ sentence: issue.sentence, messages: [issue.message] });
  }
  return out;
}

function textOf(letter: CoverLetterDetail): CoverLetterText {
  return { greeting: letter.greeting, body: letter.body, closing: letter.closing, signature: letter.signature };
}

export function fullLetter(text: CoverLetterText): string {
  return [text.greeting, text.body, `${text.closing}\n${text.signature}`].filter((p) => p.trim()).join("\n\n");
}

export function CoverLetterPage() {
  const { id } = useParams();
  const letterId = Number(id);
  const navigate = useNavigate();
  const state = useApi(() => api.coverLetter(letterId));
  useDocumentTitle(state.data ? `Cover letter v${state.data.version} · ${state.data.job_title}` : "Cover letter");
  const [letter, setLetter] = useState<CoverLetterDetail | null>(null);
  const [text, setText] = useState<CoverLetterText | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [confirmUnsupported, setConfirmUnsupported] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (state.data) {
      setLetter(state.data);
      setText(textOf(state.data));
    }
  }, [state.data]);

  const unsaved =
    !!letter && !!text && (["greeting", "body", "closing", "signature"] as const).some((k) => letter[k] !== text[k]);
  useUnsavedChanges(unsaved);

  if (state.error) {
    return (
      <div className="page">
        <p className="back-link">
          <Link to="/letters">← Cover letters</Link>
        </p>
        <ErrorNotice error={state.error} onRetry={state.reload} />
      </div>
    );
  }
  if (!letter || !text) {
    return (
      <div className="page">
        <Loading />
      </div>
    );
  }

  const saved = textOf(letter);
  const dirty = (Object.keys(saved) as (keyof CoverLetterText)[]).some((k) => saved[k] !== text[k]);
  const approved = letter.status === "approved";
  const unsupported = groupBySentence(letter.issues.filter((i) => i.kind === "unsupported"));
  const placeholders = letter.issues.filter((i) => i.kind === "placeholder");
  const words = text.body.split(/\s+/).filter(Boolean).length;

  const run = async (action: () => Promise<CoverLetterDetail>) => {
    setBusy(true);
    setError(null);
    try {
      const next = await action();
      setLetter(next);
      setText(textOf(next));
      setConfirmUnsupported(false);
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const save = () => run(() => api.saveCoverLetter(letter.id, text));
  const approve = () => run(() => api.approveCoverLetter(letter.id, confirmUnsupported));

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(fullLetter(text));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2500);
    } catch {
      setError(new ApiError("Couldn't copy to the clipboard. Select the text and copy it yourself.", 0, "clipboard"));
    }
  };

  const remove = async () => {
    try {
      await api.deleteCoverLetter(letter.id);
      navigate(letter.job_id ? `/jobs/${letter.job_id}` : "/letters");
    } catch (err) {
      setError(toApiError(err));
    }
  };

  const field = (key: keyof CoverLetterText, label: string) => (
    <div className="field field--tight">
      <label className="field__label" htmlFor={`letter-${key}`}>
        {label}
      </label>
      <input
        id={`letter-${key}`}
        className="input"
        value={text[key]}
        maxLength={200}
        onChange={(e) => setText({ ...text, [key]: e.target.value })}
      />
    </div>
  );

  return (
    <div className="page page--wide">
      <p className="back-link">
        {letter.job_id ? <Link to={`/jobs/${letter.job_id}`}>← Back to the job</Link> : <Link to="/letters">← Cover letters</Link>}
      </p>
      <header className="page__header">
        <h1>
          Cover letter <span className="muted">v{letter.version}</span>
        </h1>
        <p className="lede">
          For {letter.job_title}
          {letter.company && ` at ${letter.company}`}. CareerPilot never sends it; you do.
        </p>
      </header>

      <div className="version-bar">
        <span className={`badge${approved ? "" : " badge--muted"}`}>{approved ? "Approved" : "Draft"}</span>
        <span className="muted">
          Created {formatDate(letter.created_at)}
          {letter.method === "ai" ? ` · drafted by ${letter.model ?? "your local model"}` : " · from the template"}
          {letter.edited && " · edited by you"}
          {letter.approved_at && ` · approved ${formatDate(letter.approved_at)}`}
        </span>
        <div className="version-bar__actions">
          {approved && !dirty && (
            <a className="button" href={api.coverLetterDownloadUrl(letter.id)} download>
              Download DOCX
            </a>
          )}
          <button type="button" className="button button--quiet" onClick={copy}>
            {copied ? "Copied" : "Copy text"}
          </button>
          {!confirmDelete ? (
            <button type="button" className="button button--quiet button--danger" onClick={() => setConfirmDelete(true)}>
              Delete
            </button>
          ) : (
            <span className="confirm-inline" role="alert">
              Delete this letter?{" "}
              <button type="button" className="button button--small button--danger-solid" onClick={remove}>
                Delete letter
              </button>{" "}
              <button type="button" className="button button--small button--quiet" onClick={() => setConfirmDelete(false)}>
                Cancel
              </button>
            </span>
          )}
        </div>
      </div>

      {letter.generation_note && (
        <div className="notice notice--draft" role="status">
          <p className="notice__message">{letter.generation_note}</p>
        </div>
      )}
      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}

      <div className="letter-layout">
        <section className="panel letter-editor" aria-labelledby="editor-heading">
          <h2 id="editor-heading">Letter</h2>
          {field("greeting", "Greeting")}
          <div className="field field--tight">
            <label className="field__label" htmlFor="letter-body">
              Body
            </label>
            <textarea
              id="letter-body"
              className="input letter-body"
              rows={20}
              maxLength={8000}
              value={text.body}
              onChange={(e) => setText({ ...text, body: e.target.value })}
              aria-describedby="letter-body-help"
            />
            <p className="field__help" id="letter-body-help">
              {words} words. Leave a blank line between paragraphs.
            </p>
          </div>
          <div className="letter-editor__pair">
            {field("closing", "Closing")}
            {field("signature", "Your name")}
          </div>
          <div className="letter-editor__actions">
            <button type="button" className="button" onClick={save} disabled={!dirty || busy}>
              {busy && dirty ? "Saving…" : "Save changes"}
            </button>
            {dirty && (
              <button type="button" className="button button--quiet" onClick={() => setText(saved)} disabled={busy}>
                Undo changes
              </button>
            )}
            <span className="muted" role="status">
              {dirty ? "Unsaved changes. Checks update when you save." : approved ? "" : "All changes saved."}
            </span>
          </div>
        </section>

        <aside className="letter-side">
          <section className="panel" aria-labelledby="approve-heading">
            <h2 id="approve-heading">{approved ? "Approved" : "Approve"}</h2>
            {approved ? (
              <p className="field__help">
                The DOCX is ready. Editing the letter puts it back to draft until you approve it again.
              </p>
            ) : (
              <>
                <p className="field__help">
                  Read the letter through. Approving creates a DOCX you can download and send yourself.
                </p>
                {unsupported.length > 0 && placeholders.length === 0 && (
                  <label className="check-label letter-confirm">
                    <input
                      type="checkbox"
                      checked={confirmUnsupported}
                      onChange={(e) => setConfirmUnsupported(e.target.checked)}
                    />
                    I've checked the {unsupported.length === 1 ? "sentence" : "sentences"} not found in my resume, and{" "}
                    {unsupported.length === 1 ? "it is" : "they are"} true
                  </label>
                )}
                <button
                  type="button"
                  className="button"
                  onClick={approve}
                  disabled={busy || dirty || placeholders.length > 0 || (unsupported.length > 0 && !confirmUnsupported)}
                >
                  Approve
                </button>
                {dirty && <p className="field__help">Save your changes first.</p>}
                {!dirty && placeholders.length > 0 && <p className="field__help">Fill in the text in [brackets] first.</p>}
              </>
            )}
          </section>

          <section className="panel" aria-labelledby="checks-heading">
            <h2 id="checks-heading">Checks</h2>
            {letter.issues.length === 0 ? (
              <p className="muted">No problems found.</p>
            ) : (
              ISSUE_GROUPS.map((group) => {
                const items = groupBySentence(letter.issues.filter((i) => i.kind === group.kind));
                if (!items.length) return null;
                return (
                  <div key={group.kind} className={`letter-issues letter-issues--${group.kind}`}>
                    <h3>
                      {group.title} <span className="muted">({items.length})</span>
                    </h3>
                    <p className="field__help">{group.help}</p>
                    <ul className="plain-list">
                      {items.map((item, n) => (
                        <li key={`${item.sentence}-${n}`}>
                          {item.sentence && <q>{item.sentence}</q>}
                          <span>{item.messages.join(" ")}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                );
              })
            )}
          </section>

          {(letter.coverage.mentioned.length > 0 || letter.coverage.not_mentioned.length > 0) && (
            <section className="panel" aria-labelledby="coverage-heading">
              <h2 id="coverage-heading">Required skills you have</h2>
              {letter.coverage.mentioned.length > 0 && (
                <p>
                  <strong>Mentioned:</strong> {letter.coverage.mentioned.join(", ")}
                </p>
              )}
              {letter.coverage.not_mentioned.length > 0 && (
                <p>
                  <strong>Not mentioned:</strong> {letter.coverage.not_mentioned.join(", ")}
                </p>
              )}
              <p className="field__help">You don't need to mention every one. Pick the ones you can back up best.</p>
            </section>
          )}

          {letter.removed.length > 0 && (
            <section className="panel" aria-labelledby="removed-heading">
              <h2 id="removed-heading">Taken out of the draft ({letter.removed.length})</h2>
              <p className="field__help">
                Your local model wrote these, but they couldn't be matched to your resume. If one is true, add it back
                in your own words.
              </p>
              <ul className="plain-list letter-removed">
                {letter.removed.map((r, n) => (
                  <li key={`${r.sentence}-${n}`}>
                    <q>{r.sentence}</q>
                    <span className="muted">{r.reasons.join(" ")}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <p className="field__help">{letter.employer_note}</p>
        </aside>
      </div>
    </div>
  );
}
