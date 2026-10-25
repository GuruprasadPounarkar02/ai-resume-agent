"""Getting an application ready to send, and opening it in the browser assistant.

``build_pack`` collects what may go into a form: facts from your saved profile and the files
you approved (your original resume, or the approved tailored resume, and the approved cover
letter). ``fill`` opens the application page with the browser assistant and fills it.
Nothing is ever submitted: you check the form and press Submit yourself.
"""

from __future__ import annotations

import contextlib
import logging
import re
import shutil
import tempfile
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import Application, CoverLetter, ResumeVersion
from app.repositories import candidate_repository
from app.schemas.apply import AnswerItem, ApplyPackOut, AskYourself, FillReport, PackFile
from app.schemas.candidate import CandidateProfileData
from app.services import application_service, cover_letter_service, resume_service, resume_version_service
from app.services.browser_assistant import BrowserAssistant
from app.services.form_filler import ApplyPack
from app.utils.security import safe_display_filename, safe_http_url

logger = logging.getLogger("careerpilot.apply")

ASK_YOURSELF = [
    AskYourself(
        question="Right to work and visa sponsorship",
        note="Only you can answer this. CareerPilot never stores or fills it.",
    ),
    AskYourself(question="Salary expectations", note="Check the listing and your own research."),
    AskYourself(question="Notice period and start date", note="Give your real availability."),
    AskYourself(
        question="Equal opportunities questions",
        note="Gender, ethnicity, disability and similar. These are voluntary: answer them or choose "
        "“prefer not to say”.",
    ),
    AskYourself(
        question="How did you hear about this job?", note="Usually the job site or the company's page."
    ),
    AskYourself(
        question="Questions about this job",
        note="Answer in your own words, using your resume and the listing.",
    ),
]


def _url(value: str) -> str:
    value = value.strip()
    if re.match(r"^[a-z][a-z0-9+.-]*:(?!\d)", value, re.I) and not value.lower().startswith(
        ("http://", "https://")
    ):
        return ""  # another scheme, such as javascript: or mailto:
    if value and not value.lower().startswith(("http://", "https://")):
        value = "https://" + value
    return safe_http_url(value)


def _year(text: str) -> str:
    match = re.search(r"(19|20)\d{2}", text or "")
    return match.group(0) if match else ""


def profile_facts(profile: CandidateProfileData) -> ApplyPack:
    """Only facts you saved in your profile."""
    names = profile.full_name.split()
    current = next(
        (e for e in profile.experience if re.search(r"present|current|now", e.end_date, re.I)), None
    )
    current = current or (profile.experience[0] if profile.experience else None)
    school = profile.education[0] if profile.education else None
    c = profile.contact
    return ApplyPack(
        first_name=names[0] if names else "",
        last_name=" ".join(names[1:]) if len(names) > 1 else "",
        full_name=profile.full_name,
        email=c.email,
        phone=c.phone,
        location=c.location,
        linkedin=_url(c.linkedin),
        github=_url(c.github),
        website=_url(c.website),
        current_company=current.employer if current else "",
        current_title=current.job_title if current else "",
        school=school.institution if school else "",
        degree=school.qualification if school else "",
        discipline=school.field_of_study if school else "",
    )


def _profile(db: Session) -> CandidateProfileData:
    row = candidate_repository.get_profile(db)
    if row is None:
        raise AppError(
            "There's no saved profile to fill the form from.",
            hint="Upload your resume on the Resume profile page, review the draft and save it.",
            code="no_profile",
            status_code=409,
        )
    return CandidateProfileData.model_validate(row.data)


def _letter_text(letter: CoverLetter) -> str:
    parts = [letter.greeting, letter.body, f"{letter.closing}\n{letter.signature}".strip()]
    return "\n\n".join(p for p in parts if p.strip())


def _readiness(db: Session, app: Application):
    version = db.get(ResumeVersion, app.resume_version_id) if app.resume_version_id else None
    letter = db.get(CoverLetter, app.cover_letter_id) if app.cover_letter_id else None
    original = application_service.original_resume(db)
    return (
        application_service.readiness(app, version, letter, original is not None),
        version,
        letter,
        original,
    )


