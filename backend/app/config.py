from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parents[1] / ".env", extra="ignore")

    # Persistence: "memory" (dev adapter, JSON snapshot optional) or "firestore"
    data_backend: str = "memory"
    dev_data_file: str = ""  # optional JSON snapshot for the memory adapter
    google_cloud_project: str = ""
    gemini_live_location: str = "us-central1"  # Live API region
    gemini_agent_location: str = "global"  # ADK text agent location (newer models are global-only)
    firestore_database: str = "(default)"
    gcs_bucket: str = ""

    # Auth: "dev" (local signed tokens for synthetic demo users) or "firebase"
    auth_mode: str = "dev"
    dev_token_secret: str = "change-me-dev-only"
    firebase_project_id: str = ""

    # Gemini. Model ids are NEVER hardcoded; verify against current Google docs / models.list.
    gemini_api_key: str = ""
    google_genai_use_vertexai: bool = False
    gemini_live_model: str = ""
    gemini_agent_model: str = ""

    # Safeguards
    rate_limit_per_minute: int = 60
    max_live_sessions_per_user: int = 1
    max_live_session_seconds: int = 600
    max_daily_live_sessions: int = 50
    cors_origins: str = "http://localhost:5173"
    synthetic_banner: str = "SYNTHETIC DEMONSTRATION DATA - not connected to real machinery"


@lru_cache
def get_settings() -> Settings:
    return Settings()
