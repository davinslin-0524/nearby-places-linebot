"""Google Places API (New) client with filtering and Haversine distance sorting."""

import asyncio
from datetime import datetime, timedelta, timezone
import math
import random
import re
from typing import Any, Optional
from urllib.parse import quote_plus

import httpx

from app.config import Settings
from app.models import CATEGORIES, DEFAULT_CATEGORY_KEY, Place
from app.utils.geo import haversine_distance_meters

TAIPEI_TZ = timezone(timedelta(hours=8))

PLACES_TEXT_SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
PLACES_PHOTO_BASE_URL = "https://places.googleapis.com/v1"

FIELD_MASK = ",".join(
    [
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.rating",
        "places.userRatingCount",
        "places.currentOpeningHours",
        "places.priceLevel",
        "places.googleMapsUri",
        "places.primaryTypeDisplayName",
        "places.photos",
        "places.nationalPhoneNumber",
    ]
)

PRICE_LEVEL_MAP: dict[str, str] = {
    "PRICE_LEVEL_FREE": "免費",
    "PRICE_LEVEL_INEXPENSIVE": "$",
    "PRICE_LEVEL_MODERATE": "$$",
    "PRICE_LEVEL_EXPENSIVE": "$$$",
    "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$",
}


class GooglePlacesError(Exception):
    """Raised when Google Places API (New) returns an error."""


def extract_today_hours(
    opening_hours: dict[str, Any],
    weekday_index: Optional[int] = None,
) -> Optional[str]:
    """Extract and format today's opening hours (e.g. '09:00 至 18:00').

    weekday_index follows Python's datetime.weekday(): Monday=0 .. Sunday=6.
    """
    if not opening_hours:
        return None

    idx = weekday_index if weekday_index is not None else datetime.now(TAIPEI_TZ).weekday()

    weekday_descriptions = opening_hours.get("weekdayDescriptions")
    if isinstance(weekday_descriptions, list) and len(weekday_descriptions) == 7:
        raw_desc = str(weekday_descriptions[idx]).strip()
        # Strip leading weekday label such as "星期一:" or "Monday:"
        parts = re.split(r"[:：]", raw_desc, maxsplit=1)
        hours_part = parts[1].strip() if len(parts) == 2 else raw_desc
        if hours_part:
            formatted = re.sub(r"\s*[–—\-~～]\s*", " 至 ", hours_part)
            formatted = re.sub(r"\s*,\s*", "、", formatted)
            return formatted

    periods = opening_hours.get("periods")
    if isinstance(periods, list) and periods:
        # Google Places API uses 0=Sunday, 1=Monday, ..., 6=Saturday
        google_day = (idx + 1) % 7
        spans: list[str] = []
        for period in periods:
            open_info = period.get("open") or {}
            close_info = period.get("close")
            if open_info.get("day") != google_day:
                continue
            if close_info is None:
                return "24 小時營業"
            oh = int(open_info.get("hour", 0))
            om = int(open_info.get("minute", 0))
            ch = int(close_info.get("hour", 0))
            cm = int(close_info.get("minute", 0))
            spans.append(f"{oh:02d}:{om:02d} 至 {ch:02d}:{cm:02d}")
        if spans:
            return "、".join(spans)

    return None


def compute_place_score(place: Place) -> float:
    """Compute a composite recommendation score in [0, 1] balancing distance, rating, and reviews.

    Weights:
    - Distance proximity (40%): smooth inverse decay 1 / (1 + distance_m / 500)
    - Rating quality (35%): normalized across [4.0, 5.0]
    - Review popularity (25%): log10-scaled across [30, 5000]
    """
    distance_score = 1.0 / (1.0 + max(place.distance_meters, 0.0) / 500.0)
    rating_score = min(1.0, max(0.0, place.rating - 4.0))

    min_log = math.log10(30.0)
    max_log = math.log10(5000.0)
    review_log = math.log10(max(place.user_rating_count, 1))
    review_score = min(1.0, max(0.0, (review_log - min_log) / (max_log - min_log)))

    return 0.40 * distance_score + 0.35 * rating_score + 0.25 * review_score


