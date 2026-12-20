"""Zero-cost mock providers for Apify, website fetching, OpenAI, SMTP, and IMAP."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


MOCK_PLACES: list[dict[str, Any]] = [
    {
        "placeId": "mock_place_001",
        "title": "SmileCraft Dental Studio",
        "categoryName": "Dentist",
        "categories": ["Dentist", "Dental clinic"],
        "street": "A-12, Paschim Vihar",
        "city": "New Delhi",
        "state": "Delhi",
        "countryCode": "IN",
        "phone": "09811011221",
        "website": "https://smilecraftdelhi.in",
        "url": "https://maps.google.com/?cid=10001",
        "totalScore": 4.7,
        "reviewsCount": 22,
    },
    {
        "placeId": "mock_place_002",
        "title": "Delhi Root & Crown Clinic",
        "categoryName": "Dentist",
        "categories": ["Dentist"],
        "street": "B-44, Punjabi Bagh",
        "city": "New Delhi",
        "state": "Delhi",
        "countryCode": "IN",
        "phone": "+91 98110 22334",
        "website": "",
        "url": "https://maps.google.com/?cid=10002",
        "totalScore": 4.5,
        "reviewsCount": 48,
    },
    {
        "placeId": "mock_place_003",
        "title": "CareWell Dental & Implant Centre",
        "categoryName": "Dental clinic",
        "categories": ["Dental clinic"],
        "street": "M-18, Rajouri Garden",
        "city": "New Delhi",
        "state": "Delhi",
        "countryCode": "IN",
        "phone": "9811033445",
        "website": "https://carewelldental.in",
        "url": "https://maps.google.com/?cid=10003",
        "totalScore": 4.8,
        "reviewsCount": 145,
    },
    {
        "placeId": "mock_place_004",
        "title": "BrightBite Family Dentistry",
        "categoryName": "Dentist",
        "categories": ["Dentist"],
        "street": "C-9, Pitampura",
        "city": "New Delhi",
        "state": "Delhi",
        "countryCode": "IN",
        "phone": "9811044556",
        "website": "https://brightbite.in",
        "url": "https://maps.google.com/?cid=10004",
        "totalScore": 4.3,
        "reviewsCount": 64,
    },
    {
        "placeId": "mock_place_005",
        "title": "West Delhi Dental Care",
        "categoryName": "Dentist",
        "categories": ["Dentist"],
        "street": "G-7, Janakpuri",
        "city": "New Delhi",
        "state": "Delhi",
        "countryCode": "IN",
        "phone": "9811055667",
        "website": "https://westdelhidental.in",
        "url": "https://maps.google.com/?cid=10005",
        "totalScore": 4.6,
        "reviewsCount": 19,
    },
]


def mock_apify_fetch(categories: list[str], location_query: str, max_places: int) -> list[dict[str, Any]]:
    city_part = location_query.split(",")[0].strip() or "New Delhi"
    cat_label = (categories[0] if categories else "Dentist").title()
    items = []
    for base in MOCK_PLACES[: max(1, min(len(MOCK_PLACES), max_places))]:
        copy = dict(base)
        copy["city"] = city_part
        copy["categoryName"] = cat_label
        items.append(copy)
    return items


def mock_site_check(website: str) -> dict[str, Any]:
    """Return realistic deterministic mock site facts and public email."""
    low = (website or "").lower()
    if "smilecraftdelhi" in low:
        return {
            "email": "care@smilecraftdelhi.in",
            "email_source_url": f"{website}/contact",
            "has_booking_form": True,
            "has_viewport_meta": True,
            "pagespeed_mobile_score": 82,
            "homepage_snippet": "SmileCraft Dental Studio offers root canal therapy, braces, and teeth whitening in Paschim Vihar.",
        }
    if "carewelldental" in low:
        return {
            "email": "info@carewelldental.in",
            "email_source_url": f"{website}/contact-us",
            "has_booking_form": True,
            "has_viewport_meta": True,
            "pagespeed_mobile_score": 78,
            "homepage_snippet": "CareWell Dental & Implant Centre handles dental implants, cosmetic dentistry, and family care in Rajouri Garden.",
        }
    if "brightbite" in low:
        return {
            "email": "contact@brightbite.in",
            "email_source_url": f"{website}/",
            "has_booking_form": False,
            "has_viewport_meta": False,
            "pagespeed_mobile_score": 52,
            "homepage_snippet": "BrightBite Family Dentistry serves patients in Pitampura with preventive and restorative dental care.",
        }
    # West Delhi Dental Care -> no email found, goes to WhatsApp Queue
    return {
        "email": "",
        "email_source_url": "",
        "has_booking_form": False,
        "has_viewport_meta": True,
        "pagespeed_mobile_score": 71,
        "homepage_snippet": "West Delhi Dental Care in Janakpuri.",
    }


def mock_ai_write_email(
    lead_title: str,
    city: str,
    offer_id: int,
    offer_name: str,
    offer_description: str,
    language: str,
    observation: str,
) -> dict[str, Any]:
    subject = f"Quick question about {lead_title}"
    if language.lower() == "hinglish":
        body = (
            f"Namaste,\n\n"
            f"{observation}\n\n"
            f"Hum LIMINIQ se {offer_name.lower()} mein help karte hain: {offer_description}\n\n"
            f"Kya ek chhota audit bhejna useful rahega?"
        )
        wa_msg = (
            f"Namaste {lead_title} team, {observation} "
            f"Kya main ek short note/audit share kar sakta hoon?"
        )
    else:
        body = (
            f"Hello,\n\n"
            f"{observation}\n\n"
            f"At LIMINIQ we can help with {offer_name.lower()}: {offer_description}\n\n"
            f"Would it be useful if I sent you a short audit?"
        )
        wa_msg = (
            f"Hello {lead_title} team, I noticed a quick opportunity around {offer_name.lower()} in {city}. "
            f"Would a short note be helpful?"
        )
    return {
        "subject": subject,
        "body": body,
        "whatsapp_message": wa_msg,
        "model_name": "mock-model",
        "prompt_tokens": 120,
        "completion_tokens": 85,
        "estimated_cost_usd": 0.0,
    }


def mock_imap_messages() -> list[dict[str, Any]]:
    return [
        {
            "uid": "mock_imap_1",
            "from_email": "care@smilecraftdelhi.in",
            "subject": "Re: Quick question about SmileCraft Dental Studio",
            "body": "Yes please send the short audit for our website.",
            "in_reply_to": "",
            "references": "",
            "received_at": datetime.now(timezone.utc),
        }
    ]
