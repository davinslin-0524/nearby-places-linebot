"""Google Places API (New) client with filtering and Haversine distance sorting."""

from typing import Any, Optional
from urllib.parse import quote_plus

import httpx

from app.config import Settings
from app.models import CATEGORIES, DEFAULT_CATEGORY_KEY, Place
from app.utils.geo import haversine_distance_meters

PLACES_NEARBY_URL = "https://places.googleapis.com/v1/places:searchNearby"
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


def parse_and_filter_places(
    raw_places: list[dict[str, Any]],
    origin_lat: float,
    origin_lng: float,
    *,
    min_rating: float = 4.0,
    min_review_count: int = 30,
    only_open_now: bool = True,
    max_results: int = 10,
) -> list[Place]:
    """Filter raw Google Places API (New) items, compute Haversine distance, and sort.

    Filtering criteria:
    - rating >= min_rating (default 4.0)
    - userRatingCount >= min_review_count (default 30)
    - currentOpeningHours.openNow is True (when only_open_now is True)

    Sorting:
    - Closest first (Haversine distance ascending), then rating descending,
      then review count descending.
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
            )
        )

    filtered.sort(
        key=lambda p: (
            round(p.distance_meters, 1),
            -p.rating,
            -p.user_rating_count,
        )
    )
    return filtered[:max_results]


class GooglePlacesService:
    """Async client for Google Places API (New) searchNearby and photo media."""

    def __init__(
        self,
        settings: Settings,
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.settings = settings
        self._external_client = client

    async def search_nearby(
        self,
        latitude: float,
        longitude: float,
        category_key: str = DEFAULT_CATEGORY_KEY,
        radius_meters: Optional[float] = None,
    ) -> list[Place]:
        """Query Google Places API (New) Nearby Search and return filtered places."""
        if not self.settings.google_places_api_key:
            raise GooglePlacesError("GOOGLE_PLACES_API_KEY is not configured.")

        category = CATEGORIES.get(category_key, CATEGORIES[DEFAULT_CATEGORY_KEY])
        radius = radius_meters if radius_meters is not None else self.settings.search_radius_meters

        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.settings.google_places_api_key,
            "X-Goog-FieldMask": FIELD_MASK,
        }
        payload = {
            "includedTypes": list(category.included_types),
            "maxResultCount": 20,
            "languageCode": self.settings.language_code,
            "rankPreference": "POPULARITY",
            "locationRestriction": {
                "circle": {
                    "center": {
                        "latitude": latitude,
                        "longitude": longitude,
                    },
                    "radius": radius,
                }
            },
        }

        if self._external_client is not None:
            response = await self._external_client.post(
                PLACES_NEARBY_URL, headers=headers, json=payload
            )
        else:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    PLACES_NEARBY_URL, headers=headers, json=payload
                )

        if response.status_code >= 400:
            raise GooglePlacesError(
                f"Google Places API error ({response.status_code}): {response.text[:300]}"
            )

        data = response.json()
        raw_places = data.get("places") or []

        return parse_and_filter_places(
            raw_places,
            origin_lat=latitude,
            origin_lng=longitude,
            min_rating=self.settings.min_rating,
            min_review_count=self.settings.min_review_count,
            only_open_now=True,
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
