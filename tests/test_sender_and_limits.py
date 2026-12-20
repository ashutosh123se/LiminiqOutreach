"""Tests for sender caps, warm-up ramp, IST window, opt-outs, duplicates, and status transitions."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest

from liminiq.models import GeneratedEmail, Lead, SendRecord, transition_lead_status
from liminiq.services.daily_plan import get_warmup_daily_cap
from liminiq.services.inbox import add_permanent_opt_out
from liminiq.services.sender import (
    can_send_email_to_lead,
    is_in_send_window_ist,
    send_next_eligible_email,
)
from liminiq.settings_store import set_setting
from liminiq.utils import IST


def test_warmup_ramp_and_send_window(db_session):
    set_setting(db_session, "DAILY_MAIL_LIMIT", 30)
    db_session.commit()
    assert get_warmup_daily_cap(db_session) == (15, 1)

    lead = Lead(place_id="w1", title="Clinic W", email="w@clinic.in", status="mailed")
    db_session.add(lead)
    db_session.flush()
    db_session.add(
        SendRecord(
            lead_id=lead.id,
            email_type="first",
            to_email="w@clinic.in",
            subject="Hi",
            status="sent",
            is_mock=False,
            is_dry_run=False,
            sent_at=datetime.now(timezone.utc) - timedelta(days=8),
        )
    )
    db_session.commit()
    assert get_warmup_daily_cap(db_session) == (25, 2)

    mon_noon = datetime(2026, 12, 21, 12, 0, tzinfo=IST)
    assert is_in_send_window_ist(db_session, mon_noon)[0] is True
    sun_noon = datetime(2026, 12, 20, 12, 0, tzinfo=IST)
    assert is_in_send_window_ist(db_session, sun_noon)[0] is False
    mon_night = datetime(2026, 12, 21, 20, 0, tzinfo=IST)
    assert is_in_send_window_ist(db_session, mon_night)[0] is False


def test_optout_enforcement_and_no_double_send(db_session):
    lead = Lead(place_id="s1", title="Clinic S", email="s@clinic.in", status="approved")
    db_session.add(lead)
    db_session.flush()
    db_session.add(
        GeneratedEmail(lead_id=lead.id, email_type="first", subject="Hi", body="Body", status="approved")
    )
    db_session.commit()

    sent = []
    ok, _msg = send_next_eligible_email(db_session, smtp_callable=lambda m: sent.append(m["To"]), enforce_gap=False)
    assert ok is True and len(sent) == 1
    assert lead.status == "mailed"

    # Cannot send a second first email
    ok2, reason = can_send_email_to_lead(db_session, lead, "first")
    assert ok2 is False and "already received" in reason

    # Opt-out blocks permanently (even by domain)
    lead2 = Lead(place_id="s2", title="Clinic S2", email="other@blockedclinic.in", status="approved")
    db_session.add(lead2)
    db_session.flush()
    add_permanent_opt_out(db_session, "admin@blockedclinic.in", reason="STOP")
    db_session.commit()
    ok3, reason3 = can_send_email_to_lead(db_session, lead2, "first")
    assert ok3 is False and "opt-out" in reason3.lower()


def test_status_transition_guards():
    lead = Lead(place_id="t1", title="T", status="new")
    transition_lead_status(lead, "email_found")
    transition_lead_status(lead, "unsubscribed")
    with pytest.raises(ValueError):
        transition_lead_status(lead, "new", allow_manual=True)
