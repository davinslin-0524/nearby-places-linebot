"""Domain models and category mappings."""

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class PlaceCategory:
    """Category definition mapping user-friendly labels to Google Places API (New) queries."""

    key: str
    label: str
    emoji: str
    included_types: tuple[str, ...]
    keywords: tuple[str, ...]
    search_queries: tuple[str, ...] = ()


CATEGORIES: dict[str, PlaceCategory] = {
    "snack": PlaceCategory(
        key="snack",
        label="小吃",
        emoji="🍜",
        included_types=(
            "fast_food_restaurant",
            "meal_takeaway",
            "breakfast_restaurant",
            "ramen_restaurant",
            "sandwich_shop",
            "deli",
        ),
        keywords=(
            "小吃",
            "小吃店",
            "小吃攤",
            "小食/零食吧",
            "小食",
            "零食吧",
            "台灣菜",
            "熟食店",
            "麵店",
            "拉麵",
            "滷肉飯",
            "早餐",
            "宵夜",
            "快餐",
            "外帶",
            "snack",
        ),
        search_queries=("小吃", "小吃攤", "台灣菜", "麵店", "熟食店"),
    ),
    "drinks_ice": PlaceCategory(
        key="drinks_ice",
        label="冰品飲料",
        emoji="🧋",
        included_types=("ice_cream_shop", "dessert_shop", "dessert_restaurant"),
        keywords=(
            "冰品飲料",
            "冰品飲料店",
            "點心",
            "冰淇淋",
            "甜品店",
            "飲料",
            "手搖",
            "冰店",
            "豆花",
            "ice cream",
            "drink",
        ),
        search_queries=("冰品飲料", "冰淇淋", "甜品店"),
    ),
    "souvenir": PlaceCategory(
        key="souvenir",
        label="伴手禮",
        emoji="🎁",
        included_types=("gift_shop", "bakery", "candy_store", "dessert_shop"),
        keywords=(
            "伴手禮",
            "餅店",
            "餅乾",
            "西點",
            "食品製造供應",
            "中式糕餅店",
            "食品生產商",
            "日式糖果店",
            "糖果店",
            "名產",
            "特產",
            "禮盒",
            "糕餅",
            "souvenir",
            "gift",
        ),
        search_queries=("伴手禮", "餅店", "中式糕餅店", "糖果店", "食品製造供應"),
    ),
    "family_park": PlaceCategory(
        key="family_park",
        label="親子公園",
        emoji="🏞️",
        included_types=("park", "playground", "zoo", "aquarium", "amusement_park"),
        keywords=(
            "親子公園",
            "親子",
            "城市公園",
            "遊樂場",
            "公園",
            "紀念公園",
            "溜滑梯",
            "放電",
            "動物園",
            "水族館",
            "park",
            "playground",
        ),
        search_queries=("親子公園", "城市公園", "遊樂場", "公園", "紀念公園"),
    ),
    "attraction": PlaceCategory(
        key="attraction",
        label="旅遊景點",
        emoji="🧭",
        included_types=("tourist_attraction", "historical_landmark", "museum"),
        keywords=("旅遊景點", "歷史建築", "博物館"),
        search_queries=("旅遊景點", "歷史建築", "博物館"),
    ),
}

DEFAULT_CATEGORY_KEY = "snack"

MORE_RECOMMENDATIONS_KEYWORDS: tuple[str, ...] = (
    "我要更多推薦",
    "更多推薦",
    "再推薦",
    "換一批",
    "下一批",
    "更多",
    "more",
)

LUCKY_PICK_KEYWORDS: tuple[str, ...] = (
    "幫我決定",
    "再抽一間",
    "隨機",
    "抽一間",
    "吃什麼",
    "隨便",
    "random",
    "lucky",
)

GREETING_OR_HELP_KEYWORDS: tuple[str, ...] = (
    "嗨",
    "哈囉",
    "你好",
    "您好",
    "hi",
    "hello",
    "help",
    "說明",
    "幫助",
    "使用說明",
    "?",
    "？",
)


def is_more_recommendations_text(text: str) -> bool:
    """Return True if the user is asking for more recommendations at their last location."""
    normalized = text.strip().lower()
    if not normalized:
        return False
    return any(kw in normalized for kw in MORE_RECOMMENDATIONS_KEYWORDS)


def is_lucky_pick_text(text: str) -> bool:
    """Return True if the user wants a weighted-random single recommendation."""
    normalized = text.strip().lower()
    if not normalized:
        return False
    return any(kw in normalized for kw in LUCKY_PICK_KEYWORDS)


def is_greeting_or_help_text(text: str) -> bool:
    """Return True if the text is a short greeting or help request."""
    normalized = text.strip().lower()
    if not normalized:
        return True
    return normalized in GREETING_OR_HELP_KEYWORDS


def match_category_from_text(text: str) -> Optional[PlaceCategory]:
    """Match a user text message to a PlaceCategory, or return None."""
    normalized = text.strip().lower()
    if not normalized:
        return None
    for category in CATEGORIES.values():
        if normalized == category.key:
            return category
        if any(kw in normalized for kw in category.keywords):
            return category
    return None


@dataclass
class Place:
    """Normalized representation of a nearby Google Place."""

    place_id: str
    name: str
    address: str
    latitude: float
    longitude: float
    rating: float
    user_rating_count: int
    open_now: bool
    distance_meters: float
    google_maps_uri: str
    primary_type: str = ""
    price_level: str = ""
    phone_number: Optional[str] = None
    photo_name: Optional[str] = None
    today_hours: Optional[str] = None
