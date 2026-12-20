"""Tests for email extraction, junk filtering, domain preference, and site checks."""

from __future__ import annotations

from liminiq.services.email_finder import (
    detect_booking_and_viewport,
    extract_emails_from_html,
    is_valid_public_email,
    pick_preferred_email,
)


def test_email_junk_filtering_and_extraction():
    assert is_valid_public_email("banner@2x.png") is False
    assert is_valid_public_email("noreply@clinic.in") is False
    assert is_valid_public_email("err@sentry.io") is False
    assert is_valid_public_email("user@wixpress.com") is False
    assert is_valid_public_email("test@example.com") is False
    assert is_valid_public_email("care@smileclinic.in") is True

    html = """
    <html>
      <head><meta name="viewport" content="width=device-width, initial-scale=1"></head>
      <body>
        <a href="mailto:info@smileclinic.in?subject=Hi">Email</a>
        <a href="mailto:noreply@smileclinic.in">Skip</a>
        <a href="/book-appointment">Book Appointment</a>
        <p>Contact reception@smileclinic.in or owner@gmail.com</p>
      </body>
    </html>
    """
    found = extract_emails_from_html(html)
    assert "info@smileclinic.in" in found
    assert "reception@smileclinic.in" in found
    assert "noreply@smileclinic.in" not in found

    best = pick_preferred_email(
        [("owner@gmail.com", "/about"), ("info@smileclinic.in", "/contact")],
        "smileclinic.in",
    )
    assert best == ("info@smileclinic.in", "/contact")

    has_booking, has_viewport, snippet = detect_booking_and_viewport(html)
    assert has_booking is True
    assert has_viewport is True
    assert "reception@smileclinic.in" in snippet
