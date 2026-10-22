import { useEffect, useState } from "react";
import { ErrorNotice } from "../components/ErrorNotice";
import { FileDrop } from "../components/FileDrop";
import { ProfileEditor } from "../components/ProfileEditor";
import { toApiError, useApi } from "../hooks/useApi";
import { useElapsed } from "../hooks/useElapsed";
import { api, type ApiError } from "../services/api";
import type { NewerReading, ParseResult, Profile, ResumeSummary } from "../types/api";
import { formatBytes, formatDate, formatDuration } from "../utils/format";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

type Notice =
  | { kind: "success"; message: string; hint?: string }
  | { kind: "warn"; message: string; hint?: string; replaceFrom?: number }
  | { kind: "error"; error: ApiError };

const STATUS_TEXT: Record<ResumeSummary["parse_status"], string> = {
  not_started: "Not read yet",
  parsed: "Read with AI",
  partial: "Read without AI",
  failed: "Couldn't be read",
};

export function ResumeProfilePage() {
  useDocumentTitle("Resume profile");
  const resumes = useApi(api.resumes);
  const profileState = useApi(api.profile);
  const settings = useApi(api.settings);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [editorVersion, setEditorVersion] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [parsingId, setParsingId] = useState<number | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [hideNewer, setHideNewer] = useState<string | null>(null);

  useEffect(() => {
    if (profileState.data) setProfile(profileState.data);
  }, [profileState.data]);

  const maxMb = settings.data?.max_upload_size_mb ?? 10;
  const list = resumes.data ?? [];
  const master = list.find((r) => r.is_master) ?? null;
  const others = list.filter((r) => !r.is_master);
  const busy = uploading || parsingId !== null;

  const refreshProfile = async () => {
    const fresh = await api.profile();
    setProfile(fresh);
    setEditorVersion((v) => v + 1);
  };

  const runParse = async (resume: ResumeSummary) => {
    setParsingId(resume.id);
    setNotice(null);
    try {
      const result: ParseResult = await api.parseResume(resume.id);
      resumes.reload();
      if (result.profile_updated) {
        await refreshProfile();
      } else {
        // Only refresh the "newer reading" notice; unsaved edits in the editor are kept.
        const fresh = await api.profile();
        setProfile((p) => (p ? { ...p, newer_reading: fresh.newer_reading } : fresh));
      }
      const r = result.resume;
      if (r.parse_status === "partial") {
        setNotice({
          kind: "warn",
          message: "The AI step didn't finish, so only contact details and known skills were found.",
          hint: `${r.parse_error ?? ""} Fix the problem, then choose “Read again”.`.trim(),
        });
      } else if (result.profile_note) {
        setNotice({ kind: "warn", message: result.profile_note, replaceFrom: r.id });
      } else if (result.profile_updated) {
        setNotice({
          kind: "success",
          message: "Your profile draft is ready. Review it below and save it.",
        });
      } else {
        setNotice({
          kind: "success",
          message: `“${r.original_filename}” has been read.`,
          hint: "It isn't your master resume, so your profile wasn't changed.",
        });
      }
    } catch (err) {
      setNotice({ kind: "error", error: toApiError(err) });
    } finally {
      setParsingId(null);
    }
  };

  const onFile = async (file: File) => {
    setUploading(true);
    setNotice(null);
    try {
      const uploaded = await api.uploadResume(file);
      resumes.reload();
      setUploading(false);
      if (uploaded.is_master) {
        await runParse(uploaded);
      } else {
        setNotice({
          kind: "success",
          message: `Uploaded “${uploaded.original_filename}”.`,
          hint: "Your master resume is unchanged. Use “Make master” if this version should replace it.",
        });
      }
    } catch (err) {
      setNotice({ kind: "error", error: toApiError(err) });
      setUploading(false);
    }
  };

  const replaceProfile = async (id: number) => {
    try {
      setProfile(await api.replaceProfileFromResume(id));
      setEditorVersion((v) => v + 1);
      setNotice({ kind: "success", message: "Profile replaced with the new extraction. Review it and save." });
    } catch (err) {
      setNotice({ kind: "error", error: toApiError(err) });
    }
  };

  const makeMaster = async (resume: ResumeSummary) => {
    try {
      await api.makeMaster(resume.id);
      resumes.reload();
      setNotice({
        kind: "warn",
        message: `“${resume.original_filename}” is now your master resume.`,
        hint:
          resume.parse_status === "parsed"
            ? "Your profile still holds your previous details."
            : "Read it with AI to build a profile from it.",
        replaceFrom: resume.parse_status === "parsed" ? resume.id : undefined,
      });
    } catch (err) {
      setNotice({ kind: "error", error: toApiError(err) });
    }
  };

  const remove = async (resume: ResumeSummary) => {
    try {
      await api.deleteResume(resume.id);
      resumes.reload();
      profileState.reload();
      setNotice({ kind: "success", message: `Deleted “${resume.original_filename}” from your computer.` });
    } catch (err) {
      setNotice({ kind: "error", error: toApiError(err) });
    }
  };

  if (resumes.error) {
    return (
      <div className="page">
        <header className="page__header">
          <h1>Resume profile</h1>
        </header>
        <ErrorNotice error={resumes.error} onRetry={resumes.reload} />
      </div>
    );
  }

  return (
    <div className="page page--wide">
      <header className="page__header">
        <h1>Resume profile</h1>
        <p className="lede">
          Upload your resume once. CareerPilot reads it on this computer and builds a profile you can check and
          correct. Your original file is never changed.
        </p>
      </header>

      {notice && <NoticeBanner notice={notice} onReplace={replaceProfile} onDismiss={() => setNotice(null)} />}
      {profile?.newer_reading &&
        !(notice?.kind === "warn" && notice.replaceFrom !== undefined) &&
        hideNewer !== profile.newer_reading.parsed_at && (
          <NewerReadingBanner
            reading={profile.newer_reading}
            onUse={() => replaceProfile(profile.newer_reading!.resume_id)}
            onDismiss={() => setHideNewer(profile.newer_reading!.parsed_at)}
          />
        )}

      <section className="resumes" aria-labelledby="resumes-heading">
        <h2 id="resumes-heading" className="section-title">
          Your resumes
        </h2>

        {resumes.loading && !resumes.data ? (
          <Loading />
        ) : !master && list.length === 0 ? (
          <FileDrop maxSizeMb={maxMb} busy={busy} onFile={onFile} />
        ) : (
          <>
            {master ? (
              <ResumeCard
                resume={master}
                parsing={parsingId === master.id}
                busy={busy}
                isProfileSource={profile?.source_resume_id === master.id}
                onParse={() => runParse(master)}
                onReplace={() => replaceProfile(master.id)}
                onDelete={() => remove(master)}
              />
            ) : (
              <p className="notice notice--draft notice__message">
                No master resume selected. Choose “Make master” on one of the versions below.
              </p>
            )}
            {others.length > 0 && (
              <div className="versions">
                <h3 className="versions__title">Other versions</h3>
                {others.map((r) => (
                  <ResumeCard
                    key={r.id}
                    resume={r}
                    parsing={parsingId === r.id}
                    busy={busy}
                    isProfileSource={profile?.source_resume_id === r.id}
                    onParse={() => runParse(r)}
                    onMakeMaster={() => makeMaster(r)}
                    onReplace={() => replaceProfile(r.id)}
                    onDelete={() => remove(r)}
                  />
                ))}
              </div>
            )}
            <FileDrop maxSizeMb={maxMb} busy={busy} compact onFile={onFile} />
          </>
        )}
        {uploading && (
          <p className="progress" role="status">
            Uploading and reading the text…
          </p>
        )}
      </section>

      <section className="profile-section" aria-labelledby="profile-heading">
        <h2 id="profile-heading" className="section-title">
          Profile
        </h2>
        {profileState.error ? (
          <ErrorNotice error={profileState.error} onRetry={profileState.reload} />
        ) : !profile ? (
          <Loading />
        ) : !profile.exists ? (
          <p className="muted">
            Your profile appears here after your resume has been read. Upload a resume above to start.
          </p>
        ) : (
          <ProfileEditor key={editorVersion} profile={profile} onSaved={setProfile} />
        )}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------- pieces

function NewerReadingBanner({
  reading,
  onUse,
  onDismiss,
}: {
  reading: NewerReading;
  onUse: () => void;
  onDismiss: () => void;
}) {
  return (
    <div className="notice notice--warn" role="status">
      <p className="notice__message">
        {reading.reason === "reread"
          ? `There is a newer reading of your master resume “${reading.resume_filename}” (${formatDate(reading.parsed_at)}).`
          : `Your master resume is now “${reading.resume_filename}”, but your profile was built from a different file.`}
      </p>
      <p className="notice__hint">
        Your profile doesn't include it yet. Using it replaces the profile below with a new draft to review; your
        current edits are replaced.
      </p>
      <div className="notice__actions">
        <button type="button" className="button" onClick={onUse}>
          Use the newer reading
        </button>
        <button type="button" className="button button--quiet" onClick={onDismiss}>
          Keep my current profile
        </button>
      </div>
    </div>
  );
}

function NoticeBanner({
  notice,
  onReplace,
  onDismiss,
}: {
  notice: Notice;
  onReplace: (id: number) => void;
  onDismiss: () => void;
}) {
  if (notice.kind === "error") {
    return <ErrorNotice error={notice.error} onRetry={onDismiss} retryLabel="Dismiss" />;
  }
  return (
    <div className={`notice notice--${notice.kind}`} role={notice.kind === "warn" ? "alert" : "status"}>
      <p className="notice__message">{notice.message}</p>
      {notice.hint && <p className="notice__hint">{notice.hint}</p>}
      <div className="notice__actions">
        {notice.kind === "warn" && notice.replaceFrom !== undefined && (
          <button type="button" className="button" onClick={() => onReplace(notice.replaceFrom!)}>
            Replace profile with this resume
          </button>
        )}
        <button type="button" className="button button--quiet" onClick={onDismiss}>
          Dismiss
        </button>
      </div>
    </div>
  );
}

function ResumeCard({
  resume,
  parsing,
  busy,
  isProfileSource,
  onParse,
  onMakeMaster,
  onReplace,
  onDelete,
}: {
  resume: ResumeSummary;
  parsing: boolean;
  busy: boolean;
  isProfileSource: boolean;
  onParse: () => void;
  onMakeMaster?: () => void;
  onReplace: () => void;
  onDelete: () => void;
}) {
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [text, setText] = useState<string | null>(null);
  const [textError, setTextError] = useState<ApiError | null>(null);
  const elapsed = useElapsed(parsing);

  const loadText = async (open: boolean) => {
    if (!open || text !== null) return;
    try {
      setText((await api.resume(resume.id)).extracted_text);
    } catch (err) {
      setTextError(toApiError(err));
    }
  };

  const meta = [
    resume.file_type.toUpperCase(),
    formatBytes(resume.size_bytes),
    resume.page_count ? `${resume.page_count} page${resume.page_count === 1 ? "" : "s"}` : null,
    `uploaded ${formatDate(resume.created_at)}`,
  ].filter(Boolean);

  return (
    <article className={`resume-card${resume.is_master ? " resume-card--master" : ""}`}>
      <div className="resume-card__main">
        <div>
          <h3 className="resume-card__name">
            {resume.original_filename}
            {resume.is_master && <span className="badge">Master</span>}
          </h3>
          <p className="resume-card__meta">{meta.join(", ")}</p>
          <p className={`resume-card__status resume-card__status--${resume.parse_status}`}>
            {STATUS_TEXT[resume.parse_status]}
            {resume.parsed_model && ` with ${resume.parsed_model}`}
            {resume.parsed_at && ` on ${formatDate(resume.parsed_at)}`}
            {isProfileSource && " · your profile is based on this file"}
          </p>
        </div>
        <div className="resume-card__actions">
          <button type="button" className="button" onClick={onParse} disabled={busy}>
            {parsing ? "Reading…" : resume.parse_status === "not_started" ? "Read with AI" : "Read again"}
          </button>
          {onMakeMaster && (
            <button type="button" className="button button--quiet" onClick={onMakeMaster} disabled={busy}>
              Make master
            </button>
          )}
          {resume.parse_status === "parsed" && !isProfileSource && (
            <button type="button" className="button button--quiet" onClick={onReplace} disabled={busy}>
              Use for profile
            </button>
          )}
          <a className="button button--quiet" href={api.resumeFileUrl(resume.id)} download>
            Download
          </a>
          {!confirmDelete && (
            <button
              type="button"
              className="button button--quiet button--danger"
              onClick={() => setConfirmDelete(true)}
              disabled={busy}
            >
              Delete
            </button>
          )}
        </div>
      </div>

      {parsing && (
        <p className="progress" role="status">
          Reading your resume with your local model ({formatDuration(elapsed)}). This usually takes one to three
          minutes on a laptop. Keep this tab open.
        </p>
      )}

      {confirmDelete && (
        <div className="confirm" role="alert">
          <p>
            Delete “{resume.original_filename}”? The file is removed from your computer. Your saved profile is
            kept.
          </p>
          <button type="button" className="button button--danger-solid" onClick={onDelete}>
            Delete file
          </button>
          <button type="button" className="button button--quiet" onClick={() => setConfirmDelete(false)}>
            Cancel
          </button>
        </div>
      )}

      <details className="resume-card__text" onToggle={(e) => loadText((e.target as HTMLDetailsElement).open)}>
        <summary>View extracted text ({resume.text_length.toLocaleString()} characters)</summary>
        {textError ? (
          <ErrorNotice error={textError} />
        ) : text === null ? (
          <Loading />
        ) : (
          <pre className="extracted">{text}</pre>
        )}
      </details>
    </article>
  );
}
