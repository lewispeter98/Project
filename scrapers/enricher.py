"""
Website enricher.
Visits a lead's website (or searches for it) to extract email addresses,
phone numbers, and social media profile links.
"""
from __future__ import annotations
import re
import httpx
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

from config import settings
from models import Lead

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_PHONE_RE = re.compile(r"(\+?[\d\s\-().]{7,20})")
_SOCIAL_PATTERNS = {
    "facebook": re.compile(r"facebook\.com/[\w.]+"),
    "instagram": re.compile(r"instagram\.com/[\w.]+"),
    "twitter": re.compile(r"(?:twitter|x)\.com/[\w.]+"),
    "linkedin": re.compile(r"linkedin\.com/(?:company|in)/[\w.\-]+"),
    "tiktok": re.compile(r"tiktok\.com/@[\w.]+"),
}

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; OutreachBot/1.0; +https://example.com)"
    )
}


class WebEnricher:
    def enrich(self, lead: Lead) -> Lead:
        if not lead.website:
            return lead
        try:
            html = self._fetch(lead.website)
        except Exception:
            return lead

        soup = BeautifulSoup(html, "html.parser")
        text = soup.get_text(" ", strip=True)
        raw = html

        if not lead.email:
            lead.email = self._extract_email(text, raw)

        if not lead.phone:
            lead.phone = self._extract_phone(text)

        for platform, pattern in _SOCIAL_PATTERNS.items():
            if platform not in lead.social_links:
                match = pattern.search(raw)
                if match:
                    lead.social_links[platform] = f"https://{match.group(0)}"

        # Follow /contact page if no email found yet
        if not lead.email:
            for href in self._contact_hrefs(soup, lead.website):
                try:
                    contact_html = self._fetch(href)
                    contact_text = BeautifulSoup(contact_html, "html.parser").get_text(" ", strip=True)
                    lead.email = self._extract_email(contact_text, contact_html)
                    if lead.email:
                        break
                except Exception:
                    continue

        return lead

    @retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=1, max=5))
    def _fetch(self, url: str) -> str:
        if not url.startswith("http"):
            url = "https://" + url
        with httpx.Client(
            follow_redirects=True,
            timeout=settings.enrichment_timeout,
            headers=_HEADERS,
        ) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.text

    def _extract_email(self, text: str, raw: str) -> str:
        matches = _EMAIL_RE.findall(raw)
        for email in matches:
            if not any(skip in email.lower() for skip in ("example", "domain", "email", "test", ".png", ".jpg")):
                return email.lower()
        return ""

    def _extract_phone(self, text: str) -> str:
        matches = _PHONE_RE.findall(text)
        for m in matches:
            digits = re.sub(r"\D", "", m)
            if 7 <= len(digits) <= 15:
                return m.strip()
        return ""

    def _contact_hrefs(self, soup: BeautifulSoup, base_url: str) -> list[str]:
        hrefs = []
        for a in soup.find_all("a", href=True):
            href: str = a["href"]
            lower = href.lower()
            if any(kw in lower for kw in ("contact", "about", "reach")):
                if href.startswith("http"):
                    hrefs.append(href)
                elif href.startswith("/"):
                    domain = re.match(r"https?://[^/]+", base_url)
                    if domain:
                        hrefs.append(domain.group(0) + href)
        return hrefs[:3]
