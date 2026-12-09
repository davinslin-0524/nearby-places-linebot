"""Per-user session store with optional GCP Firestore persistence and in-memory fallback."""

from dataclasses import dataclass, field
import logging
import time
from typing import Any, Optional

from app.models import CATEGORIES, DEFAULT_CATEGORY_KEY, Place

logger = logging.getLogger(__name__)

SESSION_TTL_SECONDS = 1800  # 30 minutes for in-memory pagination cache
FIRESTORE_LOCATION_TTL_SECONDS = 86400 * 7  # 7 days persisted last location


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
    """Session store backed by in-memory cache with optional Firestore persistence."""

    def __init__(
        self,
        *,
        ttl_seconds: int = SESSION_TTL_SECONDS,
        use_firestore: bool = False,
        firestore_collection: str = "linebot_sessions",
        firestore_client: Any = None,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._store: dict[str, UserSession] = {}
        self._collection_name = firestore_collection
        self._firestore_client = firestore_client
        self._firestore_enabled = use_firestore
        self._firestore_failed = False

        if self._firestore_enabled and self._firestore_client is None:
            self._init_firestore()

    def _init_firestore(self) -> None:
        try:
            from google.cloud import firestore  # type: ignore[import-untyped]

            self._firestore_client = firestore.Client()
            logger.info("Firestore session persistence enabled (collection=%s).", self._collection_name)
        except Exception as exc:
            self._firestore_failed = True
            self._firestore_client = None
            logger.warning(
                "Firestore unavailable; falling back to in-memory session store: %s", exc
            )

    def _load_from_firestore(self, user_id: str, default_radius: float) -> Optional[UserSession]:
        if not self._firestore_enabled or self._firestore_failed or self._firestore_client is None:
            return None
        try:
            doc = self._firestore_client.collection(self._collection_name).document(user_id).get()
            if not doc.exists:
                return None
            data = doc.to_dict() or {}
            updated_at = float(data.get("updated_at", 0.0))
            if updated_at and (time.time() - updated_at > FIRESTORE_LOCATION_TTL_SECONDS):
                return None
            lat = data.get("latitude")
            lng = data.get("longitude")
            cat_key = data.get("category_key", DEFAULT_CATEGORY_KEY)
            if cat_key not in CATEGORIES:
                cat_key = DEFAULT_CATEGORY_KEY
            session = UserSession(
                category_key=cat_key,
                custom_query=data.get("custom_query"),
                latitude=float(lat) if lat is not None else None,
                longitude=float(lng) if lng is not None else None,
                current_radius=default_radius,
                expires_at=time.monotonic() + self._ttl_seconds,
            )
            self._store[user_id] = session
            return session
        except Exception as exc:
            self._firestore_failed = True
            logger.warning("Failed reading session from Firestore; disabling Firestore: %s", exc)
            return None

    def save(self, user_id: Optional[str], session: UserSession) -> None:
        """Persist location and active query preferences to Firestore if enabled."""
        if not user_id:
            return
        session.expires_at = time.monotonic() + self._ttl_seconds
        self._store[user_id] = session

        if not self._firestore_enabled or self._firestore_failed or self._firestore_client is None:
            return
        try:
            self._firestore_client.collection(self._collection_name).document(user_id).set(
                {
                    "latitude": session.latitude,
                    "longitude": session.longitude,
                    "category_key": session.category_key,
                    "custom_query": session.custom_query,
                    "updated_at": time.time(),
                }
            )
        except Exception as exc:
            self._firestore_failed = True
            logger.warning("Failed writing session to Firestore; disabling Firestore: %s", exc)

    def get(self, user_id: Optional[str], default_radius: float = 1500.0) -> Optional[UserSession]:
        if not user_id:
            return None
        session = self._store.get(user_id)
        if session is not None:
            if time.monotonic() <= session.expires_at:
                return session
            self._store.pop(user_id, None)
        return self._load_from_firestore(user_id, default_radius=default_radius)

    def get_or_create(self, user_id: Optional[str], default_radius: float = 1500.0) -> UserSession:
        existing = self.get(user_id, default_radius=default_radius)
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
