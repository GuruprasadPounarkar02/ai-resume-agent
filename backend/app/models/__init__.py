"""ORM models. Import every model here so Alembic can see the full metadata."""

from app.models.app_setting import AppSetting
from app.models.candidate import CandidateProfile
from app.models.job import Job, JobSearchRun, JobSourceRequest
from app.models.match import JobMatch
from app.models.resume import Resume

__all__ = ["AppSetting", "CandidateProfile", "Job", "JobMatch", "JobSearchRun", "JobSourceRequest", "Resume"]
