from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field


class LetterIssue(BaseModel):
    sentence: str
    # unsupported: claims something your resume doesn't show; placeholder: text in [brackets] to fill in;
    # style: generic phrasing or length
    kind: Literal["unsupported", "placeholder", "style"]
    message: str


class RemovedSentence(BaseModel):
    sentence: str
    reasons: list[str]


class RequirementCoverage(BaseModel):
    """Required skills you have evidence for, and whether the letter mentions them."""

    mentioned: list[str] = Field(default_factory=list)
    not_mentioned: list[str] = Field(default_factory=list)


class CoverLetterSummary(BaseModel):
    id: int
    job_id: int | None
    job_title: str
    company: str
    version: int
    status: Literal["draft", "approved"]
    method: Literal["ai", "template"]
    model: str | None
    resume_version_id: int | None
    word_count: int
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None


class CoverLetterDetail(CoverLetterSummary):
    greeting: str
    body: str
    closing: str
    signature: str
    contact: list[str]
    issues: list[LetterIssue]
    removed: list[RemovedSentence]
    coverage: RequirementCoverage
    edited: bool
    generation_note: str
    employer_note: str


class CoverLetterCreate(BaseModel):
    use_ai: bool = True
    # Base the letter on a tailored resume version for this job (default: the latest approved one).
    resume_version_id: int | None = None


class CoverLetterUpdate(BaseModel):
    greeting: str = Field(max_length=200)
    body: str = Field(max_length=8000)
    closing: str = Field(max_length=200)
    signature: str = Field(max_length=200)


class CoverLetterApprove(BaseModel):
    # Needed when the letter still contains sentences the checker couldn't match to your resume.
    confirm_unsupported: bool = False


class LLMCoverLetter(BaseModel):
    greeting: str = ""
    # Required, with at least two non-empty paragraphs: small models sometimes left the list out or
    # empty, which used to pass and gave an empty letter. Now that fails validation, so the model is
    # asked again, and the template draft is used if it still can't write one.
    paragraphs: list[Annotated[str, Field(min_length=1)]] = Field(min_length=2, max_length=6)
    closing: str = ""