def pack_summary(db: Session, assistant: BrowserAssistant, app: Application) -> ApplyPackOut:
    """What will be used, without touching any files (for the application page)."""
    readiness, version, letter, original = _readiness(db, app)
    facts = profile_facts(_profile(db))
    answers = [
        AnswerItem(question=q, answer=a)
        for q, a in (
            ("First name", facts.first_name),
            ("Last name", facts.last_name),
            ("Email", facts.email),
            ("Phone", facts.phone),
            ("Location", facts.location),
            ("LinkedIn", facts.linkedin),
            ("GitHub", facts.github),
            ("Website", facts.website),
            ("Current or most recent company", facts.current_company),
            ("Current or most recent title", facts.current_title),
            ("School", facts.school),
            ("Degree", facts.degree),
            ("Field of study", facts.discipline),
        )
        if a
    ]
    if app.resume_choice == "original":
        resume = PackFile(
            kind="original",
            name=original.original_filename if original else "",
            ready=original is not None,
        )
    else:
        resume = PackFile(
            kind="tailored",
            name=f"Tailored resume v{version.version}" if version else "",
            ready=bool(version and version.status == "approved"),
        )
    letter_file = (
        PackFile(
            kind="cover_letter", name=f"Cover letter v{letter.version}", ready=letter.status == "approved"
        )
        if letter
        else None
    )
    available, assistant_message = assistant.available()
    why_not = list(readiness.todo)
    url = safe_http_url(app.apply_url)
    if not url:
        why_not.append("Add the link to the application page (edit the job details)")
    if readiness.state in ("applied", "closed"):
        why_not.append(
            "This application is already " + ("sent" if readiness.state == "applied" else "closed")
        )
    if not available:
        why_not.append(assistant_message)
    return ApplyPackOut(
        resume=resume,
        cover_letter=letter_file,
        answers=answers,
        ask_yourself=ASK_YOURSELF,
        apply_url=url,
        assistant_available=available,
        assistant_message=assistant_message,
        can_fill=not why_not,
        why_not=why_not,
    )


def temp_root(settings: Settings) -> Path:
    return settings.data_dir / "apply-tmp"


def clear_temp(settings: Settings) -> None:
    """Remove copies left behind if CareerPilot stopped in the middle of a fill."""
    shutil.rmtree(temp_root(settings), ignore_errors=True)


def _remove_temp(settings: Settings, folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
    with contextlib.suppress(OSError):  # only removed when no other fill is using it
        temp_root(settings).rmdir()


def _prepare_files(
    db: Session, settings: Settings, app: Application, version, letter, original, pack: ApplyPack
) -> Path:
    """Copy the files to send into a new temporary folder of their own, under friendly names.

    Each fill gets its own folder, and the resume and letter their own sub-folders, so no two
    files can ever replace each other."""
    root = temp_root(settings)
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=root))
    try:
        if app.resume_choice == "original":
            source = resume_service.file_path(settings, original)
            if not source.exists():
                raise AppError(
                    "Your uploaded resume file is missing from the data folder.",
                    hint="Upload it again on the Resume profile page.",
                    code="resume_file_missing",
                    status_code=409,
                )
            name = safe_display_filename(original.original_filename, fallback=f"resume.{original.file_type}")
        else:
            source, name = resume_version_service.docx_for_download(db, settings, version)
        (folder / "resume").mkdir()
        pack.resume_path = folder / "resume" / name
        pack.resume_filename = name
        shutil.copyfile(source, pack.resume_path)
        if letter is not None:
            source, name = cover_letter_service.docx_for_download(db, settings, letter)
            (folder / "letter").mkdir()
            pack.letter_path = folder / "letter" / name
            pack.letter_filename = name
            shutil.copyfile(source, pack.letter_path)
            pack.letter_text = _letter_text(letter)
    except BaseException:
        _remove_temp(settings, folder)
        raise
    return folder


def fill(db: Session, settings: Settings, assistant: BrowserAssistant, app: Application) -> FillReport:
    summary = pack_summary(db, assistant, app)
    if not summary.can_fill:
        raise AppError(
            "This application isn't ready to open and fill yet.",
            hint=" ".join(f"{w}." if not w.endswith(".") else w for w in summary.why_not),
            code="not_ready_to_fill",
            status_code=409,
        )
    _, version, letter, original = _readiness(db, app)
    pack = profile_facts(_profile(db))
    folder = _prepare_files(db, settings, app, version, letter, original, pack)
    # The copies are removed once the browser has finished with them, not when this request
    # ends: after a timeout the page may still be loading and need them.
    report = assistant.fill(summary.apply_url, pack, on_done=lambda: _remove_temp(settings, folder))
    filled = len(report.filled) + len(report.uploaded)
    application_service.add_event(
        app,
        "details",
        f"Opened the application form: filled {filled} field{'s' if filled != 1 else ''}, "
        f"{len(report.needs_you)} left for you",
    )
    db.commit()
    logger.info(
        "apply_form_filled application=%s filled=%d needs_you=%d", app.id, filled, len(report.needs_you)
    )
    return report
