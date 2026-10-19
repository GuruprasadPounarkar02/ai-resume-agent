"""User preferences stored in app_settings: job preferences and match-score weights."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.repositories import settings_repository
from app.schemas.match import MatchWeights
from app.schemas.settings import JobPreferences

JOB_PREFERENCES_KEY = "job_preferences"
MATCH_WEIGHTS_KEY = "match_weights"


def load_job_preferences(db: Session) -> JobPreferences:
    stored = settings_repository.get_value(db, JOB_PREFERENCES_KEY)
    return JobPreferences.model_validate(stored) if stored else JobPreferences()


def save_job_preferences(db: Session, prefs: JobPreferences) -> None:
    settings_repository.set_value(db, JOB_PREFERENCES_KEY, prefs.model_dump())


def load_match_weights(db: Session) -> MatchWeights:
    stored = settings_repository.get_value(db, MATCH_WEIGHTS_KEY)
    return MatchWeights.model_validate(stored) if stored else MatchWeights()


def save_match_weights(db: Session, weights: MatchWeights) -> None:
    settings_repository.set_value(db, MATCH_WEIGHTS_KEY, weights.model_dump())
