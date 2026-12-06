"""FastAPI entrypoint for Nearby Places LINE Bot."""

import logging
import time
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Query, Request, Response
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    AsyncApiClient,
    AsyncMessagingApi,
    Configuration,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhook import WebhookParser
from linebot.v3.webhooks import (
    LocationMessageContent,
    MessageEvent,
    TextMessageContent,
)

from app.config import Settings, get_settings
from app.models import CATEGORIES, DEFAULT_CATEGORY_KEY, match_category_from_text
from app.services.flex_builder import (
    build_category_selected_message,
    build_no_results_message,
    build_places_flex_message,
    build_quick_reply,
    build_welcome_message,
)
from app.services.places import GooglePlacesError, GooglePlacesService

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

CATEGORY_TTL_SECONDS = 1800  # 30 minutes


class UserCategoryStore:
    """In-memory per-user category preference store with TTL."""

    def __init__(self, ttl_seconds: int = CATEGORY_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._store: dict[str, tuple[str, float]] = {}

    def set(self, user_id: str, category_key: str) -> None:
        self._store[user_id] = (category_key, time.monotonic() + self._ttl_seconds)

    def get(self, user_id: Optional[str]) -> str:
        if not user_id:
            return DEFAULT_CATEGORY_KEY
        entry = self._store.get(user_id)
        if not entry:
            return DEFAULT_CATEGORY_KEY
        category_key, expires_at = entry
        if time.monotonic() > expires_at:
            self._store.pop(user_id, None)
            return DEFAULT_CATEGORY_KEY
        return category_key


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or get_settings()
    app = FastAPI(
        title="Nearby Places LINE Bot",
        description=(
            "FastAPI LINE Bot powered by Google Places API (New): "
            "4+ stars, >= 30 reviews, currently open, Haversine distance, and Flex Carousel."
        ),
        version="1.0.0",
    )

    places_service = GooglePlacesService(cfg)
    category_store = UserCategoryStore()

    app.state.settings = cfg
    app.state.places_service = places_service
    app.state.category_store = category_store

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/photo")
    async def proxy_place_photo(
        name: str = Query(..., description="Google Places API (New) photo resource name"),
    ) -> Response:
        """Proxy Google Places photos so the API key is never exposed to LINE clients."""
        try:
            image_bytes, content_type = await app.state.places_service.fetch_photo_bytes(name)
        except GooglePlacesError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return Response(
            content=image_bytes,
            media_type=content_type,
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.post("/webhook")
    async def line_webhook(
        request: Request,
        x_line_signature: Optional[str] = Header(default=None, alias="X-Line-Signature"),
    ) -> dict[str, str]:
        if not cfg.line_channel_secret or not cfg.line_channel_access_token:
            raise HTTPException(
                status_code=500,
                detail="LINE_CHANNEL_SECRET and LINE_CHANNEL_ACCESS_TOKEN must be configured.",
            )
        if not x_line_signature:
            raise HTTPException(status_code=400, detail="Missing X-Line-Signature header.")

        body = (await request.body()).decode("utf-8")
        parser = WebhookParser(cfg.line_channel_secret)

        try:
            events = parser.parse(body, x_line_signature)
        except InvalidSignatureError as exc:
            raise HTTPException(status_code=400, detail="Invalid LINE signature.") from exc

        configuration = Configuration(access_token=cfg.line_channel_access_token)
        async with AsyncApiClient(configuration) as api_client:
            line_bot_api = AsyncMessagingApi(api_client)
            for event in events:
                if not isinstance(event, MessageEvent):
                    continue
                await _handle_message_event(
                    event=event,
                    line_bot_api=line_bot_api,
                    places_service=app.state.places_service,
                    category_store=app.state.category_store,
                    cfg=cfg,
                )

        return {"status": "ok"}

    return app


async def _handle_message_event(
    event: MessageEvent,
    line_bot_api: AsyncMessagingApi,
    places_service: GooglePlacesService,
    category_store: UserCategoryStore,
    cfg: Settings,
) -> None:
    """Dispatch incoming LINE text and location messages."""
    user_id = getattr(event.source, "user_id", None)
    message = event.message

    if isinstance(message, LocationMessageContent):
        category_key = category_store.get(user_id)
        category = CATEGORIES[category_key]
        try:
            places = await places_service.search_nearby(
                latitude=message.latitude,
                longitude=message.longitude,
                category_key=category_key,
            )
        except GooglePlacesError as exc:
            logger.exception("Google Places API call failed: %s", exc)
            reply = TextMessage(
                text="抱歉，查詢附近地點時發生錯誤，請稍後再試一次 🙏",
                quick_reply=build_quick_reply(include_location=True),
            )
        else:
            if not places:
                reply = build_no_results_message(
                    category=category,
                    radius_meters=cfg.search_radius_meters,
                    min_rating=cfg.min_rating,
                    min_review_count=cfg.min_review_count,
                )
            else:
                reply = build_places_flex_message(
                    places=places,
                    category=category,
                    public_base_url=cfg.public_base_url,
                )

        await line_bot_api.reply_message(
            ReplyMessageRequest(reply_token=event.reply_token, messages=[reply])
        )
        return

    if isinstance(message, TextMessageContent):
        matched_category = match_category_from_text(message.text)
        if matched_category:
            if user_id:
                category_store.set(user_id, matched_category.key)
            reply = build_category_selected_message(matched_category)
        else:
            current_key = category_store.get(user_id)
            reply = build_welcome_message(CATEGORIES[current_key])

        await line_bot_api.reply_message(
            ReplyMessageRequest(reply_token=event.reply_token, messages=[reply])
        )


app = create_app()
