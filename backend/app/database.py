"""Database engine, session handling and migrations.

SQLAlchemy keeps the code database-agnostic: switching to PostgreSQL later is a
matter of changing ``DATABASE_URL`` and installing a driver.
"""

from __future__ import annotations

from collections.abc import Iterator

from alembic import command
from alembic.config import Config
from fastapi import Request
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BACKEND_DIR, Settings


class Base(DeclarativeBase):
    """Base class for all ORM models."""


def build_engine(settings: Settings) -> Engine:
    url = settings.resolved_database_url
    connect_args: dict = {}
    if settings.is_sqlite:
        # FastAPI may use the connection from a different thread than the one
        # that created it; SQLite needs to be told that is fine.
        connect_args["check_same_thread"] = False
    engine = create_engine(url, connect_args=connect_args, future=True)

    if settings.is_sqlite:

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - trivial
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def run_migrations(settings: Settings) -> None:
    """Upgrade the database to the latest Alembic revision."""
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", settings.resolved_database_url)
    cfg.attributes["skip_logging"] = True  # keep the app's logging config intact
    command.upgrade(cfg, "head")


def check_database(engine: Engine) -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - any failure means "unavailable"
        return False


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    session: Session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()
