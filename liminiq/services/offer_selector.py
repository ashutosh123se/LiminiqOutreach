"""Deterministic offer selection rules (Section 4)."""

from __future__ import annotations

from liminiq.models import Lead, LeadSiteFacts


def select_offer_for_lead(lead: Lead, site_facts: LeadSiteFacts | None) -> tuple[int, str, str]:
    """Pick exactly ONE offer code (1..4) in strict priority order.

    Returns (offer_code, reason_text, factual_observation).
    """
    city = lead.city or "your area"
    reviews = lead.reviews_count if lead.reviews_count is not None else None

    # Rule 1: No website -> offer 1 (Clinic website)
    if not lead.website or not lead.website.strip():
        return (
            1,
            "No website listed on Google Maps.",
            f"I saw {lead.title} in {city} on Google Maps and noticed there is no website listed yet.",
        )

    # Rule 2: Website present and (mobile PageSpeed < 70 OR no viewport meta) -> offer 2
    if site_facts is not None:
        issues: list[str] = []
        if site_facts.pagespeed_mobile_score is not None and site_facts.pagespeed_mobile_score < 70:
            issues.append(f"a mobile PageSpeed score of {site_facts.pagespeed_mobile_score}/100")
        if site_facts.has_viewport_meta is False:
            issues.append("no mobile viewport meta tag")
        if issues:
            issue_str = " and ".join(issues)
            return (
                2,
                f"Detected website issue: {issue_str}.",
                f"I checked {lead.title}'s website and noticed {issue_str}.",
            )

    # Rule 3: Decent website and fewer than 30 reviews -> offer 3 (Technical and local SEO)
    if reviews is not None and reviews < 30:
        return (
            3,
            f"Clinic has a working website and {reviews} Google reviews (< 30).",
            f"I saw {lead.title} in {city} has a website and {reviews} Google reviews so far.",
        )

    # Rule 4: 100 or more reviews (busy clinic) -> offer 4 (Custom automation)
    if reviews is not None and reviews >= 100:
        return (
            4,
            f"Busy clinic with {reviews} Google reviews (>= 100).",
            f"I saw {lead.title} in {city} has {reviews} Google reviews, so patient volume looks steady.",
        )

    # Rule 5: Otherwise -> offer 2 (Free website audit)
    return (
        2,
        "Default offer for clinic with an existing website.",
        f"I came across {lead.title} in {city} and took a quick look at your website.",
    )
