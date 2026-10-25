"""Numbers and lists for the dashboard. Everything is counted from the database; nothing is estimated."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Application, ApplicationEvent, CoverLetter, Job, JobSearchRun, ResumeVersion
from app.schemas.application import (
    STATUS_LABELS,
    STATUSES,
    SUBMITTED,
    ActivityItem,
    DashboardApplications,
    DashboardJobs,
    DashboardOut,
    DashboardQueue,
    UpcomingItem,
)
from app.services import match_service
from app.utils.timeutil import as_utc

UPCOMING_DAYS = 14
ACTIVITY_LIMIT = 12


def _job_counts(db: Session, now: datetime) -> DashboardJobs:
    distinct = select(func.count(Job.id)).where(Job.duplicate_of_id.is_(None))
    return DashboardJobs(
        total=db.scalar(distinct) or 0,
        new_this_week=db.scalar(
            distinct.where(Job.user_state == "new", Job.first_seen_at >= now - timedelta(days=7))
        )
        or 0,
        shortlisted=db.scalar(distinct.where(Job.user_state == "shortlisted")) or 0,
    )


def _application_counts(db: Session, apps: list[Application]) -> DashboardApplications:
    by_status = {s: 0 for s in STATUSES}
    for a in apps:
        by_status[a.status] += 1
    # Stages each application has ever reached, so an interview still counts after a later rejection.
    reached: dict[int, set[str]] = {a.id: {a.status} for a in apps}
    for app_id, to_status in db.execute(
        select(ApplicationEvent.application_id, ApplicationEvent.to_status).where(
            ApplicationEvent.to_status.is_not(None)
        )
    ):
        reached.setdefault(app_id, set()).add(to_status)
    submitted = sum(1 for a in apps if a.applied_on is not None or a.status in SUBMITTED)
    interviews = sum(1 for a in apps if a.interview_at is not None or reached[a.id] & {"interview", "offer"})
    offers = sum(1 for a in apps if "offer" in reached[a.id])
    return DashboardApplications(
        tracked=len(apps),
        by_status=by_status,
        submitted=submitted,
        interviews=interviews,
        offers=offers,
        active=sum(1 for a in apps if a.status not in ("offer", "rejected", "withdrawn")),
    )


def _upcoming(apps: list[Application], today: date) -> list[UpcomingItem]:
    horizon = today + timedelta(days=UPCOMING_DAYS)
    items: list[UpcomingItem] = []
    for a in apps:
        closed = a.status in ("rejected", "withdrawn")
        base = {"application_id": a.id, "job_title": a.job_title, "company": a.company}
        preparing = a.status in ("discovered", "shortlisted", "resume_generated", "ready_to_review")
        if a.deadline and preparing and today - timedelta(days=3) <= a.deadline <= horizon:
            items.append(UpcomingItem(**base, kind="deadline", date=a.deadline, overdue=a.deadline < today))
        if a.follow_up_on and not closed and a.follow_up_on <= horizon:
            items.append(
                UpcomingItem(**base, kind="follow_up", date=a.follow_up_on, overdue=a.follow_up_on < today)
            )
        if a.interview_at and not closed and today <= a.interview_at.date() <= horizon:
            items.append(
                UpcomingItem(
                    **base,
                    kind="interview",
                    date=a.interview_at.date(),
                    time=f"{a.interview_at:%H:%M}",
                    overdue=False,
                )
            )
    items.sort(key=lambda i: (i.date, i.time or "", i.kind))
    return items[:12]


def _what(title: str, company: str) -> str:
    return f"{title} at {company}" if company else title


def _activity(db: Session) -> list[ActivityItem]:
    items: list[ActivityItem] = []
    events = db.execute(
        select(ApplicationEvent, Application)
        .join(Application, Application.id == ApplicationEvent.application_id)
        .order_by(ApplicationEvent.created_at.desc(), ApplicationEvent.id.desc())
        .limit(ACTIVITY_LIMIT)
    ).all()
    for event, app in events:
        what = _what(app.job_title, app.company)
        if event.kind == "created":
            text = f"Started tracking {what}"
        elif event.kind == "status" and event.to_status:
            text = f"{what}: now {STATUS_LABELS[event.to_status]}"
        else:
            text = f"{what}: {event.message}"
        items.append(
            ActivityItem(
                kind="application",
                at=as_utc(event.created_at),  # type: ignore[arg-type]
                text=text,
                link=f"/applications/{app.id}",
            )
        )

    runs = db.execute(
        select(
            JobSearchRun.run_id,
            func.max(JobSearchRun.finished_at),
            func.sum(JobSearchRun.new_count),
            func.sum(JobSearchRun.kept_count),
        )
        .where(JobSearchRun.finished_at.is_not(None))
        .group_by(JobSearchRun.run_id)
        .order_by(func.max(JobSearchRun.finished_at).desc())
        .limit(ACTIVITY_LIMIT)
    ).all()
    for _run_id, finished, new, kept in runs:
        items.append(
            ActivityItem(
                kind="search",
                at=as_utc(finished),  # type: ignore[arg-type]
                text=f"Job search: {kept or 0} matching listing{'s' if kept != 1 else ''}, {new or 0} new",
                link="/jobs",
            )
        )

    for v in db.scalars(
        select(ResumeVersion).order_by(ResumeVersion.created_at.desc()).limit(ACTIVITY_LIMIT)
    ):
        items.append(
            ActivityItem(
                kind="resume",
                at=as_utc(v.created_at),  # type: ignore[arg-type]
                text=f"Tailored resume v{v.version} for {_what(v.job_title, v.company)}",
                link=f"/tailored/{v.id}",
            )
        )
    for c in db.scalars(select(CoverLetter).order_by(CoverLetter.created_at.desc()).limit(ACTIVITY_LIMIT)):
        items.append(
            ActivityItem(
                kind="letter",
                at=as_utc(c.created_at),  # type: ignore[arg-type]
                text=f"Cover letter v{c.version} for {_what(c.job_title, c.company)}",
                link=f"/letters/{c.id}",
            )
        )
    items.sort(key=lambda i: i.at, reverse=True)
    return items[:ACTIVITY_LIMIT]


def _queue(db: Session) -> DashboardQueue:
    from app.services import application_service, prep_service

    states = [i.readiness.state for i in application_service.list_applications(db).items]
    run = prep_service.latest(db)
    queue = DashboardQueue(needs_review=states.count("needs_review"), ready=states.count("ready"))
    if run is not None:
        queue.run_status = run.status
        queue.run_total = len(run.items)
        queue.run_done = sum(1 for i in run.items if i.status in ("done", "skipped", "failed"))
    return queue


def dashboard(db: Session, *, today: date | None = None, now: datetime | None = None) -> DashboardOut:
    today = today or date.today()
    now = now or datetime.now(UTC)
    apps = list(db.scalars(select(Application)))
    return DashboardOut(
        has_profile=match_service.context(db) is not None,
        jobs=_job_counts(db, now),
        applications=_application_counts(db, apps),
        queue=_queue(db),
        upcoming=_upcoming(apps, today),
        activity=_activity(db),
    )
