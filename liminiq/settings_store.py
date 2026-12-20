"""Encrypted settings store backed by SQLite with .env fallback."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from liminiq.config import get_env, get_env_bool, get_env_float, get_env_int
from liminiq.crypto import decrypt_secret, encrypt_secret, mask_secret
from liminiq.models import ServiceItem, Setting

ENCRYPTED_KEYS = frozenset(
    {
        "APIFY_TOKEN",
        "OPENAI_API_KEY",
        "PAGESPEED_API_KEY",
        "MAIL_APP_PASSWORD",
    }
)

DEFAULT_SERVICES = [
    {
        "code": 1,
        "name": "Clinic website",
        "description": "A fast, mobile-friendly website with online appointment booking and Google Business Profile setup.",
        "audit_url": "",
    },
    {
        "code": 2,
        "name": "Free website audit",
        "description": "A free check of the clinic website (speed, SEO, mobile experience) via liminiq.com/tools/website-audit.",
        "audit_url": "https://liminiq.com/tools/website-audit",
    },
    {
        "code": 3,
        "name": "Technical and local SEO",
        "description": "Help the clinic appear when patients search nearby on Google.",
        "audit_url": "",
    },
    {
        "code": 4,
        "name": "Custom automation",
        "description": "Custom-built workflows such as appointment reminders and patient follow-ups. This is a custom project, not an off-the-shelf product.",
        "audit_url": "",
    },
]


def ensure_default_services(db: Session) -> None:
    for item in DEFAULT_SERVICES:
        existing = db.query(ServiceItem).filter(ServiceItem.code == item["code"]).first()
        if not existing:
            db.add(ServiceItem(**item, active=True))


def get_setting(db: Session, key: str, default: str = "") -> str:
    """Read a setting from DB (decrypting if encrypted), falling back to .env."""
    row = db.query(Setting).filter(Setting.key == key).first()
    if row and row.value:
        if row.is_encrypted:
            plain = decrypt_secret(row.value)
            if plain:
                return plain
        else:
            return row.value
    return get_env(key, default)


def get_setting_bool(db: Session, key: str, default: bool = False) -> bool:
    raw = get_setting(db, key, "")
    if raw == "":
        return get_env_bool(key, default)
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def get_setting_int(db: Session, key: str, default: int) -> int:
    raw = get_setting(db, key, "")
    if raw == "":
        return get_env_int(key, default)
    try:
        return int(raw)
    except ValueError:
        return default


def get_setting_float(db: Session, key: str, default: float) -> float:
    raw = get_setting(db, key, "")
    if raw == "":
        return get_env_float(key, default)
    try:
        return float(raw)
    except ValueError:
        return default


def get_setting_list(db: Session, key: str, default_items: list[str]) -> list[str]:
    raw = get_setting(db, key, "")
    if not raw:
        return list(default_items)
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except json.JSONDecodeError:
        pass
    return [p.strip() for p in raw.splitlines() if p.strip()]


def set_setting(db: Session, key: str, value: Any) -> None:
    """Persist a setting in SQLite, encrypting secrets with Fernet automatically."""
    is_enc = key in ENCRYPTED_KEYS
    str_val = str(value) if value is not None else ""
    stored_val = encrypt_secret(str_val) if (is_enc and str_val) else str_val

    row = db.query(Setting).filter(Setting.key == key).first()
    if row:
        row.value = stored_val
        row.is_encrypted = is_enc
    else:
        db.add(Setting(key=key, value=stored_val, is_encrypted=is_enc))


def get_masked_secret(db: Session, key: str) -> str:
    return mask_secret(get_setting(db, key, ""))


def get_sender_contact_line(db: Session) -> str:
    custom = get_setting(db, "BUSINESS_CONTACT_LINE", "")
    if custom:
        return custom
    sender_name = get_setting(db, "SENDER_NAME", "LIMINIQ Team")
    biz = get_setting(db, "BUSINESS_NAME", "LIMINIQ")
    return f"{sender_name} | {biz} | liminiq.com | +91 9431471654 | Paschim Vihar, Delhi"
