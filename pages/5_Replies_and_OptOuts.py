"""Page 5: Replies Inbox and Permanent Opt-Out Manager."""

from __future__ import annotations

import streamlit as st

from liminiq.audit import write_audit
from liminiq.auth import require_login
from liminiq.database import get_db, init_db
from liminiq.models import Lead, OptOut, Reply, transition_lead_status
from liminiq.services.inbox import add_permanent_opt_out, check_inbox_replies
from liminiq.ui import render_sidebar_footer

st.set_page_config(page_title="Replies & Opt-Outs | Liminiq Lead Engine", layout="wide")
init_db()
username = require_login()
render_sidebar_footer()

st.title("Replies & Opt-Outs")

if st.button("Check Inbox Now (Read-Only IMAP)", type="primary"):
    with st.spinner("Checking inbox..."):
        with get_db() as db:
            found = check_inbox_replies(db)
    st.success(f"Processed {found} new message(s).")

tab1, tab2 = st.tabs(["Replies & Bounces", "Permanent Opt-Out List"])

with tab1:
    with get_db() as db:
        replies = db.query(Reply).order_by(Reply.received_at.desc()).limit(100).all()
        rows = [
            {
                "id": r.id,
                "lead_id": r.lead_id,
                "from": r.from_email,
                "subject": r.subject or "",
                "body": r.body,
                "classification": r.classification,
                "received": r.received_at.strftime("%Y-%m-%d %H:%M"),
            }
            for r in replies
        ]
    if not rows:
        st.info("No replies or bounces recorded yet.")
    else:
        for r in rows:
            with st.container(border=True):
                st.markdown(f"**{r['from']}** · `{r['classification']}` · {r['received']}")
                st.write(f"**Subject:** {r['subject']}")
                st.text(r["body"])
                c1, c2 = st.columns(2)
                if c1.button("Mark Interested", key=f"int_{r['id']}"):
                    with get_db() as db:
                        lead = db.query(Lead).filter(Lead.id == r["lead_id"]).first()
                        if lead and lead.status != "unsubscribed":
                            transition_lead_status(lead, "interested", allow_manual=True)
                    st.rerun()
                if c2.button("Mark Not Interested", key=f"ni_{r['id']}"):
                    with get_db() as db:
                        lead = db.query(Lead).filter(Lead.id == r["lead_id"]).first()
                        if lead and lead.status != "unsubscribed":
                            transition_lead_status(lead, "not_interested", allow_manual=True)
                    st.rerun()

with tab2:
    with st.form("add_opt_out"):
        email_in = st.text_input("Add email to permanent opt-out list")
        reason_in = st.text_input("Reason", value="Manual request")
        if st.form_submit_button("Add Permanent Opt-Out"):
            if "@" in email_in:
                with get_db() as db:
                    add_permanent_opt_out(db, email_in, reason=reason_in, source="manual")
                    write_audit(db, "opt_out_added", f"Added {email_in} to opt_outs.", actor=username)
                st.success(f"Added {email_in} permanently.")
                st.rerun()
            else:
                st.error("Enter a valid email address.")

    with get_db() as db:
        optouts = db.query(OptOut).order_by(OptOut.created_at.desc()).all()
        o_rows = [
            {
                "Email": o.email,
                "Domain": o.domain or "",
                "Reason": o.reason or "",
                "Source": o.source,
                "Added": o.created_at.strftime("%Y-%m-%d %H:%M"),
            }
            for o in optouts
        ]
    if o_rows:
        st.dataframe(o_rows, use_container_width=True, hide_index=True)
    else:
        st.info("No opted-out addresses yet.")
