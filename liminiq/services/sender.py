"""Gmail SMTP SSL sender with warm-up, IST send window, random gaps, opt-out & lock guards."""

from __future__ import annotations

from datetime import datetime
from email.message import EmailMessage as MimeEmailMessage
from email.utils import formataddr, make_msgid
import logging
import random
import smtplib
from typing import Callable

from sqlalchemy.orm import Session

from liminiq.audit import write_audit
from liminiq.models import (
    GeneratedEmail,
    Lead,
    OptOut,
    SendRecord,
    TERMINAL_OUTREACH_STATUSES,
    transition_lead_status,
    utcnow,
)
from liminiq.services.daily_plan import count_sent_today, get_warmup_daily_cap
from liminiq.settings_store import (
    get_setting,
    get_setting_bool,
    get_setting_int,
    set_setting,
)
from liminiq.utils import extract_registered_domain, now_ist, today_ist_str

logger = logging.getLogger("liminiq.sender")


def is_in_send_window_ist(db: Session, current_ist: datetime | None = None) -> tuple[bool, str]:
    """Allow sending Monday–Saturday between SEND_START_HOUR_IST and SEND_END_HOUR_IST."""
    now = current_ist or now_ist()
    if now.weekday() == 6:  # Sunday
        return False, "Sunday is outside the Mon–Sat sending window."
    start_hr = get_setting_int(db, "SEND_START_HOUR_IST", 10)
    end_hr = get_setting_int(db, "SEND_END_HOUR_IST", 17)
    if not (start_hr <= now.hour < end_hr):
        return (
            False,
            f"Current IST hour ({now.strftime('%H:%M')}) is outside {start_hr:02d}:00–{end_hr:02d}:00.",
        )
    return True, "ok"


def is_opted_out(db: Session, email_addr: str) -> bool:
    clean = (email_addr or "").strip().lower()
    if not clean:
        return True
    dom = extract_registered_domain(clean)
    return bool(
        db.query(OptOut)
        .filter(
            (OptOut.email == clean)
            | ((OptOut.domain == dom) & (OptOut.domain.isnot(None)) & (OptOut.domain != ""))
        )
        .first()
    )


def can_send_email_to_lead(
    db: Session,
    lead: Lead,
    email_type: str,
) -> tuple[bool, str]:
    """Strict pre-send check against opt-outs, terminal statuses, and duplicate sends."""
    if not lead.email:
        return False, "Lead has no email address."
    if is_opted_out(db, lead.email):
        return False, "Recipient email or domain is on the permanent opt-out list."
    if lead.status in TERMINAL_OUTREACH_STATUSES:
        return False, f"Lead status '{lead.status}' is terminal for outreach."

    already_sent = (
        db.query(SendRecord)
        .filter(
            SendRecord.lead_id == lead.id,
            SendRecord.email_type == email_type,
            SendRecord.status == "sent",
            SendRecord.is_dry_run.is_(False),
        )
        .first()
    )
    if already_sent:
        return False, f"Lead already received a '{email_type}' email."

    if email_type == "followup":
        has_first = (
            db.query(SendRecord)
            .filter(
                SendRecord.lead_id == lead.id,
                SendRecord.email_type == "first",
                SendRecord.status == "sent",
                SendRecord.is_dry_run.is_(False),
            )
            .first()
        )
        if not has_first:
            return False, "Cannot send follow-up before a first email."

    return True, "ok"


def _build_mime(
    from_addr: str,
    sender_name: str,
    to_addr: str,
    subject: str,
    body: str,
    message_id: str,
    in_reply_to: str | None = None,
) -> MimeEmailMessage:
    msg = MimeEmailMessage()
    msg["From"] = formataddr((sender_name or "LIMINIQ", from_addr))
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg["Message-ID"] = message_id
    msg["List-Unsubscribe"] = f"<mailto:{from_addr}?subject=STOP>"
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(body)
    return msg


def _send_smtp_ssl(db: Session, mime: MimeEmailMessage) -> None:
    host = get_setting(db, "SMTP_HOST", "smtp.gmail.com")
    port = get_setting_int(db, "SMTP_PORT", 465)
    addr = get_setting(db, "MAIL_ADDRESS", "")
    pwd = get_setting(db, "MAIL_APP_PASSWORD", "").replace(" ", "")
    if not addr or not pwd:
        raise RuntimeError("MAIL_ADDRESS or MAIL_APP_PASSWORD is not configured.")
    with smtplib.SMTP_SSL(host, port, timeout=25) as server:
        server.login(addr, pwd)
        server.send_message(mime)


def _is_rate_or_auth_error(exc: Exception) -> bool:
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return True
    low = str(exc).lower()
    return any(
        m in low
        for m in (
            "quota",
            "rate limit",
            "sending limit",
            "authentication",
            "5.4.5",
            "5.7.8",
            "5.7.9",
        )
    )


