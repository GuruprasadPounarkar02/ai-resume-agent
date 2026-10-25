from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.application import ResumeChoice
from app.schemas.job import ExperienceLevel


class PrepCriteria(BaseModel):
    """Which jobs to prepare, and how."""

    min_score: int = Field(default=70, ge=0, le=100)
    limit: int = Field(default=10, ge=1, le=25)
    # Empty: any level.
    levels: list[ExperienceLevel] = Field(default_factory=list, max_length=7)
    # "tailored": make a tailored resume for each job (you review it). "original": send your uploaded resume.
    resume_mode: ResumeChoice = "tailored"
    cover_letter: bool = True
    # Off: no local model is used; resumes are only reordered and letters start from the template.
    use_ai: bool = True


class PrepCandidate(BaseModel):
    job_id: int
    job_title: str
    company: str
    match_score: int
    experience_level: str


class PrepPreview(BaseModel):
    jobs: list[PrepCandidate]
    # Jobs scoring high enough that were left out, and why.
    skipped_tracked: int
    total_matching: int


ItemStatus = Literal["pending", "working", "done", "skipped", "failed"]
RunStatus = Literal["running", "stopping", "stopped", "completed", "failed"]


class PrepItemOut(BaseModel):
    id: int
    position: int
    job_id: int | None
    job_title: str
    company: str
    match_score: int | None
    status: ItemStatus
    step: str
    message: str
    application_id: int | None
    started_at: datetime | None
    finished_at: datetime | None


class PrepCounts(BaseModel):
    pending: int = 0
    working: int = 0
    done: int = 0
    skipped: int = 0
    failed: int = 0


class PrepRunOut(BaseModel):
    id: int
    status: RunStatus
    criteria: PrepCriteria
    message: str
    counts: PrepCounts
    total: int
    current: PrepItemOut | None
    items: list[PrepItemOut]
    can_continue: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
