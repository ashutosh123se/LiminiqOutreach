"""Page 9: Audit Log, Login Attempts, and Change Password."""

from __future__ import annotations

import streamlit as st

from liminiq.auth import change_user_password, require_login
from liminiq.database import get_db, init_db
from liminiq.models import AuditLog, LoginAttempt
from liminiq.ui import render_sidebar_footer

st.set_page_config(page_title="Audit & Password | Liminiq Lead Engine", layout="wide")
init_db()
username = require_login()
render_sidebar_footer()

st.title("Audit Log & Security")

tab_audit, tab_logins, tab_pw = st.tabs(["Audit Log", "Login Attempts", "Change Password"])

with tab_audit:
    with get_db() as db:
        entries = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(200).all()
        rows = [
            {
                "Time (UTC)": e.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                "Actor": e.actor,
                "Action": e.action,
                "Details": e.details or "",
            }
            for e in entries
        ]
    st.dataframe(rows, use_container_width=True, hide_index=True)

with tab_logins:
    with get_db() as db:
        attempts = db.query(LoginAttempt).order_by(LoginAttempt.attempted_at.desc()).limit(100).all()
        l_rows = [
            {
                "Time (UTC)": a.attempted_at.strftime("%Y-%m-%d %H:%M:%S"),
                "Username": a.username,
                "Success": "Yes" if a.success else "No",
                "Reason": a.reason or "",
            }
            for a in attempts
        ]
    st.dataframe(l_rows, use_container_width=True, hide_index=True)

with tab_pw:
    with st.form("change_pw_form"):
        cur = st.text_input("Current password", type="password")
        new_pw = st.text_input("New password (minimum 12 characters)", type="password")
        confirm = st.text_input("Confirm new password", type="password")
        if st.form_submit_button("Change Password", type="primary"):
            if new_pw != confirm:
                st.error("New password and confirmation do not match.")
            else:
                with get_db() as db:
                    ok, msg = change_user_password(db, username, cur, new_pw)
                (st.success if ok else st.error)(msg)
