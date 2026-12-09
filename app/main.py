"""FastAPI entrypoint for Nearby Places LINE Bot."""

from dataclasses import dataclass, field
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
from app.models import (
    CATEGORIES,
    DEFAULT_CATEGORY_KEY,
    Place,
    is_greeting_or_help_text,
    is_lucky_pick_text,
    is_more_recommendations_text,
    match_category_from_text,
)
from app.services.flex_builder import (
    build_category_selected_message,
    build_custom_query_selected_message,
    build_lucky_pick_flex_message,
    build_need_location_for_more_message,
    build_no_more_results_message,
    build_no_results_message,
    build_places_flex_message,
    build_quick_reply,
    build_welcome_message,
)
from app.services.places import GooglePlacesError, GooglePlacesService, pick_lucky_place

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

SESSION_TTL_SECONDS = 1800  # 30 minutes
RADIUS_EXPANSION_STEPS = (1500.0, 3000.0, 5000.0)


@dataclass
class UserSession:
    """Per-user session storing last shared location, category/custom query, and pagination state."""

    category_key: str = DEFAULT_CATEGORY_KEY
    custom_query: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    current_radius: float = 1500.0
    cached_places: list[Place] = field(default_factory=list)
    all_fetched_places: list[Place] = field(default_factory=list)
    shown_place_ids: set[str] = field(default_factory=set)
    last_lucky_place_id: Optional[str] = None
    expires_at: float = 0.0

    @property
    def has_location(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    @property
    def search_label(self) -> str:
        if self.custom_query:
            return f"🔍 {self.custom_query}"
        category = CATEGORIES.get(self.category_key, CATEGORIES[DEFAULT_CATEGORY_KEY])
        return f"{category.emoji} {category.label}"

    def reset_search_state(self, initial_radius: float) -> None:
        self.current_radius = initial_radius
        self.cached_places = []
        self.all_fetched_places = []
        self.shown_place_ids = set()
        self.last_lucky_place_id = None


class UserSessionStore:
    """In-memory per-user session store with TTL."""

    def __init__(self, ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._store: dict[str, UserSession] = {}

    def get(self, user_id: Optional[str]) -> Optional[UserSession]:
        if not user_id:
            return None
        session = self._store.get(user_id)
        if not session:
            return None
        if time.monotonic() > session.expires_at:
            self._store.pop(user_id, None)
            return None
        return session

    def get_or_create(self, user_id: Optional[str], default_radius: float = 1500.0) -> UserSession:
        existing = self.get(user_id)
        if existing is not None:
            existing.expires_at = time.monotonic() + self._ttl_seconds
            return existing
        session = UserSession(
            current_radius=default_radius,
            expires_at=time.monotonic() + self._ttl_seconds,
        )
        if user_id:
            self._store[user_id] = session
        return session


def _next_radius(current_radius: float, max_radius: float) -> Optional[float]:
    """Return the next larger search radius step, or None if already at max."""
    for step in RADIUS_EXPANSION_STEPS:
        if step > current_radius and step <= max_radius:
            return step
    if current_radius < max_radius:
        return max_radius
    return None


def _take_unshown_batch(session: UserSession, page_size: int) -> list[Place]:
    """Pop up to page_size unshown places from session.cached_places."""
    batch: list[Place] = []
    remaining: list[Place] = []
    for place in session.cached_places:
        if place.place_id in session.shown_place_ids:
            continue
        if len(batch) < page_size:
            batch.append(place)
            session.shown_place_ids.add(place.place_id)
        else:
            remaining.append(place)
    session.cached_places = remaining
    return batch


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or get_settings()
    app = FastAPI(
        title="Nearby Places LINE Bot",
        description=(
            "FastAPI LINE Bot powered by Google Places API (New): "
            "4+ stars, >= 30 reviews, currently open, Haversine distance, "
            "free-text keyword search, lucky pick, and Flex Carousel."
        ),
        version="1.2.0",
    )

    places_service = GooglePlacesService(cfg)
    session_store = UserSessionStore()

    app.state.settings = cfg
    app.state.places_service = places_service
    app.state.session_store = session_store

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
                    session_store=app.state.session_store,
                    cfg=cfg,
                )

        return {"status": "ok"}

    return app


async def _fetch_for_session(
    session: UserSession,
    places_service: GooglePlacesService,
) -> list[Place]:
    assert session.latitude is not None and session.longitude is not None
    kwargs = {
        "latitude": session.latitude,
        "longitude": session.longitude,
        "category_key": session.category_key,
        "radius_meters": session.current_radius,
    }
    if session.custom_query:
        kwargs["custom_query"] = session.custom_query
    return await places_service.search_nearby(**kwargs)


async def _search_and_build_reply(
    session: UserSession,
    places_service: GooglePlacesService,
    cfg: Settings,
    *,
    is_more_request: bool = False,
):
    """Fetch places (from cache or Google Places API with radius expansion) and build reply."""
    search_label = session.search_label

    if is_more_request:
        batch = _take_unshown_batch(session, cfg.page_size)
        while not batch:
            next_r = _next_radius(session.current_radius, cfg.max_search_radius_meters)
            if next_r is None:
                return build_no_more_results_message(
                    category=search_label,
                    max_radius_meters=cfg.max_search_radius_meters,
                )
            session.current_radius = next_r
            places = await _fetch_for_session(session, places_service)
            existing_ids = {p.place_id for p in session.all_fetched_places}
            for p in places:
                if p.place_id not in existing_ids:
                    session.all_fetched_places.append(p)
                    existing_ids.add(p.place_id)
            session.cached_places = [
                p for p in places if p.place_id not in session.shown_place_ids
            ]
            batch = _take_unshown_batch(session, cfg.page_size)

        return build_places_flex_message(
            places=batch,
            category=search_label,
            public_base_url=cfg.public_base_url,
        )

    # Fresh search for current location & category/custom_query
    session.reset_search_state(initial_radius=cfg.search_radius_meters)
    places = await _fetch_for_session(session, places_service)
    session.all_fetched_places = list(places)
    session.cached_places = list(places)
    batch = _take_unshown_batch(session, cfg.page_size)

    if not batch:
        return build_no_results_message(
            category=search_label,
            radius_meters=session.current_radius,
            min_rating=cfg.min_rating,
            min_review_count=cfg.min_review_count,
        )

    return build_places_flex_message(
        places=batch,
        category=search_label,
        public_base_url=cfg.public_base_url,
    )


async def _lucky_pick_reply(
    session: UserSession,
    places_service: GooglePlacesService,
    cfg: Settings,
):
    """Pick one featured place using score-weighted randomness."""
    search_label = session.search_label
    if not session.all_fetched_places:
        session.reset_search_state(initial_radius=cfg.search_radius_meters)
        places = await _fetch_for_session(session, places_service)
        session.all_fetched_places = list(places)
        session.cached_places = list(places)

    if not session.all_fetched_places:
        return build_no_results_message(
            category=search_label,
            radius_meters=session.current_radius,
            min_rating=cfg.min_rating,
            min_review_count=cfg.min_review_count,
        )

    winner = pick_lucky_place(
        session.all_fetched_places,
        exclude_place_id=session.last_lucky_place_id,
    )
    assert winner is not None
    session.last_lucky_place_id = winner.place_id
    return build_lucky_pick_flex_message(
        place=winner,
        search_label=search_label,
        public_base_url=cfg.public_base_url,
    )


async def _handle_message_event(
    event: MessageEvent,
    line_bot_api: AsyncMessagingApi,
    places_service: GooglePlacesService,
    session_store: UserSessionStore,
    cfg: Settings,
) -> None:
    """Dispatch incoming LINE text and location messages."""
    user_id = getattr(event.source, "user_id", None)
    message = event.message

    if isinstance(message, LocationMessageContent):
        session = session_store.get_or_create(user_id, default_radius=cfg.search_radius_meters)
        session.latitude = message.latitude
        session.longitude = message.longitude
        try:
            reply = await _search_and_build_reply(
                session=session,
                places_service=places_service,
                cfg=cfg,
                is_more_request=False,
            )
        except GooglePlacesError as exc:
            logger.exception("Google Places API call failed: %s", exc)
            reply = TextMessage(
                text="抱歉，查詢附近地點時發生錯誤，請稍後再試一次 🙏",
                quick_reply=build_quick_reply(include_location=True),
            )

        await line_bot_api.reply_message(
            ReplyMessageRequest(reply_token=event.reply_token, messages=[reply])
        )
        return

    if isinstance(message, TextMessageContent):
        text = message.text.strip()

        # 1. Lucky pick ("🎲 幫我決定")
        if is_lucky_pick_text(text):
            session = session_store.get(user_id)
            if session is None or not session.has_location:
                reply = build_need_location_for_more_message()
            else:
                try:
                    reply = await _lucky_pick_reply(
                        session=session,
                        places_service=places_service,
                        cfg=cfg,
                    )
                except GooglePlacesError as exc:
                    logger.exception("Google Places API call failed: %s", exc)
                    reply = TextMessage(
                        text="抱歉，隨機推薦時發生錯誤，請稍後再試一次 🙏",
                        quick_reply=build_quick_reply(include_location=True, include_lucky=True),
                    )
            await line_bot_api.reply_message(
                ReplyMessageRequest(reply_token=event.reply_token, messages=[reply])
            )
            return

        # 2. More recommendations ("➕ 我要更多推薦")
        if is_more_recommendations_text(text):
            session = session_store.get(user_id)
            if session is None or not session.has_location:
                reply = build_need_location_for_more_message()
            else:
                try:
                    reply = await _search_and_build_reply(
                        session=session,
                        places_service=places_service,
                        cfg=cfg,
                        is_more_request=True,
                    )
                except GooglePlacesError as exc:
                    logger.exception("Google Places API call failed: %s", exc)
                    reply = TextMessage(
                        text="抱歉，載入更多推薦時發生錯誤，請稍後再試一次 🙏",
                        quick_reply=build_quick_reply(include_location=True, include_more=True),
                    )
            await line_bot_api.reply_message(
                ReplyMessageRequest(reply_token=event.reply_token, messages=[reply])
            )
            return

        # 3. Greeting / help prompt
        if is_greeting_or_help_text(text):
            session = session_store.get(user_id)
            current_key = session.category_key if session else DEFAULT_CATEGORY_KEY
            reply = build_welcome_message(CATEGORIES[current_key])
            await line_bot_api.reply_message(
                ReplyMessageRequest(reply_token=event.reply_token, messages=[reply])
            )
            return

        # 4. Fixed category match
        matched_category = match_category_from_text(text)
        if matched_category:
            session = session_store.get_or_create(user_id, default_radius=cfg.search_radius_meters)
            session.category_key = matched_category.key
            session.custom_query = None
            if session.has_location:
                try:
                    reply = await _search_and_build_reply(
                        session=session,
                        places_service=places_service,
                        cfg=cfg,
                        is_more_request=False,
                    )
                except GooglePlacesError as exc:
                    logger.exception("Google Places API call failed: %s", exc)
                    reply = TextMessage(
                        text="抱歉，查詢附近地點時發生錯誤，請稍後再試一次 🙏",
                        quick_reply=build_quick_reply(include_location=True),
                    )
            else:
                reply = build_category_selected_message(matched_category)

            await line_bot_api.reply_message(
                ReplyMessageRequest(reply_token=event.reply_token, messages=[reply])
            )
            return

        # 5. Free-text keyword search (e.g. "牛肉麵", "臭豆腐", "室內停車場")
        session = session_store.get_or_create(user_id, default_radius=cfg.search_radius_meters)
        session.custom_query = text[:40]
        if session.has_location:
            try:
                reply = await _search_and_build_reply(
                    session=session,
                    places_service=places_service,
                    cfg=cfg,
                    is_more_request=False,
                )
            except GooglePlacesError as exc:
                logger.exception("Google Places API call failed: %s", exc)
                reply = TextMessage(
                    text="抱歉，搜尋附近地點時發生錯誤，請稍後再試一次 🙏",
                    quick_reply=build_quick_reply(include_location=True),
                )
        else:
            reply = build_custom_query_selected_message(session.custom_query)

        await line_bot_api.reply_message(
            ReplyMessageRequest(reply_token=event.reply_token, messages=[reply])
        )


app = create_app()
