"""Daily quota and warm-up math for batch lead discovery."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from liminiq.models import GeneratedEmail, Lead, SendRecord
from liminiq.services.apify_finder import (
    estimate_apify_cost_usd,
    get_monthly_apify_spend_usd,
    get_today_apify_spend_usd,
)
from liminiq.settings_store import get_setting_int
from liminiq.utils import now_ist


def get_warmup_daily_cap(db: Session) -> tuple[int, int]:
    """Return (allowed_daily_cap, week_number_since_first_real_send).

    Warm-up ramp:
    - Week 1: max 15/day
    - Week 2: max 25/day
    - Week 3+: max 30/day
    Never exceeds configured DAILY_MAIL_LIMIT.
    """
    hard_cap = max(1, get_setting_int(db, "DAILY_MAIL_LIMIT", 30))
    first_send = (
        db.query(SendRecord)
        .filter(
            SendRecord.is_mock.is_(False),
            SendRecord.is_dry_run.is_(False),
            SendRecord.status == "sent",
        )
        .order_by(SendRecord.sent_at.asc())
        .first()
    )
    if not first_send:
        return min(hard_cap, 15), 1

    sent_at = first_send.sent_at
    if sent_at.tzinfo is None:
        sent_at = sent_at.replace(tzinfo=timezone.utc)
    days_elapsed = max(0, (datetime.now(timezone.utc) - sent_at).days)
    week_num = (days_elapsed // 7) + 1
    if week_num == 1:
        ramp = 15
    elif week_num == 2:
        ramp = 25
    else:
        ramp = 30
    return min(hard_cap, ramp), week_num


def count_sent_today(db: Session) -> int:
    start_ist = now_ist().replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        db.query(SendRecord)
        .filter(
            SendRecord.status == "sent",
            SendRecord.is_dry_run.is_(False),
            SendRecord.sent_at >= start_ist,
        )
        .count()
    )


def compute_daily_plan(db: Session) -> dict[str, Any]:
    """Compute today's Daily Plan box numbers for the Home page and scheduler."""
    allowed_cap, week_num = get_warmup_daily_cap(db)
    sent_today = count_sent_today(db)
    emails_queued = (
        db.query(GeneratedEmail)
        .filter(GeneratedEmail.status.in_(["approved", "draft"]))
        .count()
    )
    emails_needed = max(0, allowed_cap - sent_today - emails_queued)

    max_places_day = get_setting_int(db, "MAX_PLACES_PER_DAY", 120)
    # ~33% email find rate -> roughly 3x places needed
    est_places_needed = min(max_places_day, emails_needed * 3) if emails_needed > 0 else 0
    batch_size = get_setting_int(db, "PLACES_PER_BATCH", 30)

    return {
        "warmup_week": week_num,
        "allowed_daily_cap": allowed_cap,
        "sent_today": sent_today,
        "remaining_today": max(0, allowed_cap - sent_today),
        "emails_queued": emails_queued,
        "emails_needed": emails_needed,
        "places_to_find_today": est_places_needed,
        "batch_size": batch_size,
        "max_places_per_day": max_places_day,
        "est_apify_cost_today_usd": estimate_apify_cost_usd(est_places_needed),
        "actual_apify_cost_today_usd": get_today_apify_spend_usd(db),
        "actual_apify_cost_month_usd": get_monthly_apify_spend_usd(db),
        "leads_with_email": db.query(Lead).filter(Lead.email.isnot(None), Lead.email != "").count(),
    }
