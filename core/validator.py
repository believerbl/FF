"""
core/validator.py — Lead ingestion, hygiene checks, and DNS/MX validation.
"""

import csv
import re
import socket
from pathlib import Path

import dns.resolver
import dns.exception
from rich.console import Console
from rich.progress import track as rich_track

from config import DNS_TIMEOUT_SEC, KNOWN_TYPO_DOMAINS
import db.database as db

console = Console()

# ─── Basic email regex (deliberately simple — DNS is the real gate) ───────────
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _is_valid_syntax(email: str) -> bool:
    return bool(_EMAIL_RE.match(email))


def _extract_domain(email: str) -> str:
    return email.split("@")[-1].lower()


def _has_mx_record(domain: str) -> bool:
    """Return True if domain has at least one MX record."""
    try:
        resolver = dns.resolver.Resolver()
        resolver.timeout = DNS_TIMEOUT_SEC
        resolver.lifetime = DNS_TIMEOUT_SEC
        answers = resolver.resolve(domain, "MX")
        return len(answers) > 0
    except (dns.exception.DNSException, socket.error):
        return False


# ─── CSV import ───────────────────────────────────────────────────────────────

REQUIRED_COLS = {"company_name", "email", "track"}

def import_leads(csv_path: Path, campaign_id: int) -> dict:
    """
    Parse a CSV file and upsert all leads into SQLite.
    Returns a summary dict: {inserted, skipped_dup, skipped_bad}.
    """
    if not csv_path.exists():
        raise FileNotFoundError(f"CSV not found: {csv_path}")

    inserted = skipped_dup = skipped_bad = 0

    with open(csv_path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)

        missing = REQUIRED_COLS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"CSV is missing required columns: {missing}")

        rows = list(reader)

    for row in rows:
        email = (row.get("email") or "").strip().lower()
        company = (row.get("company_name") or "").strip()
        contact = (row.get("contact_name") or "").strip() or "Hiring Team"
        track   = (row.get("track") or "GENERAL").strip().upper()
        hook    = (row.get("custom_hook") or "").strip() or None

        if not company:
            console.print(f"[yellow]  ⚠ Missing company_name, skipping:[/] {email!r}")
            skipped_bad += 1
            continue

        # --- syntax guard ---
        if not email or not _is_valid_syntax(email):
            console.print(f"[yellow]  ⚠ Bad syntax, skipping:[/] {email!r}")
            skipped_bad += 1
            continue

        domain = _extract_domain(email)
        if domain in KNOWN_TYPO_DOMAINS:
            console.print(f"[yellow]  ⚠ Known typo domain, skipping:[/] {email!r}")
            skipped_bad += 1
            continue

        lead_id, was_inserted = db.upsert_lead(
            campaign_id, company, contact, email, track, hook
        )
        if was_inserted:
            inserted += 1
        else:
            skipped_dup += 1

    return {"inserted": inserted, "skipped_dup": skipped_dup, "skipped_bad": skipped_bad}


# ─── MX validation pass ───────────────────────────────────────────────────────

def validate_mx(campaign_id: int, skip_cache: bool = False) -> dict:
    """
    For every PENDING lead in this campaign, run a DNS MX check and update DB.
    Returns {valid, invalid}.
    """
    leads = db.get_all_leads(campaign_id)
    # Only process leads that haven't been checked yet (mx_valid == 0) unless skip_cache
    to_check = [l for l in leads if skip_cache or l["mx_valid"] == 0]

    valid = invalid = 0

    for lead in rich_track(to_check, description="[cyan]Checking MX records…"):
        domain = _extract_domain(lead["email"])
        ok = _has_mx_record(domain)
        db.mark_mx(lead["id"], ok)
        if ok:
            valid += 1
        else:
            invalid += 1
            console.print(f"[red]  ✗ No MX:[/] {lead['email']}  ({domain})")

    return {"valid": valid, "invalid": invalid}
