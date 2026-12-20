"""Rotating file logger (logs/app.log) with automatic secret redaction."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
import re

from liminiq.config import LOGS_DIR

SECRET_ENV_KEYS = (
    "APIFY_TOKEN",
    "OPENAI_API_KEY",
    "PAGESPEED_API_KEY",
    "MAIL_APP_PASSWORD",
    "APP_SECRET_KEY",
    "ADMIN_INITIAL_PASSWORD",
)


class SecretRedactingFilter(logging.Filter):
    """Scrubs known secret values and API-key patterns before any log write."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for key in SECRET_ENV_KEYS:
            val = os.getenv(key, "").strip()
            if val and len(val) >= 6 and val in message:
                message = message.replace(val, "[REDACTED]")
        # Common provider token prefixes
        message = re.sub(r"\bsk-[A-Za-z0-9_\-]{12,}\b", "[REDACTED_OPENAI_KEY]", message)
        message = re.sub(r"\bapify_api_[A-Za-z0-9]{12,}\b", "[REDACTED_APIFY_TOKEN]", message)
        message = re.sub(r"\bAIza[0-9A-Za-z\-_]{12,}\b", "[REDACTED_GOOGLE_KEY]", message)
        record.msg = message
        record.args = ()
        return True


def setup_logging() -> logging.Logger:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("liminiq")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    redactor = SecretRedactingFilter()

    file_handler = RotatingFileHandler(
        LOGS_DIR / "app.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    file_handler.addFilter(redactor)

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    console.addFilter(redactor)

    logger.addHandler(file_handler)
    logger.addHandler(console)
    logger.propagate = False
    return logger
