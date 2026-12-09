#!/usr/bin/env python3
"""Generate a crisp 2500x1686 LINE Rich Menu PNG matching the tap areas in setup_rich_menu.py."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

WIDTH = 2500
HEIGHT = 1686
ROW_SPLIT = 843

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
]


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    title: str,
    subtitle: str,
    badge: str,
    bg_color: str,
    accent_color: str,
    title_color: str,
    sub_color: str,
    title_size: int = 86,
    sub_size: int = 44,
    badge_size: int = 52,
) -> None:
    x0, y0, x1, y1 = box
    pad = 24
    # Card background
    draw.rounded_rectangle(
        [x0 + pad, y0 + pad, x1 - pad, y1 - pad],
        radius=36,
        fill=bg_color,
    )
    # Top accent bar
    draw.rounded_rectangle(
        [x0 + pad + 40, y0 + pad + 26, x1 - pad - 40, y0 + pad + 44],
        radius=9,
        fill=accent_color,
    )

    cx = (x0 + x1) // 2
    cy = (y0 + y1) // 2

    badge_font = load_font(badge_size)
    title_font = load_font(title_size)
    sub_font = load_font(sub_size)

    # Pill badge
    bbox_b = draw.textbbox((0, 0), badge, font=badge_font)
    bw = bbox_b[2] - bbox_b[0]
    bh = bbox_b[3] - bbox_b[1]
    pill_y = cy - 175
    draw.rounded_rectangle(
        [cx - bw // 2 - 36, pill_y - 18, cx + bw // 2 + 36, pill_y + bh + 22],
        radius=30,
        fill=accent_color,
    )
    draw.text((cx, pill_y + bh // 2), badge, font=badge_font, fill="#FFFFFF", anchor="mm")

    # Title
    draw.text((cx, cy + 15), title, font=title_font, fill=title_color, anchor="mm")

    # Subtitle
    draw.text((cx, cy + 140), subtitle, font=sub_font, fill=sub_color, anchor="mm")


def main() -> None:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#0F172A")
    draw = ImageDraw.Draw(img)

    # Row 1: 3 primary action tiles
    top_tiles = [
        (
            (0, 0, 833, ROW_SPLIT),
            "分享目前位置",
            "定位找 4★+ 營業中好店",
            "STEP 1",
            "#115E59",
            "#14B8A6",
            "#FFFFFF",
            "#CCFBF1",
        ),
        (
            (833, 0, 1667, ROW_SPLIT),
            "幫我決定",
            "選擇障礙？隨機抽一間",
            "LUCKY",
            "#92400E",
            "#F59E0B",
            "#FFFFFF",
            "#FEF3C7",
        ),
        (
            (1667, 0, 2500, ROW_SPLIT),
            "更多推薦",
            "看下一批 / 擴大範圍",
            "MORE",
            "#1E3A8A",
            "#3B82F6",
            "#FFFFFF",
            "#DBEAFE",
        ),
    ]
    for box, title, sub, badge, bg, accent, tc, sc in top_tiles:
        draw_centered_text(draw, box, title, sub, badge, bg, accent, tc, sc)

    # Row 2: 5 category tiles
    bottom_tiles = [
        ("小吃", "小吃攤 · 麵店", "01", "#EA580C"),
        ("冰品飲料", "冰店 · 甜品", "02", "#0284C7"),
        ("伴手禮", "餅店 · 糕餅", "03", "#DB2777"),
        ("親子公園", "公園 · 遊樂場", "04", "#16A34A"),
        ("旅遊景點", "歷史 · 博物館", "05", "#7C3AED"),
    ]
    col_w = WIDTH // len(bottom_tiles)
    for idx, (title, sub, badge, accent) in enumerate(bottom_tiles):
        x0 = idx * col_w
        x1 = (idx + 1) * col_w if idx < len(bottom_tiles) - 1 else WIDTH
        draw_centered_text(
            draw,
            (x0, ROW_SPLIT, x1, HEIGHT),
            title,
            sub,
            badge,
            "#1E293B",
            accent,
            "#F8FAFC",
            "#94A3B8",
            title_size=74,
            sub_size=38,
            badge_size=42,
        )

    out_path = Path(__file__).resolve().parent.parent / "assets" / "rich_menu.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)
    print(f"Generated Rich Menu image: {out_path} ({WIDTH}x{HEIGHT})")


if __name__ == "__main__":
    main()
