"""Page 3: Leads CRM — filters, search, notes, status edit, delete lead, CSV export."""

from __future__ import annotations

import csv
import io

from sqlalchemy import or_
import streamlit as st

from liminiq.auth import require_login
from liminiq.database import get_db, init_db
from liminiq.models import LEAD_STATUSES, Lead, transition_lead_status
from liminiq.services.inbox import add_permanent_opt_out
from liminiq.ui import render_sidebar_footer

st.set_page_config(page_title="Leads CRM | Liminiq Lead Engine", layout="wide")
init_db()
require_login()
render_sidebar_footer()

st.title("Leads (CRM)")

f1, f2, f3, f4, f5 = st.columns(5)
search = f1.text_input("Search name/email/phone")
status_filter = f2.selectbox("Status", ["All"] + list(LEAD_STATUSES))
city_filter = f3.text_input("City filter")
has_email = f4.selectbox("Has Email", ["All", "Yes", "No"])
offer_filter = f5.selectbox("Offer", ["All", "1", "2", "3", "4"])

with get_db() as db:
    q = db.query(Lead)
    if search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(or_(Lead.title.ilike(like), Lead.email.ilike(like), Lead.phone.ilike(like)))
    if status_filter != "All":
        q = q.filter(Lead.status == status_filter)
    if city_filter.strip():
        q = q.filter(Lead.city.ilike(f"%{city_filter.strip()}%"))
    if has_email == "Yes":
        q = q.filter(Lead.email.isnot(None), Lead.email != "")
    elif has_email == "No":
        q = q.filter(or_(Lead.email.is_(None), Lead.email == ""))
    if offer_filter != "All":
        q = q.filter(Lead.selected_offer_id == int(offer_filter))

    leads = q.order_by(Lead.updated_at.desc()).limit(300).all()
    table_rows = [
        {
            "ID": l.id,
            "Clinic": l.title,
            "City": l.city or "",
            "Category": l.category or "",
            "Email": l.email or "",
            "Phone": l.phone or "",
            "Reviews": l.reviews_count if l.reviews_count is not None else "",
            "Offer": l.selected_offer_id or "",
            "Status": l.status,
        }
        for l in leads
    ]

if table_rows:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(table_rows[0].keys()))
    writer.writeheader()
    writer.writerows(table_rows)
    st.download_button(
        "Export Filtered Leads CSV",
        data=buf.getvalue(),
        file_name="liminiq_leads.csv",
        mime="text/csv",
    )
    st.dataframe(table_rows, use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("Edit or Delete a Lead")
    options = {f"#{l.id} — {l.title} ({l.status})": l.id for l in leads}
    chosen_label = st.selectbox("Select Lead", options=list(options.keys()))
    chosen_id = options[chosen_label]

    with get_db() as db:
        lead = db.query(Lead).filter(Lead.id == chosen_id).first()
        if lead:
            c1, c2 = st.columns(2)
            with c1:
                st.write(f"**Website:** {lead.website or 'None'}")
                st.write(f"**Email Source:** {lead.email_source_url or 'N/A'}")
                st.write(f"**Maps Link:** {lead.maps_url or 'N/A'}")
                if lead.site_facts:
                    st.write(
                        f"**Site Facts:** Booking={lead.site_facts.has_booking_form} · "
                        f"Viewport={lead.site_facts.has_viewport_meta} · "
                        f"PageSpeed={lead.site_facts.pagespeed_mobile_score}"
                    )
            with c2:
                new_status = st.selectbox(
                    "Status",
                    options=list(LEAD_STATUSES),
                    index=list(LEAD_STATUSES).index(lead.status),
                    key=f"st_{lead.id}",
                )
                new_notes = st.text_area("Notes", value=lead.notes or "", key=f"nt_{lead.id}")
                b1, b2 = st.columns(2)
                if b1.button("Save Lead Changes", type="primary"):
                    try:
                        lead.notes = new_notes
                        if new_status != lead.status:
                            transition_lead_status(lead, new_status, allow_manual=True)
                            if new_status == "unsubscribed" and lead.email:
                                add_permanent_opt_out(db, lead.email, reason="Manual CRM opt-out", source="crm")
                        st.success("Lead updated.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))
                if b2.button("Delete Lead Permanently"):
                    db.delete(lead)
                    st.warning("Lead deleted.")
                    st.rerun()
else:
    st.info("No leads found. Use **2 Find Leads** to discover leads first.")
