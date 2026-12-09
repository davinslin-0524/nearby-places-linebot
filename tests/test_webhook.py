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


def _make_place(idx: int) -> Place:
    return Place(
        place_id=f"p{idx}",
        name=f"小吃店 {idx}",
        address=f"台北市信義區測試路 {idx} 號",
        latitude=25.034 + idx * 0.0005,
        longitude=121.564,
        rating=4.5,
        user_rating_count=100 + idx,
        open_now=True,
        distance_meters=100.0 * idx,
        google_maps_uri=f"https://maps.google.com/?cid={idx}",
    )


def _post_event(client: TestClient, secret: str, message: dict, reply_token: str) -> None:
    payload = {
        "destination": "U00000000000000000000000000000000",
        "events": [
            {
                "type": "message",
                "mode": "active",
                "timestamp": 1700000000000,
                "source": {"type": "user", "userId": "U_FLOW_USER"},
                "webhookEventId": f"01H{reply_token}",
                "deliveryContext": {"isRedelivery": False},
                "replyToken": reply_token,
                "message": message,
            }
        ],
    }
    body = json.dumps(payload)
    resp = client.post(
        "/webhook",
        content=body,
        headers={
            "X-Line-Signature": _sign(body, secret),
            "Content-Type": "application/json",
        },
    )
    assert resp.status_code == 200


def test_webhook_switch_category_and_more_recommendations_without_resharing_location() -> None:
    secret = "test_secret"
    cfg = Settings(
        line_channel_secret=secret,
        line_channel_access_token="test_token",
        google_places_api_key="test_places_key",
        page_size=2,
        search_radius_meters=1500.0,
        max_search_radius_meters=3000.0,
        use_firestore=False,
    )
    app = create_app(cfg)

    search_mock = AsyncMock(
        side_effect=[
            # 1) Initial location share (default snack)
            [_make_place(1)],
            # 2) User switches to 小吃 at remembered location -> 3 results (page 1 shows 2, cache keeps 1)
            [_make_place(10), _make_place(11), _make_place(12)],
            # 3) Cache exhausted on 2nd "我要更多推薦" -> expands radius to 3000m and returns new place 13
            [_make_place(10), _make_place(11), _make_place(12), _make_place(13)],
        ]
    )
    app.state.places_service.search_nearby = search_mock
    client = TestClient(app)

    with patch("app.main.AsyncMessagingApi.reply_message", new_callable=AsyncMock) as mock_reply:
        # Step 1: Share location
        _post_event(
            client,
            secret,
            {
                "id": "m1",
                "type": "location",
                "title": "台北 101",
                "address": "台北市信義區",
                "latitude": 25.033964,
                "longitude": 121.564468,
            },
            "rt-1",
        )
        # Step 2: Select 小吃 without re-sharing location
        _post_event(
            client,
            secret,
            {"id": "m2", "type": "text", "text": "小吃", "quoteToken": "q2"},
            "rt-2",
        )
        # Step 3: Ask for 我要更多推薦 (served from cache: p12)
        _post_event(
            client,
            secret,
            {"id": "m3", "type": "text", "text": "我要更多推薦", "quoteToken": "q3"},
            "rt-3",
        )
        # Step 4: Ask for 我要更多推薦 again (expands radius to 3000m: p13)
        _post_event(
            client,
            secret,
            {"id": "m4", "type": "text", "text": "我要更多推薦", "quoteToken": "q4"},
            "rt-4",
        )

    assert mock_reply.await_count == 4
    # Step 2 replied with 2 snack places (Flex)
    step2_msg = mock_reply.await_args_list[1].args[0].messages[0]
    assert step2_msg.type == "flex"
    assert "2 間" in step2_msg.alt_text
    # Step 3 replied with remaining 1 cached snack place (p12)
    step3_msg = mock_reply.await_args_list[2].args[0].messages[0]
    assert step3_msg.type == "flex"
    assert "1 間" in step3_msg.alt_text
    # Step 4 expanded radius to 3000m and returned p13
    step4_msg = mock_reply.await_args_list[3].args[0].messages[0]
    assert step4_msg.type == "flex"
    assert "1 間" in step4_msg.alt_text
    assert search_mock.await_args_list[1].kwargs["category_key"] == "snack"
    assert search_mock.await_args_list[2].kwargs["radius_meters"] == 3000.0


