"""Read-only Gmail IMAP inbox checker for replies, English/Hinglish opt-outs, and bounces."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import email
from email.header import decode_header
from email.utils import parseaddr, parsedate_to_datetime
import imaplib
import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from liminiq.audit import write_audit
from liminiq.mocks import mock_imap_messages
from liminiq.models import Lead, OptOut, Reply, SendRecord, transition_lead_status, utcnow
from liminiq.settings_store import get_setting, get_setting_bool, get_setting_int
from liminiq.utils import extract_registered_domain

logger = logging.getLogger("liminiq.inbox")

BOUNCE_SENDERS = ("mailer-daemon", "postmaster", "mail-daemon")
BOUNCE_MARKERS = (
    "delivery status notification",
    "address not found",
    "undeliverable",
    "mail delivery subsystem",
    "550 5.1.1",
    "user unknown",
    "does not exist",
)

OPTOUT_PATTERNS = (
    r"\bstop\b",
    r"\bunsubscribe\b",
    r"\bremove me\b",
    r"\bnot interested\b",
    r"\bdo not email\b",
    r"\bdo not contact\b",
    r"\bband karo\b",
    r"\bmat bhejo\b",
    r"\bnahi chahiye\b",
    r"\bnahin chahiye\b",
    r"\bnahi interest\b",
)


def classify_incoming_email(from_email: str, subject: str, body: str) -> str:
    """Return 'bounce', 'opt_out', or 'reply' (English & Hinglish STOP detection)."""
    sender_low = (from_email or "").lower()
    combined = f"{subject or ''}\n{body or ''}".lower()

    if any(b in sender_low for b in BOUNCE_SENDERS) or any(m in combined for m in BOUNCE_MARKERS):
        return "bounce"

    top = re.split(r"\nOn .+ wrote:\n|\n---+\s*Original Message", body or "", maxsplit=1)[0]
    top_low = f"{subject or ''}\n{top}".lower()
    if any(re.search(pat, top_low) for pat in OPTOUT_PATTERNS):
        return "opt_out"

    return "reply"


def add_permanent_opt_out(db: Session, email_addr: str, reason: str = "STOP reply", source: str = "imap") -> None:
    clean = (email_addr or "").strip().lower()
    if not clean:
        return
    dom = extract_registered_domain(clean)
    exists = db.query(OptOut).filter(OptOut.email == clean).first()
    if not exists:
        db.add(OptOut(email=clean, domain=dom or None, reason=reason, source=source))


def _match_lead(db: Session, from_email: str, in_reply_to: str, references: str, body: str) -> Lead | None:
    ids = re.findall(r"<[^>]+>", f"{in_reply_to or ''} {references or ''}")
    for mid in ids:
        rec = db.query(SendRecord).filter(SendRecord.message_id == mid).first()
        if rec:
            return db.query(Lead).filter(Lead.id == rec.lead_id).first()

    clean_sender = parseaddr(from_email)[1].strip().lower()
    if clean_sender:
        lead = db.query(Lead).filter(Lead.email == clean_sender).first()
        if lead:
            return lead

    for addr in re.findall(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,15}", body or ""):
        lead = db.query(Lead).filter(Lead.email == addr.lower()).first()
        if lead:
            return lead
    return None


def process_incoming_message(
    db: Session,
    msg_data: dict[str, Any],
    *,
    actor: str = "imap",
) -> Reply | None:
    uid = str(msg_data.get("uid") or "")
    if uid and db.query(Reply).filter(Reply.imap_uid == uid).first():
        return None

    from_email = str(msg_data.get("from_email") or "")
    subject = str(msg_data.get("subject") or "")
    body = str(msg_data.get("body") or "")
    lead = _match_lead(
        db,
        from_email,
        str(msg_data.get("in_reply_to") or ""),
        str(msg_data.get("references") or ""),
        body,
    )
    if not lead:
        return None

    cls = classify_incoming_email(from_email, subject, body)
    reply = Reply(
        lead_id=lead.id,
        from_email=parseaddr(from_email)[1].strip().lower() or from_email,
        subject=subject[:300],
        body=body,
        imap_uid=uid or None,
        message_id=str(msg_data.get("message_id") or "") or None,
        in_reply_to=str(msg_data.get("in_reply_to") or "") or None,
        classification=cls,
        received_at=msg_data.get("received_at") or utcnow(),
    )
    db.add(reply)

    if cls == "opt_out":
        transition_lead_status(lead, "unsubscribed", allow_manual=True)
        add_permanent_opt_out(db, lead.email or reply.from_email, reason="STOP / opt-out reply", source="imap")
        write_audit(db, "lead_unsubscribed", f"Opt-out received from {lead.email}; added to permanent opt-out list.", actor=actor)
    elif cls == "bounce":
        if lead.status != "unsubscribed":
            transition_lead_status(lead, "bounced", allow_manual=True)
        write_audit(db, "lead_bounced", f"Bounce detected for {lead.email}.", actor=actor)
    else:
        lead.replied_at = reply.received_at
        if lead.status not in {"unsubscribed", "bounced", "interested", "not_interested"}:
            transition_lead_status(lead, "replied", allow_manual=True)
        write_audit(db, "lead_replied", f"Reply received from {lead.title} ({lead.email}).", actor=actor)

    return reply


def _decode_header_val(raw: str | None) -> str:
    if not raw:
        return ""
    parts = []
    for chunk, cs in decode_header(raw):
        parts.append(chunk.decode(cs or "utf-8", errors="replace") if isinstance(chunk, bytes) else chunk)
    return "".join(parts).strip()


def _extract_body(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    return payload.decode(part.get_content_charset() or "utf-8", errors="replace").strip()
    payload = msg.get_payload(decode=True)
    if isinstance(payload, bytes):
        return payload.decode(msg.get_content_charset() or "utf-8", errors="replace").strip()
    return str(payload or "").strip()


def check_inbox_replies(db: Session, *, lookback_days: int = 14) -> int:
    """Poll Gmail IMAP read-only (never deletes or modifies emails)."""
    if get_setting_bool(db, "MOCK_MODE", True):
        count = 0
        for item in mock_imap_messages():
            if process_incoming_message(db, item, actor="mock_imap"):
                count += 1
        if count:
            db.flush()
        return count

    host = get_setting(db, "IMAP_HOST", "imap.gmail.com")
    port = get_setting_int(db, "IMAP_PORT", 993)
    addr = get_setting(db, "MAIL_ADDRESS", "")
    pwd = get_setting(db, "MAIL_APP_PASSWORD", "").replace(" ", "")
    if not addr or not pwd:
        return 0

    since_str = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime("%d-%b-%Y")
    processed = 0
    conn = None
    try:
        conn = imaplib.IMAP4_SSL(host, port, timeout=25)
        conn.login(addr, pwd)
        conn.select("INBOX", readonly=True)
        status_code, data = conn.uid("SEARCH", None, f'(SINCE "{since_str}")')
        if status_code != "OK" or not data or not data[0]:
            return 0
        for uid_b in data[0].split()[-100:]:
            uid_str = uid_b.decode("ascii", errors="ignore")
            if db.query(Reply).filter(Reply.imap_uid == uid_str).first():
                continue
            fs, msg_data = conn.uid("FETCH", uid_str, "(BODY.PEEK[])")
            if fs != "OK" or not msg_data:
                continue
            raw_bytes = None
            for part in msg_data:
                if isinstance(part, tuple) and len(part) >= 2 and isinstance(part[1], (bytes, bytearray)):
                    raw_bytes = bytes(part[1])
                    break
            if not raw_bytes:
                continue
            parsed = email.message_from_bytes(raw_bytes)
            from_hdr = _decode_header_val(parsed.get("From"))
            if parseaddr(from_hdr)[1].strip().lower() == addr.lower():
                continue
            dt = utcnow()
            if parsed.get("Date"):
                try:
                    dt = parsedate_to_datetime(parsed["Date"]).astimezone(timezone.utc)
                except Exception:
                    pass
            rec = process_incoming_message(
                db,
                {
                    "uid": uid_str,
                    "from_email": from_hdr,
                    "subject": _decode_header_val(parsed.get("Subject")),
                    "body": _extract_body(parsed),
                    "in_reply_to": (parsed.get("In-Reply-To") or "").strip(),
                    "references": (parsed.get("References") or "").strip(),
                    "message_id": (parsed.get("Message-ID") or "").strip(),
                    "received_at": dt,
                },
            )
            if rec:
                processed += 1
    except Exception as exc:
        logger.warning("IMAP check failed: %s", exc)
    finally:
        if conn is not None:
            try:
                conn.close()
                conn.logout()
            except Exception:
                pass
    return processed
