"""
Claude-powered personalised email generator.
Uses prompt caching for the system prompt to reduce token costs on batch runs.
"""
from __future__ import annotations
import anthropic
from models import Lead, EmailVariant
from config import settings

_CLIENT = anthropic.Anthropic(api_key=settings.anthropic_api_key)

_SYSTEM_PROMPT = """You are an expert B2B outreach copywriter.
Your job is to write short, personalised cold emails to local business owners.

Rules:
- Maximum 120 words in the body
- Sound human, not salesy or AI-generated
- Reference something specific about the business (name, type, location)
- One clear, low-friction call to action (e.g. "happy to hop on a 10-min call")
- No bullet points, no subject line fluff, no generic openers like "I hope this email finds you well"
- Sign off with the sender's first name only

Output format — return ONLY valid JSON with two keys:
  "subject": the email subject line (max 60 chars)
  "body": the full email body (plain text, include greeting and sign-off)
"""


def generate_email(
    lead: Lead,
    variant: EmailVariant,
    sender_name: str = "Alex",
    sender_company: str = "",
    value_prop: str = "",
) -> tuple[str, str]:
    """
    Returns (subject, body) for the given lead using the variant as a style guide.
    Falls back to template substitution if the API call fails.
    """
    try:
        subject, body = _generate_with_claude(lead, variant, sender_name, sender_company, value_prop)
    except Exception:
        subject, body = _template_fallback(lead, variant, sender_name)
    return subject, body


def _generate_with_claude(
    lead: Lead,
    variant: EmailVariant,
    sender_name: str,
    sender_company: str,
    value_prop: str,
) -> tuple[str, str]:
    prompt = f"""Business details:
- Name: {lead.name}
- Type: {lead.segment or ", ".join(lead.business_types[:3])}
- Location: {lead.address}
- Rating: {lead.rating} ({lead.review_count} reviews)
- Website: {lead.website or "unknown"}

Variant style guide:
- Persona target: {variant.persona_target or "business owner"}
- Subject template hint: {variant.subject_template}
- Body template hint: {variant.body_template}

Sender: {sender_name}{(" at " + sender_company) if sender_company else ""}
Value proposition: {value_prop or "helping local businesses grow their online presence"}

Write the email now."""

    response = _CLIENT.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=400,
        system=[
            {
                "type": "text",
                "text": _SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": prompt}],
    )

    import json
    text = response.content[0].text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        text = "\n".join(text.split("\n")[1:])
        if text.endswith("```"):
            text = text[:-3].strip()
    data = json.loads(text)
    return data["subject"], data["body"]


def _template_fallback(lead: Lead, variant: EmailVariant, sender_name: str) -> tuple[str, str]:
    subject = variant.subject_template.replace("{business_name}", lead.name)
    body = variant.body_template.replace("{business_name}", lead.name).replace(
        "{location}", lead.address.split(",")[0]
    ).replace("{sender_name}", sender_name)
    return subject, body


def generate_evolved_variant(top_variants: list[EmailVariant]) -> EmailVariant:
    """
    Asks Claude to synthesize the best-performing variants into a new challenger.
    Called by the A/B optimizer when it wants to introduce a new variant.
    """
    summaries = "\n".join(
        f"- '{v.name}' (reply rate {v.reply_rate:.1%}): subject='{v.subject_template}', body hint='{v.body_template[:120]}...'"
        for v in top_variants
    )
    prompt = f"""These email variants have been tested for cold outreach to local businesses.
Here are the top performers:
{summaries}

Analyse what's working and create ONE new variant that combines the best elements.
Return valid JSON with keys: name, subject_template, body_template, persona_target, business_type_filter
Keep subject_template and body_template as short template strings (use {{business_name}}, {{location}}, {{sender_name}} as placeholders).
"""
    response = _CLIENT.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=600,
        messages=[{"role": "user", "content": prompt}],
    )
    import json
    text = response.content[0].text.strip()
    if text.startswith("```"):
        text = "\n".join(text.split("\n")[1:])
        if text.endswith("```"):
            text = text[:-3].strip()
    data = json.loads(text)
    return EmailVariant(
        name=data.get("name", "evolved_variant"),
        subject_template=data.get("subject_template", "Quick question about {business_name}"),
        body_template=data.get("body_template", "Hi, I noticed {business_name} in {location}..."),
        persona_target=data.get("persona_target", ""),
        business_type_filter=data.get("business_type_filter", ""),
    )
