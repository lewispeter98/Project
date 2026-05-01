"""
Main orchestration pipeline.

Commands (via CLI):
  python pipeline.py auth              -- run Gmail OAuth flow
  python pipeline.py scrape            -- scrape + enrich + segment leads
  python pipeline.py send              -- generate + send emails for queued/new leads
  python pipeline.py track             -- check Gmail for replies
  python pipeline.py evolve            -- analyse performance & add new variant if justified
  python pipeline.py run               -- full pipeline (scrape → send → track)
  python pipeline.py analytics         -- print and write analytics to Sheets
"""
from __future__ import annotations
import sys
import time
from datetime import datetime, timezone

import click
from rich.console import Console
from rich.table import Table

from config import settings
from models import Lead, SentEmail, CampaignRun
from scrapers.maps import GoogleMapsScraper
from scrapers.enricher import WebEnricher
from segmentation import segment_leads
from sheets.client import SheetsClient
from email_engine.generator import generate_email, generate_evolved_variant
from email_engine.sender import GmailSender
from email_engine.tracker import ReplyTracker
from ab_testing.optimizer import ABOptimizer, default_variants

console = Console()


@click.group()
def cli():
    pass


@cli.command()
def auth():
    """Run the Gmail OAuth flow (required once before first use)."""
    from email_engine.sender import _get_service
    _get_service()
    console.print("[green]Gmail authentication successful.[/green]")


@cli.command()
@click.option("--query", "-q", required=True, help="Search query, e.g. 'plumbers'")
@click.option("--location", "-l", required=True, help="City or area, e.g. 'Austin, TX'")
@click.option("--segments", "-s", default="", help="Comma-separated segments to keep, e.g. 'restaurant,salon_spa'")
@click.option("--max", "max_leads", default=0, type=int, help="Max leads (default from .env)")
def scrape(query: str, location: str, segments: str, max_leads: int):
    """Scrape Google Maps, enrich websites, segment, and store leads."""
    sheets = SheetsClient()
    run = CampaignRun(query=query, location=location)
    sheets.log_campaign(run)

    console.print(f"[cyan]Searching Google Maps:[/cyan] {query} in {location}")
    scraper = GoogleMapsScraper()
    max_n = max_leads or settings.max_leads_per_run
    leads = scraper.search(query, location, max_results=max_n)
    run.leads_found = len(leads)
    console.print(f"  Found {len(leads)} places")

    allowed = [s.strip() for s in segments.split(",") if s.strip()] if segments else None
    leads = segment_leads(leads, allowed_segments=allowed)
    console.print(f"  After segmentation: {len(leads)} leads")

    enricher = WebEnricher()
    with console.status("Enriching websites…"):
        for lead in leads:
            if lead.website or lead.email:
                lead = enricher.enrich(lead)
    enriched_count = sum(1 for l in leads if l.email)
    run.leads_enriched = enriched_count
    console.print(f"  Emails found: {enriched_count}/{len(leads)}")

    # Filter to only leads with an email address
    sendable = [l for l in leads if l.email]
    sheets.append_leads(sendable)

    run.status = "scraped"
    run.finished_at = datetime.now(timezone.utc).isoformat()
    sheets.update_campaign(run)
    console.print(f"[green]Stored {len(sendable)} leads with emails.[/green]")


@cli.command()
@click.option("--sender-name", default="Alex", help="First name used in email sign-off")
@click.option("--sender-company", default="", help="Your company name (optional)")
@click.option("--value-prop", default="", help="One-line value proposition")
@click.option("--limit", default=0, type=int, help="Max emails to send this run")
def send(sender_name: str, sender_company: str, value_prop: str, limit: int):
    """Generate personalised emails and send to leads."""
    sheets = SheetsClient()
    gmail = GmailSender()

    # Load or seed variants
    variant_records = sheets.get_variants()
    if not variant_records:
        for v in default_variants():
            sheets.upsert_variant(v)
        variant_records = sheets.get_variants()

    optimizer = ABOptimizer.from_sheet_records(variant_records)

    # Load leads without a sent email yet
    all_leads = sheets.get_leads()
    sent_lead_ids = {r["lead_id"] for r in sheets.get_sent_emails()}
    pending = [
        _row_to_lead(r) for r in all_leads
        if r.get("email") and r["id"] not in sent_lead_ids
    ]

    daily_limit = limit or settings.daily_send_limit
    batch = pending[:daily_limit]

    if not batch:
        console.print("No pending leads to email.")
        return

    console.print(f"[cyan]Sending {len(batch)} emails…[/cyan]")

    table = Table("Business", "Email", "Variant", "Status")
    sent_count = 0

    for lead in batch:
        variant = optimizer.select_variant(segment=lead.segment)
        subject, body = generate_email(
            lead, variant,
            sender_name=sender_name,
            sender_company=sender_company,
            value_prop=value_prop,
        )
        try:
            thread_id, msg_id = gmail.send(lead.email, subject, body)
            sent = SentEmail(
                lead_id=lead.id,
                variant_id=variant.id,
                to_address=lead.email,
                subject=subject,
                body=body,
                gmail_thread_id=thread_id,
                gmail_message_id=msg_id,
            )
            sheets.log_sent_email(sent)
            sheets.increment_variant_sends(variant.id)
            table.add_row(lead.name, lead.email, variant.name, "[green]sent[/green]")
            sent_count += 1
        except Exception as exc:
            table.add_row(lead.name, lead.email, variant.name, f"[red]failed: {exc}[/red]")

        time.sleep(1.5)  # polite sending rate

    console.print(table)
    console.print(f"[green]Sent {sent_count}/{len(batch)} emails.[/green]")


