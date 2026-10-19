from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.match import MatchWeights

RoleLevel = Literal["graduate", "fresher", "junior", "entry_level", "internship"]
WorkMode = Literal["remote", "hybrid", "onsite"]

ROLE_LEVELS: list[RoleLevel] = ["graduate", "fresher", "junior", "entry_level", "internship"]
WORK_MODES: list[WorkMode] = ["remote", "hybrid", "onsite"]

ROLE_CATEGORY_SUGGESTIONS = [
    "Software Engineer",
    "Python Developer",
    "Backend Developer",
    "Full-Stack Developer",
    "AI Engineer",
    "Machine Learning Engineer",
    "Generative AI Engineer",
    "LLM Engineer",
    "Data Engineer",
    "Data Scientist",
    "Cloud Engineer",
    "MLOps Engineer",
]

COUNTRY_SUGGESTIONS = [
    "United Kingdom",
    "India",
    "Ireland",
    "Germany",
    "Netherlands",
    "France",
    "Spain",
    "Poland",
    "Sweden",
    "Remote (Europe)",
]


def _clean_list(values: list[str], max_len: int = 80) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for value in values:
        item = " ".join(value.split())
        if not item:
            continue
        if len(item) > max_len:
            raise ValueError(f"'{item[:20]}…' is too long (max {max_len} characters)")
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    return cleaned


class JobPreferences(BaseModel):
    countries: list[str] = Field(
        default_factory=lambda: ["United Kingdom", "India", "Remote (Europe)"], max_length=30
    )
    role_levels: list[RoleLevel] = Field(default_factory=lambda: list(ROLE_LEVELS))
    role_categories: list[str] = Field(
        default_factory=lambda: [
            "Software Engineer",
            "Python Developer",
            "AI Engineer",
            "Machine Learning Engineer",
        ],
        max_length=30,
    )
    keywords: list[str] = Field(default_factory=list, max_length=50)
    work_modes: list[WorkMode] = Field(default_factory=lambda: list(WORK_MODES))
    min_match_score: int = Field(default=50, ge=0, le=100)

    @field_validator("countries", "role_categories", "keywords")
    @classmethod
    def _clean(cls, value: list[str]) -> list[str]:
        return _clean_list(value)

    @field_validator("role_levels", "work_modes")
    @classmethod
    def _dedupe(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))


class OllamaSettingsOut(BaseModel):
    base_url: str
    model: str | None
    timeout_seconds: float
    note: str = "Ollama settings come from backend/.env. Restart the backend after changing them."


class SettingsOut(BaseModel):
    ollama: OllamaSettingsOut
    job_preferences: JobPreferences
    match_weights: MatchWeights
    max_upload_size_mb: int
    environment: str


class SettingsUpdate(BaseModel):
    job_preferences: JobPreferences
    # Optional: leave out to keep the current weights.
    match_weights: MatchWeights | None = None


class SettingsOptions(BaseModel):
    role_levels: list[str] = Field(default_factory=lambda: list(ROLE_LEVELS))
    work_modes: list[str] = Field(default_factory=lambda: list(WORK_MODES))
    role_categories: list[str] = Field(default_factory=lambda: list(ROLE_CATEGORY_SUGGESTIONS))
    countries: list[str] = Field(default_factory=lambda: list(COUNTRY_SUGGESTIONS))
