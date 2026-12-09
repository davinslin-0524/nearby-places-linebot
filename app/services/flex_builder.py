"""LINE Flex Message Carousel and Quick Reply builders."""

import re
from typing import Any, Optional
from urllib.parse import quote

from linebot.v3.messaging import (
    FlexContainer,
    FlexMessage,
    LocationAction,
    MessageAction,
    QuickReply,
    QuickReplyItem,
    TextMessage,
)

from app.models import CATEGORIES, Place, PlaceCategory
from app.utils.geo import format_distance


def build_quick_reply(
    include_location: bool = True,
    include_more: bool = False,
    include_lucky: bool = False,
    lucky_label: str = "🎲 幫我決定",
) -> QuickReply:
    """Build Quick Reply items for lucky pick, more recommendations, location, and categories."""
    items: list[QuickReplyItem] = []
    if include_lucky:
        items.append(
            QuickReplyItem(
                action=MessageAction(
                    label=lucky_label,
                    text="幫我決定",
                )
            )
        )
    if include_more:
        items.append(
            QuickReplyItem(
                action=MessageAction(
                    label="➕ 我要更多推薦",
                    text="我要更多推薦",
                )
            )
        )
    if include_location:
        items.append(
            QuickReplyItem(
                action=LocationAction(label="📍 分享目前位置"),
            )
        )
    for category in CATEGORIES.values():
        items.append(
            QuickReplyItem(
                action=MessageAction(
                    label=f"{category.emoji} {category.label}",
                    text=category.label,
                )
            )
        )
    return QuickReply(items=items)


def _resolve_photo_url(place: Place, public_base_url: str) -> Optional[str]:
    """Build a safe HTTPS photo proxy URL if PUBLIC_BASE_URL is configured."""
    if not place.photo_name or not public_base_url:
        return None
    base = public_base_url.rstrip("/")
    if not base.startswith("https://"):
        return None
    encoded_name = quote(place.photo_name, safe="")
    return f"{base}/api/photo?name={encoded_name}"


def _format_tel_uri(phone_number: str) -> Optional[str]:
    """Convert a phone number into a valid tel: URI."""
    cleaned = re.sub(r"[^\d+]", "", phone_number)
    if not cleaned:
        return None
    return f"tel:{cleaned}"


