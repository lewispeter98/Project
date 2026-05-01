"""
Gmail reply tracker.
Polls Gmail for replies to previously sent threads and marks them
in Google Sheets.
"""
from __future__ import annotations
import os
import pickle
from datetime import datetime, timezone

from google.auth.transport.requests import Request
from googleapiclient.discovery import build

from config import settings
from sheets.client import SheetsClient


def _get_service():
    token_path = settings.gmail_token_json
    creds = None
    if os.path.exists(token_path):
        with open(token_path, "rb") as f:
            creds = pickle.load(f)
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    return build("gmail", "v1", credentials=creds)


class ReplyTracker:
    def __init__(self, sheets: SheetsClient):
        self._service = _get_service()
        self._sheets = sheets

    def check_replies(self) -> int:
        """
        Scans all sent emails that haven't been marked as replied.
        For each, checks Gmail thread for a reply from a different sender.
        Returns the count of newly discovered replies.
        """
        sent_rows = self._sheets.get_sent_emails()
        new_replies = 0

        for row in sent_rows:
            if row.get("replied") in (True, "TRUE", "true", 1, "1"):
                continue
            thread_id = row.get("gmail_thread_id", "")
            if not thread_id:
                continue

            if self._has_reply(thread_id, row.get("to_address", "")):
                replied_at = datetime.now(timezone.utc).isoformat()
                self._sheets.mark_replied(row["id"], replied_at)
                self._sheets.increment_variant_replies(row["variant_id"])
                new_replies += 1

        return new_replies

    def _has_reply(self, thread_id: str, original_recipient: str) -> bool:
        """
        A thread has a reply if it contains more than one message,
        or if any message in the thread was sent FROM the recipient.
        """
        try:
            thread = (
                self._service.users()
                .threads()
                .get(userId="me", id=thread_id, format="metadata")
                .execute()
            )
        except Exception:
            return False

        messages = thread.get("messages", [])
        if len(messages) <= 1:
            return False

        sender_email = settings.gmail_sender_email.lower()
        for msg in messages[1:]:
            headers = {
                h["name"].lower(): h["value"]
                for h in msg.get("payload", {}).get("headers", [])
            }
            from_header = headers.get("from", "").lower()
            if sender_email not in from_header:
                return True

        return False
