"""ORM models. Import every model here so Alembic can see the full metadata."""

from app.models.app_setting import AppSetting
from app.models.application import Application, ApplicationEvent
from app.models.candidate import CandidateProfile
from app.models.cover_letter import CoverLetter
from app.models.job import Job, JobSearchRun, JobSourceRequest
from app.models.match import JobMatch
from app.models.prep_run import PrepItem, PrepRun
from app.models.resume import Resume
from app.models.resume_version import ResumeVersion

__all__ = [
    "AppSetting",
    "Application",
    "ApplicationEvent",
    "CandidateProfile",
    "CoverLetter",
    "Job",
    "JobMatch",
    "JobSearchRun",
    "JobSourceRequest",
    "PrepItem",
    "PrepRun",
    "Resume",
    "ResumeVersion",
]