@cli.command()
def track():
    """Check Gmail for replies and update Sheets."""
    sheets = SheetsClient()
    tracker = ReplyTracker(sheets)
    with console.status("Checking for replies…"):
        new_replies = tracker.check_replies()
    console.print(f"[green]New replies found: {new_replies}[/green]")


@cli.command()
def evolve():
    """Analyse A/B performance and introduce a new evolved variant if warranted."""
    sheets = SheetsClient()
    variant_records = sheets.get_variants()
    if not variant_records:
        console.print("No variants to analyse yet.")
        return

    optimizer = ABOptimizer.from_sheet_records(variant_records)

    console.print("[cyan]Current variant performance:[/cyan]")
    for v in optimizer.top_variants(n=len(optimizer.variants)):
        console.print(f"  {v.name}: {v.sends} sends, {v.replies} replies, {v.reply_rate:.1%} reply rate")

    if optimizer.should_evolve():
        console.print("[yellow]Generating evolved variant…[/yellow]")
        new_variant = generate_evolved_variant(optimizer.top_variants(3))
        sheets.upsert_variant(new_variant)
        console.print(f"[green]New variant added:[/green] '{new_variant.name}'")
    else:
        total = sum(v.sends for v in optimizer.variants)
        console.print(f"Evolution not triggered yet. Total sends: {total} (need {30}+ with clear winner).")

    sheets.write_analytics(optimizer.analytics_rows())


@cli.command()
@click.option("--query", "-q", required=True)
@click.option("--location", "-l", required=True)
@click.option("--segments", "-s", default="")
@click.option("--sender-name", default="Alex")
@click.option("--sender-company", default="")
@click.option("--value-prop", default="")
@click.option("--limit", default=0, type=int)
@click.pass_context
def run(ctx, query, location, segments, sender_name, sender_company, value_prop, limit):
    """Full pipeline: scrape → send → track → evolve."""
    ctx.invoke(scrape, query=query, location=location, segments=segments)
    ctx.invoke(send, sender_name=sender_name, sender_company=sender_company,
               value_prop=value_prop, limit=limit)
    ctx.invoke(track)
    ctx.invoke(evolve)


@cli.command()
def analytics():
    """Print analytics table and refresh the Analytics sheet tab."""
    sheets = SheetsClient()
    variant_records = sheets.get_variants()
    if not variant_records:
        console.print("No data yet.")
        return

    optimizer = ABOptimizer.from_sheet_records(variant_records)
    sheets.write_analytics(optimizer.analytics_rows())

    table = Table("Variant", "Sends", "Replies", "Reply Rate")
    for v in optimizer.top_variants(n=len(optimizer.variants)):
        table.add_row(v.name, str(v.sends), str(v.replies), f"{v.reply_rate:.1%}")
    console.print(table)

    sent_rows = sheets.get_sent_emails()
    total_sent = len(sent_rows)
    total_replied = sum(1 for r in sent_rows if r.get("replied") in (True, "TRUE", "true", 1, "1"))
    console.print(
        f"\nOverall: {total_sent} sent, {total_replied} replies "
        f"({total_replied/total_sent:.1%} reply rate)" if total_sent else "\nNo emails sent yet."
    )


def _row_to_lead(row: dict) -> Lead:
    import ast
    social_raw = row.get("social_links", "{}")
    try:
        socials = ast.literal_eval(social_raw) if isinstance(social_raw, str) else {}
    except Exception:
        socials = {}
    return Lead(
        id=row["id"],
        name=row["name"],
        place_id=row.get("place_id", ""),
        address=row.get("address", ""),
        phone=row.get("phone", ""),
        website=row.get("website", ""),
        email=row.get("email", ""),
        business_types=row.get("business_types", "").split(",") if row.get("business_types") else [],
        rating=float(row.get("rating", 0)),
        review_count=int(row.get("review_count", 0)),
        social_links=socials,
        segment=row.get("segment", ""),
        created_at=row.get("created_at", ""),
    )


if __name__ == "__main__":
    cli()
