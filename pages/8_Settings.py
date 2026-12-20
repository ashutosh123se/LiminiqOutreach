"""Page 8: Settings — Encrypted Connections, Test buttons, Catalogue, Limits, and Modes."""

from __future__ import annotations

import json

import streamlit as st

from liminiq.audit import write_audit
from liminiq.auth import require_login
from liminiq.database import get_db, init_db
from liminiq.models import ServiceItem
from liminiq.services.connection_tests import (
    test_apify_connection,
    test_imap_connection,
    test_openai_connection,
    test_smtp_connection,
)
from liminiq.settings_store import (
    get_masked_secret,
    get_setting,
    get_setting_bool,
    get_setting_float,
    get_setting_int,
    get_setting_list,
    set_setting,
)
from liminiq.ui import render_sidebar_footer

st.set_page_config(page_title="Settings | Liminiq Lead Engine", layout="wide")
init_db()
username = require_login()
render_sidebar_footer()

st.title("Settings")

tab_conn, tab_modes, tab_cats, tab_cat = st.tabs(
    ["Connections", "Modes & Limits", "Categories & Cities", "Service Catalogue"]
)

with tab_conn:
    st.caption("Secrets are encrypted with Fernet in SQLite. Only the last 4 characters are shown. Leave a field blank to keep the existing value.")
    with get_db() as db:
        m_apify = get_masked_secret(db, "APIFY_TOKEN")
        m_openai = get_masked_secret(db, "OPENAI_API_KEY")
        m_ps = get_masked_secret(db, "PAGESPEED_API_KEY")
        m_mail_pw = get_masked_secret(db, "MAIL_APP_PASSWORD")
        cur_model = get_setting(db, "OPENAI_MODEL", "")
        cur_mail = get_setting(db, "MAIL_ADDRESS", "")
        cur_smtp_h = get_setting(db, "SMTP_HOST", "smtp.gmail.com")
        cur_smtp_p = get_setting_int(db, "SMTP_PORT", 465)
        cur_imap_h = get_setting(db, "IMAP_HOST", "imap.gmail.com")
        cur_imap_p = get_setting_int(db, "IMAP_PORT", 993)

    with st.form("connections_form"):
        apify_in = st.text_input(f"Apify Token (current: {m_apify})", type="password")
        openai_in = st.text_input(f"OpenAI API Key (current: {m_openai})", type="password")
        model_in = st.text_input("OpenAI Model ID (exact ID, never hardcoded)", value=cur_model)
        ps_in = st.text_input(f"PageSpeed API Key (optional, current: {m_ps})", type="password")
        mail_in = st.text_input("Mail Address", value=cur_mail)
        mail_pw_in = st.text_input(f"Gmail App Password (current: {m_mail_pw})", type="password")
        c1, c2 = st.columns(2)
        smtp_h = c1.text_input("SMTP Host", value=cur_smtp_h)
        smtp_p = c1.number_input("SMTP Port", value=cur_smtp_p, min_value=1, max_value=65535)
        imap_h = c2.text_input("IMAP Host", value=cur_imap_h)
        imap_p = c2.number_input("IMAP Port", value=cur_imap_p, min_value=1, max_value=65535)
        save_conn = st.form_submit_button("Save Connections (Encrypted)", type="primary")

    if save_conn:
        with get_db() as db:
            if apify_in.strip():
                set_setting(db, "APIFY_TOKEN", apify_in.strip())
            if openai_in.strip():
                set_setting(db, "OPENAI_API_KEY", openai_in.strip())
            if ps_in.strip():
                set_setting(db, "PAGESPEED_API_KEY", ps_in.strip())
            if mail_pw_in.strip():
                set_setting(db, "MAIL_APP_PASSWORD", mail_pw_in.replace(" ", "").strip())
            set_setting(db, "OPENAI_MODEL", model_in.strip())
            set_setting(db, "MAIL_ADDRESS", mail_in.strip())
            set_setting(db, "SMTP_HOST", smtp_h.strip())
            set_setting(db, "SMTP_PORT", int(smtp_p))
            set_setting(db, "IMAP_HOST", imap_h.strip())
            set_setting(db, "IMAP_PORT", int(imap_p))
            write_audit(db, "settings_connections_updated", "Updated encrypted connection settings.", actor=username)
        st.success("Connections saved.")

    st.subheader("Test Connections")
    t1, t2, t3, t4 = st.columns(4)
    if t1.button("Test Apify", use_container_width=True):
        with get_db() as db:
            ok, msg = test_apify_connection(db)
        (st.success if ok else st.error)(msg)
    if t2.button("Test OpenAI", use_container_width=True):
        with get_db() as db:
            ok, msg = test_openai_connection(db)
        (st.success if ok else st.error)(msg)
    if t3.button("Test Gmail SMTP", use_container_width=True):
        with get_db() as db:
            ok, msg = test_smtp_connection(db)
        (st.success if ok else st.error)(msg)
    if t4.button("Test Gmail IMAP", use_container_width=True):
        with get_db() as db:
            ok, msg = test_imap_connection(db)
        (st.success if ok else st.error)(msg)

