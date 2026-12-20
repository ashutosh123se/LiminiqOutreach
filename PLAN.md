# Liminiq Lead Engine — Architecture & Build Plan

## 1. Overview
**Liminiq Lead Engine** is a local, admin-only **Streamlit multipage dashboard** for LIMINIQ (`liminiq.com`, Paschim Vihar, Delhi) that automates local clinic/doctor lead generation and outreach in strict safety modes:

1. **Find Leads** via Apify (`compass/crawler-google-places`) with hard per-run and monthly budget caps, category/city rotation, and daily batch target filling.
2. **Email Finder & Site Checker** (respecting `robots.txt`, timeouts, polite delays, junk filtering, online booking + viewport detection, optional PageSpeed Insights score).
3. **AI Writer** using the official `openai` Python SDK with untrusted-data isolation (prompt-injection defense), deterministic offer-selection rules (1–4), plain-text cold email (≤110 words) + 2-line WhatsApp message.
4. **Sender** via Gmail SMTP SSL (`465`) with Approval / Auto / Dry-run modes, warm-up ramp (15 → 25 → 30/day), IST send window, random gap, `Message-ID`, `List-Unsubscribe`, and permanent opt-out checks.
5. **Inbox & Follow-ups** via read-only Gmail IMAP SSL (`993`), matching replies by `In-Reply-To`/`References`/sender, English & Hinglish `STOP` opt-out detection, bounce marking, and single 4-day follow-up.
6. **Manual WhatsApp Queue** (`wa.me` +91 click-to-chat links only; zero automated WhatsApp sending).
7. **Automation** via standalone `run_scheduler.py` (`scheduler.bat`) with APScheduler, DB locks, and idempotent steps.

---

## 2. Folder Tree
```text
outreach/
├── PLAN.md
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── start.bat
├── scheduler.bat
├── app.py                        # Streamlit entrypoint + Login / Home redirect
├── run_scheduler.py              # Standalone APScheduler worker (IST)
├── liminiq/
│   ├── __init__.py
│   ├── config.py                 # .env loader, APP_SECRET_KEY auto-generation, typed Settings
│   ├── logging_setup.py          # Rotating logs/app.log + SecretRedactingFilter
│   ├── crypto.py                 # Fernet encryption/decryption + masking (last 4 chars)
│   ├── database.py               # SQLAlchemy engine, SessionLocal, init_db, backup helper
│   ├── models.py                 # All ORM tables + lead status transition state machine
│   ├── auth.py                   # bcrypt password hashing, lockout, timeouts, require_login()
│   ├── settings_store.py         # Encrypted DB settings store with .env fallback + defaults
│   ├── audit.py                  # audit_log writer
│   ├── mocks.py                  # Realistic zero-cost mock Apify / OpenAI / SMTP / IMAP
│   ├── utils.py                  # +91 phone normalization, domain extraction, safe HTML escaping
│   ├── services/
│   │   ├── __init__.py
│   │   ├── apify_finder.py       # Apify crawler-google-places, cost estimate, budget caps, dedupe
│   │   ├── daily_plan.py         # Daily quota math (batches of 30 up to MAX_PLACES_PER_DAY)
│   │   ├── email_finder.py       # Polite website scraper, robots.txt, email extraction, site checks
│   │   ├── offer_selector.py     # Deterministic offer rules (1–4)
│   │   ├── ai_writer.py          # OpenAI SDK writer, prompt-injection defense, cost tracking
│   │   ├── sender.py             # SMTP SSL sender, warm-up, IST window, caps, dry-run, locks
│   │   ├── inbox.py              # Read-only IMAP checker, replies, bounces, English/Hinglish STOP
│   │   ├── followup.py           # Single 4-day follow-up generator (<=60 words)
│   │   ├── whatsapp.py           # Manual wa.me (+91) link builder
│   │   └── connection_tests.py   # Test buttons: Apify, OpenAI, SMTP, IMAP
│   └── ui.py                     # Shared sidebar, logout, mock banner, safe formatting
├── pages/
│   ├── 1_Home.py                 # KPIs, Daily plan box, Apify/OpenAI spend, warnings
│   ├── 2_Find_Leads.py           # Categories/city, cost estimate + confirm, run history
│   ├── 3_Leads_CRM.py            # Filters, search, notes, status edit, delete, CSV export
│   ├── 4_Approval_Queue.py       # View/edit/approve/reject/regenerate, bulk approve, site facts
│   ├── 5_Replies_and_OptOuts.py  # Replies inbox + permanent opt-out manager
│   ├── 6_WhatsApp_Queue.py       # Phone-only/no-email leads with wa.me link + Mark done
│   ├── 7_Automation.py           # Start/Stop switch, schedule, run history, errors
│   ├── 8_Settings.py             # Connections (encrypted + Test buttons), catalogue, limits, modes
│   └── 9_Audit_and_Password.py   # Audit Log + Change Password
├── scripts/
│   └── selftest.py               # Runs full pipeline end-to-end in mock mode
└── tests/
    ├── conftest.py
    ├── test_auth_and_security.py
    ├── test_email_and_site.py
    ├── test_offers_and_ai.py
    ├── test_sender_and_limits.py
    ├── test_inbox_and_followup.py
    └── test_apify_and_plan.py
```

