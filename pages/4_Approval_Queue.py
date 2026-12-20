"""Page 4: Approval Queue — edit, approve, reject, regenerate, bulk approve, and send one."""

from __future__ import annotations

import streamlit as st

from liminiq.audit import write_audit
from liminiq.auth import require_login
from liminiq.database import get_db, init_db
from liminiq.models import GeneratedEmail, Lead, transition_lead_status
from liminiq.services.ai_writer import generate_email_for_lead
from liminiq.services.sender import send_next_eligible_email
from liminiq.ui import render_sidebar_footer

st.set_page_config(page_title="Approval Queue | Liminiq Lead Engine", layout="wide")
init_db()
username = require_login()
render_sidebar_footer()

st.title("Approval Queue")

top1, top2 = st.columns([1, 1])
if top1.button("Bulk Approve All Drafts", type="primary", use_container_width=True):
    with get_db() as db:
        drafts = db.query(GeneratedEmail).filter(GeneratedEmail.status == "draft").all()
        for d in drafts:
            d.status = "approved"
            lead = db.query(Lead).filter(Lead.id == d.lead_id).first()
            if lead and lead.status == "email_ready":
                transition_lead_status(lead, "approved")
        write_audit(db, "bulk_approved", f"Approved {len(drafts)} email drafts.", actor=username)
    st.success(f"Approved {len(drafts)} drafts.")
    st.rerun()

if top2.button("Send Next Approved Email (respects Dry-Run & caps)", use_container_width=True):
    with get_db() as db:
        ok, msg = send_next_eligible_email(db, enforce_gap=False, actor=username)
    (st.success if ok else st.warning)(msg)

with get_db() as db:
    drafts = (
        db.query(GeneratedEmail)
        .filter(GeneratedEmail.status == "draft")
        .order_by(GeneratedEmail.created_at.asc())
        .all()
    )
    items = []
    for d in drafts:
        lead = db.query(Lead).filter(Lead.id == d.lead_id).first()
        sf = lead.site_facts if lead else None
        items.append(
            {
                "id": d.id,
                "lead_id": d.lead_id,
                "title": lead.title if lead else "Unknown",
                "email": lead.email if lead else "",
                "type": d.email_type,
                "offer_id": d.offer_id,
                "offer_reason": d.offer_reason or "",
                "subject": d.subject,
                "body": d.body,
                "wa": d.whatsapp_message or "",
                "facts": f"Booking={sf.has_booking_form}, Viewport={sf.has_viewport_meta}, PageSpeed={sf.pagespeed_mobile_score}" if sf else "No website facts",
                "model": d.model_name or "",
            }
        )

if not items:
    st.info("No drafts waiting for approval.")
else:
    for item in items:
        with st.container(border=True):
            st.markdown(f"**{item['title']}** (`{item['email']}`) · Type: `{item['type']}` · Offer #{item['offer_id']}")
            st.caption(f"Offer reason: {item['offer_reason']} · Site facts: {item['facts']} · Model: {item['model']}")
            new_subj = st.text_input("Subject", value=item["subject"], key=f"subj_{item['id']}")
            new_body = st.text_area("Body", value=item["body"], height=200, key=f"body_{item['id']}")
            b1, b2, b3 = st.columns(3)
            if b1.button("Approve", key=f"app_{item['id']}", type="primary", use_container_width=True):
                with get_db() as db:
                    d = db.query(GeneratedEmail).filter(GeneratedEmail.id == item["id"]).first()
                    if d:
                        d.subject = new_subj
                        d.body = new_body
                        d.status = "approved"
                        lead = db.query(Lead).filter(Lead.id == d.lead_id).first()
                        if lead and lead.status == "email_ready":
                            transition_lead_status(lead, "approved")
                        write_audit(db, "draft_approved", f"Approved draft #{d.id}", actor=username)
                st.rerun()
            if b2.button("Reject", key=f"rej_{item['id']}", use_container_width=True):
                with get_db() as db:
                    d = db.query(GeneratedEmail).filter(GeneratedEmail.id == item["id"]).first()
                    if d:
                        d.status = "rejected"
                        write_audit(db, "draft_rejected", f"Rejected draft #{d.id}", actor=username)
                st.rerun()
            if b3.button("Regenerate", key=f"reg_{item['id']}", use_container_width=True):
                with get_db() as db:
                    old = db.query(GeneratedEmail).filter(GeneratedEmail.id == item["id"]).first()
                    if old:
                        lead = db.query(Lead).filter(Lead.id == old.lead_id).first()
                        if lead:
                            old.status = "rejected"
                            generate_email_for_lead(db, lead)
                st.rerun()
