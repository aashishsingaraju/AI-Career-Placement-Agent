"""Central configuration, read from environment variables / .env file."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    # LLM
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    # Tried in order when the primary model is overloaded, rate-limited or retired.
    GEMINI_FALLBACK_MODELS: str = os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.7-flash,gemini-3.5-flash,gemini-3.5-flash-lite")
    GEMINI_TIMEOUT: float = float(os.getenv("GEMINI_TIMEOUT", "45"))  # seconds per request
    GEMINI_MAX_RETRIES: int = int(os.getenv("GEMINI_MAX_RETRIES", "1"))         # retries per model
    GEMINI_RETRY_DELAY: float = float(os.getenv("GEMINI_RETRY_DELAY", "1.5"))     # seconds (grows per retry)
    GEMINI_COOLDOWN_SECONDS: float = float(os.getenv("GEMINI_COOLDOWN_SECONDS", "60"))  # skip a busy model this long
    GEMINI_EMBED_MODEL: str = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")

    # Database
    DB_BACKEND: str = os.getenv("DB_BACKEND", "auto").lower()
    MONGO_URI: str = os.getenv("MONGO_URI", "mongodb://localhost:27017")
    MONGO_DB: str = os.getenv("MONGO_DB", "career_agent")

    # Job discovery
    ENABLE_REMOTIVE: bool = _bool("ENABLE_REMOTIVE", True)
    ADZUNA_APP_ID: str = os.getenv("ADZUNA_APP_ID", "").strip()
    ADZUNA_APP_KEY: str = os.getenv("ADZUNA_APP_KEY", "").strip()
    ADZUNA_COUNTRY: str = os.getenv("ADZUNA_COUNTRY", "in")
    JSEARCH_API_KEY: str = os.getenv("JSEARCH_API_KEY", "").strip()
    JOB_CACHE_HOURS: float = float(os.getenv("JOB_CACHE_HOURS", "6"))
    HTTP_TIMEOUT: float = float(os.getenv("HTTP_TIMEOUT", "10"))

    # Automation (n8n) - see backend/events.py
    N8N_WEBHOOK_URL: str = os.getenv("N8N_WEBHOOK_URL", "").strip()
    N8N_WEBHOOK_SECRET: str = os.getenv("N8N_WEBHOOK_SECRET", "").strip()

    # Sign-in (JWT). Use a long random string in production.
    JWT_SECRET: str = os.getenv("JWT_SECRET", "").strip()
    JWT_EXPIRE_MINUTES: int = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

    # Web
    # Comma-separated list of allowed browser origins, or "*" for any (dev only).
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "*")

    # Misc
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "10"))
    DATA_DIR: Path = ROOT_DIR / "backend" / "data"


settings = Settings()