def pick_lucky_place(
    places: list[Place],
    exclude_place_id: Optional[str] = None,
) -> Optional[Place]:
    """Select one place via score-weighted random choice, avoiding immediate repeats."""
    if not places:
        return None
    candidates = [p for p in places if p.place_id != exclude_place_id] or places
    weights = [max(compute_place_score(p), 0.05) ** 2 for p in candidates]
    return random.choices(candidates, weights=weights, k=1)[0]


def parse_and_filter_places(
    raw_places: list[dict[str, Any]],
    origin_lat: float,
    origin_lng: float,
    *,
    min_rating: float = 4.0,
    min_review_count: int = 30,
    only_open_now: bool = True,
    max_distance_meters: Optional[float] = None,
    max_results: int = 10,
) -> list[Place]:
    """Filter raw Google Places API (New) items, compute Haversine distance, and sort.

    Filtering criteria:
    - rating >= min_rating (default 4.0)
    - userRatingCount >= min_review_count (default 30)
    - currentOpeningHours.openNow is True (when only_open_now is True)
    - Haversine distance <= max_distance_meters (when specified)

    Sorting:
    - Composite score descending (distance proximity + rating + review count),
      breaking ties by distance ascending.
    """
    filtered: list[Place] = []

    for item in raw_places:
        rating = item.get("rating")
        review_count = item.get("userRatingCount")
        opening_hours = item.get("currentOpeningHours") or {}
        open_now = opening_hours.get("openNow") is True

        if rating is None or float(rating) < min_rating:
            continue
        if review_count is None or int(review_count) < min_review_count:
            continue
        if only_open_now and not open_now:
            continue

        location = item.get("location") or {}
        lat = location.get("latitude")
        lng = location.get("longitude")
        if lat is None or lng is None:
            continue

        display_name = (item.get("displayName") or {}).get("text") or "未命名地點"
        address = item.get("formattedAddress") or "未提供地址"
        distance = haversine_distance_meters(origin_lat, origin_lng, float(lat), float(lng))

        if max_distance_meters is not None and distance > max_distance_meters:
            continue

        maps_uri = item.get("googleMapsUri") or (
            f"https://www.google.com/maps/search/?api=1&query={quote_plus(display_name)}&query_place_id={item.get('id', '')}"
        )

        primary_type = (item.get("primaryTypeDisplayName") or {}).get("text") or ""
        price_level = PRICE_LEVEL_MAP.get(item.get("priceLevel", ""), "")
        phone_number = item.get("nationalPhoneNumber")

        photos = item.get("photos") or []
        photo_name: Optional[str] = photos[0].get("name") if photos else None

        filtered.append(
            Place(
                place_id=item.get("id", ""),
                name=display_name,
                address=address,
                latitude=float(lat),
                longitude=float(lng),
                rating=float(rating),
                user_rating_count=int(review_count),
                open_now=open_now,
                distance_meters=distance,
                google_maps_uri=maps_uri,
                primary_type=primary_type,
                price_level=price_level,
                phone_number=phone_number,
                photo_name=photo_name,
                today_hours=extract_today_hours(opening_hours),
            )
        )

    filtered.sort(
        key=lambda p: (
            -compute_place_score(p),
            round(p.distance_meters, 1),
        )
    )
    return filtered[:max_results]


