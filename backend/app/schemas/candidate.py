"""Candidate profile structures.

Two families of models live here:

* ``CandidateProfileData`` and friends — what is stored and edited. Items carry
  evidence fields (``verified``, ``evidence``, ``source_section``, ``warnings``) that are
  always recomputed by the server from the resume text, never trusted from the client.
* ``LLM*`` models — the lean shape the local model is asked to fill. They have no
  length constraints (those make Ollama's output grammar large and slow); limits are
  applied when converting to the stored models.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SkillCategory = Literal[
    "programming_language",
    "framework",
    "ml_ai",
    "data",
    "cloud_devops",
    "database",
    "tool",
    "soft",
    "other",
]
SKILL_CATEGORIES: list[str] = list(SkillCategory.__args__)  # type: ignore[attr-defined]

ShortText = Field(default="", max_length=200)
LongText = Field(default="", max_length=2000)


def _clean(value: str) -> str:
    return " ".join(value.split()) if isinstance(value, str) else value


class _Clean(BaseModel):
    """Trims and collapses whitespace in every string field."""

    @field_validator("*", mode="before")
    @classmethod
    def _strip_strings(cls, value):
        if isinstance(value, str):
            return _clean(value)
        if isinstance(value, list):
            return [_clean(v) if isinstance(v, str) else v for v in value]
        return value


# ----------------------------------------------------------------------------- stored


class Evidence(BaseModel):
    """Server-computed provenance. Values sent by the client are ignored."""

    verified: bool = False
    evidence: str | None = Field(default=None, max_length=300)
    source_section: str | None = Field(default=None, max_length=60)
    warnings: list[str] = Field(default_factory=list, max_length=10)


class Contact(_Clean):
    email: str = ShortText
    phone: str = Field(default="", max_length=40)
    location: str = ShortText
    linkedin: str = ShortText
    github: str = ShortText
    website: str = ShortText


class Skill(_Clean, Evidence):
    name: str = Field(min_length=1, max_length=80)
    category: SkillCategory = "other"
    # True when the user added or explicitly confirmed this skill themselves.
    user_confirmed: bool = False
    # "resume" (found by AI), "keyword" (found by rule-based scan) or "user".
    origin: Literal["resume", "keyword", "user"] = "resume"
    # Every resume section the skill appears in (server-computed). Used later to tell
    # skills shown in experience or projects apart from skills only listed.
    found_in_sections: list[str] = Field(default_factory=list, max_length=20)


class Education(_Clean, Evidence):
    institution: str = ShortText
    qualification: str = ShortText
    field_of_study: str = ShortText
    location: str = ShortText
    start_date: str = Field(default="", max_length=40)
    end_date: str = Field(default="", max_length=40)
    grade: str = Field(default="", max_length=100)
    highlights: list[str] = Field(default_factory=list, max_length=20)


class Experience(_Clean, Evidence):
    employer: str = ShortText
    job_title: str = ShortText
    location: str = ShortText
    start_date: str = Field(default="", max_length=40)
    end_date: str = Field(default="", max_length=40)
    technologies: list[str] = Field(default_factory=list, max_length=40)
    highlights: list[str] = Field(default_factory=list, max_length=20)


class Project(_Clean, Evidence):
    name: str = ShortText
    start_date: str = Field(default="", max_length=40)
    end_date: str = Field(default="", max_length=40)
    description: str = LongText
    technologies: list[str] = Field(default_factory=list, max_length=30)
    highlights: list[str] = Field(default_factory=list, max_length=20)
    link: str = ShortText


class Certification(_Clean, Evidence):
    name: str = ShortText
    issuer: str = ShortText
    date: str = Field(default="", max_length=40)


class Language(_Clean):
    language: str = Field(default="", max_length=60)
    proficiency: str = Field(default="", max_length=60)


class CandidateProfileData(_Clean):
    full_name: str = ShortText
    headline: str = ShortText
    summary: str = LongText
    contact: Contact = Field(default_factory=Contact)
    skills: list[Skill] = Field(default_factory=list, max_length=200)
    education: list[Education] = Field(default_factory=list, max_length=20)
    experience: list[Experience] = Field(default_factory=list, max_length=30)
    projects: list[Project] = Field(default_factory=list, max_length=30)
    certifications: list[Certification] = Field(default_factory=list, max_length=30)
    achievements: list[str] = Field(default_factory=list, max_length=30)
    languages: list[Language] = Field(default_factory=list, max_length=20)

    @field_validator("achievements")
    @classmethod
    def _limit_achievements(cls, value: list[str]) -> list[str]:
        return [v[:500] for v in value if v]


# ----------------------------------------------------------------------------- API


class NewerReading(BaseModel):
    """A reading of the master resume that the profile doesn't reflect yet."""

    resume_id: int
    resume_filename: str
    parsed_at: datetime
    reason: Literal["reread", "different_master"]


class ProfileOut(BaseModel):
    exists: bool
    status: Literal["none", "draft", "confirmed"]
    source_resume_id: int | None
    source_resume_filename: str | None
    data: CandidateProfileData
    updated_at: datetime | None
    unverified_skill_count: int = 0
    newer_reading: NewerReading | None = None


class ProfileUpdate(BaseModel):
    data: CandidateProfileData


# ----------------------------------------------------------------------------- LLM output


class LLMSkill(BaseModel):
    name: str
    category: SkillCategory = "other"


class LLMEducation(BaseModel):
    institution: str = ""
    qualification: str = ""
    field_of_study: str = ""
    location: str = ""
    start_date: str = ""
    end_date: str = ""
    grade: str = ""
    highlights: list[str] = []


class LLMExperience(BaseModel):
    employer: str = ""
    job_title: str = ""
    location: str = ""
    start_date: str = ""
    end_date: str = ""
    technologies: list[str] = []
    highlights: list[str] = []


class LLMProject(BaseModel):
    name: str = ""
    start_date: str = ""
    end_date: str = ""
    description: str = ""
    technologies: list[str] = []
    highlights: list[str] = []
    link: str = ""


class LLMCertification(BaseModel):
    name: str = ""
    issuer: str = ""
    date: str = ""


class LLMLanguage(BaseModel):
    language: str = ""
    proficiency: str = ""


class LLMResumeExtraction(BaseModel):
    full_name: str = ""
    headline: str = ""
    location: str = ""
    summary: str = ""
    education: list[LLMEducation] = []
    experience: list[LLMExperience] = []
    projects: list[LLMProject] = []
    skills: list[LLMSkill] = []
    certifications: list[LLMCertification] = []
    achievements: list[str] = []
    languages: list[LLMLanguage] = []


# Smaller schemas for reading one section at a time — much easier for small models.


class LLMEducationSection(BaseModel):
    education: list[LLMEducation] = []


class LLMExperienceSection(BaseModel):
    experience: list[LLMExperience] = []


class LLMProjectSection(BaseModel):
    projects: list[LLMProject] = []


class LLMOtherSections(BaseModel):
    achievements: list[str] = []
    languages: list[LLMLanguage] = []
