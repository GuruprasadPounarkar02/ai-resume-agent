from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings
from app.config import Settings
from app.database import get_db
from app.repositories import settings_repository
from app.schemas.settings import (
    JobPreferences,
    OllamaSettingsOut,
    SettingsOptions,
    SettingsOut,
    SettingsUpdate,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])

JOB_PREFERENCES_KEY = "job_preferences"


def load_job_preferences(db: Session) -> JobPreferences:
    stored = settings_repository.get_value(db, JOB_PREFERENCES_KEY)
    return JobPreferences.model_validate(stored) if stored else JobPreferences()


def _settings_out(settings: Settings, prefs: JobPreferences) -> SettingsOut:
    return SettingsOut(
        ollama=OllamaSettingsOut(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model or None,
            timeout_seconds=settings.ollama_timeout_seconds,
        ),
        job_preferences=prefs,
        max_upload_size_mb=settings.max_upload_size_mb,
        environment=settings.app_env,
    )


@router.get("", response_model=SettingsOut, summary="Current settings")
def get_settings_endpoint(
    db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> SettingsOut:
    return _settings_out(settings, load_job_preferences(db))


@router.put("", response_model=SettingsOut, summary="Update job-search preferences")
def update_settings(
    payload: SettingsUpdate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SettingsOut:
    settings_repository.set_value(db, JOB_PREFERENCES_KEY, payload.job_preferences.model_dump())
    return _settings_out(settings, payload.job_preferences)


@router.get("/options", response_model=SettingsOptions, summary="Suggested values for preference fields")
def settings_options() -> SettingsOptions:
    return SettingsOptions()