def build_place_bubble(place: Place, public_base_url: str = "") -> dict[str, Any]:
    """Create a single LINE Flex Bubble dictionary for a Place."""
    distance_text = format_distance(place.distance_meters)
    category_tag = place.primary_type or "精選地點"

    # Top badges row: Open status + Category + Haversine Distance
    badge_row_contents: list[dict[str, Any]] = [
        {
            "type": "box",
            "layout": "baseline",
            "backgroundColor": "#DCFCE7",
            "cornerRadius": "md",
            "paddingAll": "4px",
            "paddingStart": "8px",
            "paddingEnd": "8px",
            "flex": 0,
            "contents": [
                {
                    "type": "text",
                    "text": "● 營業中",
                    "size": "xxs",
                    "weight": "bold",
                    "color": "#15803D",
                    "flex": 0,
                }
            ],
        },
        {
            "type": "text",
            "text": category_tag,
            "size": "xs",
            "color": "#64748B",
            "gravity": "center",
            "margin": "sm",
            "flex": 1,
            "wrap": False,
        },
        {
            "type": "text",
            "text": f"📍 {distance_text}",
            "size": "xs",
            "weight": "bold",
            "color": "#2563EB",
            "align": "end",
            "gravity": "center",
            "flex": 0,
        },
    ]

    # Rating & review count row
    rating_contents: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": f"★ {place.rating:.1f}",
            "size": "md",
            "weight": "bold",
            "color": "#D97706",
            "flex": 0,
        },
        {
            "type": "text",
            "text": f"({place.user_rating_count:,} 則評論)",
            "size": "xs",
            "color": "#64748B",
            "margin": "sm",
            "flex": 0,
        },
    ]
    if place.price_level:
        rating_contents.append(
            {
                "type": "text",
                "text": f"· {place.price_level}",
                "size": "xs",
                "color": "#475569",
                "margin": "sm",
                "flex": 0,
            }
        )

    body_contents: list[dict[str, Any]] = [
        {
            "type": "box",
            "layout": "horizontal",
            "alignItems": "center",
            "contents": badge_row_contents,
        },
        {
            "type": "text",
            "text": place.name,
            "weight": "bold",
            "size": "lg",
            "color": "#0F172A",
            "margin": "md",
            "wrap": True,
            "maxLines": 2,
        },
        {
            "type": "box",
            "layout": "baseline",
            "margin": "sm",
            "contents": rating_contents,
        },
        {
            "type": "separator",
            "margin": "md",
            "color": "#E2E8F0",
        },
        {
            "type": "text",
            "text": place.address,
            "size": "xs",
            "color": "#475569",
            "margin": "md",
            "wrap": True,
            "maxLines": 2,
        },
    ]

    if place.today_hours:
        body_contents.append(
            {
                "type": "text",
                "text": f"🕒 營業時間：{place.today_hours}",
                "size": "xs",
                "color": "#334155",
                "margin": "sm",
                "wrap": True,
                "maxLines": 2,
            }
        )

    footer_contents: list[dict[str, Any]] = [
        {
            "type": "button",
            "style": "primary",
            "color": "#0F766E",
            "height": "sm",
            "action": {
                "type": "uri",
                "label": "🗺️ Google Maps 導航",
                "uri": place.google_maps_uri,
            },
        }
    ]

    if place.phone_number:
        tel_uri = _format_tel_uri(place.phone_number)
        if tel_uri:
            footer_contents.append(
                {
                    "type": "button",
                    "style": "secondary",
                    "height": "sm",
                    "margin": "sm",
                    "action": {
                        "type": "uri",
                        "label": f"📞 {place.phone_number}",
                        "uri": tel_uri,
                    },
                }
            )

    bubble: dict[str, Any] = {
        "type": "bubble",
        "size": "kilo",
        "body": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": "16px",
            "contents": body_contents,
        },
        "footer": {
            "type": "box",
            "layout": "vertical",
            "spacing": "xs",
            "paddingAll": "12px",
            "contents": footer_contents,
        },
    }

    photo_url = _resolve_photo_url(place, public_base_url)
    if photo_url:
        bubble["hero"] = {
            "type": "image",
            "url": photo_url,
            "size": "full",
            "aspectRatio": "16:10",
            "aspectMode": "cover",
            "action": {
                "type": "uri",
                "uri": place.google_maps_uri,
            },
        }

    return bubble


def build_places_carousel_dict(
    places: list[Place],
    public_base_url: str = "",
) -> dict[str, Any]:
    """Build a LINE Flex Carousel container dictionary (max 12 bubbles)."""
    bubbles = [
        build_place_bubble(place, public_base_url=public_base_url)
        for place in places[:12]
    ]
    return {
        "type": "carousel",
        "contents": bubbles,
    }


def _label_text(target: PlaceCategory | str) -> str:
    if isinstance(target, PlaceCategory):
        return f"{target.emoji} {target.label}"
    return target


def build_places_flex_message(
    places: list[Place],
    category: PlaceCategory | str,
    public_base_url: str = "",
) -> FlexMessage:
    """Build a LINE FlexMessage containing the nearby places carousel and Quick Reply."""
    carousel_dict = build_places_carousel_dict(places, public_base_url=public_base_url)
    label = category.label if isinstance(category, PlaceCategory) else category
    alt_text = f"附近找到 {len(places)} 間營業中且 4★ 以上的{label}"
    return FlexMessage(
        alt_text=alt_text,
        contents=FlexContainer.from_dict(carousel_dict),
        quick_reply=build_quick_reply(
            include_location=True,
            include_more=True,
            include_lucky=True,
        ),
    )


def build_lucky_pick_flex_message(
    place: Place,
    search_label: str,
    public_base_url: str = "",
) -> FlexMessage:
    """Build a featured single Flex Bubble for the '🎲 幫我決定' lucky recommendation."""
    bubble = build_place_bubble(place, public_base_url=public_base_url)
    bubble["size"] = "mega"
    bubble["header"] = {
        "type": "box",
        "layout": "vertical",
        "backgroundColor": "#0F766E",
        "paddingAll": "12px",
        "contents": [
            {
                "type": "text",
                "text": f"🎲 今天就決定去這間！（{search_label}）",
                "color": "#FFFFFF",
                "weight": "bold",
                "size": "sm",
                "wrap": True,
            }
        ],
    }
    alt_text = f"🎲 幫你選好了：{place.name}（★ {place.rating:.1f}，{format_distance(place.distance_meters)}）"
    return FlexMessage(
        alt_text=alt_text,
        contents=FlexContainer.from_dict(bubble),
        quick_reply=build_quick_reply(
            include_location=True,
            include_more=True,
            include_lucky=True,
            lucky_label="🎲 再抽一間",
        ),
    )


