"""Audit log writer for logins, settings changes, approvals, and sends."""

from __future__ import annotations

import logging
from sqlalchemy.orm import Session

from liminiq.models import AuditLog

logger = logging.getLogger("liminiq.audit")


def write_audit(
    db: Session,
    action: str,
    details: str = "",
    *,
    actor: str = "admin",
) -> None:
    entry = AuditLog(actor=actor, action=action, details=details[:1500])
    db.add(entry)
    logger.info("[%s] (%s) %s", action, actor, details[:300])
