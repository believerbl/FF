"""
core/renderer.py — Jinja2 template rendering with strict undefined + variant rotation.
"""

from pathlib import Path
import jinja2

from config import TEMPLATES_DIR, TRACK_MAP, ATTACHMENTS_DIR, MAX_ATTACHMENT_BYTES
from rich.console import Console

console = Console()

# Fail loudly if any placeholder is missing in a template
_jinja_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)),
    undefined=jinja2.StrictUndefined,
    keep_trailing_newline=True,
)


def _get_template_name(track: str, lead_id: int) -> str:
    """Pick a variant by cycling through the list (lead_id % len)."""
    variants = TRACK_MAP.get(track, TRACK_MAP["GENERAL"])["templates"]
    return variants[lead_id % len(variants)]


def render_email(lead: dict, lead_id: int) -> dict:
    """
    Render subject + body for a lead.
    Returns {subject, body, template_name}.
    Raises jinja2.UndefinedError if any placeholder is unresolved.
    """
    track = lead.get("track", "GENERAL").upper()
    template_name = _get_template_name(track, lead_id)

    try:
        tmpl = _jinja_env.get_template(template_name)
    except jinja2.TemplateNotFound:
        raise FileNotFoundError(
            f"Template '{template_name}' not found in {TEMPLATES_DIR}. "
            f"Create it or add it to TRACK_MAP."
        )

    context = {
        "company_name": lead.get("company_name", ""),
        "contact_name": lead.get("contact_name", "Hiring Team"),
        "track":        track,
        "custom_hook":  lead.get("custom_hook") or "",
        "role":         track.replace("_", " ").title(),
    }

    rendered = tmpl.render(**context)

    # First non-empty line is the Subject:, rest is body
    lines = rendered.strip().splitlines()
    subject_line = ""
    body_lines   = []

    for i, line in enumerate(lines):
        if line.startswith("Subject:"):
            subject_line = line.replace("Subject:", "", 1).strip()
            body_lines   = lines[i + 1:]
            break
    else:
        # Template has no Subject: prefix — use first line
        subject_line = lines[0] if lines else "(no subject)"
        body_lines   = lines[1:]

    body = "\n".join(body_lines).strip()

    return {
        "subject":       subject_line,
        "body":          body,
        "template_name": template_name,
    }


def resolve_attachment(track: str) -> Path | None:
    """
    Return the absolute Path to the PDF for this track, or None.
    Raises ValueError if the attachment is missing or too large.
    """
    att_name = TRACK_MAP.get(track.upper(), TRACK_MAP["GENERAL"]).get("attachment")
    if not att_name:
        return None

    path = ATTACHMENTS_DIR / att_name
    if not path.exists():
        console.print(
            f"[yellow]  ⚠ Attachment not found:[/] {path}  (email will be sent without it)"
        )
        return None

    size = path.stat().st_size
    if size > MAX_ATTACHMENT_BYTES:
        raise ValueError(
            f"Attachment too large: {path.name} is {size // 1024} KB "
            f"(max {MAX_ATTACHMENT_BYTES // 1024} KB). Compress it first."
        )

    return path