def test_webhook_free_text_search_and_lucky_pick() -> None:
    secret = "test_secret"
    cfg = Settings(
        line_channel_secret=secret,
        line_channel_access_token="test_token",
        google_places_api_key="test_places_key",
        use_firestore=False,
    )
    app = create_app(cfg)

    search_mock = AsyncMock(
        side_effect=[
            [_make_place(1)],
            [_make_place(20), _make_place(21)],
        ]
    )
    app.state.places_service.search_nearby = search_mock
    client = TestClient(app)

    with patch("app.main.AsyncMessagingApi.reply_message", new_callable=AsyncMock) as mock_reply:
        _post_event(
            client,
            secret,
            {
                "id": "m10",
                "type": "location",
                "title": "樂華夜市",
                "address": "新北市永和區",
                "latitude": 25.0086,
                "longitude": 121.5123,
            },
            "rt-10",
        )
        # Free-text keyword search
        _post_event(
            client,
            secret,
            {"id": "m11", "type": "text", "text": "牛肉麵", "quoteToken": "q11"},
            "rt-11",
        )
        # Lucky pick #1 & #2 (must avoid repeating the same place back-to-back)
        _post_event(
            client,
            secret,
            {"id": "m12", "type": "text", "text": "幫我決定", "quoteToken": "q12"},
            "rt-12",
        )
        _post_event(
            client,
            secret,
            {"id": "m13", "type": "text", "text": "再抽一間", "quoteToken": "q13"},
            "rt-13",
        )

    assert mock_reply.await_count == 4
    assert search_mock.await_args_list[1].kwargs["custom_query"] == "牛肉麵"

    lucky1 = mock_reply.await_args_list[2].args[0].messages[0]
    lucky2 = mock_reply.await_args_list[3].args[0].messages[0]
    assert lucky1.type == "flex" and "幫你選好了" in lucky1.alt_text
    assert lucky2.type == "flex" and "幫你選好了" in lucky2.alt_text
    assert lucky1.alt_text != lucky2.alt_text


def test_firestore_session_store_persists_and_reloads_location() -> None:
    from app.services.session_store import UserSessionStore

    stored_docs: dict[str, dict] = {}

    class FakeDocSnap:
        def __init__(self, data):
            self._data = data
            self.exists = data is not None

        def to_dict(self):
            return self._data

    class FakeDocRef:
        def __init__(self, doc_id: str):
            self._id = doc_id

        def set(self, data: dict) -> None:
            stored_docs[self._id] = dict(data)

        def get(self) -> FakeDocSnap:
            return FakeDocSnap(stored_docs.get(self._id))

    class FakeCollection:
        def document(self, doc_id: str) -> FakeDocRef:
            return FakeDocRef(doc_id)

    class FakeFirestoreClient:
        def collection(self, name: str) -> FakeCollection:
            return FakeCollection()

    fake_client = FakeFirestoreClient()
    store1 = UserSessionStore(use_firestore=True, firestore_client=fake_client)
    s1 = store1.get_or_create("U_PERSIST")
    s1.latitude = 25.0086
    s1.longitude = 121.5123
    s1.custom_query = "臭豆腐"
    store1.save("U_PERSIST", s1)

    # Simulate Cloud Run cold start with a brand-new empty in-memory store
    store2 = UserSessionStore(use_firestore=True, firestore_client=fake_client)
    reloaded = store2.get("U_PERSIST")
    assert reloaded is not None
    assert reloaded.latitude == 25.0086
    assert reloaded.longitude == 121.5123
    assert reloaded.custom_query == "臭豆腐"


