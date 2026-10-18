from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CandidateProfile


def get_profile(db: Session) -> CandidateProfile | None:
    """CareerPilot is single-user: the profile is the first (and only) row."""
    return db.scalars(select(CandidateProfile).order_by(CandidateProfile.id)).first()
