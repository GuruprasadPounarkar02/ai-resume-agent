"""Preparing many applications in one go, in the background.

Press "Prepare applications" and CareerPilot picks the jobs that match your settings, then for
each one, in order of match score:

1. adds it to your tracker (as Shortlisted),
2. makes a tailored resume (or uses your original resume, if you chose that),
3. writes a cover letter (optional),
4. moves it to "Resume generated", ready for you to review.

Nothing is approved, sent or submitted. Every document waits for your review, and you open and
submit each application yourself.

**Stop** takes effect before the next call to your local model (or between jobs), so it
reacts within one model call. The job being prepared when you stop is rolled back completely,
so it is redone from the start if you continue. Only one run works at a time. If the backend
is restarted mid-run, the run is marked stopped and can be continued.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.errors import AppError
from app.models import Application, CoverLetter, Job, JobMatch, PrepItem, PrepRun, ResumeVersion
from app.schemas.application import STATUS_LABELS, ApplicationCreate
from app.schemas.prep import PrepCandidate, PrepCounts, PrepCriteria, PrepItemOut, PrepPreview, PrepRunOut
from app.services import (
    application_service,
    cover_letter_service,
    match_service,
    resume_version_service,
)
from app.services.llm_service import (
    LLMService,
    ModelNotConfiguredError,
    ModelNotFoundError,
    OllamaUnavailableError,
)
from app.utils.timeutil import as_utc

logger = logging.getLogger("careerpilot.prep")

ACTIVE = ("running", "stopping")

# Starting, continuing and stopping runs, and deleting data, happen one at a time, so two requests
# can't both start a run or leave one marked active with nobody working on it.
_CONTROL = threading.Lock()
# The local AI isn't there at all: stop the run rather than fail every remaining job.
_AI_GONE = (OllamaUnavailableError, ModelNotConfiguredError, ModelNotFoundError)


class PrepStopped(Exception):
    """You pressed Stop."""


class StoppableLLM:
    """Wraps the LLM service so a run can stop before its next model call."""

    def __init__(self, llm: LLMService, stop: threading.Event) -> None:
        self._llm = llm
        self._stop = stop

    @property
    def model(self) -> str | None:
        return self._llm.model

    def generate_structured(self, *args, **kwargs):
        if self._stop.is_set():
            raise PrepStopped
        return self._llm.generate_structured(*args, **kwargs)

    def __getattr__(self, name: str):
        return getattr(self._llm, name)


# ----------------------------------------------------------------------------- choosing jobs


def select_jobs(db: Session, criteria: PrepCriteria) -> tuple[list[tuple[Job, int]], int, int]:
    """Best matches first. Returns (chosen, skipped because already tracked, total scoring high enough)."""
    match_service.ensure_scores(db)
    stmt = (
        select(Job, JobMatch.overall_score)
        .join(JobMatch, JobMatch.job_id == Job.id)
        .where(
            JobMatch.overall_score >= criteria.min_score,
            Job.duplicate_of_id.is_(None),
            Job.user_state != "dismissed",
            Job.status != "closed",
        )
        .order_by(JobMatch.overall_score.desc(), Job.first_seen_at.desc(), Job.id)
    )
    if criteria.levels:
        stmt = stmt.where(Job.experience_level.in_(criteria.levels))
    chosen: list[tuple[Job, int]] = []
    skipped = total = 0
    for job, score in db.execute(stmt):
        total += 1
        if application_service.existing_for_job(db, job) is not None:
            skipped += 1
            continue
        if len(chosen) < criteria.limit:
            chosen.append((job, score))
    return chosen, skipped, total


def preview(db: Session, criteria: PrepCriteria) -> PrepPreview:
    match_service.require_context(db)
    chosen, skipped, total = select_jobs(db, criteria)
    return PrepPreview(
        jobs=[
            PrepCandidate(
                job_id=j.id,
                job_title=j.title,
                company=j.company,
                match_score=score,
                experience_level=j.experience_level,
            )
            for j, score in chosen
        ],
        skipped_tracked=skipped,
        total_matching=total,
    )


# ----------------------------------------------------------------------------- read


def _item_out(item: PrepItem) -> PrepItemOut:
    return PrepItemOut(
        id=item.id,
        position=item.position,
        job_id=item.job_id,
        job_title=item.job_title,
        company=item.company,
        match_score=item.match_score,
        status=item.status,  # type: ignore[arg-type]
        step=item.step,
        message=item.message,
        application_id=item.application_id,
        started_at=as_utc(item.started_at),
        finished_at=as_utc(item.finished_at),
    )


def run_out(run: PrepRun) -> PrepRunOut:
    counts = PrepCounts()
    current = None
    for item in run.items:
        setattr(counts, item.status, getattr(counts, item.status) + 1)
        if item.status == "working":
            current = _item_out(item)
    return PrepRunOut(
        id=run.id,
        status=run.status,  # type: ignore[arg-type]
        criteria=PrepCriteria.model_validate(run.criteria),
        message=run.message,
        counts=counts,
        total=len(run.items),
        current=current,
        items=[_item_out(i) for i in run.items],
        can_continue=run.status in ("stopped", "failed") and counts.pending > 0,
        created_at=as_utc(run.created_at),  # type: ignore[arg-type]
        started_at=as_utc(run.started_at),
        finished_at=as_utc(run.finished_at),
    )


def get_or_404(db: Session, run_id: int) -> PrepRun:
    run = db.get(PrepRun, run_id)
    if run is None:
        raise AppError("That preparation run doesn't exist.", code="prep_run_not_found", status_code=404)
    return run


def latest(db: Session) -> PrepRun | None:
    return db.scalars(select(PrepRun).order_by(PrepRun.id.desc())).first()


def recent(db: Session, limit: int = 10) -> list[PrepRun]:
    return list(db.scalars(select(PrepRun).order_by(PrepRun.id.desc()).limit(limit)))


def _active(db: Session) -> PrepRun | None:
    return db.scalars(select(PrepRun).where(PrepRun.status.in_(ACTIVE))).first()


# ----------------------------------------------------------------------------- start / stop / continue


def _busy_error() -> AppError:
    return AppError(
        "Applications are already being prepared.",
        hint="Wait for the current run to finish, or stop it first.",
        code="prep_run_active",
        status_code=409,
    )


def _check_can_run(db: Session, llm: LLMService, criteria: PrepCriteria) -> None:
    match_service.require_context(db)
    if criteria.resume_mode == "original" and application_service.original_resume(db) is None:
        raise AppError(
            "There's no uploaded resume to send.",
            hint="Upload your resume on the Resume profile page, or choose tailored resumes.",
            code="no_resume_file",
            status_code=409,
        )
    if criteria.use_ai:
        status = llm.check_status()
        if not status.ready:
            raise AppError(
                f"Your local AI isn't ready: {status.message}",
                hint=status.hint
                or "Start Ollama, or untick “Use my local AI” to prepare with templates instead.",
                code="ollama_not_ready",
                status_code=409,
            )


def _undo_working(db: Session, settings: Settings, run: PrepRun) -> None:
    """Put jobs that were part-way through back to pending, removing what was made for them:
    the tracker entry the run added and the tailored resume and letter linked to it (files too)."""
    for item in run.items:
        if item.status != "working":
            continue
        if item.job_id is not None:
            made = db.scalars(
                select(Application).where(
                    Application.prep_run_id == run.id, Application.job_id == item.job_id
                )
            ).first()
            if made is not None:
                letter = db.get(CoverLetter, made.cover_letter_id) if made.cover_letter_id else None
                version = db.get(ResumeVersion, made.resume_version_id) if made.resume_version_id else None
                application_service.delete(db, made)
                if letter is not None:
                    cover_letter_service.delete(db, settings, letter)
                if version is not None:
                    resume_version_service.delete(db, settings, version)
        item.status, item.step, item.started_at, item.application_id = "pending", "", None, None
    db.commit()


def _heal(db: Session, runner: PrepRunner, message: str) -> None:
    """A run the database calls active while no worker is alive (it ended without saying so) is
    marked stopped, with its unfinished job undone, so it can be continued. Call with _CONTROL held."""
    if runner.busy:
        return
    for run in db.scalars(select(PrepRun).where(PrepRun.status.in_(ACTIVE))):
        _undo_working(db, runner.settings, run)
        run.status = "stopped"
        run.message = message
        run.finished_at = datetime.now(UTC)
        logger.info("prep_run_marked_stopped id=%s", run.id)
    db.commit()


_STOPPED = "Stopped. Continue to prepare the rest."


def _launch(db: Session, runner: PrepRunner, run: PrepRun) -> None:
    try:
        runner.start(run.id)
    except Exception:
        run.status, run.message, run.finished_at = "failed", "The run couldn't start.", datetime.now(UTC)
        db.commit()
        raise


def start(db: Session, llm: LLMService, runner: PrepRunner, criteria: PrepCriteria) -> PrepRun:
    with _CONTROL:
        _heal(db, runner, _STOPPED)
        if _active(db) is not None or runner.busy:
            raise _busy_error()
        _check_can_run(db, llm, criteria)
        chosen, skipped, total = select_jobs(db, criteria)
        if not chosen:
            raise AppError(
                "No jobs match these settings."
                if total == 0
                else f"All {total} matching jobs are already in your tracker.",
                hint="Lower the minimum score, choose more levels, or search for new jobs first.",
                code="no_matching_jobs",
                status_code=422,
            )
        now = datetime.now(UTC)
        run = PrepRun(status="running", criteria=criteria.model_dump(mode="json"), started_at=now)
        for n, (job, score) in enumerate(chosen):
            run.items.append(
                PrepItem(
                    position=n,
                    job_id=job.id,
                    job_title=job.title[:300],
                    company=job.company[:200],
                    match_score=score,
                    status="pending",
                )
            )
        db.add(run)
        db.commit()
        logger.info(
            "prep_run_started id=%s jobs=%d mode=%s ai=%s",
            run.id,
            len(chosen),
            criteria.resume_mode,
            criteria.use_ai,
        )
        _launch(db, runner, run)
        return run


def stop(db: Session, runner: PrepRunner, run: PrepRun) -> PrepRun:
    with _CONTROL:
        db.refresh(run)
        if run.status in ACTIVE and not runner.busy:
            # Nobody is working on it: it can be marked stopped straight away.
            _heal(db, runner, _STOPPED)
            db.refresh(run)
            return run
        # Only a run that is still running becomes "stopping"; one that finished meanwhile stays finished.
        changed = db.execute(
            update(PrepRun)
            .where(PrepRun.id == run.id, PrepRun.status == "running")
            .values(status="stopping", message="Stopping before the next step…")
        ).rowcount
        db.commit()
        db.refresh(run)
        if not changed and run.status not in ACTIVE:
            raise AppError("That run isn't running.", code="prep_run_not_active", status_code=409)
        runner.request_stop()
        return run


def resume(db: Session, llm: LLMService, runner: PrepRunner, run: PrepRun) -> PrepRun:
    with _CONTROL:
        _heal(db, runner, _STOPPED)
        db.refresh(run)
        if _active(db) is not None or runner.busy:
            raise _busy_error()
        if run.status not in ("stopped", "failed") or not any(i.status == "pending" for i in run.items):
            raise AppError(
                "There's nothing left to prepare in that run.", code="prep_run_finished", status_code=409
            )
        _check_can_run(db, llm, PrepCriteria.model_validate(run.criteria))
        run.status = "running"
        run.message = ""
        run.finished_at = None
        db.commit()
        _launch(db, runner, run)
        return run


@contextmanager
def no_run_in_progress(db: Session, runner: PrepRunner) -> Iterator[None]:
    """Hold off new runs while the caller works (deleting data), refusing if one is in progress."""
    with _CONTROL:
        if runner.busy:
            raise _busy_error()
        _heal(db, runner, _STOPPED)
        yield


def recover(db: Session, settings: Settings) -> int:
    """After a restart: runs that were working are marked stopped, with the job that was part-way
    through undone, so they can be continued."""
    count = 0
    for run in db.scalars(select(PrepRun).where(PrepRun.status.in_(ACTIVE))):
        _undo_working(db, settings, run)
        run.status = "stopped"
        run.message = "Stopped because CareerPilot was restarted. Continue to prepare the rest."
        run.finished_at = datetime.now(UTC)
        count += 1
    db.commit()
    return count


# ----------------------------------------------------------------------------- the runner


class PrepRunner:
    """Works through one run at a time in a background thread."""

    def __init__(self, session_factory: sessionmaker, llm: LLMService, settings: Settings) -> None:
        self._session_factory = session_factory
        self._llm = llm
        self._settings = settings
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, run_id: int) -> None:
        with self._lock:
            if self.busy:
                raise _busy_error()
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run, args=(run_id,), name=f"prep-run-{run_id}", daemon=True
            )
            self._thread.start()

    def request_stop(self) -> None:
        self._stop.set()

    def wait(self, timeout: float | None = 60) -> bool:
        """Wait for the current run to end (used by tests and at shutdown). True if it ended."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
        return not self.busy

    # -- work

    def _run(self, run_id: int) -> None:
        db = self._session_factory()
        try:
            while True:
                run = db.get(PrepRun, run_id)
                if run is None:
                    return
                if self._stop.is_set():
                    self._finish(db, run, "stopped", "Stopped. Continue to prepare the rest.")
                    return
                item = next((i for i in run.items if i.status == "pending"), None)
                if item is None:
                    done = sum(1 for i in run.items if i.status == "done")
                    self._finish(
                        db, run, "completed", f"Finished: {done} of {len(run.items)} ready to review."
                    )
                    return
                outcome = self._process(db, run, item)
                if outcome == "stopped":
                    self._finish(db, run, "stopped", "Stopped. Continue to prepare the rest.")
                    return
                if isinstance(outcome, str) and outcome.startswith("ai_gone:"):
                    self._finish(
                        db,
                        run,
                        "stopped",
                        f"Paused because the local AI stopped responding ({outcome[8:]}). "
                        "Start Ollama, then continue.",
                    )
                    return
        except Exception as exc:  # pragma: no cover - last resort
            logger.exception("prep_run_crashed id=%s type=%s", run_id, type(exc).__name__)
            db.rollback()
            run = db.get(PrepRun, run_id)
            if run is not None:
                for item in run.items:
                    if item.status == "working":
                        item.status, item.step = "pending", ""
                self._finish(db, run, "failed", "Something unexpected went wrong. You can continue the run.")
        finally:
            db.close()

    def _finish(self, db: Session, run: PrepRun, status: str, message: str) -> None:
        run.status = status
        run.message = message
        run.finished_at = datetime.now(UTC)
        db.commit()
        logger.info("prep_run_finished id=%s status=%s", run.id, status)

    def _set_step(self, db: Session, item: PrepItem, step: str) -> None:
        if self._stop.is_set():
            raise PrepStopped
        item.step = step
        db.commit()

    def _process(self, db: Session, run: PrepRun, item: PrepItem) -> str:
        criteria = PrepCriteria.model_validate(run.criteria)
        llm = StoppableLLM(self._llm, self._stop)
        item.status, item.started_at, item.message = "working", datetime.now(UTC), ""
        db.commit()
        made: dict[str, int | None] = {"application": None, "version": None, "letter": None}
        try:
            job = db.get(Job, item.job_id) if item.job_id else None
            if job is None:
                return self._end(db, item, "skipped", "The job is no longer in your list.")
            existing = application_service.existing_for_job(db, job)
            if existing is not None:
                item.application_id = existing.id
                return self._end(db, item, "skipped", "Already in your tracker.")

            self._set_step(db, item, "Adding to your tracker")
            app = application_service.create(
                db,
                ApplicationCreate(
                    job_id=job.id, status="shortlisted", link_latest=False, resume_choice=criteria.resume_mode
                ),
            )
            made["application"] = app.id
            app.prep_run_id = run.id
            db.commit()

            notes: list[str] = []
            if criteria.resume_mode == "tailored":
                self._set_step(db, item, "Tailoring your resume")
                version = resume_version_service.create_version(
                    db, llm, self._settings, job, use_ai=criteria.use_ai
                )  # type: ignore[arg-type]
                made["version"] = version.id
                app.resume_version_id = version.id
                db.commit()
                notes.append(f"tailored resume v{version.version}")
            if criteria.cover_letter:
                self._set_step(db, item, "Writing the cover letter")
                letter = cover_letter_service.create_letter(
                    db,
                    llm,  # type: ignore[arg-type]
                    self._settings,
                    job,
                    use_ai=criteria.use_ai,
                    resume_version_id=made["version"],
                )
                made["letter"] = letter.id
                app.cover_letter_id = letter.id
                db.commit()
                notes.append(f"cover letter v{letter.version}" + ("" if criteria.use_ai else " (template)"))

            self._set_step(db, item, "Finishing")
            if notes:
                old = app.status
                app.status = "resume_generated"
                application_service.add_event(
                    app,
                    "status",
                    f"{STATUS_LABELS[old]} → {STATUS_LABELS['resume_generated']} (prepared by the assistant)",
                    old,
                    "resume_generated",
                )
            item.application_id = app.id
            message = (
                f"Ready to review: {' and '.join(notes)}."
                if notes
                else "Ready to apply with your original resume."
            )
            return self._end(db, item, "done", message)
        except PrepStopped:
            db.rollback()
            self._undo(db, made)
            item.status, item.step, item.started_at, item.application_id = "pending", "", None, None
            db.commit()
            return "stopped"
        except _AI_GONE as exc:
            db.rollback()
            self._undo(db, made)
            item.status, item.step, item.started_at, item.application_id = "pending", "", None, None
            db.commit()
            return f"ai_gone:{exc.message}"
        except AppError as exc:
            db.rollback()
            self._undo(db, made)
            return self._end(db, item, "failed", exc.message)
        except Exception as exc:
            logger.exception("prep_item_failed run=%s item=%s type=%s", run.id, item.id, type(exc).__name__)
            db.rollback()
            self._undo(db, made)
            return self._end(db, item, "failed", "Something unexpected went wrong preparing this job.")

    def _end(self, db: Session, item: PrepItem, status: str, message: str) -> str:
        item.status, item.message, item.step = status, message[:500], ""
        item.finished_at = datetime.now(UTC)
        db.commit()
        logger.info("prep_item_%s run=%s item=%s", status, item.run_id, item.id)
        return status

    def _undo(self, db: Session, made: dict[str, int | None]) -> None:
        """Remove everything made for a job that didn't finish, files included."""
        if made["letter"] and (letter := db.get(CoverLetter, made["letter"])):
            cover_letter_service.delete(db, self._settings, letter)
        if made["version"] and (version := db.get(ResumeVersion, made["version"])):
            resume_version_service.delete(db, self._settings, version)
        if made["application"] and (app := db.get(Application, made["application"])):
            application_service.delete(db, app)
