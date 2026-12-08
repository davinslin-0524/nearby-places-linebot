"""Tests for Google Places API (New) parsing, filtering, and Haversine sorting."""

import httpx
import pytest

from app.config import Settings
from app.models import match_category_from_text
from app.services.places import (
    GooglePlacesService,
    extract_today_hours,
    parse_and_filter_places,
)

ORIGIN_LAT = 25.033964
ORIGIN_LNG = 121.564468


def _make_raw_place(
    place_id: str,
    name: str,
    lat: float,
    lng: float,
    rating: float,
    reviews: int,
    open_now: bool,
    price_level: str = "PRICE_LEVEL_MODERATE",
) -> dict:
    return {
        "id": place_id,
        "displayName": {"text": name, "languageCode": "zh-TW"},
        "formattedAddress": f"台北市信義區測試路 {place_id} 號",
        "location": {"latitude": lat, "longitude": lng},
        "rating": rating,
        "userRatingCount": reviews,
        "currentOpeningHours": {"openNow": open_now},
        "priceLevel": price_level,
        "googleMapsUri": f"https://maps.google.com/?cid={place_id}",
        "primaryTypeDisplayName": {"text": "餐廳"},
        "photos": [{"name": f"places/{place_id}/photos/abc123"}],
        "nationalPhoneNumber": "02 2345 6789",
    }


def test_parse_and_filter_places_enforces_criteria_and_sorts_by_distance() -> None:
    raw = [
        # Valid & farther (~400m)
        _make_raw_place("far", "遠一點的好店", 25.0375, 121.564468, 4.8, 500, True),
        # Valid & closer (~115m)
        _make_raw_place("near", "最近的好店", 25.0350, 121.564468, 4.3, 120, True),
        # Excluded: rating < 4.0
        _make_raw_place("low_rating", "低分店", 25.0341, 121.564468, 3.9, 200, True),
        # Excluded: userRatingCount < 30
        _make_raw_place("few_reviews", "少評論店", 25.0341, 121.564468, 4.9, 29, True),
        # Excluded: not open now
        _make_raw_place("closed", "已打烊店", 25.0341, 121.564468, 4.7, 300, False),
        # Boundary: exact 4.0 rating and 30 reviews, open -> included
        _make_raw_place("boundary", "剛好達標店", 25.0360, 121.564468, 4.0, 30, True),
    ]

    result = parse_and_filter_places(raw, ORIGIN_LAT, ORIGIN_LNG)

    assert [p.place_id for p in result] == ["near", "boundary", "far"]
    assert result[0].distance_meters < result[1].distance_meters < result[2].distance_meters
    assert result[0].price_level == "$$"
    assert result[0].open_now is True


@pytest.mark.asyncio
async def test_google_places_service_search_nearby_uses_new_api() -> None:
    import json

    captured_queries: list[str] = []
    captured_meta: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        q = body["textQuery"]
        captured_queries.append(q)
        captured_meta["url"] = str(request.url)
        captured_meta["api_key"] = request.headers.get("x-goog-api-key")
        captured_meta["field_mask"] = request.headers.get("x-goog-fieldmask")
        captured_meta["body"] = body

        if q == "小吃":
            items = [
                _make_raw_place("p1", "樂華三鮮羹", 25.0345, 121.5645, 4.5, 88, True),
                # Farther than 1500m radius -> should be filtered out
                _make_raw_place("too_far", "太遠的小吃", 25.0600, 121.5645, 4.9, 500, True),
            ]
        elif q == "台灣菜":
            items = [
                # Duplicate p1 across queries -> should be deduplicated
                _make_raw_place("p1", "樂華三鮮羹", 25.0345, 121.5645, 4.5, 88, True),
                # Closer new place -> should be merged and sorted first
                _make_raw_place("p2", "白雪公豬刈包", 25.0341, 121.5645, 4.7, 150, True),
            ]
        else:
            items = []

        return httpx.Response(200, json={"places": items})

    transport = httpx.MockTransport(handler)
    settings = Settings(google_places_api_key="test-key")

    async with httpx.AsyncClient(transport=transport) as client:
        service = GooglePlacesService(settings, client=client)
        places = await service.search_nearby(ORIGIN_LAT, ORIGIN_LNG, category_key="snack")

    assert captured_meta["url"] == "https://places.googleapis.com/v1/places:searchText"
    assert captured_meta["api_key"] == "test-key"
    assert "places.currentOpeningHours" in str(captured_meta["field_mask"])
    assert captured_meta["body"]["openNow"] is True
    assert captured_meta["body"]["minRating"] == 4.0
    assert captured_meta["body"]["rankPreference"] == "DISTANCE"
    assert set(captured_queries) == {"小吃", "小吃攤", "台灣菜", "麵店", "熟食店"}
    assert [p.name for p in places] == ["白雪公豬刈包", "樂華三鮮羹"]


