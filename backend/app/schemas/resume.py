from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.candidate import CandidateProfileData

ParseStatus = Literal["not_started", "parsed", "partial", "failed"]


class ResumeSummary(BaseModel):
    id: int
    original_filename: str
    file_type: str
    size_bytes: int
    page_count: int | None
    text_length: int
    parse_status: ParseStatus
    parse_error: str | None
    parsed_model: str | None
    parsed_at: datetime | None
    is_master: bool
    created_at: datetime


class ResumeDetail(ResumeSummary):
    extracted_text: str
    parsed_profile: CandidateProfileData | None


class ParseResult(BaseModel):
    resume: ResumeDetail
    # True when the candidate profile was created or refreshed from this resume.
    profile_updated: bool
    # Set when the profile was left alone (e.g. it was already confirmed by the user).
    profile_note: str | None = None
