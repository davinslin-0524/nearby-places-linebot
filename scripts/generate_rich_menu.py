#!/usr/bin/env python3
"""Generate a compact 2500x843 LINE Rich Menu PNG so it doesn't crowd the Flex cards above."""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

WIDTH = 2500
HEIGHT = 843
ROW_SPLIT = 421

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


def draw_compact_tile(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    title: str,
    subtitle: str,
    bg_color: str,
    accent_color: str,
    title_color: str,
    sub_color: str,
    title_size: int = 84,
    sub_size: int = 40,
) -> None:
    x0, y0, x1, y1 = box
    pad_x = 18
    pad_y = 16
    # Card background
    draw.rounded_rectangle(
        [x0 + pad_x, y0 + pad_y, x1 - pad_x, y1 - pad_y],
        radius=28,
        fill=bg_color,
    )
    # Top accent bar
    draw.rounded_rectangle(
        [x0 + pad_x + 36, y0 + pad_y + 18, x1 - pad_x - 36, y0 + pad_y + 32],
        radius=7,
        fill=accent_color,
    )

    cx = (x0 + x1) // 2
    cy = (y0 + y1) // 2

    title_font = load_font(title_size)
    sub_font = load_font(sub_size)

    draw.text((cx, cy - 22), title, font=title_font, fill=title_color, anchor="mm")
    draw.text((cx, cy + 78), subtitle, font=sub_font, fill=sub_color, anchor="mm")


def main() -> None:
    img = Image.new("RGB", (WIDTH, HEIGHT), "#0F172A")
    draw = ImageDraw.Draw(img)

    # Row 1: 3 primary action tiles (height 421px)
    top_tiles = [
        (
            (0, 0, 833, ROW_SPLIT),
            "分享目前位置",
            "定位找 4★+ 營業中好店",
            "#115E59",
            "#14B8A6",
            "#FFFFFF",
            "#CCFBF1",
        ),
        (
            (833, 0, 1667, ROW_SPLIT),
            "幫我決定",
            "隨機抽一間好店",
            "#92400E",
            "#F59E0B",
            "#FFFFFF",
            "#FEF3C7",
        ),
        (
            (1667, 0, 2500, ROW_SPLIT),
            "更多推薦",
            "下一批 / 擴大範圍",
            "#1E3A8A",
            "#3B82F6",
            "#FFFFFF",
            "#DBEAFE",
        ),
    ]
    for box, title, sub, bg, accent, tc, sc in top_tiles:
        draw_compact_tile(draw, box, title, sub, bg, accent, tc, sc, title_size=82, sub_size=40)

    # Row 2: 5 category tiles (height 422px)
    bottom_tiles = [
        ("小吃", "小吃攤 · 麵店", "#EA580C"),
        ("冰品飲料", "冰店 · 甜品", "#0284C7"),
        ("伴手禮", "餅店 · 糕餅", "#DB2777"),
        ("親子公園", "公園 · 遊樂場", "#16A34A"),
        ("旅遊景點", "歷史 · 博物館", "#7C3AED"),
    ]
    col_w = WIDTH // len(bottom_tiles)
    for idx, (title, sub, accent) in enumerate(bottom_tiles):
        x0 = idx * col_w
        x1 = (idx + 1) * col_w if idx < len(bottom_tiles) - 1 else WIDTH
        draw_compact_tile(
            draw,
            (x0, ROW_SPLIT, x1, HEIGHT),
            title,
            sub,
            "#1E293B",
            accent,
            "#F8FAFC",
            "#94A3B8",
            title_size=72,
            sub_size=36,
        )

    out_path = Path(__file__).resolve().parent.parent / "assets" / "rich_menu.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)
    print(f"Generated compact Rich Menu image: {out_path} ({WIDTH}x{HEIGHT})")


if __name__ == "__main__":
    main()
