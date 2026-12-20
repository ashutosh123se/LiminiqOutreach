"""Small shared helpers: IST time, +91 phone normalization, domain extraction, HTML escaping."""

from __future__ import annotations

from datetime import datetime
import html
import re
from zoneinfo import ZoneInfo

import tldextract

IST = ZoneInfo("Asia/Kolkata")


def now_ist() -> datetime:
    return datetime.now(IST)


def today_ist_str() -> str:
    return now_ist().strftime("%Y-%m-%d")


def normalize_phone_in(raw: str | None) -> str:
    """Normalize Indian phone numbers to +91XXXXXXXXXX format."""
    if not raw:
        return ""
    digits = re.sub(r"\D", "", str(raw))
    if not digits:
        return ""
    if len(digits) == 10 and digits[0] in "6789":
        return f"+91{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"+91{digits[1:]}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    if len(digits) >= 10:
        return f"+{digits}" if str(raw).strip().startswith("+") else digits
    return digits


def extract_registered_domain(url_or_email: str | None) -> str:
    """Return lowercase registered domain (e.g. 'smileclinic.in')."""
    if not url_or_email:
        return ""
    val = str(url_or_email).strip().lower()
    if "@" in val:
        val = val.rsplit("@", 1)[-1]
    ext = tldextract.extract(val)
    if ext.domain and ext.suffix:
        return f"{ext.domain}.{ext.suffix}".lower()
    return ""


def normalize_website_url(url: str | None) -> str:
    if not url:
        return ""
    val = str(url).strip()
    if not val or val.lower() in {"none", "null", "n/a", "-"}:
        return ""
    if not val.startswith(("http://", "https://")):
        val = "https://" + val
    return val


def safe_html(text: str | None) -> str:
    return html.escape(str(text or ""), quote=True)
