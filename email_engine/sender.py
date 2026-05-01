"""
Gmail API sender.
Sends emails via the authenticated Gmail account and returns the thread ID
and message ID needed for reply tracking.
"""
from __future__ import annotations
import base64
import os
import pickle
from email.mime.text import MIMEText

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from config import settings

_SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.modify",
]


def _get_service():
    creds = None
    token_path = settings.gmail_token_json

    if os.path.exists(token_path):
        with open(token_path, "rb") as f:
            creds = pickle.load(f)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                settings.gmail_credentials_json, _SCOPES
            )
            creds = flow.run_local_server(port=0)
        os.makedirs(os.path.dirname(token_path), exist_ok=True)
        with open(token_path, "wb") as f:
            pickle.dump(creds, f)

    return build("gmail", "v1", credentials=creds)


class GmailSender:
    def __init__(self):
        self._service = _get_service()

    def send(self, to: str, subject: str, body: str) -> tuple[str, str]:
        """
        Sends an email and returns (thread_id, message_id).
        """
        msg = MIMEText(body, "plain")
        msg["to"] = to
        msg["from"] = settings.gmail_sender_email
        msg["subject"] = subject

        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
        result = (
            self._service.users()
            .messages()
            .send(userId="me", body={"raw": raw})
            .execute()
        )
        return result.get("threadId", ""), result.get("id", "")
