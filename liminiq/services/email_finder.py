"""Polite email finder and website technical checker respecting robots.txt."""

from __future__ import annotations

import logging
import re
import time
from typing import Any
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup
from email_validator import EmailNotValidError, validate_email
import requests
from sqlalchemy.orm import Session

from liminiq.audit import write_audit
from liminiq.mocks import mock_site_check
from liminiq.models import Lead, LeadSiteFacts, OptOut, transition_lead_status, utcnow
from liminiq.settings_store import get_setting, get_setting_bool
from liminiq.utils import extract_registered_domain

logger = logging.getLogger("liminiq.email_finder")

CONTACT_PATHS = ("/", "/contact", "/contact-us", "/about", "/about-us")
USER_AGENT = "Mozilla/5.0 (compatible; LiminiqLeadChecker/1.0; +https://liminiq.com)"

EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,15}\b")

JUNK_DOMAINS = (
    "example.com",
    "example.org",
    "example.net",
    "sentry.io",
    "wixpress.com",
    "wix.com",
    "squarespace.com",
    "wordpress.org",
    "cloudflare.com",
    "godaddy.com",
    "domain.com",
    "email.com",
    "test.com",
    "localhost",
    "schema.org",
    "w3.org",
)

JUNK_TLDS = {
    "png", "jpg", "jpeg", "gif", "svg", "webp", "ico",
    "css", "js", "woff", "woff2", "ttf", "pdf", "mp4", "zip",
}

JUNK_PREFIXES = (
    "noreply", "no-reply", "no_reply", "donotreply", "do-not-reply",
    "mailer-daemon", "postmaster", "webmaster", "abuse", "bounce",
    "sentry", "notifications", "notification", "unsubscribe",
)

PREFERRED_PREFIXES = {
    "info": 30,
    "contact": 28,
    "care": 26,
    "appointments": 25,
    "appointment": 25,
    "reception": 24,
    "hello": 22,
    "clinic": 20,
    "admin": 16,
    "support": 15,
}


def is_valid_public_email(raw_email: str) -> bool:
    """Validate email syntax and reject image filenames, trackers, and noreply addresses."""
    if not raw_email or "@" not in raw_email:
        return False
    cleaned = raw_email.strip().lower()
    if not EMAIL_RE.fullmatch(cleaned):
        return False
    local, domain = cleaned.rsplit("@", 1)
    tld = domain.rsplit(".", 1)[-1]
    if tld in JUNK_TLDS:
        return False
    if any(j in domain for j in JUNK_DOMAINS):
        return False
    if any(local == p or local.startswith(p + ".") or local.startswith(p + "+") for p in JUNK_PREFIXES):
        return False
    if re.fullmatch(r"[0-9a-f]{24,}", local):
        return False
    try:
        validate_email(cleaned, check_deliverability=False)
    except EmailNotValidError:
        return False
    return True


def extract_emails_from_html(html: str, visible_text: str = "") -> list[str]:
    """Extract unique valid emails from mailto: links and visible text."""
    results: list[str] = []
    seen: set[str] = set()

    def _add(candidate: str) -> None:
        val = unquote(candidate).strip().lower()
        if "?" in val:
            val = val.split("?", 1)[0]
        val = val.strip(".,;:<>\"'()[]")
        if is_valid_public_email(val) and val not in seen:
            seen.add(val)
            results.append(val)

    if html:
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.lower().startswith("mailto:"):
                _add(href[7:])
        if not visible_text:
            for tag in soup(["script", "style", "noscript", "svg"]):
                tag.decompose()
            visible_text = soup.get_text(" ", strip=True)

    for match in EMAIL_RE.findall(visible_text or ""):
        _add(match)
    return results


def pick_preferred_email(
    found_pairs: list[tuple[str, str]],
    clinic_domain: str,
) -> tuple[str, str] | None:
    """Prefer addresses on the clinic's own registered domain, then info@/contact@/care@."""
    if not found_pairs:
        return None
    target_dom = (clinic_domain or "").lower()
    deduped: dict[str, str] = {}
    for email_addr, src in found_pairs:
        if email_addr not in deduped:
            deduped[email_addr] = src

    def _score(item: tuple[str, str]) -> tuple[int, int, str]:
        addr, _src = item
        local, _dom = addr.rsplit("@", 1)
        addr_dom = extract_registered_domain(addr)
        same_dom = 1 if (target_dom and addr_dom == target_dom) else 0
        pref = PREFERRED_PREFIXES.get(local, 5)
        return (same_dom, pref, addr)

    return sorted(deduped.items(), key=_score, reverse=True)[0]


def detect_booking_and_viewport(html: str) -> tuple[bool, bool, str]:
    """Return (has_booking_form_or_link, has_viewport_meta, homepage_snippet)."""
    soup = BeautifulSoup(html or "", "html.parser")
    has_viewport = bool(soup.find("meta", attrs={"name": lambda v: v and v.lower() == "viewport"}))

    booking_keywords = ("book", "appointment", "schedule", "consult", "practo", "calendly")
    has_booking = False
    for a in soup.find_all("a", href=True):
        label = (a.get_text(" ", strip=True) + " " + a["href"]).lower()
        if any(kw in label for kw in booking_keywords):
            has_booking = True
            break
    if not has_booking:
        for form in soup.find_all("form"):
            ftext = form.get_text(" ", strip=True).lower()
            if any(kw in ftext for kw in booking_keywords):
                has_booking = True
                break

    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    snippet = " ".join(soup.get_text(" ", strip=True).split())[:3000]
    return has_booking, has_viewport, snippet


