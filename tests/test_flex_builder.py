"""Tests for LINE Flex Message Carousel and Quick Reply builders."""

from app.models import CATEGORIES, Place
from app.services.flex_builder import (
    build_places_carousel_dict,
    build_places_flex_message,
)


def _sample_place(idx: int = 1) -> Place:
    return Place(
        place_id=f"place_{idx}",
        name=f"高評價餐廳 {idx}",
        address="台北市信義區市府路 45 號",
        latitude=25.034,
        longitude=121.564,
        rating=4.6,
        user_rating_count=420,
        open_now=True,
        distance_meters=280.0,
        google_maps_uri=f"https://maps.google.com/?cid={idx}",
        primary_type="日本料理",
        price_level="$$",
        phone_number="02-2345-6789",
        photo_name=f"places/place_{idx}/photos/photo_1",
        today_hours="09:00 至 18:00",
    )


def test_build_places_carousel_includes_hero_when_public_base_url_is_https() -> None:
    places = [_sample_place(1), _sample_place(2)]
    carousel = build_places_carousel_dict(
        places, public_base_url="https://bot.example.com"
    )

    assert carousel["type"] == "carousel"
    assert len(carousel["contents"]) == 2
    first_bubble = carousel["contents"][0]
    assert "hero" in first_bubble
    assert first_bubble["hero"]["url"].startswith("https://bot.example.com/api/photo?name=")
    body_texts = [
        item.get("text", "") for item in first_bubble["body"]["contents"] if item.get("type") == "text"
    ]
    assert "🕒 營業時間：09:00 至 18:00" in body_texts


def test_build_places_carousel_omits_hero_without_https_base_url() -> None:
    carousel = build_places_carousel_dict([_sample_place(1)], public_base_url="")
    assert "hero" not in carousel["contents"][0]


def test_build_places_flex_message_validates_with_line_sdk() -> None:
    flex_msg = build_places_flex_message(
        places=[_sample_place(1)],
        category=CATEGORIES["restaurant"],
        public_base_url="https://bot.example.com",
    )
    assert "1 間" in flex_msg.alt_text
    assert flex_msg.quick_reply is not None
    assert len(flex_msg.quick_reply.items) >= 2
