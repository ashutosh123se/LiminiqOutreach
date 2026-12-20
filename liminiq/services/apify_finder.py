"""Apify Google Maps lead finder (`compass/crawler-google-places`) with hard budget caps."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import json
import logging
from typing import Any

from apify_client import ApifyClient
from sqlalchemy import func
from sqlalchemy.orm import Session
from tenacity import retry, stop_after_attempt, wait_exponential

from liminiq.audit import write_audit
from liminiq.mocks import mock_apify_fetch
from liminiq.models import ApifyRun, Lead, utcnow
from liminiq.settings_store import (
    get_setting,
    get_setting_bool,
    get_setting_float,
)
from liminiq.utils import (
    extract_registered_domain,
    normalize_phone_in,
    normalize_website_url,
    now_ist,
)

logger = logging.getLogger("liminiq.apify")

COST_PER_1000_PLACES_USD = 4.0


def estimate_apify_cost_usd(num_places: int) -> float:
    """Estimate Apify cost at ~$4 per 1,000 places."""
    return round((max(0, int(num_places)) / 1000.0) * COST_PER_1000_PLACES_USD, 4)


def get_monthly_apify_spend_usd(db: Session) -> float:
    """Sum non-mock Apify spend for the current calendar month (IST)."""
    now = now_ist()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = (
        db.query(func.coalesce(func.sum(ApifyRun.actual_cost_usd), 0.0))
        .filter(
            ApifyRun.is_mock.is_(False),
            ApifyRun.status == "completed",
            ApifyRun.started_at >= month_start,
        )
        .scalar()
    )
    return round(float(total or 0.0), 4)


def get_today_apify_spend_usd(db: Session) -> float:
    now = now_ist()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    total = (
        db.query(func.coalesce(func.sum(ApifyRun.actual_cost_usd), 0.0))
        .filter(
            ApifyRun.is_mock.is_(False),
            ApifyRun.status == "completed",
            ApifyRun.started_at >= day_start,
        )
        .scalar()
    )
    return round(float(total or 0.0), 4)


def check_apify_budget(db: Session, max_places: int) -> tuple[bool, str, float]:
    """Check per-run and monthly budget caps before running Apify."""
    est = estimate_apify_cost_usd(max_places)
    per_run_cap = get_setting_float(db, "MAX_APIFY_COST_PER_RUN_USD", 0.50)
    monthly_cap = get_setting_float(db, "MONTHLY_APIFY_BUDGET_USD", 12.00)
    spent_month = get_monthly_apify_spend_usd(db)

    if est > per_run_cap:
        return (
            False,
            f"Estimated cost (${est:.2f}) exceeds per-run cap (${per_run_cap:.2f}). Reduce places count.",
            est,
        )
    if (spent_month + est) > monthly_cap:
        return (
            False,
            f"Estimated cost (${est:.2f}) + this month's spend (${spent_month:.2f}) "
            f"would exceed monthly budget (${monthly_cap:.2f}).",
            est,
        )
    return True, "ok", est


@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=4), reraise=True)
def _call_apify_actor(token: str, run_input: dict[str, Any], max_charge_usd: float) -> list[dict[str, Any]]:
    client = ApifyClient(token)
    run = client.actor("compass/crawler-google-places").call(
        run_input=run_input,
        max_total_charge_usd=Decimal(str(max_charge_usd)),
        run_timeout=timedelta(seconds=180),
    )
    if not run:
        raise RuntimeError("Apify run did not return a run object.")
    if isinstance(run, dict):
        dataset_id = run.get("defaultDatasetId") or run.get("default_dataset_id")
    else:
        dataset_id = getattr(run, "default_dataset_id", None) or getattr(run, "defaultDatasetId", None)
    if not dataset_id:
        raise RuntimeError("Apify run completed without a defaultDatasetId.")
    items = list(client.dataset(dataset_id).iterate_items())
    return items


def run_apify_lead_search(
    db: Session,
    categories: list[str],
    location_query: str,
    max_places: int = 30,
    *,
    actor: str = "admin",
    items_override: list[dict[str, Any]] | None = None,
) -> ApifyRun:
    """Run Apify (or mock mode) with strict budget enforcement and deduplication."""
    clean_cats = [c.strip() for c in categories if c.strip()] or ["dentist"]
    clean_loc = (location_query or "New Delhi, Delhi, India").strip()
    places_cap = max(1, int(max_places))
    is_mock = get_setting_bool(db, "MOCK_MODE", True)

    allowed, reason, est_cost = check_apify_budget(db, places_cap)
    if not is_mock and not allowed:
        blocked = ApifyRun(
            categories_json=json.dumps(clean_cats),
            location_query=clean_loc,
            max_places=places_cap,
            estimated_cost_usd=est_cost,
            actual_cost_usd=0.0,
            status="blocked",
            error_message=reason,
            is_mock=False,
            finished_at=utcnow(),
        )
        db.add(blocked)
        write_audit(db, "apify_blocked", reason, actor=actor)
        return blocked

    run_record = ApifyRun(
        categories_json=json.dumps(clean_cats),
        location_query=clean_loc,
        max_places=places_cap,
        estimated_cost_usd=0.0 if is_mock else est_cost,
        status="running",
        is_mock=is_mock,
    )
    db.add(run_record)
    db.flush()

    try:
        if items_override is not None:
            raw_items = items_override
        elif is_mock:
            raw_items = mock_apify_fetch(clean_cats, clean_loc, places_cap)
        else:
            token = get_setting(db, "APIFY_TOKEN", "")
            if not token:
                raise RuntimeError("APIFY_TOKEN is not configured in Settings or .env.")
            # All paid add-ons kept strictly OFF to stay inside budget.
            run_input = {
                "searchStringsArray": clean_cats,
                "locationQuery": clean_loc,
                "maxCrawledPlacesPerSearch": places_cap,
                "language": "en",
                "includeWebResults": False,
                "scrapeReviewerName": False,
                "scrapeReviewsPersonalData": False,
                "maxReviews": 0,
                "maxImages": 0,
                "scrapeContacts": False,
                "scrapeDirectories": False,
                "maxQuestions": 0,
            }
            per_run_cap = get_setting_float(db, "MAX_APIFY_COST_PER_RUN_USD", 0.50)
            raw_items = _call_apify_actor(token, run_input, max_charge_usd=per_run_cap)

        added = _save_and_dedupe_places(db, raw_items, clean_cats[0], clean_loc)
        run_record.places_found = len(raw_items)
        run_record.new_leads_added = added
        run_record.actual_cost_usd = 0.0 if is_mock else estimate_apify_cost_usd(len(raw_items))
        run_record.status = "completed"
        run_record.finished_at = utcnow()
        write_audit(
            db,
            "apify_run_completed",
            f"{'[MOCK] ' if is_mock else ''}Found {len(raw_items)} places, added {added} new leads ({clean_cats} in {clean_loc}).",
            actor=actor,
        )
    except Exception as exc:
        run_record.status = "failed"
        run_record.error_message = str(exc)[:500]
        run_record.finished_at = utcnow()
        write_audit(db, "apify_run_failed", f"Apify error: {exc}", actor=actor)
        logger.warning("Apify run failed: %s", exc)

    return run_record


def _save_and_dedupe_places(
    db: Session,
    raw_items: list[dict[str, Any]],
    fallback_category: str,
    fallback_location: str,
) -> int:
    existing_place_ids = {
        r[0] for r in db.query(Lead.place_id).all() if r[0]
    }
    existing_phones = {
        r[0] for r in db.query(Lead.phone).filter(Lead.phone.isnot(None), Lead.phone != "").all()
    }
    existing_domains = {
        r[0] for r in db.query(Lead.website_domain).filter(Lead.website_domain.isnot(None), Lead.website_domain != "").all()
    }

    fallback_city = fallback_location.split(",")[0].strip()
    added = 0
    for item in raw_items:
        place_id = str(item.get("placeId") or "").strip()
        title = str(item.get("title") or "").strip()
        if not place_id or not title:
            continue
        if place_id in existing_place_ids:
            continue

        phone = normalize_phone_in(item.get("phone"))
        if phone and phone in existing_phones:
            continue

        website = normalize_website_url(item.get("website"))
        domain = extract_registered_domain(website)
        if domain and domain in existing_domains:
            continue

        cats = item.get("categories")
        cat_name = str(
            item.get("categoryName")
            or (cats[0] if isinstance(cats, list) and cats else fallback_category)
        ).strip()

        lead = Lead(
            place_id=place_id,
            title=title,
            category=cat_name,
            street=str(item.get("street") or "").strip() or None,
            city=str(item.get("city") or fallback_city).strip() or None,
            state=str(item.get("state") or "").strip() or None,
            country_code=str(item.get("countryCode") or "IN").strip() or "IN",
            phone=phone or None,
            website=website or None,
            website_domain=domain or None,
            maps_url=str(item.get("url") or "").strip() or None,
            rating=float(item["totalScore"]) if item.get("totalScore") is not None else None,
            reviews_count=int(item["reviewsCount"]) if item.get("reviewsCount") is not None else None,
            status="new" if website else "no_email",
        )
        db.add(lead)
        existing_place_ids.add(place_id)
        if phone:
            existing_phones.add(phone)
        if domain:
            existing_domains.add(domain)
        added += 1

    db.flush()
    return added
