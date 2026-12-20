"""Page 2: Find Leads — Apify crawler with cost estimate confirmation & pipeline buttons."""

from __future__ import annotations

import streamlit as st

from liminiq.auth import require_login
from liminiq.database import get_db, init_db
from liminiq.models import ApifyRun
from liminiq.services.ai_writer import run_ai_writer_batch
from liminiq.services.apify_finder import (
    check_apify_budget,
    estimate_apify_cost_usd,
    run_apify_lead_search,
)
from liminiq.services.email_finder import run_email_finder_and_site_check
from liminiq.settings_store import get_setting, get_setting_bool, get_setting_list
from liminiq.ui import render_sidebar_footer

st.set_page_config(page_title="Find Leads | Liminiq Lead Engine", layout="wide")
init_db()
username = require_login()
render_sidebar_footer()

st.title("Find Leads (Apify Google Maps)")

with get_db() as db:
    default_cats = get_setting_list(db, "CATEGORIES_LIST", [get_setting(db, "DEFAULT_CATEGORY", "dentist")])
    default_cities = get_setting_list(db, "CITIES_LIST", [get_setting(db, "DEFAULT_CITY", "New Delhi, Delhi, India")])
    is_mock = get_setting_bool(db, "MOCK_MODE", True)

st.caption(
    "All paid Apify add-ons (reviews, images, contact enrichment, competitor analysis) are strictly OFF. "
    + ("**MOCK MODE is ON** — zero real Apify spend." if is_mock else "**LIVE APIFY MODE** — budget caps enforced.")
)

col1, col2, col3 = st.columns([2, 2, 1])
selected_cats = col1.multiselect(
    "Categories (type anything & press Enter)",
    options=default_cats,
    default=default_cats[:1],
    accept_new_options=True,
)
custom_cat = col1.text_input("Or add a custom category", placeholder="e.g. motivational speakers, dermatologist")
selected_city = col2.selectbox(
    "City / Location (type anything & press Enter)",
    options=default_cities,
    accept_new_options=True,
)
max_places = col3.number_input("Places per batch", min_value=1, max_value=150, value=30, step=10)

cats_to_run = list(selected_cats)
for part in custom_cat.split(","):
    cleaned = part.strip()
    if cleaned and cleaned not in cats_to_run:
        cats_to_run.append(cleaned)

est_cost = 0.0 if is_mock else estimate_apify_cost_usd(int(max_places))
with get_db() as db:
    budget_ok, budget_reason, _ = check_apify_budget(db, int(max_places))

if is_mock:
    st.info("Estimated cost: **$0.00** (MOCK MODE is enabled).")
else:
    st.warning(f"Estimated Apify cost for {int(max_places)} places: **${est_cost:.2f}** (~$4 per 1,000 places).")
    if not budget_ok:
        st.error(budget_reason)

confirm = st.checkbox("I confirm this estimated cost and want to run the search.")
if st.button("Run Lead Finder", type="primary", disabled=(not confirm or (not is_mock and not budget_ok))):
    with st.spinner("Finding leads..."):
        with get_db() as db:
            run_rec = run_apify_lead_search(
                db,
                categories=cats_to_run or ["dentist"],
                location_query=selected_city,
                max_places=int(max_places),
                actor=username,
            )
            status = run_rec.status
            found = run_rec.places_found
            added = run_rec.new_leads_added
            err = run_rec.error_message
    if status == "completed":
        st.success(f"Completed: {found} places found, {added} new unique leads added.")
    else:
        st.error(f"Run {status}: {err}")

st.divider()
st.subheader("Next Pipeline Steps")
p1, p2 = st.columns(2)
if p1.button("Run Email Finder & Site Checker", use_container_width=True):
    with st.spinner("Checking websites and extracting public emails..."):
        with get_db() as db:
            stats = run_email_finder_and_site_check(db, limit=50, actor=username)
    st.success(f"Checked {stats['checked']} leads: {stats['found']} emails found, {stats['no_email']} no email, {stats['failed']} failed.")

if p2.button("Generate AI Emails & WhatsApp Drafts", use_container_width=True):
    with st.spinner("Drafting personalised emails..."):
        with get_db() as db:
            created = run_ai_writer_batch(db, limit=30, actor=username)
    st.success(f"Generated {created} new email drafts in Approval Queue.")

st.divider()
st.subheader("Run History")
with get_db() as db:
    runs = db.query(ApifyRun).order_by(ApifyRun.started_at.desc()).limit(25).all()
    rows = [
        {
            "ID": r.id,
            "Location": r.location_query,
            "Places": r.places_found,
            "New Added": r.new_leads_added,
            "Est. USD": f"${r.estimated_cost_usd:.3f}",
            "Actual USD": f"${r.actual_cost_usd:.3f}",
            "Status": r.status,
            "Mock": "Yes" if r.is_mock else "No",
            "Error": r.error_message or "",
        }
        for r in runs
    ]
if rows:
    st.dataframe(rows, use_container_width=True, hide_index=True)
else:
    st.info("No Apify runs recorded yet.")
