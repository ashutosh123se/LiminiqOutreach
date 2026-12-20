"""End-to-end mock-mode self-test verifying the entire Liminiq Lead Engine pipeline."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

tmp_dir = Path(tempfile.mkdtemp(prefix="liminiq_selftest_"))
os.environ["DATABASE_URL"] = f"sqlite:///{tmp_dir / 'selftest.db'}"
os.environ["MOCK_MODE"] = "true"
os.environ["DRY_RUN"] = "false"
os.environ["MODE"] = "approval"
os.environ["ADMIN_INITIAL_PASSWORD"] = "SelfTestStrongPass#2026"

from liminiq.config import ensure_app_secret_key
from liminiq.database import backup_sqlite_db, get_db, init_db
from liminiq.models import GeneratedEmail, Lead, Reply, transition_lead_status
from liminiq.services.ai_writer import run_ai_writer_batch
from liminiq.services.apify_finder import run_apify_lead_search
from liminiq.services.daily_plan import compute_daily_plan
from liminiq.services.email_finder import run_email_finder_and_site_check
from liminiq.services.inbox import check_inbox_replies
from liminiq.services.sender import send_next_eligible_email
from liminiq.services.whatsapp import build_whatsapp_link


def main() -> None:
    ensure_app_secret_key()
    init_db()
    with get_db() as db:
        run_rec = run_apify_lead_search(db, ["dentist"], "New Delhi, Delhi, India", max_places=10)
        assert run_rec.status == "completed" and run_rec.new_leads_added == 5, (
            f"Find failed: status={run_rec.status}, found={run_rec.places_found}, added={run_rec.new_leads_added}, err={run_rec.error_message}"
        )

        stats = run_email_finder_and_site_check(db, limit=10)
        assert stats["found"] == 3 and stats["no_email"] == 1, f"Unexpected email stats: {stats}"
        assert db.query(Lead).filter(Lead.status == "no_email").count() == 2

        drafted = run_ai_writer_batch(db, limit=10)
        assert drafted == 3, f"Expected 3 drafted emails, got {drafted}"

        for d in db.query(GeneratedEmail).filter(GeneratedEmail.status == "draft").all():
            d.status = "approved"
            lead = db.query(Lead).filter(Lead.id == d.lead_id).first()
            if lead and lead.status == "email_ready":
                transition_lead_status(lead, "approved")
        db.flush()

        ok, msg = send_next_eligible_email(db, enforce_gap=False)
        assert ok, f"Mock send failed: {msg}"

        replies = check_inbox_replies(db)
        assert replies >= 1, "Expected mock reply to be matched"

        wa = build_whatsapp_link("09811011221", "Hello clinic")
        assert wa.startswith("https://wa.me/919811011221?text="), f"Bad WA link: {wa}"

        plan = compute_daily_plan(db)
        assert plan["sent_today"] == 1
        assert db.query(Reply).count() >= 1

    bkp = backup_sqlite_db()
    print(f"SELFTEST PASSED: leads=5, emails_found=3, drafted=3, sent=1, replies={replies}, backup={bool(bkp)}")


if __name__ == "__main__":
    main()