with tab_modes:
    with get_db() as db:
        cur_mode = get_setting(db, "MODE", "approval")
        cur_dry = get_setting_bool(db, "DRY_RUN", True)
        cur_mock = get_setting_bool(db, "MOCK_MODE", True)
        cur_lang = get_setting(db, "EMAIL_LANGUAGE", "English")
        cur_daily = get_setting_int(db, "DAILY_MAIL_LIMIT", 30)
        cur_batch = get_setting_int(db, "PLACES_PER_BATCH", 30)
        cur_max_places = get_setting_int(db, "MAX_PLACES_PER_DAY", 120)
        cur_run_cap = get_setting_float(db, "MAX_APIFY_COST_PER_RUN_USD", 0.50)
        cur_month_cap = get_setting_float(db, "MONTHLY_APIFY_BUDGET_USD", 12.00)
        cur_start = get_setting_int(db, "SEND_START_HOUR_IST", 10)
        cur_end = get_setting_int(db, "SEND_END_HOUR_IST", 17)
        cur_min_g = get_setting_int(db, "MIN_GAP_SECONDS", 90)
        cur_max_g = get_setting_int(db, "MAX_GAP_SECONDS", 240)
        cur_sender = get_setting(db, "SENDER_NAME", "")
        cur_contact = get_setting(db, "BUSINESS_CONTACT_LINE", "")

    with st.form("modes_limits_form"):
        c1, c2 = st.columns(2)
        mode_sel = c1.selectbox("Sending Mode", ["approval", "auto", "dry_run"], index=["approval", "auto", "dry_run"].index(cur_mode if cur_mode in {"approval", "auto", "dry_run"} else "approval"))
        lang_sel = c2.selectbox("Email Language", ["English", "Hinglish"], index=0 if cur_lang.lower() == "english" else 1)
        mock_chk = st.checkbox("MOCK_MODE (Zero-cost sample Apify, OpenAI, SMTP, IMAP)", value=cur_mock)
        dry_chk = st.checkbox("DRY_RUN (Preview emails, send nothing real)", value=cur_dry)

        l1, l2, l3 = st.columns(3)
        daily_in = l1.number_input("DAILY_MAIL_LIMIT", min_value=1, max_value=100, value=cur_daily)
        batch_in = l2.number_input("PLACES_PER_BATCH", min_value=5, max_value=100, value=cur_batch)
        max_p_in = l3.number_input("MAX_PLACES_PER_DAY", min_value=10, max_value=300, value=cur_max_places)

        b1, b2 = st.columns(2)
        run_cap_in = b1.number_input("MAX_APIFY_COST_PER_RUN_USD", min_value=0.05, max_value=10.0, value=float(cur_run_cap), step=0.05)
        month_cap_in = b2.number_input("MONTHLY_APIFY_BUDGET_USD", min_value=0.50, max_value=100.0, value=float(cur_month_cap), step=0.50)

        w1, w2, w3, w4 = st.columns(4)
        start_in = w1.number_input("Start Hour IST", min_value=0, max_value=23, value=cur_start)
        end_in = w2.number_input("End Hour IST", min_value=1, max_value=24, value=cur_end)
        min_g_in = w3.number_input("Min Gap (sec)", min_value=10, max_value=900, value=cur_min_g)
        max_g_in = w4.number_input("Max Gap (sec)", min_value=10, max_value=1800, value=cur_max_g)

        sender_in = st.text_input("Sender Name", value=cur_sender)
        contact_in = st.text_input("Business Contact Line", value=cur_contact, placeholder="NAME | LIMINIQ | liminiq.com | +91 9431471654 | Paschim Vihar, Delhi")
        if st.form_submit_button("Save Modes & Limits", type="primary"):
            with get_db() as db:
                set_setting(db, "MODE", mode_sel)
                set_setting(db, "EMAIL_LANGUAGE", lang_sel)
                set_setting(db, "MOCK_MODE", "true" if mock_chk else "false")
                set_setting(db, "DRY_RUN", "true" if dry_chk else "false")
                set_setting(db, "DAILY_MAIL_LIMIT", int(daily_in))
                set_setting(db, "PLACES_PER_BATCH", int(batch_in))
                set_setting(db, "MAX_PLACES_PER_DAY", int(max_p_in))
                set_setting(db, "MAX_APIFY_COST_PER_RUN_USD", float(run_cap_in))
                set_setting(db, "MONTHLY_APIFY_BUDGET_USD", float(month_cap_in))
                set_setting(db, "SEND_START_HOUR_IST", int(start_in))
                set_setting(db, "SEND_END_HOUR_IST", int(end_in))
                set_setting(db, "MIN_GAP_SECONDS", int(min_g_in))
                set_setting(db, "MAX_GAP_SECONDS", max(int(min_g_in), int(max_g_in)))
                set_setting(db, "SENDER_NAME", sender_in.strip())
                set_setting(db, "BUSINESS_CONTACT_LINE", contact_in.strip())
                write_audit(db, "settings_limits_updated", f"mode={mode_sel}, mock={mock_chk}, dry={dry_chk}", actor=username)
            st.success("Modes and safety limits saved.")

