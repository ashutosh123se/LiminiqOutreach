"""SQLAlchemy ORM models and enforced lead status transitions."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from liminiq.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


LEAD_STATUSES = (
    "new",
    "email_found",
    "no_email",
    "email_ready",
    "approved",
    "mailed",
    "followed_up",
    "replied",
    "interested",
    "not_interested",
    "unsubscribed",
    "bounced",
)

TERMINAL_OUTREACH_STATUSES = frozenset(
    {
        "replied",
        "interested",
        "not_interested",
        "unsubscribed",
        "bounced",
    }
)

ALLOWED_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "new": frozenset({"email_found", "no_email", "unsubscribed"}),
    "no_email": frozenset({"email_found", "unsubscribed", "interested", "not_interested"}),
    "email_found": frozenset({"email_ready", "no_email", "unsubscribed", "bounced"}),
    "email_ready": frozenset({"approved", "mailed", "unsubscribed", "email_found"}),
    "approved": frozenset({"mailed", "email_ready", "unsubscribed", "bounced"}),
    "mailed": frozenset({"followed_up", "replied", "interested", "not_interested", "unsubscribed", "bounced"}),
    "followed_up": frozenset({"replied", "interested", "not_interested", "unsubscribed", "bounced"}),
    "replied": frozenset({"interested", "not_interested", "unsubscribed"}),
    "interested": frozenset({"not_interested", "unsubscribed"}),
    "not_interested": frozenset({"unsubscribed"}),
    "bounced": frozenset({"unsubscribed"}),
    "unsubscribed": frozenset(),  # permanent opt-out
}


def can_transition(current: str, target: str) -> bool:
    if current == target:
        return True
    return target in ALLOWED_STATUS_TRANSITIONS.get(current, frozenset())


def transition_lead_status(lead: "Lead", target: str, *, allow_manual: bool = False) -> None:
    """Apply a validated lead status change; `unsubscribed` is always permanent."""
    if target not in LEAD_STATUSES:
        raise ValueError(f"Unknown lead status: {target}")
    if lead.status == "unsubscribed" and target != "unsubscribed":
        raise ValueError("Cannot leave permanent 'unsubscribed' status.")
    if allow_manual and lead.status in TERMINAL_OUTREACH_STATUSES and target in {
        "new",
        "email_found",
        "email_ready",
        "approved",
        "mailed",
        "followed_up",
    }:
        raise ValueError(f"Cannot revert terminal outreach status '{lead.status}' to '{target}'.")
    if not allow_manual and not can_transition(lead.status, target):
        raise ValueError(f"Invalid transition: {lead.status} -> {target}")
    lead.status = target
    lead.updated_at = utcnow()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(80), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    is_admin = Column(Boolean, default=True, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    must_change_password = Column(Boolean, default=True, nullable=False)
    failed_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class LoginAttempt(Base):
    __tablename__ = "login_attempts"

    id = Column(Integer, primary_key=True)
    username = Column(String(80), nullable=False, index=True)
    success = Column(Boolean, default=False, nullable=False)
    reason = Column(String(200), nullable=True)
    attempted_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class ServiceItem(Base):
    __tablename__ = "services"

    id = Column(Integer, primary_key=True)
    code = Column(Integer, unique=True, nullable=False)  # 1, 2, 3, 4
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=False)
    audit_url = Column(String(255), nullable=True)
    active = Column(Boolean, default=True, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class Setting(Base):
    __tablename__ = "settings"

    key = Column(String(120), primary_key=True)
    value = Column(Text, nullable=False, default="")
    is_encrypted = Column(Boolean, default=False, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ApifyRun(Base):
    __tablename__ = "apify_runs"

    id = Column(Integer, primary_key=True)
    categories_json = Column(Text, nullable=False)
    location_query = Column(String(200), nullable=False)
    max_places = Column(Integer, nullable=False, default=30)
    estimated_cost_usd = Column(Float, nullable=False, default=0.0)
    actual_cost_usd = Column(Float, nullable=False, default=0.0)
    places_found = Column(Integer, nullable=False, default=0)
    new_leads_added = Column(Integer, nullable=False, default=0)
    status = Column(String(32), nullable=False, default="running")  # running|completed|failed|blocked
    error_message = Column(Text, nullable=True)
    is_mock = Column(Boolean, nullable=False, default=True)
    started_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True)
    place_id = Column(String(255), unique=True, nullable=False, index=True)
    title = Column(String(255), nullable=False, index=True)
    category = Column(String(120), nullable=True, index=True)
    street = Column(String(300), nullable=True)
    city = Column(String(120), nullable=True, index=True)
    state = Column(String(120), nullable=True)
    country_code = Column(String(10), nullable=True)
    phone = Column(String(40), nullable=True, index=True)
    website = Column(String(500), nullable=True)
    website_domain = Column(String(255), nullable=True, index=True)
    maps_url = Column(String(500), nullable=True)
    rating = Column(Float, nullable=True)
    reviews_count = Column(Integer, nullable=True)

    email = Column(String(255), nullable=True, index=True)
    email_source_url = Column(String(500), nullable=True)
    selected_offer_id = Column(Integer, nullable=True)

    status = Column(String(32), nullable=False, default="new", index=True)
    notes = Column(Text, nullable=True)
    whatsapp_message = Column(Text, nullable=True)
    whatsapp_done = Column(Boolean, nullable=False, default=False)

    first_mailed_at = Column(DateTime(timezone=True), nullable=True)
    followed_up_at = Column(DateTime(timezone=True), nullable=True)
    replied_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    site_facts = relationship("LeadSiteFacts", back_populates="lead", uselist=False, cascade="all, delete-orphan")
    emails = relationship("GeneratedEmail", back_populates="lead", cascade="all, delete-orphan")
    sends = relationship("SendRecord", back_populates="lead", cascade="all, delete-orphan")
    replies = relationship("Reply", back_populates="lead", cascade="all, delete-orphan")


class LeadSiteFacts(Base):
    __tablename__ = "lead_site_facts"

    id = Column(Integer, primary_key=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), unique=True, nullable=False)
    has_booking_form = Column(Boolean, nullable=True)
    has_viewport_meta = Column(Boolean, nullable=True)
    pagespeed_mobile_score = Column(Integer, nullable=True)
    homepage_snippet = Column(Text, nullable=True)
    error_note = Column(Text, nullable=True)
    checked_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    lead = relationship("Lead", back_populates="site_facts")


class GeneratedEmail(Base):
    __tablename__ = "generated_emails"

    id = Column(Integer, primary_key=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    email_type = Column(String(20), nullable=False, default="first")  # first | followup
    subject = Column(String(300), nullable=False)
    body = Column(Text, nullable=False)
    whatsapp_message = Column(Text, nullable=True)
    offer_id = Column(Integer, nullable=True)
    offer_reason = Column(String(300), nullable=True)
    status = Column(String(20), nullable=False, default="draft", index=True)  # draft|approved|rejected|sent|failed
    prompt_version = Column(String(40), nullable=False, default="v1.0")
    model_name = Column(String(120), nullable=True)
    prompt_tokens = Column(Integer, nullable=False, default=0)
    completion_tokens = Column(Integer, nullable=False, default=0)
    estimated_cost_usd = Column(Float, nullable=False, default=0.0)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    lead = relationship("Lead", back_populates="emails")


class SendRecord(Base):
    __tablename__ = "sends"

    id = Column(Integer, primary_key=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    generated_email_id = Column(Integer, ForeignKey("generated_emails.id", ondelete="SET NULL"), nullable=True)
    email_type = Column(String(20), nullable=False, default="first")  # first | followup
    to_email = Column(String(255), nullable=False, index=True)
    subject = Column(String(300), nullable=False)
    message_id = Column(String(255), nullable=True, unique=True, index=True)
    status = Column(String(20), nullable=False, default="sent", index=True)  # sent|dry_run|failed|skipped
    is_dry_run = Column(Boolean, nullable=False, default=False)
    is_mock = Column(Boolean, nullable=False, default=True)
    error_message = Column(Text, nullable=True)
    sent_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    lead = relationship("Lead", back_populates="sends")


class Reply(Base):
    __tablename__ = "replies"

    id = Column(Integer, primary_key=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="CASCADE"), nullable=False, index=True)
    from_email = Column(String(255), nullable=False)
    subject = Column(String(300), nullable=True)
    body = Column(Text, nullable=False)
    imap_uid = Column(String(128), nullable=True, index=True)
    message_id = Column(String(255), nullable=True, index=True)
    in_reply_to = Column(String(255), nullable=True)
    classification = Column(String(32), nullable=False, default="reply")  # reply|opt_out|bounce
    received_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    lead = relationship("Lead", back_populates="replies")


class OptOut(Base):
    __tablename__ = "opt_outs"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    domain = Column(String(255), nullable=True, index=True)
    reason = Column(String(200), nullable=True)
    source = Column(String(80), nullable=False, default="manual")
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class SchedulerRun(Base):
    __tablename__ = "scheduler_runs"

    id = Column(Integer, primary_key=True)
    job_name = Column(String(80), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="completed")  # running|completed|failed
    summary = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True)
    actor = Column(String(80), nullable=False, default="system")
    action = Column(String(100), nullable=False, index=True)
    details = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
