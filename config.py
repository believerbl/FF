"""
config.py — Central configuration for Fast Forward (ff)
All tunables live here; nothing is hardcoded in modules.
"""

import os
from pathlib import Path

# ─────────────────────────── Paths ───────────────────────────────────────────
BASE_DIR        = Path(__file__).parent
ATTACHMENTS_DIR = BASE_DIR / "attachments"
TEMPLATES_DIR   = BASE_DIR / "templates"
DATA_DIR        = BASE_DIR / "data"
DB_PATH         = DATA_DIR / "outreach.db"

# ─────────────────────────── Sending Limits ──────────────────────────────────
DAILY_SEND_CAP   = 20            # hard max emails per calendar day
MIN_DELAY_SEC    = 180           # 3 minutes minimum between sends
MAX_DELAY_SEC    = 420           # 7 minutes maximum between sends

# ─────────────────────────── Business Hours (IST) ────────────────────────────
# Only send Mon–Fri between these hours (24-h format)
BIZ_HOUR_START   = 9            # 09:30 AM
BIZ_MIN_START    = 30
BIZ_HOUR_END     = 17           # 05:30 PM
BIZ_MIN_END      = 30

# ─────────────────────────── DNS Validation ──────────────────────────────────
DNS_TIMEOUT_SEC  = 5

# Common domain typos to flag before even doing DNS
KNOWN_TYPO_DOMAINS = {
    "gamil.com",
    "gmai.com",
    "gmial.com",
    "yaho.com",
    "yahooo.com",
    "hotmial.com",
    "outlok.com",
}

# ─────────────────────────── Track → Template + Attachment Map ───────────────
# Each track maps to:
#   "templates" : list of .txt filenames (variants are rotated by lead_id % len)
#   "attachment": PDF filename inside attachments/ (None = no attachment)
TRACK_MAP: dict[str, dict] = {
    "AI_ML": {
        "templates":  ["ai_ml_v1.txt", "ai_ml_v2.txt"],
        "attachment": "Resume_AI_ML.pdf",
    },
    "BACKEND": {
        "templates":  ["backend_v1.txt", "backend_v2.txt"],
        "attachment": "Resume_Backend.pdf",
    },
    "FREELANCE": {
        "templates":  ["freelance_v1.txt"],
        "attachment": "Portfolio_OnePager.pdf",
    },
    "GENERAL": {
        "templates":  ["general_v1.txt", "general_v2.txt"],
        "attachment": "Resume_General.pdf",
    },
}

# ─────────────────────────── Attachment Guard ────────────────────────────────
MAX_ATTACHMENT_BYTES = 200 * 1024   # 200 KB

# ─────────────────────────── Follow-Up Settings ──────────────────────────────
FOLLOWUP_AFTER_BUSINESS_DAYS = 5   # days after SENT with no reply

# ─────────────────────────── Bounce Circuit Breaker ─────────────────────────
BOUNCE_RATE_THRESHOLD = 0.10        # halt campaign if bounce rate > 10 %

# ─────────────────────────── Gmail SMTP ──────────────────────────────────────
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465                     # SSL