with tab_cats:
    with get_db() as db:
        cats = get_setting_list(db, "CATEGORIES_LIST", [get_setting(db, "DEFAULT_CATEGORY", "dentist")])
        cities = get_setting_list(db, "CITIES_LIST", [get_setting(db, "DEFAULT_CITY", "New Delhi, Delhi, India")])
    with st.form("cats_cities_form"):
        cats_txt = st.text_area("Categories (one per line)", value="\n".join(cats), height=140)
        cities_txt = st.text_area("Cities / Locations (one per line)", value="\n".join(cities), height=140)
        if st.form_submit_button("Save Rotation Lists", type="primary"):
            c_list = [x.strip() for x in cats_txt.splitlines() if x.strip()]
            l_list = [x.strip() for x in cities_txt.splitlines() if x.strip()]
            with get_db() as db:
                set_setting(db, "CATEGORIES_LIST", json.dumps(c_list))
                set_setting(db, "CITIES_LIST", json.dumps(l_list))
                write_audit(db, "rotation_lists_updated", f"{len(c_list)} categories, {len(l_list)} cities.", actor=username)
            st.success("Rotation lists saved.")

with tab_cat:
    with get_db() as db:
        services = db.query(ServiceItem).order_by(ServiceItem.code.asc()).all()
        s_data = [{"id": s.id, "code": s.code, "name": s.name, "desc": s.description} for s in services]
    for s in s_data:
        with st.form(f"svc_{s['code']}"):
            st.markdown(f"**Offer {s['code']}**")
            nm = st.text_input("Service Name", value=s["name"], key=f"sn_{s['code']}")
            ds = st.text_area("Description (AI may only mention facts here)", value=s["desc"], key=f"sd_{s['code']}")
            if st.form_submit_button("Save Service"):
                with get_db() as db:
                    item = db.query(ServiceItem).filter(ServiceItem.id == s["id"]).first()
                    if item:
                        item.name = nm.strip()
                        item.description = ds.strip()
                        write_audit(db, "service_updated", f"Updated offer #{s['code']} ({nm}).", actor=username)
                st.success(f"Offer {s['code']} updated.")
