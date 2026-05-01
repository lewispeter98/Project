from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
import uuid


def _uid() -> str:
    return str(uuid.uuid4())


@dataclass
class Lead:
    name: str
    place_id: str
    address: str
    phone: str = ""
    website: str = ""
    email: str = ""
    business_types: list[str] = field(default_factory=list)
    rating: float = 0.0
    review_count: int = 0
    social_links: dict[str, str] = field(default_factory=dict)
    segment: str = ""
    id: str = field(default_factory=_uid)
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_row(self) -> list:
        return [
            self.id,
            self.name,
            self.place_id,
            self.address,
            self.phone,
            self.website,
            self.email,
            ",".join(self.business_types),
            self.rating,
            self.review_count,
            str(self.social_links),
            self.segment,
            self.created_at,
        ]

    @classmethod
    def headers(cls) -> list[str]:
        return [
            "id", "name", "place_id", "address", "phone", "website", "email",
            "business_types", "rating", "review_count", "social_links", "segment", "created_at",
        ]


@dataclass
class EmailVariant:
    name: str
    subject_template: str
    body_template: str
    persona_target: str = ""
    business_type_filter: str = ""
    sends: int = 0
    replies: int = 0
    id: str = field(default_factory=_uid)
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    @property
    def reply_rate(self) -> float:
        return self.replies / self.sends if self.sends > 0 else 0.0

    def to_row(self) -> list:
        return [
            self.id,
            self.name,
            self.subject_template,
            self.body_template,
            self.persona_target,
            self.business_type_filter,
            self.sends,
            self.replies,
            round(self.reply_rate, 4),
            self.created_at,
        ]

    @classmethod
    def headers(cls) -> list[str]:
        return [
            "id", "name", "subject_template", "body_template",
            "persona_target", "business_type_filter",
            "sends", "replies", "reply_rate", "created_at",
        ]


@dataclass
class SentEmail:
    lead_id: str
    variant_id: str
    to_address: str
    subject: str
    body: str
    gmail_thread_id: str = ""
    gmail_message_id: str = ""
    replied: bool = False
    replied_at: str = ""
    opened: bool = False
    id: str = field(default_factory=_uid)
    sent_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_row(self) -> list:
        return [
            self.id,
            self.lead_id,
            self.variant_id,
            self.to_address,
            self.subject,
            self.body,
            self.gmail_thread_id,
            self.gmail_message_id,
            self.replied,
            self.replied_at,
            self.opened,
            self.sent_at,
        ]

    @classmethod
    def headers(cls) -> list[str]:
        return [
            "id", "lead_id", "variant_id", "to_address", "subject", "body",
            "gmail_thread_id", "gmail_message_id", "replied", "replied_at", "opened", "sent_at",
        ]


@dataclass
class CampaignRun:
    query: str
    location: str
    leads_found: int = 0
    leads_enriched: int = 0
    emails_sent: int = 0
    status: str = "running"
    id: str = field(default_factory=_uid)
    started_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    finished_at: str = ""

    def to_row(self) -> list:
        return [
            self.id, self.query, self.location, self.leads_found,
            self.leads_enriched, self.emails_sent, self.status,
            self.started_at, self.finished_at,
        ]

    @classmethod
    def headers(cls) -> list[str]:
        return [
            "id", "query", "location", "leads_found", "leads_enriched",
            "emails_sent", "status", "started_at", "finished_at",
        ]
