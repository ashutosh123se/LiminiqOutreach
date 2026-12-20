"""Tests for IMAP classification (English & Hinglish STOP), bounces, and 4-day follow-ups."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from liminiq.models import GeneratedEmail, Lead
from liminiq.services.followup import schedule_due_followups
from liminiq.services.inbox import classify_incoming_email, process_incoming_message


def test_english_and_hinglish_optout_and_bounce_classification():
    assert classify_incoming_email("doc@clinic.in", "Re: Hi", "STOP please") == "opt_out"
    assert classify_incoming_email("doc@clinic.in", "Re: Hi", "Bhai mat bhejo, nahi chahiye") == "opt_out"
    assert classify_incoming_email("doc@clinic.in", "Re: Hi", "Not interested") == "opt_out"
    assert classify_incoming_email("mailer-daemon@googlemail.com", "Delivery Status Notification", "550 5.1.1") == "bounce"
    assert classify_incoming_email("doc@clinic.in", "Re: Hi", "Please send the short audit.") == "reply"


def test_process_optout_and_single_followup(db_session):
    l_stop = Lead(place_id="i1", title="Stop Clinic", email="stop@clinic.in", status="mailed")
    l_due = Lead(
        place_id="i2",
        title="Due Clinic",
        email="due@clinic.in",
        status="mailed",
        first_mailed_at=datetime.now(timezone.utc) - timedelta(days=5),
    )
    db_session.add_all([l_stop, l_due])
    db_session.flush()
    db_session.add(GeneratedEmail(lead_id=l_due.id, email_type="first", subject="Quick question", body="Hi", status="sent"))
    db_session.commit()

    process_incoming_message(
        db_session,
        {"uid": "u1", "from_email": "stop@clinic.in", "subject": "Re:", "body": "band karo"},
    )
    assert l_stop.status == "unsubscribed"

    created = schedule_due_followups(db_session)
    assert created == 1
    assert schedule_due_followups(db_session) == 0
