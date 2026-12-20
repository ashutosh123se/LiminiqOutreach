"""Page 1: Home — KPIs, Daily Plan box, spend vs budget, and warnings."""

from __future__ import annotations

from sqlalchemy import func
import streamlit as st

from liminiq.auth import require_login
from liminiq.database import get_db, init_db
from liminiq.models import GeneratedEmail, Lead, OptOut, Reply
from liminiq.services.daily_plan import compute_daily_plan
from liminiq.settings_store import get_setting, get_setting_bool, get_setting_float
from liminiq.ui import render_sidebar_footer
from liminiq.utils import today_ist_str

st.set_page_config(page_title="Home | Liminiq Lead Engine", layout="wide")
init_db()
require_login()
render_sidebar_footer()

st.title("Home — Dashboard & Daily Plan")

with get_db() as db:
    plan = compute_daily_plan(db)
    total_leads = db.query(Lead).count()
    with_email = db.query(Lead).filter(Lead.email.isnot(None), Lead.email != "").count()
    without_email = total_leads - with_email
    replies_count = db.query(Reply).filter(Reply.classification == "reply").count()
    opt_outs_count = db.query(OptOut).count()
    openai_cost = float(
        db.query(func.coalesce(func.sum(GeneratedEmail.estimated_cost_usd), 0.0)).scalar() or 0.0
    )
    monthly_budget = get_setting_float(db, "MONTHLY_APIFY_BUDGET_USD", 12.00)
    mode = get_setting(db, "MODE", "approval")
    mock_mode = get_setting_bool(db, "MOCK_MODE", True)
    dry_run = get_setting_bool(db, "DRY_RUN", True)
    halted_date = get_setting(db, "SENDING_HALTED_DATE", "")

if halted_date == today_ist_str():
    st.error("Sending is halted for today due to a Gmail auth or rate-limit error. Check Audit Log and Settings.")
if plan["actual_apify_cost_month_usd"] >= monthly_budget:
    st.warning(
        f"Monthly Apify budget reached (${plan['actual_apify_cost_month_usd']:.2f} / ${monthly_budget:.2f}). "
        "New paid Apify runs are blocked; queued emails will keep sending."
    )

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("Leads Found", total_leads)
col2.metric("With Email", with_email)
col3.metric("Without Email (WA)", without_email)
col4.metric("Sent Today / Cap", f"{plan['sent_today']} / {plan['allowed_daily_cap']}")
col5.metric("Remaining Today", plan["remaining_today"])

col6, col7, col8, col9 = st.columns(4)
col6.metric("Replies", replies_count)
col7.metric("Opt-Outs", opt_outs_count)
col8.metric("Apify Spend (Month)", f"${plan['actual_apify_cost_month_usd']:.2f} / ${monthly_budget:.2f}")
col9.metric("Est. OpenAI Cost", f"${openai_cost:.4f}")

st.subheader("Daily Plan")
with st.container(border=True):
    d1, d2, d3, d4, d5 = st.columns(5)
    d1.metric("Warm-up Week", f"Week {plan['warmup_week']}")
    d2.metric("Emails Needed", plan["emails_needed"])
    d3.metric("Emails Queued", plan["emails_queued"])
    d4.metric("Places to Find Today", plan["places_to_find_today"])
    d5.metric("Est. Apify Cost Today", f"${plan['est_apify_cost_today_usd']:.2f}")
    st.caption(
        f"Batch size: **{plan['batch_size']}** places · Max places/day: **{plan['max_places_per_day']}** · "
        f"Mode: **{mode.upper()}** · Dry-run: **{'ON' if dry_run else 'OFF'}** · Mock: **{'ON' if mock_mode else 'OFF'}**"
    )
