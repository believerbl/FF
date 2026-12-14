"""
main.py — Fast Forward (ff) CLI entry point.

Commands
--------
  ff init          Create / verify the SQLite database schema
  ff import        Parse a CSV and load leads into a campaign
  ff validate      Run DNS/MX checks on pending leads
  ff preview       Dry-run: render N emails and print to terminal
  ff send          Live send with throttling (use --test-to for safe testing)
  ff status        Print campaign stats
  ff campaigns     List all campaigns
"""

import signal
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel   import Panel
from rich.table   import Table
from rich import box

import db.database as db
from core.validator import import_leads, validate_mx
from core.renderer  import render_email, resolve_attachment
from core.mailer    import send_email
from core.scheduler import (
    is_business_hours,
    wait_for_business_hours,
    check_daily_cap,
    check_bounce_circuit_breaker,
    jitter_sleep,
)
from config import DATA_DIR, DAILY_SEND_CAP, MIN_DELAY_SEC, MAX_DELAY_SEC

app     = Console()
cli     = typer.Typer(
    name="ff",
    help="[bold green]Fast Forward[/] — Personalized Cold Outreach Engine",
    rich_markup_mode="rich",
    no_args_is_help=True,
)
console = Console()


# ─── Graceful Ctrl+C ─────────────────────────────────────────────────────────

def _sigint_handler(sig, frame):
    console.print("\n[bold yellow]  ⚡ Interrupted. All sends already logged — safe to resume.[/]")
    sys.exit(0)

signal.signal(signal.SIGINT, _sigint_handler)


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _require_campaign(name: str) -> db.sqlite3.Row:
    row = db.get_campaign(name)
    if not row:
        console.print(f"[red]Campaign '{name}' not found.[/] Run [bold]ff import[/] first.")
        raise typer.Exit(1)
    return row


# ═══════════════════════════════ COMMANDS ════════════════════════════════════

@cli.command()
def init():
    """Initialise (or re-verify) the SQLite database schema."""
    db.init_db()
    console.print(f"[green]✓ Database ready:[/] {db.DB_PATH}")


@cli.command("import")
def import_cmd(
    csv_file:  Path = typer.Argument(..., help="Path to leads CSV file"),
    campaign:  str  = typer.Option(...,  "--campaign", "-c", help="Campaign name (created if new)"),
    daily_cap: int  = typer.Option(DAILY_SEND_CAP, help="Max emails per day for this campaign"),
):
    """Import leads from a CSV file into a campaign."""
    db.init_db()

    # Get or create campaign
    row = db.get_campaign(campaign)
    if not row:
        cid = db.create_campaign(campaign, daily_cap, MIN_DELAY_SEC, MAX_DELAY_SEC)
        console.print(f"[green]✓ Created campaign[/] [bold]{campaign}[/] (id={cid})")
    else:
        cid = row["id"]
        console.print(f"[blue]ℹ Using existing campaign[/] [bold]{campaign}[/] (id={cid})")

    result = import_leads(csv_file, cid)
    console.print(
        f"\n[green]✓ Import complete:[/]  "
        f"[bold]{result['inserted']}[/] inserted  |  "
        f"[yellow]{result['skipped_dup']}[/] duplicates skipped  |  "
        f"[red]{result['skipped_bad']}[/] bad syntax skipped"
    )


@cli.command()
def validate(
    campaign: str  = typer.Option(..., "--campaign", "-c", help="Campaign name"),
    force:    bool = typer.Option(False, "--force", help="Re-check already-validated leads"),
):
    """Run DNS/MX validation on all pending leads."""
    row = _require_campaign(campaign)
    result = validate_mx(row["id"], skip_cache=force)
    console.print(
        f"\n[green]✓ MX check complete:[/]  "
        f"[bold]{result['valid']}[/] valid  |  "
        f"[red]{result['invalid']}[/] invalid (marked INVALID_DOMAIN)"
    )


@cli.command()
def preview(
    campaign: str = typer.Option(..., "--campaign", "-c", help="Campaign name"),
    limit:    int = typer.Option(5,  "--limit", "-n",   help="Number of emails to preview"),
    output:   Optional[Path] = typer.Option(None, "--output", "-o", help="Save preview to a text file"),
):
    """
    [bold]Dry-run[/]: render emails and display them — nothing is sent.
    Always run this before `ff send`.
    """
    row     = _require_campaign(campaign)
    leads   = db.get_pending_leads(row["id"])[:limit]

    if not leads:
        console.print("[yellow]No PENDING leads with valid MX to preview.[/]")
        raise typer.Exit(0)

    output_lines: list[str] = []

    for lead in leads:
        lead_dict = dict(lead)
        rendered  = render_email(lead_dict, lead["id"])
        att_path  = resolve_attachment(lead["track"])

        att_label = att_path.name if att_path else "(no attachment)"
        att_size  = f"{att_path.stat().st_size // 1024} KB" if att_path else ""

        panel_body = (
            f"[bold]To:[/]         {lead['email']}\n"
            f"[bold]Subject:[/]    {rendered['subject']}\n"
            f"[bold]Template:[/]   {rendered['template_name']}\n"
            f"[bold]Attachment:[/] {att_label}  {att_size}\n"
            f"\n"
            f"{rendered['body']}"
        )
        console.print(
            Panel(
                panel_body,
                title=f"[bold cyan]#{lead['id']} · {lead['company_name']}[/]",
                border_style="cyan",
                box=box.ROUNDED,
            )
        )

        if output:
            output_lines.append(
                f"=== #{lead['id']} {lead['company_name']} ===\n"
                f"To: {lead['email']}\n"
                f"Subject: {rendered['subject']}\n"
                f"Template: {rendered['template_name']}\n"
                f"Attachment: {att_label}\n\n"
                f"{rendered['body']}\n\n"
            )

    if output:
        output.write_text("\n".join(output_lines), encoding="utf-8")
        console.print(f"\n[green]✓ Preview saved to:[/] {output}")

    console.print(
        f"\n[bold yellow]⚠ This was a DRY RUN. Nothing was sent.[/]  "
        f"Run [bold]ff send[/] when ready."
    )


