"""Job requirements and match results.

Requirements are what a listing asks for, each with the sentence it came from. Match
results are computed by deterministic code in ``services/matching.py``; the model is only
ever used to help *read* requirements, never to produce a score.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

Importance = Literal["required", "preferred", "mentioned"]
EducationLevel = Literal["phd", "master", "bachelor", "degree", ""]


class SkillRequirement(BaseModel):
    name: str
    importance: Importance
    # The sentence from the listing that mentions it, quoted.
    quote: str = ""


class TextRequirement(BaseModel):
    importance: Importance = "mentioned"
    # Quoted (or closely copied) from the listing.
    text: str
    # education only
    level: EducationLevel = ""
    flexible: bool = False  # "or equivalent experience"
    # work authorisation only: right_to_work | sponsorship | clearance
    topic: str = ""
    # languages only
    language: str = ""
    # True when CareerPilot inferred it rather than the listing stating it
    inferred: bool = False


class JobRequirements(BaseModel):
    skills: list[SkillRequirement] = Field(default_factory=list)
    years_required: int | None = None
    years_quote: str = ""
    years_importance: Importance = "required"
    education: list[TextRequirement] = Field(default_factory=list)
    certifications: list[TextRequirement] = Field(default_factory=list)
    work_authorisation: list[TextRequirement] = Field(default_factory=list)
    location: list[TextRequirement] = Field(default_factory=list)
    languages: list[TextRequirement] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    other: list[str] = Field(default_factory=list)
    listing_language: str = ""  # "en", "de" or "" when unclear
    method: Literal["rules", "rules+ai"] = "rules"
    model: str | None = None
    extracted_at: datetime | None = None
    # Items the model suggested that could not be found in the listing and were discarded.
    ai_discarded: int = 0


class LLMJobRequirements(BaseModel):
    """What the local model is asked to fill. Everything is validated against the listing."""

    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    min_years_experience: int | None = None
    education: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    work_authorisation: list[str] = Field(default_factory=list)
    location_requirements: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    other_requirements: list[str] = Field(default_factory=list)


# ----------------------------------------------------------------------------- weights


class MatchWeights(BaseModel):
    """How much each component counts towards the overall score (percent; must add up to 100)."""

    skills: int = Field(default=40, ge=0, le=100)
    experience: int = Field(default=30, ge=0, le=100)
    role_fit: int = Field(default=20, ge=0, le=100)
    location: int = Field(default=10, ge=0, le=100)

    @model_validator(mode="after")
    def _sum_to_100(self) -> MatchWeights:
        total = self.skills + self.experience + self.role_fit + self.location
        if total != 100:
            raise ValueError(f"The weights must add up to 100 (they add up to {total}).")
        return self


# ----------------------------------------------------------------------------- results

SkillStatus = Literal["confirmed", "partial", "no_evidence"]
CheckStatus = Literal["met", "partial", "unmet", "unknown", "check"]
ComponentKey = Literal["skills", "experience", "role_fit", "location"]


class SkillMatch(BaseModel):
    name: str
    importance: Importance
    status: SkillStatus
    reason: str
    # Line from your resume that shows the skill, and the section it is in.
    evidence: str | None = None
    evidence_section: str | None = None
    # Your skill that this match relies on, for implied or related matches ("PostgreSQL").
    via: str | None = None
    listing_quote: str = ""


class EligibilityCheck(BaseModel):
    kind: Literal[
        "education", "experience", "work_authorisation", "clearance", "language", "certification", "location"
    ]
    status: CheckStatus
    importance: Importance
    requirement: str
    detail: str


class ComponentScore(BaseModel):
    key: ComponentKey
    label: str
    score: int  # 0-100
    weight: int  # percent
    points: float  # score * weight / 100
    explanation: str
    neutral: bool = False  # True when the listing gave too little to judge, so a middle value was used


class MatchCounts(BaseModel):
    skills_total: int
    confirmed: int
    partial: int
    no_evidence: int
    required_total: int
    required_confirmed: int


class MatchOut(BaseModel):
    job_id: int
    overall_score: int
    components: list[ComponentScore]
    counts: MatchCounts
    skills: list[SkillMatch]
    eligibility: list[EligibilityCheck]
    reasons: list[str]
    actions: list[str]
    confidence: Literal["low", "medium", "high"]
    confidence_note: str
    requirements: JobRequirements
    has_unmet: bool
    needs_check: bool
    candidate_experience_months: int | None
    profile_updated_at: datetime | None
    computed_at: datetime


class MatchSummary(BaseModel):
    """The short version shown on job cards."""

    overall_score: int
    confirmed: int
    skills_total: int
    required_total: int
    required_confirmed: int
    has_unmet: bool
    needs_check: bool
    confidence: Literal["low", "medium", "high"]


class MatchRequest(BaseModel):
    use_ai: bool = False
