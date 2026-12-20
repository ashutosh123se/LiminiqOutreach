"""Single 4-day follow-up scheduler (<=60 words, distinct from first email)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from liminiq.audit import write_audit
from liminiq.models import GeneratedEmail, Lead, Reply, TERMINAL_OUTREACH_STATUSES, utcnow
from liminiq.services.ai_writer import OPTOUT_LINE
from liminiq.services.sender import is_opted_out
from liminiq.settings_store import get_sender_contact_line, get_setting


def schedule_due_followups(db: Session, *, now_utc: datetime | None = None, actor: str = "scheduler") -> int:
    """Create at most one follow-up draft per lead mailed >=4 days ago with no reply."""
    now = now_utc or utcnow()
    cutoff = now - timedelta(days=4)
    contact_line = get_sender_contact_line(db)
    language = get_setting(db, "EMAIL_LANGUAGE", "English")

    leads = (
        db.query(Lead)
        .filter(Lead.status == "mailed", Lead.first_mailed_at.isnot(None))
        .all()
    )
    created = 0
    for lead in leads:
        first_at = lead.first_mailed_at
        if first_at.tzinfo is None:
            first_at = first_at.replace(tzinfo=timezone.utc)
        if first_at > cutoff:
            continue
        if lead.status in TERMINAL_OUTREACH_STATUSES or not lead.email or is_opted_out(db, lead.email):
            continue
        if db.query(Reply).filter(Reply.lead_id == lead.id).first():
            continue
        if (
            db.query(GeneratedEmail)
            .filter(GeneratedEmail.lead_id == lead.id, GeneratedEmail.email_type == "followup")
            .first()
        ):
            continue

        first_email = (
            db.query(GeneratedEmail)
            .filter(GeneratedEmail.lead_id == lead.id, GeneratedEmail.email_type == "first")
            .first()
        )
        subj = f"Re: {first_email.subject}" if first_email else f"Following up about {lead.title}"
        if language.lower() == "hinglish":
            core = (
                f"Namaste,\n\n"
                f"Pichle mail par bas ek chhota follow-up tha {lead.title} ke liye. "
                f"Agar abhi priority nahi hai to bilkul koi baat nahi. "
                f"Kya short audit bhejna useful rahega?"
            )
        else:
            core = (
                f"Hello,\n\n"
                f"Just checking back briefly on my note regarding {lead.title}. "
                f"No worries if the timing is not right. "
                f"Would a short summary be useful to review later?"
            )
        full_body = f"{core}\n\n{contact_line}\n{OPTOUT_LINE}"

        mode = get_setting(db, "MODE", "approval").lower()
        db.add(
            GeneratedEmail(
                lead_id=lead.id,
                email_type="followup",
                subject=subj,
                body=full_body,
                offer_id=lead.selected_offer_id,
                offer_reason="4-day single follow-up",
                status="approved" if mode == "auto" else "draft",
                prompt_version="followup-v1.0",
                model_name="template",
            )
        )
        created += 1
        write_audit(db, "followup_scheduled", f"Scheduled 4-day follow-up for {lead.title}.", actor=actor)

    if created:
        db.flush()
    return created
