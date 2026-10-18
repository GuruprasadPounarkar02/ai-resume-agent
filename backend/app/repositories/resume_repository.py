from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Resume


def list_resumes(db: Session) -> list[Resume]:
    return list(db.scalars(select(Resume).order_by(Resume.created_at.desc(), Resume.id.desc())))


def get(db: Session, resume_id: int) -> Resume | None:
    return db.get(Resume, resume_id)


def get_by_sha256(db: Session, sha256: str) -> Resume | None:
    return db.scalars(select(Resume).where(Resume.sha256 == sha256)).first()


def get_master(db: Session) -> Resume | None:
    return db.scalars(select(Resume).where(Resume.is_master.is_(True))).first()


def set_master(db: Session, resume: Resume) -> None:
    db.execute(update(Resume).where(Resume.id != resume.id).values(is_master=False))
    resume.is_master = True
