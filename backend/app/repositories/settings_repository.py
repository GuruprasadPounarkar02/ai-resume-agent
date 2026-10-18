from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import AppSetting


def get_value(db: Session, key: str) -> Any | None:
    row = db.get(AppSetting, key)
    return row.value if row else None


def set_value(db: Session, key: str, value: Any) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    db.commit()
