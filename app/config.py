"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for Nearby Places LINE Bot."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LINE Messaging API
    line_channel_access_token: str = ""
    line_channel_secret: str = ""

    # Google Places API (New)
    google_places_api_key: str = ""

    # Search & filter defaults
    search_radius_meters: float = 1500.0
    max_search_radius_meters: float = 5000.0
    min_rating: float = 4.0
    min_review_count: int = 30
    max_results: int = 30
    page_size: int = 10
    language_code: str = "zh-TW"

    # Optional public HTTPS base URL for proxying place photos without exposing API key
    # Example: https://your-service.onrender.com
    public_base_url: str = ""

    # Firestore persistence for user location & preferences (auto-falls back to memory if unavailable)
    use_firestore: bool = True
    firestore_collection: str = "linebot_sessions"


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
