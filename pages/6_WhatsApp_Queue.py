"""Page 6: Manual WhatsApp Queue — click-to-chat wa.me links only (no automated sending)."""

from __future__ import annotations

import streamlit as st

from liminiq.auth import require_login
from liminiq.database import get_db, init_db
from liminiq.models import Lead
from liminiq.services.whatsapp import build_whatsapp_link
from liminiq.ui import render_sidebar_footer

st.set_page_config(page_title="WhatsApp Queue | Liminiq Lead Engine", layout="wide")
init_db()
require_login()
render_sidebar_footer()

st.title("WhatsApp Queue (Manual Only)")
st.caption("No automated WhatsApp sending. Click a link to open WhatsApp Web/App with the message pre-filled, then click Mark as done.")

show_done = st.checkbox("Show completed items", value=False)

with get_db() as db:
    q = db.query(Lead).filter(Lead.phone.isnot(None), Lead.phone != "", Lead.status != "unsubscribed")
    if not show_done:
        q = q.filter(Lead.whatsapp_done.is_(False))
    # Prioritize no_email leads first
    leads = q.order_by((Lead.status == "no_email").desc(), Lead.updated_at.desc()).limit(100).all()
    rows = [
        {
            "id": l.id,
            "title": l.title,
            "city": l.city or "",
            "phone": l.phone or "",
            "status": l.status,
            "done": l.whatsapp_done,
            "msg": l.whatsapp_message or f"Hello {l.title} team, I came across your clinic in {l.city or 'Delhi'}. Would a short note on improving online patient enquiries be helpful?",
        }
        for l in leads
    ]

if not rows:
    st.info("No pending WhatsApp leads.")
else:
    for item in rows:
        link = build_whatsapp_link(item["phone"], item["msg"])
        with st.container(border=True):
            c1, c2, c3 = st.columns([3, 1.5, 1])
            with c1:
                st.markdown(f"**{item['title']}** ({item['city']}) · `{item['phone']}` · status: `{item['status']}`")
                st.caption(item["msg"])
            with c2:
                if link:
                    st.link_button("Open in WhatsApp", link, use_container_width=True)
            with c3:
                if not item["done"] and st.button("Mark as done", key=f"wad_{item['id']}", use_container_width=True):
                    with get_db() as db:
                        l = db.query(Lead).filter(Lead.id == item["id"]).first()
                        if l:
                            l.whatsapp_done = True
                    st.rerun()
