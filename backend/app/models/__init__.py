"""ORM models. Import every model here so Alembic can see the full metadata."""

from app.models.app_setting import AppSetting

__all__ = ["AppSetting"]
