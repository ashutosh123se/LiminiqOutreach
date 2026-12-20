"""Tests for login lockout, password change, Fernet encryption, masking, and log redaction."""

from __future__ import annotations

import logging
import os

from liminiq.auth import authenticate_user, change_user_password
from liminiq.crypto import decrypt_secret, encrypt_secret, mask_secret
from liminiq.logging_setup import SecretRedactingFilter


def test_login_lockout_and_password_change(db_session):
    for _ in range(4):
        ok, _msg, user = authenticate_user(db_session, "admin", "wrong")
        assert ok is False and user is None

    # 5th failure locks the account for 15 minutes
    ok, msg, user = authenticate_user(db_session, "admin", "wrong")
    assert ok is False and "locked" in msg.lower()

    # Even the correct password is blocked while locked
    ok, msg, user = authenticate_user(db_session, "admin", "TempStrongPass#2026")
    assert ok is False and "locked" in msg.lower()

    # Password change enforces minimum 12 chars
    ok, _ = change_user_password(db_session, "admin", "TempStrongPass#2026", "short")
    assert ok is False
    ok, _ = change_user_password(db_session, "admin", "TempStrongPass#2026", "BrandNewSecurePass#2027")
    assert ok is True


def test_secret_encryption_masking_and_log_redaction():
    raw = "sk-test1234567890abcdef"
    cipher = encrypt_secret(raw)
    assert cipher != raw
    assert decrypt_secret(cipher) == raw
    masked = mask_secret(raw)
    assert masked.endswith("cdef")
    assert "test1234" not in masked

    os.environ["OPENAI_API_KEY"] = raw
    flt = SecretRedactingFilter()
    rec = logging.LogRecord("liminiq", logging.INFO, "", 0, f"Using key {raw}", (), None)
    assert flt.filter(rec) is True
    assert raw not in rec.msg
    assert "[REDACTED]" in rec.msg
