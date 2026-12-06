"""Tests for FastAPI endpoints and LINE webhook signature validation."""

import base64
import hashlib
import hmac
import json
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Place


def _sign(body: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def test_health_endpoint() -> None:
    app = create_app(Settings())
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_webhook_rejects_invalid_signature() -> None:
    cfg = Settings(
        line_channel_secret="test_secret",
        line_channel_access_token="test_token",
    )
    app = create_app(cfg)
    client = TestClient(app)

    resp = client.post(
        "/webhook",
        content="{}",
        headers={"X-Line-Signature": "invalid-sig"},
    )
    assert resp.status_code == 400


def test_webhook_handles_location_event_and_replies_with_flex() -> None:
    secret = "test_secret"
    cfg = Settings(
        line_channel_secret=secret,
        line_channel_access_token="test_token",
        google_places_api_key="test_places_key",
    )
    app = create_app(cfg)

    mock_place = Place(
        place_id="p1",
        name="測試拉麵",
        address="台北市信義區測試路 1 號",
        latitude=25.034,
        longitude=121.564,
        rating=4.5,
        user_rating_count=150,
        open_now=True,
        distance_meters=120.0,
        google_maps_uri="https://maps.google.com/?cid=1",
    )
    app.state.places_service.search_nearby = AsyncMock(return_value=[mock_place])

    payload = {
        "destination": "U00000000000000000000000000000000",
        "events": [
            {
                "type": "message",
                "mode": "active",
                "timestamp": 1700000000000,
                "source": {"type": "user", "userId": "U1234567890"},
                "webhookEventId": "01H00000000000000000000000",
                "deliveryContext": {"isRedelivery": False},
                "replyToken": "reply-token-123",
                "message": {
                    "id": "100001",
                    "type": "location",
                    "title": "台北 101",
                    "address": "台北市信義區信義路五段7號",
                    "latitude": 25.033964,
                    "longitude": 121.564468,
                },
            }
        ],
    }
    body = json.dumps(payload)
    signature = _sign(body, secret)

    with patch("app.main.AsyncMessagingApi.reply_message", new_callable=AsyncMock) as mock_reply:
        client = TestClient(app)
        resp = client.post(
            "/webhook",
            content=body,
            headers={"X-Line-Signature": signature, "Content-Type": "application/json"},
        )

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    mock_reply.assert_awaited_once()
    reply_request = mock_reply.await_args.args[0]
    assert reply_request.reply_token == "reply-token-123"
    assert reply_request.messages[0].type == "flex"
