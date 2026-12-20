"""Shared Streamlit UI sidebar, badges, and logout helper."""

from __future__ import annotations

import streamlit as st

from liminiq.auth import logout_user
from liminiq.database import get_db
from liminiq.settings_store import get_setting_bool


def render_sidebar_footer() -> None:
    with get_db() as db:
        mock_mode = get_setting_bool(db, "MOCK_MODE", True)
        dry_run = get_setting_bool(db, "DRY_RUN", True)

    with st.sidebar:
        st.divider()
        st.caption(f"Signed in as **{st.session_state.get('auth_user', 'admin')}**")
        if mock_mode:
            st.warning("MOCK MODE is ON (zero cost, fake data)")
        elif dry_run:
            st.info("DRY-RUN is ON (no real emails sent)")
        if st.button("Logout", use_container_width=True):
            logout_user()
            st.rerun()
