"""
Business segmentation.
Maps Google Places types (and optional custom keywords) to clean segment labels.
Provides a filter to assign each Lead its segment.
"""
from __future__ import annotations
from models import Lead

# Maps a clean segment label to the Places API types it covers.
SEGMENT_MAP: dict[str, list[str]] = {
    "restaurant": [
        "restaurant", "food", "meal_takeaway", "meal_delivery",
        "bakery", "cafe", "bar", "night_club",
    ],
    "salon_spa": [
        "beauty_salon", "hair_care", "spa", "nail_salon",
    ],
    "fitness": [
        "gym", "stadium", "health",
    ],
    "medical": [
        "doctor", "dentist", "physiotherapist", "pharmacy",
        "hospital", "medical_clinic",
    ],
    "retail": [
        "clothing_store", "shoe_store", "jewelry_store",
        "electronics_store", "furniture_store", "florist",
        "pet_store", "book_store", "store",
    ],
    "home_services": [
        "plumber", "electrician", "painter", "locksmith",
        "moving_company", "roofing_contractor", "general_contractor",
    ],
    "automotive": [
        "car_repair", "car_dealer", "car_wash", "gas_station",
    ],
    "real_estate": [
        "real_estate_agency",
    ],
    "legal_financial": [
        "lawyer", "accounting", "finance", "insurance_agency",
    ],
    "education": [
        "school", "university", "tutoring_center",
    ],
    "hotel_accommodation": [
        "lodging", "rv_park", "campground",
    ],
    "other": [],
}

# Reverse lookup: Places type → segment
_TYPE_TO_SEGMENT: dict[str, str] = {}
for _seg, _types in SEGMENT_MAP.items():
    for _t in _types:
        _TYPE_TO_SEGMENT[_t] = _seg


def assign_segment(lead: Lead) -> str:
    for btype in lead.business_types:
        seg = _TYPE_TO_SEGMENT.get(btype)
        if seg:
            return seg
    return "other"


def segment_leads(leads: list[Lead], allowed_segments: list[str] | None = None) -> list[Lead]:
    """
    Assigns segments to all leads and optionally filters to only allowed segments.
    Mutates each lead in place and returns the filtered list.
    """
    for lead in leads:
        lead.segment = assign_segment(lead)

    if allowed_segments:
        return [l for l in leads if l.segment in allowed_segments]
    return leads