def test_match_category_restaurant_and_snack() -> None:
    assert match_category_from_text("餐廳") is None
    assert match_category_from_text("咖啡廳") is None
    assert match_category_from_text("甜點麵包") is None

    snack = match_category_from_text("小吃店")
    family_park = match_category_from_text("親子公園")
    attraction = match_category_from_text("旅遊景點")

    assert snack is not None and snack.key == "snack"
    assert snack.label == "小吃"
    assert "fast_food_restaurant" in snack.included_types
    assert family_park is not None and family_park.key == "family_park"
    assert "park" in family_park.included_types
    assert attraction is not None and attraction.key == "attraction"
    assert attraction.label == "旅遊景點"
    assert "tourist_attraction" in attraction.included_types
    for kw in ("旅遊景點", "歷史建築", "博物館"):
        matched = match_category_from_text(kw)
        assert matched is not None and matched.key == "attraction"
    assert match_category_from_text("打卡") is None

    for kw in ("小食/零食吧", "台灣菜", "熟食店", "小吃攤", "麵店"):
        matched = match_category_from_text(kw)
        assert matched is not None and matched.key == "snack"

    for kw in ("冰品飲料", "點心", "冰淇淋", "甜品店", "冰品飲料店"):
        matched = match_category_from_text(kw)
        assert matched is not None and matched.key == "drinks_ice"
        assert matched.label == "冰品飲料"

    for kw in (
        "伴手禮",
        "餅店",
        "餅乾",
        "西點",
        "食品製造供應",
        "中式糕餅店",
        "食品生產商",
        "日式糖果店",
        "糖果店",
    ):
        matched = match_category_from_text(kw)
        assert matched is not None and matched.key == "souvenir"
        assert matched.label == "伴手禮"


def test_extract_today_hours_weekday_descriptions_and_periods() -> None:
    opening_from_desc = {
        "openNow": True,
        "weekdayDescriptions": [
            "星期一: 09:00 – 18:00",
            "星期二: 11:30 – 14:30, 17:30 – 21:30",
            "星期三: 24 小時營業",
            "星期四: 09:00 – 18:00",
            "星期五: 09:00 – 21:00",
            "星期六: 09:00 – 21:00",
            "星期日: 09:00 – 18:00",
        ],
    }
    assert extract_today_hours(opening_from_desc, weekday_index=0) == "09:00 至 18:00"
    assert (
        extract_today_hours(opening_from_desc, weekday_index=1)
        == "11:30 至 14:30、17:30 至 21:30"
    )
    assert extract_today_hours(opening_from_desc, weekday_index=2) == "24 小時營業"

    opening_from_periods = {
        "openNow": True,
        "periods": [
            {
                "open": {"day": 1, "hour": 10, "minute": 0},
                "close": {"day": 1, "hour": 19, "minute": 30},
            }
        ],
    }
    assert extract_today_hours(opening_from_periods, weekday_index=0) == "10:00 至 19:30"




