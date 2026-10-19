from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings
from app.config import Settings
from app.database import get_db
from app.schemas.match import MatchWeights
from app.schemas.settings import (
    JobPreferences,
    OllamaSettingsOut,
    SettingsOptions,
    SettingsOut,
    SettingsUpdate,
)
from app.services.preferences import (
    load_job_preferences,
    load_match_weights,
    save_job_preferences,
    save_match_weights,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _settings_out(settings: Settings, prefs: JobPreferences, weights: MatchWeights) -> SettingsOut:
    return SettingsOut(
        ollama=OllamaSettingsOut(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model or None,
            timeout_seconds=settings.ollama_timeout_seconds,
        ),
        job_preferences=prefs,
        match_weights=weights,
        max_upload_size_mb=settings.max_upload_size_mb,
        environment=settings.app_env,
    )


@router.get("", response_model=SettingsOut, summary="Current settings")
def get_settings_endpoint(
    db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> SettingsOut:
    return _settings_out(settings, load_job_preferences(db), load_match_weights(db))


@router.put("", response_model=SettingsOut, summary="Update job-search preferences")
def update_settings(
    payload: SettingsUpdate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> SettingsOut:
    save_job_preferences(db, payload.job_preferences)
    weights = payload.match_weights or load_match_weights(db)
    if payload.match_weights is not None:
        save_match_weights(db, payload.match_weights)
    return _settings_out(settings, payload.job_preferences, weights)


@router.get("/options", response_model=SettingsOptions, summary="Suggested values for preference fields")
def settings_options() -> SettingsOptions:
    return SettingsOptions()
