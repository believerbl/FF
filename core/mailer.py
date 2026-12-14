"""
core/mailer.py — Gmail SMTP transport with plain-text + optional PDF attachment.
"""

import os
import smtplib
import email.utils
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv
from rich.console import Console

load_dotenv()
console = Console()

GMAIL_ADDRESS  = os.getenv("GMAIL_ADDRESS", "")
GMAIL_APP_PASS = os.getenv("GMAIL_APP_PASSWORD", "")


def _build_message(
    *,
    to_address:  str,
    subject:     str,
    body:        str,
    attachment:  Path | None = None,
) -> tuple[EmailMessage, str]:
    """
    Build an EmailMessage.
    Returns (message_object, message_id_string).
    """
    if not GMAIL_ADDRESS:
        raise EnvironmentError(
            "GMAIL_ADDRESS not set. Add it to your .env file."
        )

    msg_id = email.utils.make_msgid(domain=GMAIL_ADDRESS.split("@")[-1])

    msg = EmailMessage()
    msg["From"]       = GMAIL_ADDRESS
    msg["To"]         = to_address
    msg["Subject"]    = subject
    msg["Message-ID"] = msg_id
    msg["Date"]       = email.utils.formatdate(localtime=True)

    msg.set_content(body)   # plain text only — no HTML

    if attachment and attachment.exists():
        with open(attachment, "rb") as fh:
            msg.add_attachment(
                fh.read(),
                maintype="application",
                subtype="pdf",
                filename=attachment.name,
            )

    return msg, msg_id


def send_email(
    *,
    to_address:  str,
    subject:     str,
    body:        str,
    attachment:  Path | None = None,
    test_to:     str | None  = None,  # redirect target for --test-to flag
) -> str:
    """
    Send one email via Gmail SMTP/SSL.
    Returns the Message-ID on success.
    Raises on any SMTP error.
    """
    if not GMAIL_APP_PASS:
        raise EnvironmentError(
            "GMAIL_APP_PASSWORD not set. Create a Google App Password "
            "and add it to your .env file."
        )

    actual_to = test_to if test_to else to_address
    msg, msg_id = _build_message(
        to_address=actual_to,
        subject=subject,
        body=body,
        attachment=attachment,
    )

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(GMAIL_ADDRESS, GMAIL_APP_PASS)
        smtp.send_message(msg)

    return msg_id
