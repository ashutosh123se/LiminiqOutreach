"""Pytest fixtures for isolated SQLite database and secret-safe testing."""

from __future__ import annotations

import os
from cryptography.fernet import Fernet
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ["APP_SECRET_KEY"] = Fernet.generate_key().decode("ascii")
os.environ["ADMIN_USERNAME"] = "admin"
os.environ["ADMIN_INITIAL_PASSWORD"] = "TempStrongPass#2026"
os.environ["MOCK_MODE"] = "true"
os.environ["DRY_RUN"] = "false"

from liminiq.auth import ensure_initial_admin
from liminiq.database import Base
from liminiq.settings_store import ensure_default_services


@pytest.fixture()
def db_session(tmp_path):
    db_file = tmp_path / "test_lead_engine.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)
    session = Session()
    ensure_default_services(session)
    ensure_initial_admin(session)
    session.commit()
    try:
        yield session
    finally:
        session.close()
        eng.dispose()
