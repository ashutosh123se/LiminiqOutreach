"""Tests for Apify budget enforcement, deduplication, and Daily Plan calculations."""

from __future__ import annotations

from liminiq.services.apify_finder import check_apify_budget, estimate_apify_cost_usd, run_apify_lead_search
from liminiq.services.daily_plan import compute_daily_plan
from liminiq.settings_store import set_setting


def test_apify_budget_caps_and_dedupe(db_session):
    assert estimate_apify_cost_usd(30) == 0.12
    set_setting(db_session, "MOCK_MODE", "false")
    set_setting(db_session, "MAX_APIFY_COST_PER_RUN_USD", 0.50)
    db_session.commit()

    ok, reason, _est = check_apify_budget(db_session, 200)  # $0.80 > $0.50
    assert ok is False and "per-run cap" in reason

    # Dedupe by placeId, phone, and website domain
    items = [
        {"placeId": "p1", "title": "A", "phone": "9811011111", "website": "https://a.in"},
        {"placeId": "p1", "title": "A dup", "phone": "9811022222", "website": "https://b.in"},
        {"placeId": "p2", "title": "Phone dup", "phone": "+91 98110 11111", "website": "https://c.in"},
        {"placeId": "p3", "title": "Domain dup", "phone": "9811033333", "website": "https://www.a.in/contact"},
        {"placeId": "p4", "title": "Unique", "phone": "9811044444", "website": "https://unique.in"},
    ]
    run_rec = run_apify_lead_search(db_session, ["dentist"], "New Delhi, Delhi, India", max_places=30, items_override=items)
    assert run_rec.status == "completed"
    assert run_rec.new_leads_added == 2

    plan = compute_daily_plan(db_session)
    assert plan["allowed_daily_cap"] == 15  # Week 1 warm-up
    assert plan["emails_needed"] == 15
