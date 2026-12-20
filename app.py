"""Liminiq Lead Engine — Streamlit Dashboard Entrypoint."""

from __future__ import annotations

import streamlit as st

from liminiq.auth import require_login
from liminiq.config import ensure_app_secret_key
from liminiq.database import get_db, init_db
from liminiq.logging_setup import setup_logging
from liminiq.services.daily_plan import compute_daily_plan
from liminiq.settings_store import get_setting
from liminiq.ui import render_sidebar_footer

st.set_page_config(
    page_title="Liminiq Lead Engine",
    page_icon="L",
    layout="wide",
)

ensure_app_secret_key()
setup_logging()
init_db()

username = require_login()
render_sidebar_footer()

st.title("Liminiq Lead Engine")
st.caption(f"Welcome back, {username}. Choose a page from the sidebar to manage leads, drafts, and automation.")

with get_db() as db:
    plan = compute_daily_plan(db)
    mode = get_setting(db, "MODE", "approval")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Sent Today / Cap", f"{plan['sent_today']} / {plan['allowed_daily_cap']}")
c2.metric("Emails Queued", plan["emails_queued"])
c3.metric("Emails Still Needed", plan["emails_needed"])
c4.metric("Current Mode", mode.upper())

st.info(
    "Start with **1 Home** for your Daily Plan and spend metrics, **2 Find Leads** to run Apify (mock mode is ON by default), "
    "and **8 Settings** to add API keys privately and run connection tests."
)
