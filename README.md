# Fast Forward (`ff`) — Personalized Cold Outreach Engine

A local-first, 1-on-1 email automator for internship hunting, referral outreach, and B2B client pitching. No BCC, no mass-blast, no broken placeholders.

---

## Quick Start

```powershell
# 1. Create & activate virtualenv
python -m venv .venv
.venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Set up credentials
copy .env.example .env
# → edit .env with your Gmail address and App Password
#   (Google Account → Security → 2-Step Verification → App Passwords)

# 4. Put your PDF résumé/portfolio in attachments/
#    Resume_AI_ML.pdf, Resume_Backend.pdf, Resume_General.pdf, Portfolio_OnePager.pdf

# 5. Initialise the database
python main.py init

# 6. Import your leads CSV
python main.py import data/leads.csv --campaign "Campus 2026"

# 7. Validate MX records (filters dead domains)
python main.py validate --campaign "Campus 2026"

# 8. Dry-run preview (ALWAYS do this first)
python main.py preview --campaign "Campus 2026" --limit 5

# 9. Safe end-to-end test — real SMTP, your own inbox
python main.py send --campaign "Campus 2026" --test-to your_alt@gmail.com --limit 2 --no-hours

# 10. Live send 🚀
python main.py send --campaign "Campus 2026"
```

---

## CSV Format

```csv
company_name,contact_name,email,track,custom_hook
"Acme Tech","Hiring Team","careers@acmetech.com","BACKEND","Loved your recent API launch"
"VisionAI Labs","Priya","priya@visionai.in","AI_ML","Saw your work on real-time CV"
```

| Column | Required | Notes |
|---|---|---|
| `company_name` | ✅ | Injected as `{{ company_name }}` |
| `contact_name` | No | Defaults to `Hiring Team` |
| `email` | ✅ | Lowercased + syntax-checked before import |
| `track` | ✅ | `AI_ML`, `BACKEND`, `FREELANCE`, `GENERAL` |
| `custom_hook` | No | 1-sentence personalized line |

---

## Tracks & Attachments

| Track | Templates | Attachment (place in `attachments/`) |
|---|---|---|
| `AI_ML` | `ai_ml_v1.txt`, `ai_ml_v2.txt` | `Resume_AI_ML.pdf` |
| `BACKEND` | `backend_v1.txt`, `backend_v2.txt` | `Resume_Backend.pdf` |
| `FREELANCE` | `freelance_v1.txt` | `Portfolio_OnePager.pdf` |
| `GENERAL` | `general_v1.txt`, `general_v2.txt` | `Resume_General.pdf` |

> **Attachment size**: Keep each PDF under 200 KB. The engine refuses to send anything larger.

---

## Commands

| Command | Description |
|---|---|
| `ff init` | Create / verify the SQLite database |
| `ff import <csv> -c <campaign>` | Import leads; deduplicates automatically |
| `ff validate -c <campaign>` | DNS/MX check every lead domain |
| `ff preview -c <campaign> -n 5` | Dry-run: render + display emails |
| `ff send -c <campaign>` | Live send with throttling |
| `ff send --test-to me@gmail.com` | Full pipeline test, all to your inbox |
| `ff status -c <campaign>` | Live stats table |
| `ff campaigns` | List all campaigns |

---

## Safety Features

- **MX validation** — dead domains never enter the send queue
- **Deduplication** — same email can't appear twice in a campaign
- **StrictUndefined Jinja2** — missing placeholders crash loudly before sending
- **Daily cap** (default 20/day) — stays well under Gmail's limits
- **3–7 min jitter delay** — human-like pacing
- **Business hours guard** — Mon–Fri 9:30 AM – 5:30 PM IST only
- **Bounce circuit breaker** — halts if bounce rate exceeds 10 %
- **Crash-safe checkpointing** — WAL-mode SQLite updated after every send
- **Graceful Ctrl+C** — safe to interrupt mid-run

---

## Project Structure

```
FF/
├── main.py              CLI entry point (ff import / validate / preview / send / status)
├── config.py            All tunables: caps, delays, track map, paths
├── requirements.txt
├── .env.example         → copy to .env, never commit .env
├── .gitignore
├── core/
│   ├── validator.py     CSV parsing + DNS/MX checks
│   ├── renderer.py      Jinja2 rendering + variant rotation
│   ├── mailer.py        Gmail SMTP/SSL transport
│   └── scheduler.py     Throttling, jitter, business-hours guard
├── db/
│   └── database.py      SQLite schema + all DB operations
├── templates/           Jinja2 plain-text email templates (edit these!)
│   ├── ai_ml_v1.txt
│   ├── ai_ml_v2.txt
│   ├── backend_v1.txt
│   ├── backend_v2.txt
│   ├── freelance_v1.txt
│   ├── general_v1.txt
│   └── general_v2.txt
├── attachments/         Your PDF résumés (gitignored)
└── data/
    ├── leads.csv        Sample input
    └── outreach.db      SQLite state (gitignored)
```

---

## Roadmap

### Phase 1 (MVP) ✅ — this repo
CLI, SMTP, Jinja2 templates, MX validation, SQLite checkpointing, dry-run mode

### Phase 2 — Production Reliability
- [ ] Migrate transport to Gmail API (OAuth2)
- [ ] Business-hours scheduler (auto-pause overnight)
- [ ] IMAP bounce/reply watcher + auto-status update
- [ ] Bounce circuit breaker (Phase 1 has rate check; Phase 2 adds live IMAP polling)
- [ ] Threaded follow-up automation (In-Reply-To headers)

### Phase 3 — AI Layer + Web Dashboard
- [ ] Gemini API hook generator (company URL → 1-line personalized hook)
- [ ] FastAPI backend + Vite/React dashboard
- [ ] CSV upload, MX health inspector, reply-rate charts
- [ ] GitHub showcase packaging

---

## Gmail App Password Setup

1. Go to [myaccount.google.com/security](https://myaccount.google.com/security)
2. Enable **2-Step Verification** (required)
3. Search for **App Passwords**
4. Create one for "Mail" → "Windows Computer"
5. Copy the 16-character password into `.env` as `GMAIL_APP_PASSWORD`

> **Never put the App Password in your code or push it to GitHub.**
