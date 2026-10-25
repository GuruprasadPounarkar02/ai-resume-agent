import { Link } from "react-router-dom";
import type { Job, UserState } from "../types/api";
import { formatAge, formatDay } from "../utils/format";
import { LEVEL_LABELS, otherListings, workModeText } from "../utils/jobLabels";
import { ScoreBadge } from "./ScoreBadge";
import { StatusBadge } from "./StatusBadge";

interface Props {
  job: Job;
  busy?: boolean;
  onState: (job: Job, state: UserState) => void;
}

function AlsoListed({ job }: { job: Job }) {
  const { otherSites, otherLocations } = otherListings(job);
  const n = otherLocations.length;
  return (
    <>
      {otherSites.length > 0 && <> · also on {otherSites.join(", ")}</>}
      {n > 0 && (
        <span title={otherLocations.map((d) => d.location).join("\n")}>
          {" · "}same advert in {n} other location{n === 1 ? "" : "s"}
        </span>
      )}
    </>
  );
}

export function JobCard({ job, busy, onState }: Props) {
  const shortlisted = job.user_state === "shortlisted";
  const dismissed = job.user_state === "dismissed";
  const closed = job.status === "closed";
  const place = [job.location || null, job.country && !job.location.includes(job.country) ? job.country : null]
    .filter(Boolean)
    .join(", ");

  return (
    <article className={`job-card${shortlisted ? " job-card--shortlisted" : ""}${closed ? " job-card--closed" : ""}`}>
      <div className="job-card__top">
        <div>
          <div className="job-card__head">
            <h3 className="job-card__title">
              <Link to={`/jobs/${job.id}`}>{job.title}</Link>
            </h3>
            {shortlisted && <span className="badge">Shortlisted</span>}
            {closed && <span className="badge badge--muted">Closed</span>}
            {job.application && (
              <Link to={`/applications/${job.application.id}`} className="job-card__tracked" title="Open in the application tracker">
                <StatusBadge status={job.application.status} prefix="Tracker" />
              </Link>
            )}
          </div>
          <p className="job-card__company">
            {job.company || "Company not stated"}
            {place && <span className="job-card__place"> · {place}</span>}
          </p>
        </div>
        {job.match && <ScoreBadge score={job.match.overall_score} />}
      </div>
      {job.match && (
        <p className="job-card__match">
          {job.match.skills_total > 0
            ? `${job.match.confirmed} of ${job.match.skills_total} ${job.match.skills_total === 1 ? "skill" : "skills"} shown in your resume` +
              (job.match.required_total
                ? ` · ${job.match.required_confirmed} of ${job.match.required_total} required`
                : "")
            : "No specific skills named in the listing"}
          {job.match.has_unmet && <span className="job-card__flag"> · A stated requirement isn't met</span>}
          {!job.match.has_unmet && job.match.needs_check && (
            <span className="job-card__flag job-card__flag--check"> · Has conditions to check</span>
          )}
          {job.match.confidence === "low" && <span className="muted"> · based on little text</span>}
        </p>
      )}

      <ul className="job-tags" aria-label="Job details">
        <li className={`job-tag job-tag--level-${job.experience_level}`} title={job.level_reason}>
          {LEVEL_LABELS[job.experience_level]}
        </li>
        <li className="job-tag">{workModeText(job)}</li>
        {job.salary_text && <li className="job-tag">{job.salary_text}</li>}
        {job.has_visa_mention && <li className="job-tag job-tag--note">Mentions visas or sponsorship</li>}
      </ul>

      {job.description_preview && <p className="job-card__preview">{job.description_preview}</p>}

      <p className="job-card__dates">
        {job.posted_at ? (
          <>
            Posted <time dateTime={job.posted_at}>{formatAge(job.posted_at)}</time>
          </>
        ) : (
          "Posting date not given"
        )}
        {" · found "}
        <time dateTime={job.first_seen_at}>{formatAge(job.first_seen_at)}</time>
        {job.closing_date && <> · closes {formatDay(job.closing_date)}</>}
        {" · "}
        <a href={job.source_url || job.apply_url} target="_blank" rel="noopener noreferrer">
          {job.attribution}
        </a>
        <AlsoListed job={job} />
      </p>
      {closed && job.status_note && <p className="job-card__closed">{job.status_note}</p>}

      <div className="job-card__actions">
        <Link className="button button--small" to={`/jobs/${job.id}`}>
          View details
        </Link>
        <button
          type="button"
          className="button button--small button--quiet"
          aria-pressed={shortlisted}
          disabled={busy}
          onClick={() => onState(job, shortlisted ? "new" : "shortlisted")}
        >
          {shortlisted ? "Remove from shortlist" : "Shortlist"}
        </button>
        <button
          type="button"
          className="button button--small button--quiet"
          disabled={busy}
          onClick={() => onState(job, dismissed ? "new" : "dismissed")}
        >
          {dismissed ? "Restore" : "Not interested"}
        </button>
        {job.apply_url && !closed && (
          <a
            className="button button--small button--quiet"
            href={job.apply_url}
            target="_blank"
            rel="noopener noreferrer"
          >
            Apply on {job.source_name.replace(/ boards$/, "")} <span aria-hidden="true">↗</span>
            <span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        )}
      </div>
    </article>
  );
}