@cli.command()
def send(
    campaign:  str           = typer.Option(...,  "--campaign",  "-c", help="Campaign name"),
    test_to:   Optional[str] = typer.Option(None, "--test-to",          help="Redirect ALL emails to this address (safe testing)"),
    limit:     Optional[int] = typer.Option(None, "--limit",    "-n",  help="Max emails to send in this run"),
    no_hours:  bool          = typer.Option(False, "--no-hours",        help="Skip business-hours check (useful for testing)"),
):
    """
    Send emails to PENDING leads with smart throttling.
    Use [bold]--test-to your@email.com[/] for a full end-to-end test.
    """
    cam_row   = _require_campaign(campaign)
    campaign_id = cam_row["id"]

    if test_to:
        console.print(
            f"[bold yellow]⚠ TEST MODE — All emails redirected to:[/] {test_to}"
        )

    if not no_hours and not is_business_hours():
        console.print("[blue]ℹ Outside business hours. Waiting…[/]")
        wait_for_business_hours()

    if not test_to:
        if not check_daily_cap(campaign_id, cam_row["daily_limit"]):
            raise typer.Exit(0)

        if not check_bounce_circuit_breaker(campaign_id):
            raise typer.Exit(1)

    leads  = db.get_pending_leads(campaign_id)
    if limit:
        leads = leads[:limit]

    if not leads:
        console.print("[yellow]No PENDING leads with valid MX in this campaign.[/]")
        raise typer.Exit(0)

    console.print(f"\n[green]Starting send run:[/] {len(leads)} leads queued\n")
    sent_count = 0

    for i, lead in enumerate(leads):
        # Re-check guards on each iteration (skipped in --test-to mode)
        if not test_to:
            if not check_daily_cap(campaign_id, cam_row["daily_limit"]):
                break
            if not check_bounce_circuit_breaker(campaign_id):
                break
        if not no_hours and not is_business_hours():
            wait_for_business_hours()

        lead_dict = dict(lead)

        try:
            rendered = render_email(lead_dict, lead["id"])
            att_path = resolve_attachment(lead["track"])

            console.print(
                f"[cyan]  → #{lead['id']}[/] {lead['company_name']} "
                f"<{lead['email']}> | {rendered['subject']}"
            )

            msg_id = send_email(
                to_address = lead["email"],
                subject    = rendered["subject"],
                body       = rendered["body"],
                attachment = att_path,
                test_to    = test_to,
            )

            if test_to:
                console.print(
                    f"[green]     ✓ Test sent to {test_to}[/]  "
                    f"Message-ID: {msg_id[:30]}… [dim](DB untouched)[/]"
                )
            else:
                db.mark_sent(lead["id"], msg_id)
                db.log_send(
                    lead["id"],
                    rendered["subject"],
                    rendered["template_name"],
                    str(att_path) if att_path else None,
                )
                console.print(f"[green]     ✓ Sent[/]  Message-ID: {msg_id[:30]}…")
            sent_count += 1

        except Exception as exc:
            if not test_to:
                db.mark_failed(lead["id"], str(exc))
            console.print(f"[red]     ✗ FAILED:[/] {exc}")

        # Jitter sleep between sends (skip in test mode or after last lead)
        if not test_to and i < len(leads) - 1:
            jitter_sleep(cam_row["min_delay_sec"], cam_row["max_delay_sec"])

    console.print(f"\n[bold green]✓ Run complete.[/] Sent {sent_count} / {len(leads)} emails.")


@cli.command()
def status(
    campaign: str = typer.Option(..., "--campaign", "-c", help="Campaign name"),
):
    """Show a status table for a campaign."""
    row = _require_campaign(campaign)
    stats = db.get_lead_stats(row["id"])

    table = Table(title=f"Campaign: {campaign}", box=box.ROUNDED)
    table.add_column("Status",   style="bold")
    table.add_column("Count",    justify="right")

    status_colors = {
        "PENDING":        "white",
        "SENT":           "green",
        "BOUNCED":        "red",
        "REPLIED":        "bright_green",
        "INVALID_DOMAIN": "yellow",
        "FOLLOWUP_SENT":  "cyan",
        "OPTED_OUT":      "dim",
    }
    for s, n in stats.items():
        color = status_colors.get(s, "white")
        table.add_row(f"[{color}]{s}[/]", str(n))

    total = sum(stats.values())
    table.add_row("[bold]TOTAL[/]", f"[bold]{total}[/]")
    console.print(table)

    br = db.campaign_bounce_rate(row["id"])
    console.print(f"\nBounce rate: [{'red' if br > 0.1 else 'green'}]{br:.1%}[/]")


@cli.command()
def campaigns():
    """List all campaigns."""
    db.init_db()
    rows = db.list_campaigns()
    if not rows:
        console.print("[yellow]No campaigns found. Run [bold]ff import[/] first.[/]")
        return

    table = Table(title="All Campaigns", box=box.ROUNDED)
    table.add_column("ID",    justify="right", style="dim")
    table.add_column("Name",  style="bold")
    table.add_column("Status")
    table.add_column("Daily Cap", justify="right")
    table.add_column("Created At")

    for r in rows:
        table.add_row(str(r["id"]), r["name"], r["status"], str(r["daily_limit"]), r["created_at"])

    console.print(table)


if __name__ == "__main__":
    cli()
