# Liminiq Lead Engine (Windows 11 Guide)

Local, admin-only **Streamlit** dashboard for **LIMINIQ** (`liminiq.com`) to find clinic & doctor leads via Apify, extract public emails and site facts, write personalised cold emails with OpenAI, send safely via Gmail SMTP SSL, track replies and opt-outs via read-only IMAP SSL, and manage manual WhatsApp follow-ups.

> **Security Warning:** The dashboard binds strictly to `127.0.0.1:8501` by default. **Do NOT expose this app to the internet without HTTPS and a reverse proxy.** Never commit or share `.env`, `data/`, `logs/`, or `backups/`.

---

## 1. Install Python (Windows 11)
1. Download **Python 3.11 or newer** from [python.org](https://www.python.org/downloads/).
2. Check **"Add python.exe to PATH"** during installation.

## 2. Create the Virtual Environment & Install Packages
Open PowerShell inside this folder:
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
```

## 3. Fill `.env` Privately
```powershell
Copy-Item .env.example .env
notepad .env
```
Set a temporary `ADMIN_INITIAL_PASSWORD` (12+ characters). Leave `MOCK_MODE=true` and `DRY_RUN=true` for your first test run. (`APP_SECRET_KEY` is generated automatically on first start.)

Where to get your keys (paste them privately inside `.env` or **Settings → Connections** — never paste them in chat):
- **Apify API Token:** Apify Console → **Settings → API & Integrations**. (At 30 emails/day, budget ~$9–$12/month.)
- **OpenAI API Key:** [platform.openai.com](https://platform.openai.com/) → **API keys → Create new secret key**. Put your exact model ID in `OPENAI_MODEL`.
- **Gmail App Password:** Google Account → **Security** → enable **2-Step Verification** → **App passwords** (16 characters, spaces removed).
- **PageSpeed Insights Key (optional, free):** Google Cloud Console → PageSpeed Insights API.

## 4. Launch the Dashboard (One Double-Click)
Double-click **`start.bat`** (or run `.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501`).

Open **http://127.0.0.1:8501**:
1. Sign in with `ADMIN_USERNAME` and `ADMIN_INITIAL_PASSWORD`.
2. You will immediately be forced to choose a new password (12+ characters).
3. Afterwards, **delete `ADMIN_INITIAL_PASSWORD` from `.env`**.

## 5. Run the Mock Self-Test & Pytest
```powershell
.\.venv\Scripts\python.exe scripts\selftest.py
.\.venv\Scripts\python.exe -m pytest -v
```

## 6. Recommended First-Week Plan
1. **Day 1 (Mock Mode):** Leave `MOCK_MODE=true`. Click through **Find Leads → Email Finder → Generate AI Emails → Approval Queue → Send Next Approved Email → Replies & Opt-Outs → WhatsApp Queue**.
2. **Day 2 (Connections):** Paste your real keys in **Settings → Connections**, click **Test Apify**, **Test OpenAI**, **Test Gmail SMTP**, and **Test Gmail IMAP**.
3. **Day 3 (5 Real Leads, Dry-Run):** Turn `MOCK_MODE=false`, keep `DRY_RUN=true` and `MODE=approval`. Find 5 real dentist leads in New Delhi, inspect the drafted emails, and confirm dry-run output.
4. **Day 4 (Test Your Own Email):** Turn `DRY_RUN=false`, approve 1 test email to your own address and reply `STOP` to verify opt-out detection.
5. **Day 5–7 (Go Live Slowly):** Approve 3 real emails on Day 5, then turn on **Automation** and run `scheduler.bat` (warm-up ramp automatically limits Week 1 to 15/day, Week 2 to 25/day, Week 3+ to 30/day).

## 7. Windows Task Scheduler (Optional Alternative to `scheduler.bat`)
1. Open **Task Scheduler → Create Basic Task**.
2. Trigger: **At log on** (or **Daily**).
3. Action: **Start a program** → `C:\path\to\outreach\.venv\Scripts\python.exe`, Arguments: `run_scheduler.py`, Start in: `C:\path\to\outreach`.

## 8. Troubleshooting
- **Nothing loads before login / locked out:** Wait 15 minutes after 5 failed attempts (lockout protection).
- **SMTP/IMAP auth error:** Verify 2-Step Verification is ON and you used a 16-character App Password, not your normal Gmail password.
- **Apify blocked by budget:** Check **Home → Daily Plan** and **Settings → Modes & Limits** (`MAX_APIFY_COST_PER_RUN_USD`, `MONTHLY_APIFY_BUDGET_USD`).
- **Logs & Backups:** Check `logs\app.log` (secrets are automatically redacted) and daily SQLite snapshots in `backups\`.
