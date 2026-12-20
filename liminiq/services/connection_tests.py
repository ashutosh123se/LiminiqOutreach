"""Safe connection testers for Settings page (never log or return secrets)."""

from __future__ import annotations

import imaplib
import smtplib

from apify_client import ApifyClient
from openai import OpenAI
from sqlalchemy.orm import Session

from liminiq.settings_store import get_setting, get_setting_int


def test_apify_connection(db: Session) -> tuple[bool, str]:
    token = get_setting(db, "APIFY_TOKEN", "")
    if not token:
        return False, "APIFY_TOKEN is not set yet."
    try:
        client = ApifyClient(token)
        me = client.user("me").get()
        if isinstance(me, dict):
            username = me.get("username") or "account"
        else:
            username = getattr(me, "username", None) or "account"
        return True, f"Connected to Apify as '{username}'."
    except Exception as exc:
        return False, f"Apify connection failed: {type(exc).__name__}. Check that your token is valid."


def test_openai_connection(db: Session) -> tuple[bool, str]:
    api_key = get_setting(db, "OPENAI_API_KEY", "")
    model = get_setting(db, "OPENAI_MODEL", "")
    if not api_key:
        return False, "OPENAI_API_KEY is not set yet."
    if not model:
        return False, "OPENAI_MODEL is not set yet (enter your exact model ID)."
    try:
        client = OpenAI(api_key=api_key, timeout=15.0)
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "Reply with OK."}],
            max_completion_tokens=16,
        )
        text = (resp.choices[0].message.content or "").strip()
        return True, f"Connected to OpenAI model '{model}' (reply: '{text}')."
    except Exception as exc:
        return False, f"OpenAI test failed: {type(exc).__name__}. Check your API key, model ID, and billing."


def test_smtp_connection(db: Session) -> tuple[bool, str]:
    host = get_setting(db, "SMTP_HOST", "smtp.gmail.com")
    port = get_setting_int(db, "SMTP_PORT", 465)
    addr = get_setting(db, "MAIL_ADDRESS", "")
    pwd = get_setting(db, "MAIL_APP_PASSWORD", "").replace(" ", "")
    if not addr or not pwd:
        return False, "MAIL_ADDRESS or MAIL_APP_PASSWORD is not set yet."
    try:
        with smtplib.SMTP_SSL(host, port, timeout=15) as server:
            server.login(addr, pwd)
        return True, f"SMTP login succeeded on {host}:{port} (no email sent)."
    except smtplib.SMTPAuthenticationError:
        return False, "SMTP authentication failed. Make sure 2-Step Verification is ON and use a 16-char App Password."
    except Exception as exc:
        return False, f"SMTP login failed: {type(exc).__name__}. Check host/port and internet connection."


def test_imap_connection(db: Session) -> tuple[bool, str]:
    host = get_setting(db, "IMAP_HOST", "imap.gmail.com")
    port = get_setting_int(db, "IMAP_PORT", 993)
    addr = get_setting(db, "MAIL_ADDRESS", "")
    pwd = get_setting(db, "MAIL_APP_PASSWORD", "").replace(" ", "")
    if not addr or not pwd:
        return False, "MAIL_ADDRESS or MAIL_APP_PASSWORD is not set yet."
    try:
        with imaplib.IMAP4_SSL(host, port, timeout=15) as server:
            server.login(addr, pwd)
            server.select("INBOX", readonly=True)
        return True, f"IMAP read-only login succeeded on {host}:{port}."
    except Exception as exc:
        return False, f"IMAP login failed: {type(exc).__name__}. Confirm IMAP is enabled and App Password is correct."