def build_no_results_message(
    category: PlaceCategory | str,
    radius_meters: float,
    min_rating: float,
    min_review_count: int,
) -> TextMessage:
    """Build a friendly empty-state message with Quick Reply options."""
    radius_text = format_distance(radius_meters)
    target_label = _label_text(category)
    return TextMessage(
        text=(
            f"在方圓 {radius_text} 內沒有找到符合條件的 {target_label}\n"
            f"（條件：⭐ {min_rating:.1f} 星以上、💬 評論數 ≥ {min_review_count}、🟢 營業中）。\n\n"
            "可以點選下方切換其他分類、輸入「我要更多推薦」擴大搜尋範圍，或直接打想找的關鍵字！"
        ),
        quick_reply=build_quick_reply(include_location=True, include_more=True),
    )


def build_no_more_results_message(
    category: PlaceCategory | str,
    max_radius_meters: float,
) -> TextMessage:
    """Inform the user that all matching places up to max_radius have already been shown."""
    radius_text = format_distance(max_radius_meters)
    target_label = _label_text(category)
    return TextMessage(
        text=(
            f"在方圓 {radius_text} 內符合條件的 {target_label} 都已經推薦完囉！\n\n"
            "可以直接點選下方切換其他分類、直接打任意關鍵字搜尋，或重新「📍 分享目前位置」。"
        ),
        quick_reply=build_quick_reply(include_location=True, include_more=False, include_lucky=True),
    )


def build_need_location_for_more_message() -> TextMessage:
    """Prompt the user to share their location before requesting more recommendations."""
    return TextMessage(
        text=(
            "目前還沒有你的位置紀錄（或位置已超過 30 分鐘）。\n"
            "請先點擊下方「📍 分享目前位置」，之後就能直接切換分類、打任意關鍵字搜尋，或點「🎲 幫我決定」囉！"
        ),
        quick_reply=build_quick_reply(include_location=True, include_more=False),
    )


def build_category_selected_message(category: PlaceCategory) -> TextMessage:
    """Acknowledge category selection and prompt the user to share their location."""
    return TextMessage(
        text=(
            f"已切換搜尋分類為 {category.emoji} {category.label}！\n"
            "請點擊下方「📍 分享目前位置」，我會幫你找附近 4★ 以上、評論 ≥ 30 且營業中的好去處。"
        ),
        quick_reply=build_quick_reply(include_location=True),
    )


def build_custom_query_selected_message(query: str) -> TextMessage:
    """Acknowledge free-text keyword and prompt the user to share their location."""
    return TextMessage(
        text=(
            f"已記下你想找「🔍 {query}」！\n"
            "請先點擊下方「📍 分享目前位置」，我馬上幫你找附近 4★ 以上、評論 ≥ 30 且營業中的好去處。"
        ),
        quick_reply=build_quick_reply(include_location=True),
    )


def build_welcome_message(current_category: PlaceCategory) -> TextMessage:
    """Build a usage prompt asking the user to share their location."""
    return TextMessage(
        text=(
            "👋 嗨！我是附近高評價地點搜尋小幫手。\n\n"
            f"目前搜尋分類：{current_category.emoji} {current_category.label}\n"
            "篩選標準：⭐ 4.0 星以上 ｜ 💬 評論 ≥ 30 ｜ 🟢 營業中\n\n"
            "先點下方「📍 分享目前位置」，之後就能：\n"
            "• 直接點選分類按鈕（不用重傳位置）\n"
            "• 直接輸入任意關鍵字搜尋（如：牛肉麵、臭豆腐）\n"
            "• 點「🎲 幫我決定」隨機抽一間！"
        ),
        quick_reply=build_quick_reply(include_location=True),
    )