---

## 3. Database Schema (SQLite + SQLAlchemy)
| Table | Purpose |
|---|---|
| `users` | Admin accounts (`username`, `password_hash`, `must_change_password`, `failed_attempts`, `locked_until`, `is_active`, `created_at`) |
| `login_attempts` | Login audit history (`username`, `success`, `reason`, `attempted_at`) |
| `leads` | Business contact & CRM state (`place_id`, `title`, `category`, `street`, `city`, `state`, `phone`, `website`, `website_domain`, `maps_url`, `rating`, `reviews_count`, `email`, `email_source_url`, `selected_offer_id`, `status`, `notes`, `whatsapp_done`, `whatsapp_message`, `first_mailed_at`, `followed_up_at`, `replied_at`, `created_at`, `updated_at`) |
| `lead_site_facts` | Website check facts (`lead_id`, `has_booking_form`, `has_viewport_meta`, `pagespeed_mobile_score`, `homepage_snippet`, `checked_at`) |
| `apify_runs` | Apify run history & spend (`categories_json`, `location_query`, `max_places`, `estimated_cost_usd`, `actual_cost_usd`, `places_found`, `new_leads_added`, `status`, `error_message`, `is_mock`, `started_at`, `finished_at`) |
| `generated_emails` | Drafted first & follow-up emails (`lead_id`, `email_type`, `subject`, `body`, `whatsapp_message`, `offer_id`, `offer_reason`, `status`, `prompt_version`, `model_name`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`, `created_at`, `updated_at`) |
| `sends` | Send audit & lock table (`lead_id`, `generated_email_id`, `email_type`, `to_email`, `subject`, `message_id`, `status`, `is_dry_run`, `is_mock`, `error_message`, `sent_at`) |
| `replies` | Incoming replies & bounces (`lead_id`, `from_email`, `subject`, `body`, `imap_uid`, `message_id`, `in_reply_to`, `classification`, `received_at`) |
| `opt_outs` | Permanent suppression list (`email`, `domain`, `reason`, `source`, `created_at`) |
| `services` | Editable Liminiq service catalogue (Offers 1–4) |
| `settings` | Key/value settings store (`is_encrypted` flag for Fernet-encrypted secrets) |
| `scheduler_runs` | Automation run history (`job_name`, `status`, `summary`, `error_message`, `started_at`, `finished_at`) |
| `audit_log` | Security & operational audit trail (`actor`, `action`, `details`, `created_at`) |

### Lead Status State Machine
Valid statuses: `new`, `email_found`, `no_email`, `email_ready`, `approved`, `mailed`, `followed_up`, `replied`, `interested`, `not_interested`, `unsubscribed`, `bounced`.
- Terminal for outreach: `replied`, `interested`, `not_interested`, `unsubscribed`, `bounced`.
- `unsubscribed` is permanently terminal and backed by `opt_outs`.

---

## 4. Build Phases & Safety Gates
1. **Foundation** — Project structure, `PLAN.md`, SQLAlchemy schema, config & Fernet encryption, login hardening (lockout, idle/absolute timeouts, forced first password change), Settings Connections page with Test buttons, mock layer, `start.bat`.
2. **Lead finding** — Apify integration (`compass/crawler-google-places`), cost estimator, per-run & monthly budget caps, daily batch target math, Leads CRM page. *(STOP gate before any real Apify spend.)*
3. **Email finder & site checker** — Polite crawler (`robots.txt`, timeouts, delays), junk filter, booking/viewport detection, optional PageSpeed score.
4. **AI writer** — Deterministic offer selection (1–4), OpenAI SDK writer with untrusted-data framing, WhatsApp 2-line message, Approval Queue UI.
5. **Sender** — Gmail SMTP SSL, daily cap, warm-up ramp (15/25/30), Mon–Sat IST window, random gap, Approval/Auto/Dry-run modes. *(STOP gate before any real email send.)*
6. **Inbox** — Read-only IMAP SSL, reply matching, English/Hinglish `STOP` opt-outs, bounce handling, single 4-day follow-up.
7. **Automation** — `run_scheduler.py`, `scheduler.bat`, Start/Stop dashboard switch, run history, DB locks, Windows Task Scheduler guide.
8. **Hardening** — Audit log, daily SQLite backup (14-day retention), `scripts/selftest.py`, full `pytest` suite, plain-English Windows 11 `README.md`.
