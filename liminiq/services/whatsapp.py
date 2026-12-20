"""Manual WhatsApp click-to-chat link builder (NO automated sending)."""

from __future__ import annotations

import re
from urllib.parse import quote

from liminiq.utils import normalize_phone_in


def build_whatsapp_link(phone: str | None, message: str | None) -> str:
    """Build a safe https://wa.me/91XXXXXXXXXX?text=... link for manual clicking."""
    norm = normalize_phone_in(phone)
    digits = re.sub(r"\D", "", norm)
    if not digits:
        return ""
    if len(digits) == 10:
        digits = "91" + digits
    text = quote((message or "").strip())
    return f"https://wa.me/{digits}?text={text}" if text else f"https://wa.me/{digits}"
