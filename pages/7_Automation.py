"""Page 7: Automation — scheduler on/off switch, daily schedule, run history, and backups."""

from __future__ import annotations

import streamlit as st

from liminiq.audit import write_audit
from liminiq.auth import require_login
from liminiq.database import backup_sqlite_db, get_db, init_db
from liminiq.models import SchedulerRun
from liminiq.settings_store import get_setting_bool, set_setting
from liminiq.ui import render_sidebar_footer

st.set_page_config(page_title="Automation | Liminiq Lead Engine", layout="wide")
init_db()
username = require_login()
render_sidebar_footer()

st.title("Automation & Scheduler")

with get_db() as db:
    enabled = get_setting_bool(db, "SCHEDULER_ENABLED", False)

new_enabled = st.toggle("Enable Background Automation (checked by run_scheduler.py)", value=enabled)
if new_enabled != enabled:
    with get_db() as db:
        set_setting(db, "SCHEDULER_ENABLED", "true" if new_enabled else "false")
        write_audit(db, "scheduler_toggled", f"SCHEDULER_ENABLED set to {new_enabled}", actor=username)
    st.success(f"Automation {'enabled' if new_enabled else 'paused'}.")
    st.rerun()

st.markdown(
    """
### Daily Schedule (IST)
- **09:00 IST:** Rotate saved categories/cities, find leads in batches of `PLACES_PER_BATCH` (within budget caps), run email finder + site checker, write drafts into Approval Queue (or Auto queue).
- **Every 5 minutes (Mon–Sat, within send window):** Send 1 eligible email obeying warm-up ramp, daily cap, opt-outs, and random gaps.
- **Every 30 minutes:** Check Gmail IMAP read-only for replies, bounces, and English/Hinglish `STOP` opt-outs.
- **10:00 IST daily:** Schedule 4-day single follow-ups and create a daily SQLite backup (`backups/`, 14-day retention).

Double-click **`scheduler.bat`** (or configure Windows Task Scheduler) to keep `run_scheduler.py` running in the background.
"""
)

if st.button("Create SQLite Backup Now"):
    dest = backup_sqlite_db(keep_days=14)
    if dest:
        st.success(f"Backup saved to `{dest}`.")
    else:
        st.warning("Database file not found yet.")

st.divider()
st.subheader("Scheduler Run History")
with get_db() as db:
    runs = db.query(SchedulerRun).order_by(SchedulerRun.started_at.desc()).limit(50).all()
    rows = [
        {
            "Job": r.job_name,
            "Status": r.status,
            "Summary": r.summary or "",
            "Error": r.error_message or "",
            "Started": r.started_at.strftime("%Y-%m-%d %H:%M"),
        }
        for r in runs
    ]
if rows:
    st.dataframe(rows, use_container_width=True, hide_index=True)
else:
    st.info("No scheduler runs recorded yet.")
