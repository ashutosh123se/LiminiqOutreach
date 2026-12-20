"""Environment configuration loader with automatic APP_SECRET_KEY generation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from cryptography.fernet import Fernet
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
BACKUPS_DIR = BASE_DIR / "backups"

load_dotenv(ENV_PATH, override=False)


def _as_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: Optional[str], default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_float(value: Optional[str], default: float) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def ensure_app_secret_key(env_file: Path = ENV_PATH) -> str:
    """Return APP_SECRET_KEY, generating and persisting a Fernet key in .env if missing."""
    existing = os.getenv("APP_SECRET_KEY", "").strip()
    if existing:
        return existing

    new_key = Fernet.generate_key().decode("ascii")
    os.environ["APP_SECRET_KEY"] = new_key

    # Append or replace empty APP_SECRET_KEY= in .env without touching other lines
    try:
        if env_file.exists():
            lines = env_file.read_text(encoding="utf-8").splitlines()
            updated = False
            for idx, line in enumerate(lines):
                if line.strip().startswith("APP_SECRET_KEY="):
                    lines[idx] = f"APP_SECRET_KEY={new_key}"
                    updated = True
                    break
            if not updated:
                lines.append(f"APP_SECRET_KEY={new_key}")
            env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            env_file.write_text(f"APP_SECRET_KEY={new_key}\n", encoding="utf-8")
    except OSError:
        # Keep key in process env even if disk is read-only during tests
        pass

    return new_key


def get_env(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


def get_env_bool(key: str, default: bool = False) -> bool:
    return _as_bool(os.getenv(key), default)


def get_env_int(key: str, default: int) -> int:
    return _as_int(os.getenv(key), default)


def get_env_float(key: str, default: float) -> float:
    return _as_float(os.getenv(key), default)


def get_database_url() -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'lead_engine.db'}")
