"""
Thompson Sampling A/B test optimizer.

Each email variant is modelled as a Beta(alpha, beta) distribution where:
  alpha = replies + 1   (successes + Laplace smoothing)
  beta  = (sends - replies) + 1   (failures + smoothing)

When selecting a variant for a new send, we sample from each distribution
and pick the variant with the highest sample. This naturally balances
exploration (low-data variants) with exploitation (high performers).

A new "evolved" variant is introduced whenever:
  - At least MIN_SENDS_FOR_EVOLUTION total sends have occurred
  - The top variant has a statistically significant lead over the rest
  - MAX_VARIANTS has not been reached
"""
from __future__ import annotations
import math
from datetime import datetime, timezone

import numpy as np
from scipy import stats

from models import EmailVariant
from config import settings

MIN_SENDS_FOR_EVOLUTION = 30
EVOLUTION_SIGNIFICANCE = 0.90
MAX_VARIANTS = 10
DEFAULT_VARIANTS: list[dict] = [
    {
        "name": "direct_question",
        "subject_template": "Quick question about {business_name}",
        "body_template": (
            "Hi,\n\nI came across {business_name} while researching {segment} businesses in {location} "
            "and had a quick question.\n\nAre you currently looking for ways to attract more customers online? "
            "I help businesses like yours do exactly that — happy to share what's working.\n\n"
            "Would a 10-minute chat this week work for you?\n\n{sender_name}"
        ),
        "persona_target": "owner",
        "business_type_filter": "",
    },
    {
        "name": "compliment_hook",
        "subject_template": "Noticed something about {business_name}",
        "body_template": (
            "Hi,\n\nI was looking at {business_name} and noticed you have great reviews — "
            "that's genuinely rare for a {segment} business in {location}.\n\n"
            "I work with local businesses to turn that reputation into more inbound leads. "
            "It doesn't take much, and results show up fast.\n\n"
            "Would you be open to a quick call to see if it could work for you?\n\n{sender_name}"
        ),
        "persona_target": "owner",
        "business_type_filter": "",
    },
    {
        "name": "problem_agitate",
        "subject_template": "Most {segment} owners miss this",
        "body_template": (
            "Hi,\n\nRunning a {segment} business in {location} is tough — "
            "most of the foot traffic goes to whoever shows up first online, "
            "not necessarily the best option.\n\n"
            "{business_name} is clearly doing something right with {rating} stars, "
            "but there's likely a gap between your reputation and your online visibility.\n\n"
            "I fix that. Want to see a quick audit of where you're missing out?\n\n{sender_name}"
        ),
        "persona_target": "owner",
        "business_type_filter": "",
    },
]


class ABOptimizer:
    def __init__(self, variants: list[EmailVariant]):
        self.variants = variants

    @classmethod
    def from_sheet_records(cls, records: list[dict]) -> "ABOptimizer":
        variants = [
            EmailVariant(
                id=r["id"],
                name=r["name"],
                subject_template=r["subject_template"],
                body_template=r["body_template"],
                persona_target=r.get("persona_target", ""),
                business_type_filter=r.get("business_type_filter", ""),
                sends=int(r.get("sends", 0)),
                replies=int(r.get("replies", 0)),
                created_at=r.get("created_at", ""),
            )
            for r in records
        ]
        return cls(variants)

    def select_variant(self, segment: str = "") -> EmailVariant:
        """Pick the best variant for a new send using Thompson Sampling."""
        candidates = self._filter_candidates(segment)
        if not candidates:
            candidates = self.variants

        samples = np.array([
            np.random.beta(v.replies + 1, max(v.sends - v.replies, 0) + 1)
            for v in candidates
        ])
        return candidates[int(np.argmax(samples))]

    def should_evolve(self) -> bool:
        total_sends = sum(v.sends for v in self.variants)
        if total_sends < MIN_SENDS_FOR_EVOLUTION:
            return False
        if len(self.variants) >= MAX_VARIANTS:
            return False
        return self._top_variant_is_significant()

    def top_variants(self, n: int = 3) -> list[EmailVariant]:
        return sorted(self.variants, key=lambda v: v.reply_rate, reverse=True)[:n]

    def analytics_rows(self) -> list[list]:
        headers = [["variant_id", "name", "sends", "replies", "reply_rate", "updated_at"]]
        now = datetime.now(timezone.utc).isoformat()
        rows = [
            [v.id, v.name, v.sends, v.replies, round(v.reply_rate, 4), now]
            for v in sorted(self.variants, key=lambda x: x.reply_rate, reverse=True)
        ]
        return headers + rows

    def _filter_candidates(self, segment: str) -> list[EmailVariant]:
        if not segment:
            return self.variants
        filtered = [
            v for v in self.variants
            if not v.business_type_filter or v.business_type_filter == segment
        ]
        return filtered or self.variants

    def _top_variant_is_significant(self) -> bool:
        sorted_v = sorted(self.variants, key=lambda v: v.reply_rate, reverse=True)
        if len(sorted_v) < 2:
            return False
        best = sorted_v[0]
        second = sorted_v[1]
        if best.sends < 10:
            return False

        # Chi-squared test between best and second-best
        contingency = [
            [best.replies, best.sends - best.replies],
            [second.replies, second.sends - second.replies],
        ]
        if contingency[1][0] == 0:
            return False
        _, p_value, _, _ = stats.chi2_contingency(contingency, correction=False)
        return (1 - p_value) >= EVOLUTION_SIGNIFICANCE


def default_variants() -> list[EmailVariant]:
    return [EmailVariant(**d) for d in DEFAULT_VARIANTS]
