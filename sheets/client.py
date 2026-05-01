"""
Google Sheets client.
Manages all read/write operations across the six campaign tabs.
"""
from __future__ import annotations
import gspread
from google.oauth2.service_account import Credentials

from config import settings
from models import Lead, EmailVariant, SentEmail, CampaignRun

_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

TAB_LEADS = "Leads"
TAB_VARIANTS = "Variants"
TAB_SENT = "Sent Emails"
TAB_QUEUE = "Email Queue"
TAB_ANALYTICS = "Analytics"
TAB_CAMPAIGN_LOG = "Campaign Log"


class SheetsClient:
    def __init__(self):
        creds = Credentials.from_service_account_file(
            settings.google_service_account_json, scopes=_SCOPES
        )
        self._gc = gspread.authorize(creds)
        self._spreadsheet = self._gc.open_by_key(settings.google_sheets_id)
        self._ensure_tabs()

    # ── leads ──────────────────────────────────────────────────────────────

    def append_leads(self, leads: list[Lead]) -> None:
        ws = self._ws(TAB_LEADS)
        rows = [lead.to_row() for lead in leads]
        ws.append_rows(rows, value_input_option="RAW")

    def get_leads(self) -> list[dict]:
        ws = self._ws(TAB_LEADS)
        return ws.get_all_records()

    def update_lead_field(self, lead_id: str, field: str, value: str) -> None:
        ws = self._ws(TAB_LEADS)
        records = ws.get_all_records()
        headers = ws.row_values(1)
        if field not in headers:
            return
        col = headers.index(field) + 1
        for i, row in enumerate(records, start=2):
            if row.get("id") == lead_id:
                ws.update_cell(i, col, value)
                return

    # ── variants ───────────────────────────────────────────────────────────

    def upsert_variant(self, variant: EmailVariant) -> None:
        ws = self._ws(TAB_VARIANTS)
        records = ws.get_all_records()
        for i, row in enumerate(records, start=2):
            if row.get("id") == variant.id:
                ws.update(f"A{i}", [variant.to_row()])
                return
        ws.append_rows([variant.to_row()], value_input_option="RAW")

    def get_variants(self) -> list[dict]:
        ws = self._ws(TAB_VARIANTS)
        return ws.get_all_records()

    def increment_variant_sends(self, variant_id: str) -> None:
        self._increment_variant_counter(variant_id, "sends")

    def increment_variant_replies(self, variant_id: str) -> None:
        self._increment_variant_counter(variant_id, "replies")

    def _increment_variant_counter(self, variant_id: str, col_name: str) -> None:
        ws = self._ws(TAB_VARIANTS)
        records = ws.get_all_records()
        headers = ws.row_values(1)
        col = headers.index(col_name) + 1
        for i, row in enumerate(records, start=2):
            if row.get("id") == variant_id:
                current = int(row.get(col_name, 0))
                ws.update_cell(i, col, current + 1)
                # update reply_rate
                if "reply_rate" in headers:
                    sends = int(row.get("sends", 0)) + (1 if col_name == "sends" else 0)
                    replies = int(row.get("replies", 0)) + (1 if col_name == "replies" else 0)
                    rate_col = headers.index("reply_rate") + 1
                    ws.update_cell(i, rate_col, round(replies / sends, 4) if sends else 0)
                return

    # ── sent emails ────────────────────────────────────────────────────────

    def log_sent_email(self, sent: SentEmail) -> None:
        ws = self._ws(TAB_SENT)
        ws.append_rows([sent.to_row()], value_input_option="RAW")

    def get_sent_emails(self) -> list[dict]:
        ws = self._ws(TAB_SENT)
        return ws.get_all_records()

    def mark_replied(self, sent_id: str, replied_at: str) -> None:
        ws = self._ws(TAB_SENT)
        records = ws.get_all_records()
        headers = ws.row_values(1)
        replied_col = headers.index("replied") + 1
        replied_at_col = headers.index("replied_at") + 1
        for i, row in enumerate(records, start=2):
            if row.get("id") == sent_id:
                ws.update_cell(i, replied_col, True)
                ws.update_cell(i, replied_at_col, replied_at)
                return

    # ── email queue ────────────────────────────────────────────────────────

    def queue_email(self, row: list) -> None:
        ws = self._ws(TAB_QUEUE)
        ws.append_rows([row], value_input_option="RAW")

    def get_queued_emails(self) -> list[dict]:
        ws = self._ws(TAB_QUEUE)
        return ws.get_all_records()

    def clear_queue(self) -> None:
        ws = self._ws(TAB_QUEUE)
        ws.clear()
        ws.append_row(["lead_id", "variant_id", "to_address", "subject", "body"])

    # ── campaign log ───────────────────────────────────────────────────────

    def log_campaign(self, run: CampaignRun) -> None:
        ws = self._ws(TAB_CAMPAIGN_LOG)
        ws.append_rows([run.to_row()], value_input_option="RAW")

    def update_campaign(self, run: CampaignRun) -> None:
        ws = self._ws(TAB_CAMPAIGN_LOG)
        records = ws.get_all_records()
        for i, row in enumerate(records, start=2):
            if row.get("id") == run.id:
                ws.update(f"A{i}", [run.to_row()])
                return

    # ── analytics ──────────────────────────────────────────────────────────

    def write_analytics(self, rows: list[list]) -> None:
        ws = self._ws(TAB_ANALYTICS)
        ws.clear()
        if rows:
            ws.update("A1", rows)

    # ── internals ──────────────────────────────────────────────────────────

    def _ws(self, title: str) -> gspread.Worksheet:
        return self._spreadsheet.worksheet(title)

    def _ensure_tabs(self) -> None:
        existing = {ws.title for ws in self._spreadsheet.worksheets()}
        tab_headers = {
            TAB_LEADS: Lead.headers(),
            TAB_VARIANTS: EmailVariant.headers(),
            TAB_SENT: SentEmail.headers(),
            TAB_QUEUE: ["lead_id", "variant_id", "to_address", "subject", "body"],
            TAB_ANALYTICS: ["variant_id", "name", "sends", "replies", "reply_rate", "updated_at"],
            TAB_CAMPAIGN_LOG: CampaignRun.headers(),
        }
        for title, headers in tab_headers.items():
            if title not in existing:
                ws = self._spreadsheet.add_worksheet(title=title, rows=1000, cols=len(headers))
                ws.append_row(headers)
