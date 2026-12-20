"""SQLAlchemy engine, session helpers, schema creation, and daily SQLite backups."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
import shutil
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from liminiq.config import BACKUPS_DIR, DATA_DIR, get_database_url


class Base(DeclarativeBase):
    pass


def build_engine(database_url: str | None = None):
    url = database_url or get_database_url()
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    eng = create_engine(url, connect_args=connect_args, pool_pre_ping=True)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.close()

    return eng


engine = build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)


@contextmanager
def get_db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_db() -> None:
    """Create all database tables and seed defaults safely (idempotent)."""
    from liminiq import models  # noqa: F401
    from liminiq.auth import ensure_initial_admin
    from liminiq.settings_store import ensure_default_services

    Base.metadata.create_all(bind=engine)
    with get_db() as db:
        ensure_default_services(db)
        ensure_initial_admin(db)


def backup_sqlite_db(keep_days: int = 14) -> Path | None:
    """Copy the SQLite DB to backups/ and prune backups older than `keep_days`."""
    url = get_database_url()
    if not url.startswith("sqlite:///"):
        return None
    db_file = Path(url.replace("sqlite:///", "", 1))
    if not db_file.exists():
        alt = DATA_DIR / "lead_engine.db"
        if not alt.exists():
            return None
        db_file = alt

    BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    dest = BACKUPS_DIR / f"lead_engine_{stamp}.db"
    shutil.copy2(db_file, dest)

    cutoff = datetime.now() - timedelta(days=keep_days)
    for old_file in BACKUPS_DIR.glob("lead_engine_*.db"):
        try:
            if datetime.fromtimestamp(old_file.stat().st_mtime) < cutoff:
                old_file.unlink()
        except OSError:
            pass
    return dest
