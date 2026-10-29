"""Drafting, checking, editing and exporting cover letters.

A draft is written by your local model from three things only: facts from your profile,
evidence lines from your resume (or an approved tailored resume), and what the listing says
about the role and employer. Every sentence is checked (``letter_checker``); sentences that
claim something your resume doesn't support are removed from the draft and listed, so you
can put them back yourself if they're true. Without the model, a plain template is built from
the same evidence, with [placeholders] for the parts only you can write.

CareerPilot never sends a cover letter anywhere.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import CoverLetter, Job, ResumeVersion
from app.schemas.candidate import CandidateProfileData
from app.schemas.cover_letter import (
    CoverLetterDetail,
    CoverLetterSummary,
    CoverLetterUpdate,
    LetterIssue,
    LLMCoverLetter,
    RemovedSentence,
    RequirementCoverage,
)
from app.schemas.match import MatchOut
from app.services import letter_checker, match_service, resume_version_service, tailoring
from app.services.claim_validator import SkillVocabulary
from app.services.job_requirements import education_level, sentences
from app.services.llm_service import LLMResponseError, LLMService, untrusted_block
from app.services.matching import EDU_RANK
from app.services.profile_extractor import canonical_skill, skill_terms
from app.services.resume_docx import render_letter_docx
from app.utils.security import new_stored_filename, resolve_inside, write_private_file
from app.utils.text_processing import normalise, term_pattern
from app.utils.timeutil import as_utc

logger = logging.getLogger("careerpilot.letters")

DEFAULT_GREETING = "Dear Hiring Manager,"
DEFAULT_CLOSING = "Kind regards,"
EMPLOYER_NOTE = (
    "Details about the employer come only from the job listing. Check the company's own website "
    "before you send the letter, and add anything you know first-hand."
)


class LetterNotFound(AppError):
    status_code = 404
    code = "cover_letter_not_found"


def get_or_404(db: Session, letter_id: int) -> CoverLetter:
    row = db.get(CoverLetter, letter_id)
    if row is None:
        raise LetterNotFound("That cover letter doesn't exist.")
    return row


# ----------------------------------------------------------------------------- evidence


@dataclass
class Evidence:
    facts: list[str] = field(default_factory=list)
    lines: list[tuple[str, str]] = field(default_factory=list)  # (where, resume text)
    source_text: str = ""
    candidate_skills: set[str] = field(default_factory=set)
    matched_required: list[str] = field(default_factory=list)
    edu_rank: int = 0
    education: list[str] = field(default_factory=list)
    studied: str = ""  # "I studied Computer Science at Example University (MSc)."
    entries: list[tuple[str, str, str, list[str]]] = field(
        default_factory=list
    )  # (kind, title, org, bullets)


def _profile_text(p: CandidateProfileData) -> str:
    parts = [p.full_name, p.headline, p.summary]
    for e in p.experience:
        parts += [e.job_title, e.employer, e.location, *e.technologies, *e.highlights]
    for pr in p.projects:
        parts += [pr.name, pr.description, *pr.technologies, *pr.highlights]
    for ed in p.education:
        parts += [ed.qualification, ed.field_of_study, ed.institution, ed.grade, *ed.highlights]
    parts += [c.name for c in p.certifications] + list(p.achievements)
    parts += [s.name for s in p.skills if s.verified or s.user_confirmed]
    return "\n".join(x for x in parts if x)


def gather_evidence(
    profile: CandidateProfileData, resume_text: str | None, match: MatchOut, version: ResumeVersion | None
) -> Evidence:
    ev = Evidence()
    skills, _ = tailoring.included_skills(profile)
    ev.candidate_skills = {canonical_skill(s.name) for s in skills}

    # Bullets, from the approved tailored resume when there is one (its accepted wording is already checked).
    if version is not None:
        doc = resume_version_service.document(version)
        for section in doc.sections:
            if section.key in ("experience", "projects"):
                for entry in section.entries:
                    ev.entries.append((section.key, entry.title, entry.subtitle or "", list(entry.bullets)))
    else:
        for e in profile.experience:
            ev.entries.append(("experience", e.job_title, e.employer, list(e.highlights)))
        for pr in profile.projects:
            ev.entries.append(("projects", pr.name, "", list(pr.highlights)))

    keywords = [k for k in tailoring.job_keywords(match) if k.weight]
    scored: list[tuple[int, int, str, str]] = []
    for order, (kind, title, org, bullets) in enumerate(ev.entries):
        for bullet in bullets:
            score = tailoring.relevance(bullet, keywords)
            if score:
                where = _where(kind, title, org)
                scored.append((-score, order, where, bullet))
    ev.lines = [(where, bullet) for _, _, where, bullet in sorted(scored)[:6]]
    # Every role gets at least its first point, so the letter can talk about your experience.
    for kind, title, org, bullets in ev.entries:
        where = _where(kind, title, org)
        if kind == "experience" and bullets and not any(w == where for w, _ in ev.lines):
            ev.lines.append((where, bullets[0]))

    seen = {normalise(b) for _, b in ev.lines}
    for s in match.skills:
        if s.status == "confirmed":
            ev.candidate_skills.add(canonical_skill(s.name))  # including "SQL" shown by PostgreSQL
            if s.importance == "required":
                ev.matched_required.append(s.name)
        section = (s.evidence_section or "").lower()
        if (
            s.status == "confirmed"
            and s.evidence
            and section not in ("skills", "")
            and len(ev.lines) < 10
            and normalise(s.evidence) not in seen
        ):
            seen.add(normalise(s.evidence))
            ev.lines.append((f"{s.name} ({s.evidence_section})", s.evidence))

    for ed in profile.education:
        label = ed.qualification
        if ed.field_of_study and normalise(ed.field_of_study) not in normalise(label):
            label = f"{label} in {ed.field_of_study}" if label else ed.field_of_study
        if label:
            ev.education.append(f"{label}{f', {ed.institution}' if ed.institution else ''}")
        ev.edu_rank = max(
            ev.edu_rank, EDU_RANK.get(education_level(f"{ed.qualification} {ed.field_of_study}"), 0)
        )
    if profile.education:
        ed = profile.education[0]
        where = f" at {ed.institution}" if ed.institution else ""
        qual = f" ({ed.qualification})" if ed.qualification else ""
        if ed.field_of_study:
            ev.studied = f"I studied {ed.field_of_study}{where}{qual}."
        elif ed.institution and ed.qualification:
            ev.studied = f"I studied for my {ed.qualification}{where}."

    ev.facts = [
        f"Name: {profile.full_name}" if profile.full_name else "",
        f"Headline: {profile.headline}" if profile.headline else "",
        f"Summary: {profile.summary}" if profile.summary else "",
        "Education: " + "; ".join(ev.education) if ev.education else "",
        _list_fact("Experience", [_label(t, o) for k, t, o, _ in ev.entries if k == "experience"]),
        _list_fact("Projects", [_label(t, o) for k, t, o, _ in ev.entries if k == "projects"]),
        "Skills (confirmed): " + ", ".join(sorted(ev.candidate_skills)) if ev.candidate_skills else "",
    ]
    ev.facts = [f for f in ev.facts if f]
    version_text = resume_version_service.document(version).plain_text() if version is not None else ""
    ev.source_text = "\n".join(x for x in (resume_text or "", _profile_text(profile), version_text) if x)
    return ev


def _label(title: str, org: str) -> str:
    return f"{title} at {org}" if title and org else title or org


def _where(kind: str, title: str, org: str) -> str:
    return f"{'Experience' if kind == 'experience' else 'Project'}: {_label(title, org)}"


def _list_fact(label: str, items: list[str]) -> str:
    items = [i for i in items if i]
    return f"{label}: {'; '.join(items)}" if items else ""


def _employer_excerpt(description: str) -> str:
    sents = [s for s in sentences(description) if s.section in ("intro", "about")][:3]
    return " ".join(s.text for s in sents)[:500]


# ----------------------------------------------------------------------------- drafting

SYSTEM_PROMPT = """You draft a cover letter for one job application.
The candidate will edit it and send it themselves.

