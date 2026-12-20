"""Standalone APScheduler worker for Liminiq Lead Engine (Asia/Kolkata IST)."""

from __future__ import annotations

import logging
import time

from apscheduler.schedulers.blocking import BlockingScheduler

from liminiq.config import ensure_app_secret_key
from liminiq.database import backup_sqlite_db, get_db, init_db
from liminiq.logging_setup import setup_logging
from liminiq.models import SchedulerRun, utcnow
from liminiq.services.ai_writer import run_ai_writer_batch
from liminiq.services.apify_finder import check_apify_budget, run_apify_lead_search
from liminiq.services.daily_plan import compute_daily_plan
from liminiq.services.email_finder import run_email_finder_and_site_check
from liminiq.services.followup import schedule_due_followups
from liminiq.services.inbox import check_inbox_replies
from liminiq.services.sender import send_next_eligible_email
from liminiq.settings_store import (
    get_setting,
    get_setting_bool,
    get_setting_int,
    get_setting_list,
    set_setting,
)

logger = logging.getLogger("liminiq.scheduler")


def _record_run(job_name: str, fn) -> None:
    with get_db() as db:
        if not get_setting_bool(db, "SCHEDULER_ENABLED", False):
            return
        run_rec = SchedulerRun(job_name=job_name, status="running", started_at=utcnow())
        db.add(run_rec)
        db.flush()
        run_id = run_rec.id

    try:
        summary = fn()
        with get_db() as db:
            row = db.query(SchedulerRun).filter(SchedulerRun.id == run_id).first()
            if row:
                row.status = "completed"
                row.summary = str(summary)[:500]
                row.finished_at = utcnow()
    except Exception as exc:
        logger.exception("Scheduler job '%s' failed: %s", job_name, exc)
        with get_db() as db:
            row = db.query(SchedulerRun).filter(SchedulerRun.id == run_id).first()
            if row:
                row.status = "failed"
                row.error_message = str(exc)[:500]
                row.finished_at = utcnow()


def job_daily_pipeline() -> str:
    """09:00 IST: Rotate category/city, run Apify batches up to quota or budget, find emails, draft."""
    with get_db() as db:
        cats = get_setting_list(db, "CATEGORIES_LIST", [get_setting(db, "DEFAULT_CATEGORY", "dentist")])
        cities = get_setting_list(db, "CITIES_LIST", [get_setting(db, "DEFAULT_CITY", "New Delhi, Delhi, India")])
        rot_idx = get_setting_int(db, "ROTATION_INDEX", 0)
        batch_size = get_setting_int(db, "PLACES_PER_BATCH", 30)
        max_places_day = get_setting_int(db, "MAX_PLACES_PER_DAY", 120)
        is_mock = get_setting_bool(db, "MOCK_MODE", True)

        places_done = 0
        batches_run = 0
        while places_done < max_places_day:
            plan = compute_daily_plan(db)
            if plan["emails_needed"] <= 0:
                break
            cat = cats[rot_idx % len(cats)]
            city = cities[(rot_idx // len(cats)) % len(cities)]
            rot_idx += 1
            if not is_mock:
                ok, reason, _ = check_apify_budget(db, batch_size)
                if not ok:
                    logger.warning("Stopping daily batch discovery: %s", reason)
                    break
            run_apify_lead_search(db, [cat], city, max_places=batch_size, actor="scheduler")
            run_email_finder_and_site_check(db, limit=batch_size, actor="scheduler")
            run_ai_writer_batch(db, limit=batch_size, actor="scheduler")
            places_done += batch_size
            batches_run += 1
            if is_mock:
                break  # avoid looping identical mock fixtures

        set_setting(db, "ROTATION_INDEX", str(rot_idx))
    return f"Ran {batches_run} batch(es), ~{places_done} places processed."


def job_send_tick() -> str:
    with get_db() as db:
        _ok, msg = send_next_eligible_email(db, actor="scheduler")
    return msg


def job_check_inbox() -> str:
    with get_db() as db:
        count = check_inbox_replies(db)
    return f"Processed {count} reply/bounce/opt-out message(s)."


def job_followups_and_backup() -> str:
    with get_db() as db:
        created = schedule_due_followups(db, actor="scheduler")
    bkp = backup_sqlite_db(keep_days=14)
    return f"Scheduled {created} follow-up(s); backup={bkp.name if bkp else 'none'}."


def main() -> None:
    ensure_app_secret_key()
    setup_logging()
    init_db()
    scheduler = BlockingScheduler(timezone="Asia/Kolkata")
    scheduler.add_job(lambda: _record_run("daily_pipeline", job_daily_pipeline), "cron", hour=9, minute=0)
    scheduler.add_job(lambda: _record_run("followups_and_backup", job_followups_and_backup), "cron", hour=10, minute=0)
    scheduler.add_job(lambda: _record_run("send_tick", job_send_tick), "interval", minutes=5, max_instances=1, coalesce=True)
    scheduler.add_job(lambda: _record_run("check_inbox", job_check_inbox), "interval", minutes=30, max_instances=1, coalesce=True)
    logger.info("Liminiq Lead Engine scheduler started (Asia/Kolkata IST). Toggle ON in Automation page.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped cleanly.")


if __name__ == "__main__":
    main()
