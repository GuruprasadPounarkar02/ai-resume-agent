"""Job source adapters. Add a new source by writing a ``JobSource`` subclass and listing it here."""

from __future__ import annotations

from app.config import Settings
from app.services.job_sources.adzuna import AdzunaSource
from app.services.job_sources.arbeitnow import ArbeitnowSource
from app.services.job_sources.base import (
    CheckNotSupported,
    JobGone,
    JobSource,
    Plan,
    PlanContext,
    SourceError,
    SourceJob,
    SourceQuery,
)
from app.services.job_sources.greenhouse import GreenhouseSource
from app.services.job_sources.lever import LeverSource
from app.services.job_sources.reed import ReedSource
from app.services.job_sources.remotive import RemotiveSource

SOURCE_CLASSES: list[type[JobSource]] = [
    AdzunaSource,
    ReedSource,
    GreenhouseSource,
    LeverSource,
    RemotiveSource,
    ArbeitnowSource,
]
SOURCE_IDS = [cls.id for cls in SOURCE_CLASSES]


def build_sources(settings: Settings) -> dict[str, JobSource]:
    return {cls.id: cls(settings) for cls in SOURCE_CLASSES}


__all__ = [
    "SOURCE_CLASSES",
    "SOURCE_IDS",
    "CheckNotSupported",
    "JobGone",
    "JobSource",
    "Plan",
    "PlanContext",
    "SourceError",
    "SourceJob",
    "SourceQuery",
    "build_sources",
]
