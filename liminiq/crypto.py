"""Fernet encryption/decryption and secret masking (last 4 characters only)."""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from liminiq.config import ensure_app_secret_key


def _get_fernet(secret_key: str | None = None) -> Fernet:
    raw = (secret_key or ensure_app_secret_key()).strip().encode("ascii")
    return Fernet(raw)


def encrypt_secret(plain_text: str, secret_key: str | None = None) -> str:
    """Encrypt a secret string using Fernet symmetric encryption."""
    if not plain_text:
        return ""
    token = _get_fernet(secret_key).encrypt(plain_text.encode("utf-8"))
    return token.decode("ascii")


def decrypt_secret(cipher_text: str, secret_key: str | None = None) -> str:
    """Decrypt a Fernet token; return empty string if invalid."""
    if not cipher_text:
        return ""
    try:
        plain = _get_fernet(secret_key).decrypt(cipher_text.encode("ascii"))
        return plain.decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def mask_secret(value: str | None) -> str:
    """Return a masked display string showing ONLY the last 4 characters."""
    if not value:
        return "(not set)"
    cleaned = str(value).strip()
    if len(cleaned) <= 4:
        return "*" * len(cleaned)
    return ("*" * min(12, len(cleaned) - 4)) + cleaned[-4:]