class GooglePlacesService:
    """Async client for Google Places API (New) Text Search and photo media."""

    def __init__(
        self,
        settings: Settings,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.settings = settings
        self._external_client = client

    async def _fetch_text_search(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        text_query: str,
        latitude: float,
        longitude: float,
        radius: float,
        api_min_rating: float,
    ) -> list[dict[str, Any]]:
        """Execute a single Places API (New) Text Search query."""
        payload = {
            "textQuery": text_query,
            "languageCode": self.settings.language_code,
            "openNow": True,
            "minRating": api_min_rating,
            "pageSize": 20,
            "rankPreference": "DISTANCE",
            "locationBias": {
                "circle": {
                    "center": {
                        "latitude": latitude,
                        "longitude": longitude,
                    },
                    "radius": radius,
                }
            },
        }
        response = await client.post(
            PLACES_TEXT_SEARCH_URL, headers=headers, json=payload
        )
        if response.status_code >= 400:
            raise GooglePlacesError(
                f"Google Places API error ({response.status_code}): {response.text[:300]}"
            )
        data = response.json()
        return data.get("places") or []

    async def search_nearby(
        self,
        latitude: float,
        longitude: float,
        category_key: str = DEFAULT_CATEGORY_KEY,
        radius_meters: Optional[float] = None,
        custom_query: Optional[str] = None,
    ) -> list[Place]:
        """Run all category search_queries (or a custom free-text query) concurrently (OR union)."""
        if not self.settings.google_places_api_key:
            raise GooglePlacesError("GOOGLE_PLACES_API_KEY is not configured.")

        radius = radius_meters if radius_meters is not None else self.settings.search_radius_meters
        if custom_query and custom_query.strip():
            queries: tuple[str, ...] = (custom_query.strip(),)
        else:
            category = CATEGORIES.get(category_key, CATEGORIES[DEFAULT_CATEGORY_KEY])
            queries = category.search_queries or (category.label,)
        # Places API (New) Text Search minRating accepts 0.5 increments (0.0 to 5.0)
        api_min_rating = max(0.0, min(5.0, math.floor(self.settings.min_rating * 2) / 2))

        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.settings.google_places_api_key,
            "X-Goog-FieldMask": FIELD_MASK,
        }

        async def _run_all(client: httpx.AsyncClient) -> list[Any]:
            tasks = [
                self._fetch_text_search(
                    client=client,
                    headers=headers,
                    text_query=q,
                    latitude=latitude,
                    longitude=longitude,
                    radius=radius,
                    api_min_rating=api_min_rating,
                )
                for q in queries
            ]
            return await asyncio.gather(*tasks, return_exceptions=True)

        if self._external_client is not None:
            results = await _run_all(self._external_client)
        else:
            async with httpx.AsyncClient(timeout=10.0) as client:
                results = await _run_all(client)

        merged_by_id: dict[str, dict[str, Any]] = {}
        first_error: Optional[Exception] = None
        any_succeeded = False

        for res in results:
            if isinstance(res, Exception):
                if first_error is None:
                    first_error = res
                continue
            any_succeeded = True
            for item in res:
                place_id = item.get("id")
                if place_id and place_id not in merged_by_id:
                    merged_by_id[place_id] = item

        if not any_succeeded and first_error is not None:
            if isinstance(first_error, GooglePlacesError):
                raise first_error
            raise GooglePlacesError(str(first_error)) from first_error

        return parse_and_filter_places(
            list(merged_by_id.values()),
            origin_lat=latitude,
            origin_lng=longitude,
            min_rating=self.settings.min_rating,
            min_review_count=self.settings.min_review_count,
            only_open_now=True,
            max_distance_meters=radius,
            max_results=self.settings.max_results,
        )

    async def fetch_photo_bytes(
        self,
        photo_name: str,
        max_width_px: int = 800,
        max_height_px: int = 500,
    ) -> tuple[bytes, str]:
        """Fetch place photo binary bytes via Places API (New) Photo Media endpoint."""
        if not self.settings.google_places_api_key:
            raise GooglePlacesError("GOOGLE_PLACES_API_KEY is not configured.")
        if not photo_name.startswith("places/") or "/photos/" not in photo_name:
            raise GooglePlacesError("Invalid photo resource name.")

        url = f"{PLACES_PHOTO_BASE_URL}/{photo_name}/media"
        params = {
            "maxWidthPx": max_width_px,
            "maxHeightPx": max_height_px,
        }
        headers = {
            "X-Goog-Api-Key": self.settings.google_places_api_key,
        }

        if self._external_client is not None:
            response = await self._external_client.get(
                url, params=params, headers=headers, follow_redirects=True
            )
        else:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                response = await client.get(url, params=params, headers=headers)

        if response.status_code >= 400:
            raise GooglePlacesError(
                f"Google Places Photo error ({response.status_code})"
            )

        content_type = response.headers.get("content-type", "image/jpeg")
        return response.content, content_type
