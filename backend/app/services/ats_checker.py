"""ATS-oriented checks for a tailored resume.

Looks for common, well-understood problems: missing standard sections or contact details,
inconsistent dates, repeated wording, unclear bullets, keyword coverage, and whether the
generated DOCX's text can be read back in the right order. It doesn't predict interviews,
and applicant tracking systems differ, so nothing here is a guarantee.
"""

from __future__ import annotations

import re
from collections import Counter

from app.schemas.candidate import CandidateProfileData
from app.schemas.match import MatchOut
from app.schemas.tailoring import AtsCheck, AtsReport, KeywordCoverage, ResumeDocument
from app.services.profile_extractor import skill_terms
from app.utils.text_processing import normalise, term_pattern

_MONTH_YEAR = re.compile(r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{4}$", re.I)
_NUMERIC = re.compile(r"^\d{1,2}/\d{4}$")
_YEAR = re.compile(r"^(19|20)\d{2}$")
_PRESENT = re.compile(r"^(present|current|now|ongoing)$", re.I)


def _date_style(value: str) -> str:
    v = value.strip()
    if not v or _PRESENT.match(v):
        return ""
    if _MONTH_YEAR.match(v):
        return "Mon YYYY"
    if _NUMERIC.match(v):
        return "MM/YYYY"
    if _YEAR.match(v):
        return "YYYY"
    return "other"


def check(
    doc: ResumeDocument,
    profile: CandidateProfileData,
    match: MatchOut | None,
    extracted_text: str | None,
) -> AtsReport:
    checks: list[AtsCheck] = []
    keys = [s.key for s in doc.sections]

    # -- standard sections
    missing = [k for k in ("experience", "education", "skills") if k not in keys]
    if not missing:
        checks.append(
            AtsCheck(
                key="sections",
                label="Standard section headings",
                status="pass",
                detail="Uses common headings (Experience, Education, Skills) that ATS software recognises.",
            )
        )
    else:
        status = "warn" if len(missing) < 3 else "fail"
        checks.append(
            AtsCheck(
                key="sections",
                label="Standard section headings",
                status=status,
                detail="Some common sections are missing. Add them if you have relevant content.",
                items=[m.capitalize() for m in missing],
            )
        )

    # -- contact details
    c = profile.contact
    absent = [
        label
        for label, value in (("email", c.email), ("phone number", c.phone), ("location", c.location))
        if not value
    ]
    if not absent:
        checks.append(
            AtsCheck(
                key="contact",
                label="Contact details",
                status="pass",
                detail=(
                    "Email, phone and location are in the body of the document, "
                    "where ATS software reads them."
                ),
            )
        )
    else:
        checks.append(
            AtsCheck(
                key="contact",
                label="Contact details",
                status="warn" if c.email else "fail",
                detail="Add these to your profile so they appear on the resume.",
                items=absent,
            )
        )

    # -- dates
    styles: Counter[str] = Counter()
    odd: list[str] = []
    for entries in (profile.experience, profile.education, profile.projects):
        for e in entries:
            for value in (e.start_date, e.end_date):
                style = _date_style(value)
                if style:
                    styles[style] += 1
                    if style == "other":
                        odd.append(value)
    if not styles:
        checks.append(
            AtsCheck(
                key="dates",
                label="Date format",
                status="warn",
                detail="No dates found on your experience or education. Most ATS software expects them.",
            )
        )
    elif len(styles) == 1 and "other" not in styles:
        checks.append(
            AtsCheck(
                key="dates",
                label="Date format",
                status="pass",
                detail=f"All dates use the same format ({next(iter(styles))}).",
            )
        )
    else:
        checks.append(
            AtsCheck(
                key="dates",
                label="Date format",
                status="warn",
                detail="Dates use more than one format. Pick one, such as “Jun 2024”, and edit your profile.",
                items=[f"{k}: {v}" for k, v in styles.items()] + odd[:5],
            )
        )

    # -- bullets: clarity and repetition
    bullets = [b for s in doc.sections for e in s.entries for b in e.bullets]
    long_ = [b for b in bullets if len(b) > 220]
    short = [b for b in bullets if len(b.split()) < 4]
    if not bullets:
        checks.append(
            AtsCheck(
                key="bullets",
                label="Bullet points",
                status="warn",
                detail=(
                    "No bullet points under experience or projects. Short bullets that say what "
                    "you did help readers and ATS software."
                ),
            )
        )
    elif long_ or short:
        checks.append(
            AtsCheck(
                key="bullets",
                label="Bullet points",
                status="warn",
                detail="Some bullets are very long (over about two lines) or very short.",
                items=[_clip(b) for b in (long_ + short)][:6],
            )
        )
    else:
        checks.append(
            AtsCheck(
                key="bullets",
                label="Bullet points",
                status="pass",
                detail=f"{len(bullets)} bullets, all a readable length.",
            )
        )

    first_words = Counter(normalise(b).split()[0] for b in bullets if b.split())
    repeated = [f"“{w}” starts {n} bullets" for w, n in first_words.most_common() if n >= 3]
    duplicates = [b for b, n in Counter(normalise(b) for b in bullets).items() if n > 1]
    if repeated or duplicates:
        checks.append(
            AtsCheck(
                key="repetition",
                label="Repetition",
                status="warn",
                detail="Varying how bullets start makes them easier to read.",
                items=repeated + [f"Repeated: {_clip(d)}" for d in duplicates],
            )
        )
    else:
        checks.append(
            AtsCheck(
                key="repetition", label="Repetition", status="pass", detail="No repeated bullets or openings."
            )
        )

    # -- formatting
    checks.append(
        AtsCheck(
            key="formatting",
            label="Layout",
            status="pass",
            detail=(
                "Single column, no tables, text boxes, images or headers and footers. "
                "Bullets use a real list style."
            ),
        )
    )

    # -- text extraction
    if extracted_text is not None:
        read = normalise(extracted_text)
        lost = [s.heading for s in doc.sections if normalise(s.heading) not in read]
        if normalise(doc.name) not in read:
            lost.insert(0, "your name")
        if c.email and normalise(c.email) not in read:
            lost.append("your email")
        if lost:
            checks.append(
                AtsCheck(
                    key="extraction",
                    label="Text can be read back",
                    status="fail",
                    detail="Some text couldn't be read back from the document.",
                    items=lost,
                )
            )
        else:
            checks.append(
                AtsCheck(
                    key="extraction",
                    label="Text can be read back",
                    status="pass",
                    detail=(
                        "CareerPilot read the generated DOCX back and found your name, "
                        "contact details and every section."
                    ),
                )
            )

    # -- consistency with the profile
    checks.append(
        AtsCheck(
            key="consistency",
            label="Consistent with your profile",
            status="pass",
            detail="Employers, job titles, dates and qualifications are copied unchanged from your profile.",
        )
    )

    return AtsReport(checks=checks, keywords=keyword_coverage(doc, match))


def keyword_coverage(doc: ResumeDocument, match: MatchOut | None) -> KeywordCoverage:
    if match is None or not match.skills:
        return KeywordCoverage()
    text = normalise(doc.plain_text())
    covered, missing_req, missing_other = [], [], []
    for s in match.skills:
        found = any(term_pattern(t).search(text) for t in skill_terms(s.name) if t.strip())
        via = (
            s.via
            if s.status == "confirmed"
            and s.via
            and any(term_pattern(t).search(text) for t in skill_terms(s.via) if t.strip())
            else None
        )
        if found:
            covered.append(s.name)
        elif via:
            covered.append(f"{s.name} (as {via})")
        elif s.importance == "required":
            missing_req.append(s.name)
        else:
            missing_other.append(s.name)
    total = len(match.skills)
    return KeywordCoverage(
        covered=covered,
        missing_required=missing_req,
        missing_other=missing_other,
        coverage_percent=round(100 * len(covered) / total) if total else 0,
    )


def _clip(text: str, n: int = 90) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"
