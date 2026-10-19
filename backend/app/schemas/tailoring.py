"""Tailored resume versions.

A version stores a snapshot of the profile it was made from plus a list of proposed
changes. The tailored document is always *assembled* from the snapshot and the changes the
user has accepted, so rejecting a change simply restores the original wording or order.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ChangeKind = Literal["summary", "bullet", "bullet_order", "skills_order", "projects_order", "section_order"]
SectionKey = Literal[
    "summary", "skills", "experience", "projects", "education", "certifications", "achievements", "languages"
]

DEFAULT_SECTION_ORDER: list[str] = [
    "summary",
    "skills",
    "experience",
    "projects",
    "education",
    "certifications",
    "achievements",
    "languages",
]


class Change(BaseModel):
    id: str
    kind: ChangeKind
    section: str  # human label: "Summary", "Experience · AI Engineering Intern, Northwind"
    # For bullets: ("experience" | "projects", entry index, bullet index). For bullet_order: entry only.
    target: list[str | int] = Field(default_factory=list)
    original: str = ""
    proposed: str = ""
    # Orders are stored as lists of indexes / keys / group dicts.
    original_order: list = Field(default_factory=list)
    proposed_order: list = Field(default_factory=list)
    reason: str = ""
    requirement: str = ""  # the job requirement this change serves
    evidence: str = ""  # the resume text that supports it
    accepted: bool = True
    # Problems found by the claim checker. A change with problems is never applied.
    problems: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return bool(self.problems)


class Omission(BaseModel):
    item: str
    reason: str


class SkillGroup(BaseModel):
    label: str
    skills: list[str]


class DocEntry(BaseModel):
    title: str
    subtitle: str = ""
    dates: str = ""
    location: str = ""
    lines: list[str] = Field(
        default_factory=list
    )  # non-bullet lines (technologies, description, grade, link)
    bullets: list[str] = Field(default_factory=list)


class DocSection(BaseModel):
    key: str
    heading: str
    text: str = ""
    groups: list[SkillGroup] = Field(default_factory=list)
    entries: list[DocEntry] = Field(default_factory=list)
    items: list[str] = Field(default_factory=list)


class ResumeDocument(BaseModel):
    """The resume as it will be written to DOCX."""

    name: str
    headline: str = ""
    contact: list[str] = Field(default_factory=list)
    sections: list[DocSection] = Field(default_factory=list)

    def plain_text(self) -> str:
        out = [self.name, self.headline, " | ".join(self.contact)]
        for s in self.sections:
            out.append(s.heading.upper())
            if s.text:
                out.append(s.text)
            for g in s.groups:
                out.append(f"{g.label}: {', '.join(g.skills)}")
            for e in s.entries:
                out.append(" ".join(p for p in (e.title, e.subtitle, e.dates, e.location) if p))
                out.extend(e.lines)
                out.extend(f"• {b}" for b in e.bullets)
            out.extend(f"• {i}" for i in s.items)
        return "\n".join(line for line in out if line)


class AtsCheck(BaseModel):
    key: str
    label: str
    status: Literal["pass", "warn", "fail"]
    detail: str
    items: list[str] = Field(default_factory=list)


class KeywordCoverage(BaseModel):
    covered: list[str] = Field(default_factory=list)
    missing_required: list[str] = Field(default_factory=list)
    missing_other: list[str] = Field(default_factory=list)
    coverage_percent: int = 0


class AtsReport(BaseModel):
    checks: list[AtsCheck]
    keywords: KeywordCoverage
    note: str = (
        "Applicant tracking systems differ, and no tool can guarantee that a resume passes every one. "
        "These checks look for common problems; they don't predict interviews."
    )


class ResumeVersionSummary(BaseModel):
    id: int
    job_id: int | None
    job_title: str
    company: str
    version: int
    status: Literal["draft", "approved"]
    generation: Literal["complete", "partial"]
    generation_note: str
    model: str | None
    changes_total: int
    changes_accepted: int
    keyword_coverage: int
    created_at: datetime
    approved_at: datetime | None


class ResumeVersionDetail(ResumeVersionSummary):
    changes: list[Change]
    omissions: list[Omission]
    document: ResumeDocument
    master_document: ResumeDocument
    ats: AtsReport
    profile_changed_since: bool
    based_on_profile_at: datetime | None


class OptimiseRequest(BaseModel):
    use_ai: bool = True


class DecisionsUpdate(BaseModel):
    """change id → accepted?"""

    decisions: dict[str, bool]


# ----------------------------------------------------------------------------- LLM shapes


class LLMBullet(BaseModel):
    index: int
    text: str


class LLMBulletRewrite(BaseModel):
    bullets: list[LLMBullet] = Field(default_factory=list)


class LLMSummary(BaseModel):
    summary: str = ""
