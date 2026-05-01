"""
Google Places API scraper.
Searches for businesses by query + location and returns Lead objects.
"""
from __future__ import annotations
import time
import googlemaps
from tenacity import retry, stop_after_attempt, wait_exponential

from config import settings
from models import Lead


class GoogleMapsScraper:
    def __init__(self):
        self.client = googlemaps.Client(key=settings.google_maps_api_key)

    def search(self, query: str, location: str, max_results: int | None = None) -> list[Lead]:
        max_results = max_results or settings.max_leads_per_run
        leads: list[Lead] = []
        seen_place_ids: set[str] = set()

        geo = self._geocode(location)
        if not geo:
            raise ValueError(f"Could not geocode location: {location}")

        lat_lng = geo["geometry"]["location"]
        page_token: str | None = None

        while len(leads) < max_results:
            results = self._places_page(query, lat_lng, page_token)
            for place in results.get("results", []):
                if len(leads) >= max_results:
                    break
                place_id = place.get("place_id", "")
                if place_id in seen_place_ids:
                    continue
                seen_place_ids.add(place_id)

                rating = place.get("rating", 0.0)
                if rating < settings.min_rating and rating > 0:
                    continue

                lead = Lead(
                    name=place.get("name", ""),
                    place_id=place_id,
                    address=place.get("formatted_address", place.get("vicinity", "")),
                    rating=rating,
                    review_count=place.get("user_ratings_total", 0),
                    business_types=place.get("types", []),
                )
                details = self._place_details(place_id)
                if details:
                    lead.phone = details.get("formatted_phone_number", "")
                    lead.website = details.get("website", "")

                leads.append(lead)

            page_token = results.get("next_page_token")
            if not page_token:
                break
            time.sleep(2)  # Places API requires a short delay before using next_page_token

        return leads

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _geocode(self, location: str) -> dict | None:
        results = self.client.geocode(location)
        return results[0] if results else None

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _places_page(self, query: str, lat_lng: dict, page_token: str | None) -> dict:
        kwargs: dict = {
            "query": query,
            "location": (lat_lng["lat"], lat_lng["lng"]),
            "radius": 50000,
        }
        if page_token:
            kwargs["page_token"] = page_token
        return self.client.places(**kwargs)

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _place_details(self, place_id: str) -> dict | None:
        result = self.client.place(
            place_id,
            fields=["formatted_phone_number", "website", "opening_hours"],
        )
        return result.get("result")
