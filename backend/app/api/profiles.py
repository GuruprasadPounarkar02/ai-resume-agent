from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.candidate import SKILL_CATEGORIES, ProfileOut, ProfileUpdate
from app.services import resume_service

router = APIRouter(prefix="/api/profile", tags=["profile"])


@router.get("", response_model=ProfileOut, summary="The candidate profile (draft or confirmed)")
def get_profile(db: Session = Depends(get_db)) -> ProfileOut:
    return resume_service.profile_out(db)


@router.put("", response_model=ProfileOut, summary="Save the reviewed profile")
def update_profile(payload: ProfileUpdate, db: Session = Depends(get_db)) -> ProfileOut:
    return resume_service.save_profile(db, payload.data)


@router.post(
    "/from-resume/{resume_id}",
    response_model=ProfileOut,
    summary="Replace the profile with a resume's extraction (becomes a draft again)",
)
def replace_from_resume(resume_id: int, db: Session = Depends(get_db)) -> ProfileOut:
    resume = resume_service.get_resume_or_404(db, resume_id)
    return resume_service.replace_profile_from_resume(db, resume)


@router.get("/skill-categories", response_model=list[str], summary="Allowed skill categories")
def skill_categories() -> list[str]:
    return SKILL_CATEGORIES