def send_next_eligible_email(
    db: Session,
    *,
    smtp_callable: Callable[[MimeEmailMessage], None] | None = None,
    current_ist: datetime | None = None,
    enforce_gap: bool = True,
    actor: str = "admin",
) -> tuple[bool, str]:
    """Send at most one approved (or auto-mode draft) email obeying every safety rule."""
    # Daily halt check after Gmail auth/rate-limit error
    halted_day = get_setting(db, "SENDING_HALTED_DATE", "")
    if halted_day == today_ist_str():
        return False, "Sending is paused for today due to a Gmail auth/rate-limit error."

    mode = get_setting(db, "MODE", "approval").lower()
    is_dry_run = get_setting_bool(db, "DRY_RUN", True) or mode == "dry_run"
    is_mock = get_setting_bool(db, "MOCK_MODE", True)

    allowed_cap, week_num = get_warmup_daily_cap(db)
    if not is_dry_run and count_sent_today(db) >= allowed_cap:
        return False, f"Daily warm-up cap reached ({allowed_cap}/day, Week {week_num})."

    in_win, win_reason = is_in_send_window_ist(db, current_ist=current_ist)
    if not in_win and not is_mock:
        return False, win_reason

    if enforce_gap and not is_mock and not is_dry_run:
        last_ts = get_setting(db, "LAST_SEND_EPOCH", "0")
        next_gap = get_setting_int(db, "NEXT_GAP_SECONDS", 90)
        try:
            elapsed = utcnow().timestamp() - float(last_ts or 0)
        except ValueError:
            elapsed = 999999
        if elapsed < next_gap:
            return False, f"Waiting random gap ({int(next_gap - elapsed)}s remaining)."

    allowed_statuses = ["approved"] if mode == "approval" else ["approved", "draft"]
    draft = (
        db.query(GeneratedEmail)
        .filter(GeneratedEmail.status.in_(allowed_statuses))
        .order_by(GeneratedEmail.created_at.asc())
        .first()
    )
    if not draft:
        return False, "No eligible emails queued to send."

    lead = db.query(Lead).filter(Lead.id == draft.lead_id).first()
    if not lead:
        return False, "Lead record missing."

    eligible, reason = can_send_email_to_lead(db, lead, draft.email_type)
    if not eligible:
        draft.status = "rejected"
        write_audit(db, "send_blocked", f"Blocked send to {lead.title}: {reason}", actor=actor)
        return False, reason

    from_addr = get_setting(db, "MAIL_ADDRESS", "") or "outreach@liminiq.com"
    sender_name = get_setting(db, "SENDER_NAME", "LIMINIQ")
    dom = from_addr.split("@", 1)[-1] if "@" in from_addr else "liminiq.com"
    msg_id = make_msgid(domain=dom)

    in_reply_to = None
    if draft.email_type == "followup":
        first_rec = (
            db.query(SendRecord)
            .filter(
                SendRecord.lead_id == lead.id,
                SendRecord.email_type == "first",
                SendRecord.status == "sent",
            )
            .first()
        )
        if first_rec:
            in_reply_to = first_rec.message_id

    mime = _build_mime(from_addr, sender_name, lead.email, draft.subject, draft.body, msg_id, in_reply_to)

    if is_dry_run:
        db.add(
            SendRecord(
                lead_id=lead.id,
                generated_email_id=draft.id,
                email_type=draft.email_type,
                to_email=lead.email,
                subject=draft.subject,
                message_id=msg_id,
                status="dry_run",
                is_dry_run=True,
                is_mock=is_mock,
            )
        )
        write_audit(db, "email_dry_run", f"[DRY-RUN] Would send {draft.email_type} to {lead.email}.", actor=actor)
        return True, f"[DRY-RUN] Preview logged for {lead.email} (no email sent)."

    try:
        if smtp_callable is not None:
            smtp_callable(mime)
        elif is_mock:
            logger.info("[MOCK SEND] To=%s Subject=%s", lead.email, draft.subject)
        else:
            _send_smtp_ssl(db, mime)

        now = utcnow()
        draft.status = "sent"
        db.add(
            SendRecord(
                lead_id=lead.id,
                generated_email_id=draft.id,
                email_type=draft.email_type,
                to_email=lead.email,
                subject=draft.subject,
                message_id=msg_id,
                status="sent",
                is_dry_run=False,
                is_mock=is_mock,
                sent_at=now,
            )
        )
        if draft.email_type == "first":
            transition_lead_status(lead, "mailed")
            lead.first_mailed_at = now
        else:
            transition_lead_status(lead, "followed_up")
            lead.followed_up_at = now

        min_g = get_setting_int(db, "MIN_GAP_SECONDS", 90)
        max_g = max(min_g, get_setting_int(db, "MAX_GAP_SECONDS", 240))
        set_setting(db, "LAST_SEND_EPOCH", str(now.timestamp()))
        set_setting(db, "NEXT_GAP_SECONDS", str(random.randint(min_g, max_g)))
        db.flush()

        write_audit(
            db,
            "email_sent",
            f"{'[MOCK] ' if is_mock else ''}Sent {draft.email_type} email to {lead.title} ({lead.email}).",
            actor=actor,
        )
        return True, f"Sent {draft.email_type} email to {lead.email}."
    except Exception as exc:
        err_text = str(exc)[:400]
        draft.status = "failed"
        db.add(
            SendRecord(
                lead_id=lead.id,
                generated_email_id=draft.id,
                email_type=draft.email_type,
                to_email=lead.email,
                subject=draft.subject,
                status="failed",
                is_dry_run=False,
                is_mock=is_mock,
                error_message=err_text,
            )
        )
        if _is_rate_or_auth_error(exc):
            set_setting(db, "SENDING_HALTED_DATE", today_ist_str())
            write_audit(db, "sending_halted", f"Gmail error halted sending for today: {err_text}", actor=actor)
        else:
            write_audit(db, "email_send_failed", f"Send failed for {lead.email}: {err_text}", actor=actor)
        return False, f"Send failed: {err_text}"