def fetch_pagespeed_mobile_score(url: str, api_key: str) -> int | None:
    """Optional Google PageSpeed Insights mobile performance score (0-100)."""
    if not api_key or not url:
        return None
    try:
        resp = requests.get(
            "https://www.googleapis.com/pagespeedonline/v5/runPagespeed",
            params={"url": url, "strategy": "mobile", "category": "performance", "key": api_key},
            timeout=20,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        score = data["lighthouseResult"]["categories"]["performance"]["score"]
        return int(round(float(score) * 100))
    except Exception:
        return None


def _robots_allowed(session: requests.Session, url: str) -> bool:
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return False
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    try:
        resp = session.get(robots_url, timeout=5)
        if resp.status_code == 200 and resp.text:
            rp.parse(resp.text.splitlines())
            return rp.can_fetch(USER_AGENT, url)
    except requests.RequestException:
        return True
    return True


def run_email_finder_and_site_check(
    db: Session,
    *,
    limit: int = 50,
    delay_seconds: float = 2.0,
    actor: str = "admin",
) -> dict[str, int]:
    """Check `new` leads with websites, extract emails, and store LeadSiteFacts."""
    is_mock = get_setting_bool(db, "MOCK_MODE", True)
    pagespeed_key = get_setting(db, "PAGESPEED_API_KEY", "")
    leads = db.query(Lead).filter(Lead.status == "new").limit(limit).all()

    found_count = 0
    no_email_count = 0
    failed_count = 0
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})

    for lead in leads:
        try:
            if not lead.website:
                transition_lead_status(lead, "no_email")
                no_email_count += 1
                continue

            if is_mock:
                data = mock_site_check(lead.website)
                facts = LeadSiteFacts(
                    lead_id=lead.id,
                    has_booking_form=data["has_booking_form"],
                    has_viewport_meta=data["has_viewport_meta"],
                    pagespeed_mobile_score=data["pagespeed_mobile_score"],
                    homepage_snippet=data["homepage_snippet"],
                    checked_at=utcnow(),
                )
                db.merge(facts) if lead.site_facts else db.add(facts)
                if data["email"]:
                    lead.email = data["email"]
                    lead.email_source_url = data["email_source_url"]
                    _apply_email_or_optout(db, lead)
                    found_count += 1
                else:
                    transition_lead_status(lead, "no_email")
                    no_email_count += 1
                continue

            # Real polite crawl
            parsed = urlparse(lead.website)
            root = f"{parsed.scheme}://{parsed.netloc}/"
            candidates: list[tuple[str, str]] = []
            home_facts: tuple[bool, bool, str] | None = None

            for idx, path in enumerate(CONTACT_PATHS):
                target = urljoin(root, path.lstrip("/")) if path != "/" else root
                if not _robots_allowed(session, target):
                    continue
                if idx > 0 and delay_seconds > 0:
                    time.sleep(delay_seconds)
                try:
                    resp = session.get(target, timeout=10, allow_redirects=True)
                    if resp.status_code >= 400:
                        continue
                    ctype = (resp.headers.get("content-type") or "").lower()
                    if ctype and "text/html" not in ctype:
                        continue
                    if idx == 0:
                        home_facts = detect_booking_and_viewport(resp.text)
                    for addr in extract_emails_from_html(resp.text):
                        candidates.append((addr, resp.url or target))
                except requests.RequestException:
                    continue

            ps_score = fetch_pagespeed_mobile_score(lead.website, pagespeed_key)
            if home_facts is not None or ps_score is not None:
                existing_fact = db.query(LeadSiteFacts).filter(LeadSiteFacts.lead_id == lead.id).first()
                if not existing_fact:
                    existing_fact = LeadSiteFacts(lead_id=lead.id)
                    db.add(existing_fact)
                if home_facts is not None:
                    existing_fact.has_booking_form = home_facts[0]
                    existing_fact.has_viewport_meta = home_facts[1]
                    existing_fact.homepage_snippet = home_facts[2]
                if ps_score is not None:
                    existing_fact.pagespeed_mobile_score = ps_score
                existing_fact.checked_at = utcnow()

            best = pick_preferred_email(candidates, lead.website_domain or extract_registered_domain(lead.website))
            if best:
                lead.email, lead.email_source_url = best
                _apply_email_or_optout(db, lead)
                found_count += 1
            else:
                transition_lead_status(lead, "no_email")
                no_email_count += 1
        except Exception as exc:
            failed_count += 1
            logger.warning("Email/site check failed for %s: %s", lead.title, exc)
            continue

    write_audit(
        db,
        "email_finder_completed",
        f"Checked {len(leads)} leads: {found_count} emails found, {no_email_count} no_email, {failed_count} failed.",
        actor=actor,
    )
    db.flush()
    return {"checked": len(leads), "found": found_count, "no_email": no_email_count, "failed": failed_count}


def _apply_email_or_optout(db: Session, lead: Lead) -> None:
    if not lead.email:
        return
    addr = lead.email.strip().lower()
    dom = extract_registered_domain(addr)
    opted = (
        db.query(OptOut)
        .filter((OptOut.email == addr) | ((OptOut.domain == dom) & (OptOut.domain.isnot(None))))
        .first()
    )
    if opted:
        transition_lead_status(lead, "unsubscribed")
    else:
        transition_lead_status(lead, "email_found")