Rules:
- Write in the first person as the candidate. 3 or 4 short paragraphs, 250 to 350 words in total.
- Use only the candidate facts and evidence given. Never add skills, tools, employers, projects, numbers,
  results, responsibilities or qualifications that are not listed there.
- Connect two or three of the role's requirements to specific evidence lines, in your own words.
- Say what attracts the candidate to the role using only what the listing says about the employer; don't
  invent facts about the company.
- If the role asks for a skill the candidate doesn't have, don't claim it. You may say they are keen
  to learn it.
- No clichés such as "passionate", "team player", "results-driven" or "I am writing to express my interest".
- Don't include addresses, dates or a signature block; the greeting goes in "greeting" and the sign-off
  (for example "Kind regards,") in "closing"."""


def _draft_prompt(job: Job, match: MatchOut, ev: Evidence) -> str:
    required = [s.name for s in match.skills if s.importance == "required"]
    preferred = [s.name for s in match.skills if s.importance != "required"]
    reqs = match.requirements
    about = _employer_excerpt(job.description)
    listing = "\n".join(
        x
        for x in (
            f"Role: {job.title}",
            f"Employer: {job.company}" if job.company else "",
            f"About the employer: {about}" if about else "",
            "Responsibilities: " + "; ".join(reqs.responsibilities[:4]) if reqs.responsibilities else "",
            f"Required skills: {', '.join(required)}" if required else "",
            f"Other skills mentioned: {', '.join(preferred)}" if preferred else "",
        )
        if x
    )
    evidence = (
        "\n".join(f"- [{where}] {line}" for where, line in ev.lines) or "- (no specific evidence lines)"
    )
    gaps = [s.name for s in match.skills if s.status != "confirmed"]
    return (
        untrusted_block("job_listing", listing)
        + "\n\nCandidate facts:\n"
        + "\n".join(f"- {f}" for f in ev.facts)
        + "\n\nEvidence from the candidate's resume (use only these):\n"
        + evidence
        + (
            "\n\nSkills in the listing that the candidate's resume does NOT show (never claim them): "
            + ", ".join(gaps)
            if gaps
            else ""
        )
    )


@dataclass
class Draft:
    greeting: str
    paragraphs: list[str]
    closing: str
    removed: list[RemovedSentence]
    method: str
    model: str | None
    note: str = ""


def _vocabulary(profile: CandidateProfileData, match: MatchOut) -> list[str]:
    names = [s.name for s in profile.skills] + [s.name for s in match.skills]
    names += [t for e in profile.experience for t in e.technologies]
    names += [t for p in profile.projects for t in p.technologies]
    return list(dict.fromkeys(n for n in names if n and len(n) <= 60))


def _allowed_names(job: Job, profile: CandidateProfileData) -> list[str]:
    names = [job.company, job.title, job.location, profile.full_name]
    names += [e.employer for e in profile.experience] + [e.institution for e in profile.education]
    return [n for n in names if n]


def draft_with_ai(
    llm: LLMService,
    settings: Settings,
    job: Job,
    match: MatchOut,
    ev: Evidence,
    profile: CandidateProfileData,
    vocab: SkillVocabulary,
) -> Draft:
    result = llm.generate_structured(
        system=SYSTEM_PROMPT,
        user=_draft_prompt(job, match, ev),
        schema=LLMCoverLetter,
        timeout=settings.ollama_timeout_seconds,
    )
    listing = f"{job.title}\n{job.company}\n{job.description}"
    names = _allowed_names(job, profile)
    removed: list[RemovedSentence] = []
    paragraphs: list[str] = []
    for para in result.paragraphs[:6]:
        kept: list[str] = []
        for sentence in letter_checker.split_sentences(" ".join(str(para).split())):
            if re.search(r"\[[^\]]+\]", sentence):
                removed.append(RemovedSentence(sentence=sentence, reasons=["Contains a placeholder."]))
                continue
            problems = letter_checker.check_sentence(
                sentence,
                source=ev.source_text,
                listing=listing,
                vocab=vocab,
                candidate_skills=ev.candidate_skills,
                allowed_names=names,
                edu_rank=ev.edu_rank,
            )
            if problems:
                removed.append(RemovedSentence(sentence=sentence, reasons=problems))
            else:
                kept.append(sentence)
        if kept:
            paragraphs.append(" ".join(kept))
    greeting = " ".join(result.greeting.split())
    if (
        not greeting
        or "[" in greeting
        or len(greeting) > 80
        or letter_checker.check_sentence(
            greeting,
            source=ev.source_text,
            listing=listing,
            vocab=vocab,
            candidate_skills=ev.candidate_skills,
            allowed_names=names,
            edu_rank=ev.edu_rank,
        )
    ):
        greeting = DEFAULT_GREETING
    closing = " ".join(result.closing.split())
    if not closing or "[" in closing or len(closing) > 60:
        closing = DEFAULT_CLOSING
    note = ""
    if len(paragraphs) < 2:
        note = (
            "Most of the model's draft couldn't be matched to your resume, so little is left. "
            "Edit the letter or try again."
        )
    return Draft(greeting, paragraphs, closing, removed, "ai", llm.model, note)


FALLBACK_NOTE = (
    "Your local model didn't write a usable letter, so this is CareerPilot's template draft built "
    "from your resume. Edit it, or try again."
)


def _ai_or_template(
    llm: LLMService,
    settings: Settings,
    job: Job,
    match: MatchOut,
    ev: Evidence,
    profile: CandidateProfileData,
    vocab: SkillVocabulary,
) -> Draft | None:
    """The model's draft, or the template draft (with a note saying so) when the model gives no
    usable text: never an empty letter."""
    try:
        draft = draft_with_ai(llm, settings, job, match, ev, profile, vocab)
    except LLMResponseError as exc:
        logger.info("cover_letter_fallback reason=bad_response detail=%s", exc.message[:80])
        draft = None
    if draft is not None and draft.paragraphs:
        return draft
    fallback = draft_from_template(job, match, ev)
    fallback.note = FALLBACK_NOTE
    if draft is not None:
        fallback.removed = draft.removed  # keep what the checks removed from the model's attempt
    return fallback


def _lower_first(text: str) -> str:
    text = text.strip().rstrip(".")
    return text[:1].lower() + text[1:] if text[:2] != text[:2].upper() else text


def draft_from_template(job: Job, match: MatchOut, ev: Evidence) -> Draft:
    company = job.company or "your organisation"
    paragraphs = [
        f"I am applying for the {job.title} role at {company}. "
        f"[Add one or two sentences on why this role and {company} interest you.]"
    ]
    exp = [(w, b) for w, b in ev.lines if w.startswith("Experience: ")]
    proj = [(w, b) for w, b in ev.lines if w.startswith("Project: ")]
    if ev.matched_required:
        skills = ev.matched_required[:4]
        listed = ", ".join(skills[:-1]) + " and " + skills[-1] if len(skills) > 1 else skills[0]
        text = f"The role asks for {listed}, which I have used in my work and projects."
        if exp:
            where, bullet = exp[0]
            text += f" In my role as {where.removeprefix('Experience: ')}, I {_lower_first(bullet)}."
        paragraphs.append(text)
    elif exp:
        where, bullet = exp[0]
        paragraphs.append(f"In my role as {where.removeprefix('Experience: ')}, I {_lower_first(bullet)}.")
    if proj:
        where, bullet = proj[0]
        name = where.removeprefix("Project: ")
        suffix = "" if name.lower().endswith("project") else " project"
        paragraphs.append(f"In my {name}{suffix}, I {_lower_first(bullet)}.")
    if ev.studied:
        paragraphs.append(f"{ev.studied} [Add a sentence about what you would bring to the team.]")
    else:
        paragraphs.append("[Add a sentence about what you would bring to the team.]")
    paragraphs.append(
        "Thank you for considering my application. I would welcome the chance to discuss the role."
    )
    return Draft(
        DEFAULT_GREETING,
        paragraphs,
        DEFAULT_CLOSING,
        [],
        "template",
        None,
        "Built from a template without the local model. Fill in the parts in [brackets].",
    )


# ----------------------------------------------------------------------------- create / read


def _latest_approved_version(db: Session, job_id: int) -> ResumeVersion | None:
    return db.scalars(
        select(ResumeVersion)
        .where(ResumeVersion.job_id == job_id, ResumeVersion.status == "approved")
        .order_by(ResumeVersion.approved_at.desc(), ResumeVersion.id.desc())
    ).first()


def create_letter(
    db: Session, llm: LLMService, settings: Settings, job: Job, *, use_ai: bool, resume_version_id: int | None
) -> CoverLetterDetail:
    ctx = match_service.require_context(db)
    match = match_service.match_for(db, ctx, job)
    version = None
    if resume_version_id is not None:
        version = resume_version_service.get_or_404(db, resume_version_id)
        if version.job_id != job.id:
            raise AppError(
                "That tailored resume was made for a different job.",
                code="wrong_resume_version",
                status_code=422,
            )
    else:
        version = _latest_approved_version(db, job.id)
    profile = resume_version_service._profile(version) if version is not None else ctx.data
    ev = gather_evidence(profile, ctx.resume_text, match, version)
    vocab_names = _vocabulary(profile, match)
    vocab = SkillVocabulary.build(vocab_names)
    started = time.monotonic()
    draft = _ai_or_template(llm, settings, job, match, ev, profile, vocab) if use_ai else None
    if draft is None:
        draft = draft_from_template(job, match, ev)

    number = (db.scalar(select(func.max(CoverLetter.version)).where(CoverLetter.job_id == job.id)) or 0) + 1
    c = profile.contact
    body = "\n\n".join(draft.paragraphs)
    row = CoverLetter(
        job_id=job.id,
        resume_version_id=version.id if version is not None else None,
        version=number,
        job_title=job.title[:300],
        company=job.company[:200],
        status="draft",
        method=draft.method,
        model=draft.model,
        generation_note=draft.note[:1000],
        greeting=draft.greeting[:200],
        body=body,
        closing=draft.closing[:200],
        signature=(profile.full_name or "")[:200],
        generated_body=body,
        removed=[r.model_dump() for r in draft.removed],
        contact=[v for v in (c.location, c.email, c.phone, c.linkedin) if v],
        source_text=ev.source_text,
        listing_text=f"{job.title}\n{job.company}\n{job.location}\n{job.description}",
        candidate_skills=sorted(ev.candidate_skills),
        required_skills=[
            s.name for s in match.skills if s.importance == "required" and s.status == "confirmed"
        ],
        allowed_names=_allowed_names(job, profile),
        vocabulary=vocab_names,
        education_rank=ev.edu_rank,
    )
    db.add(row)
    db.commit()
    logger.info(
        "cover_letter_created job=%s version=%s method=%s removed=%d seconds=%.1f",
        job.id,
        number,
        draft.method,
        len(draft.removed),
        time.monotonic() - started,
    )
    return detail(row)


def _issues(row: CoverLetter) -> list[LetterIssue]:
    vocab = SkillVocabulary.build(list(row.vocabulary) + list(row.candidate_skills))
    return letter_checker.check_letter(
        row.greeting,
        row.body,
        row.closing,
        source=row.source_text,
        listing=row.listing_text,
        vocab=vocab,
        candidate_skills=set(row.candidate_skills),
        allowed_names=list(row.allowed_names),
        edu_rank=row.education_rank,
    )


def _coverage(row: CoverLetter) -> RequirementCoverage:
    text = normalise(row.body)
    cov = RequirementCoverage()
    for name in row.required_skills:
        if any(term_pattern(t).search(text) for t in skill_terms(name) if t.strip()):
            cov.mentioned.append(name)
        else:
            cov.not_mentioned.append(name)
    return cov


def summary(row: CoverLetter) -> CoverLetterSummary:
    return CoverLetterSummary(
        id=row.id,
        job_id=row.job_id,
        job_title=row.job_title,
        company=row.company,
        version=row.version,
        status=row.status,  # type: ignore[arg-type]
        method=row.method,  # type: ignore[arg-type]
        model=row.model,
        resume_version_id=row.resume_version_id,
        word_count=len(row.body.split()),
        created_at=as_utc(row.created_at),  # type: ignore[arg-type]
        updated_at=as_utc(row.updated_at),  # type: ignore[arg-type]
        approved_at=as_utc(row.approved_at),
    )


def detail(row: CoverLetter) -> CoverLetterDetail:
    return CoverLetterDetail(
        **summary(row).model_dump(),
        greeting=row.greeting,
        body=row.body,
        closing=row.closing,
        signature=row.signature,
        contact=list(row.contact),
        issues=_issues(row),
        removed=[RemovedSentence.model_validate(r) for r in row.removed],
        coverage=_coverage(row),
        edited=row.body != row.generated_body,
        generation_note=row.generation_note,
        employer_note=EMPLOYER_NOTE,
    )


def list_letters(db: Session, job_id: int | None = None) -> list[CoverLetterSummary]:
    stmt = select(CoverLetter).order_by(CoverLetter.created_at.desc(), CoverLetter.id.desc())
    if job_id is not None:
        stmt = stmt.where(CoverLetter.job_id == job_id)
    return [summary(r) for r in db.scalars(stmt)]


# ----------------------------------------------------------------------------- edit / approve / export


def update_text(db: Session, row: CoverLetter, payload: CoverLetterUpdate) -> CoverLetter:
    def clean(text: str) -> str:
        paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text.replace("\r", ""))]
        return "\n\n".join(p for p in paragraphs if p)

    row.greeting = " ".join(payload.greeting.split())
    row.body = clean(payload.body)
    row.closing = " ".join(payload.closing.split())
    row.signature = " ".join(payload.signature.split())
    if row.status == "approved":
        row.status, row.approved_at = "draft", None
    db.commit()
    return row


def approve(db: Session, settings: Settings, row: CoverLetter, *, confirm_unsupported: bool) -> CoverLetter:
    issues = _issues(row)
    if not row.body.strip():
        raise AppError("The letter is empty.", code="letter_empty", status_code=422)
    if any(i.kind == "placeholder" for i in issues):
        raise AppError(
            "The letter still has parts in [brackets] to fill in.",
            hint="Replace or delete the text in square brackets, save, then approve.",
            code="letter_placeholders",
            status_code=409,
        )
    unsupported = [i for i in issues if i.kind == "unsupported"]
    if unsupported and not confirm_unsupported:
        raise AppError(
            f"{len(unsupported)} sentence{'s' if len(unsupported) != 1 else ''} "
            "couldn't be matched to your resume.",
            hint="Check they're true, then confirm, or edit them.",
            code="letter_unsupported_claims",
            status_code=409,
        )
    row.status = "approved"
    row.approved_at = datetime.now(UTC)
    _write_docx(settings, row)
    db.commit()
    return row


def _paragraphs(row: CoverLetter) -> list[str]:
    return [p for p in row.body.split("\n\n") if p.strip()]


def _render(row: CoverLetter) -> bytes:
    when = as_utc(row.approved_at) or datetime.now(UTC)
    recipient = ["Hiring Manager"] + ([row.company] if row.company else [])
    return render_letter_docx(
        name=row.signature or "Cover letter",
        contact=list(row.contact),
        date_text=f"{when.day} {when:%B %Y}",
        recipient=recipient,
        greeting=row.greeting or DEFAULT_GREETING,
        paragraphs=_paragraphs(row),
        closing=row.closing or DEFAULT_CLOSING,
        signature=row.signature,
    )


def _write_docx(settings: Settings, row: CoverLetter) -> Path:
    data = _render(row)
    digest = hashlib.sha256(
        "\n".join([row.greeting, row.body, row.closing, row.signature, str(row.approved_at)]).encode()
    ).hexdigest()
    folder = resume_version_service.generated_dir(settings)
    if row.docx_filename and row.docx_hash == digest:
        path = resolve_inside(folder, row.docx_filename)
        if path.exists():
            return path
    _remove_file(settings, row)
    name = new_stored_filename("docx")
    path = resolve_inside(folder, name)
    write_private_file(path, data)
    row.docx_filename, row.docx_hash = name, digest
    return path


def docx_for_download(db: Session, settings: Settings, row: CoverLetter) -> tuple[Path, str]:
    if row.status != "approved":
        raise AppError(
            "Approve this cover letter before downloading it.",
            hint="Read it through, then choose “Approve”.",
            code="not_approved",
            status_code=409,
        )
    path = _write_docx(settings, row)
    db.commit()
    parts = [row.signature, "Cover letter", row.job_title, row.company]
    text = re.sub(r"[^\w .,()&'-]+", " ", " - ".join(p for p in parts if p))
    return path, f"{' '.join(text.split())[:120] or 'Cover letter'}.docx"


def _remove_file(settings: Settings, row: CoverLetter) -> None:
    if row.docx_filename:
        with contextlib.suppress(AppError):
            resolve_inside(resume_version_service.generated_dir(settings), row.docx_filename).unlink(
                missing_ok=True
            )
        row.docx_filename = row.docx_hash = None


def delete(db: Session, settings: Settings, row: CoverLetter) -> None:
    _remove_file(settings, row)
    db.delete(row)
    db.commit()
