#!/usr/bin/env python3
"""Create, upload, and set the default LINE Rich Menu for Nearby Places LINE Bot.

Usage:
  export LINE_CHANNEL_ACCESS_TOKEN="your_token"
  python3 scripts/setup_rich_menu.py
"""

import os
from pathlib import Path
import sys

from dotenv import load_dotenv
import httpx

LINE_API_BASE = "https://api.line.me/v2/bot"
LINE_DATA_API_BASE = "https://api-data.line.me/v2/bot"
RICH_MENU_NAME = "Nearby Places Menu"

RICH_MENU_PAYLOAD = {
    "size": {"width": 2500, "height": 1686},
    "selected": True,
    "name": RICH_MENU_NAME,
    "chatBarText": "📍 附近高評價選單",
    "areas": [
        # Row 1: Location, Lucky Pick, More Recommendations
        {
            "bounds": {"x": 0, "y": 0, "width": 833, "height": 843},
            "action": {
                "type": "uri",
                "label": "分享目前位置",
                "uri": "https://line.me/R/nv/location/",
            },
        },
        {
            "bounds": {"x": 833, "y": 0, "width": 834, "height": 843},
            "action": {"type": "message", "label": "幫我決定", "text": "幫我決定"},
        },
        {
            "bounds": {"x": 1667, "y": 0, "width": 833, "height": 843},
            "action": {"type": "message", "label": "更多推薦", "text": "我要更多推薦"},
        },
        # Row 2: 5 Categories
        {
            "bounds": {"x": 0, "y": 843, "width": 500, "height": 843},
            "action": {"type": "message", "label": "小吃", "text": "小吃"},
        },
        {
            "bounds": {"x": 500, "y": 843, "width": 500, "height": 843},
            "action": {"type": "message", "label": "冰品飲料", "text": "冰品飲料"},
        },
        {
            "bounds": {"x": 1000, "y": 843, "width": 500, "height": 843},
            "action": {"type": "message", "label": "伴手禮", "text": "伴手禮"},
        },
        {
            "bounds": {"x": 1500, "y": 843, "width": 500, "height": 843},
            "action": {"type": "message", "label": "親子公園", "text": "親子公園"},
        },
        {
            "bounds": {"x": 2000, "y": 843, "width": 500, "height": 843},
            "action": {"type": "message", "label": "旅遊景點", "text": "旅遊景點"},
        },
    ],
}


def main() -> None:
    load_dotenv()
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token:
        print("Error: LINE_CHANNEL_ACCESS_TOKEN environment variable is required.", file=sys.stderr)
        sys.exit(1)

    image_path = Path(__file__).resolve().parent.parent / "assets" / "rich_menu.png"
    if not image_path.exists():
        print(f"Error: Rich Menu image not found at {image_path}", file=sys.stderr)
        sys.exit(1)

    headers = {"Authorization": f"Bearer {token}"}

    with httpx.Client(timeout=20.0) as client:
        # 1. Remove previous menus with the same name
        list_resp = client.get(f"{LINE_API_BASE}/richmenu/list", headers=headers)
        if list_resp.status_code == 200:
            for menu in list_resp.json().get("richmenus", []):
                if menu.get("name") == RICH_MENU_NAME:
                    old_id = menu["richMenuId"]
                    client.delete(f"{LINE_API_BASE}/richmenu/{old_id}", headers=headers)
                    print(f"Deleted previous Rich Menu: {old_id}")

        # 2. Create Rich Menu
        create_resp = client.post(
            f"{LINE_API_BASE}/richmenu",
            headers={**headers, "Content-Type": "application/json"},
            json=RICH_MENU_PAYLOAD,
        )
        create_resp.raise_for_status()
        rich_menu_id = create_resp.json()["richMenuId"]
        print(f"Created Rich Menu: {rich_menu_id}")

        # 3. Upload PNG image
        img_bytes = image_path.read_bytes()
        upload_resp = client.post(
            f"{LINE_DATA_API_BASE}/richmenu/{rich_menu_id}/content",
            headers={**headers, "Content-Type": "image/png"},
            content=img_bytes,
        )
        upload_resp.raise_for_status()
        print(f"Uploaded Rich Menu image ({len(img_bytes):,} bytes)")

        # 4. Set as default Rich Menu for all users
        default_resp = client.post(
            f"{LINE_API_BASE}/user/all/richmenu/{rich_menu_id}",
            headers=headers,
        )
        default_resp.raise_for_status()
        print("Successfully set as default Rich Menu for all users!")


if __name__ == "__main__":
    main()
