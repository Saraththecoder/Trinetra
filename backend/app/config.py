"""Environment configuration for Trinetra backend."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
MANIFEST_PATH = ROOT_DIR / "data" / "manifest.json"

load_dotenv(ROOT_DIR / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(value: str | None, default: int) -> int:
    try:
        return int(value) if value is not None and value.strip() else default
    except ValueError:
        return default


def _parse_list(value: str | None, default: tuple[str, ...]) -> tuple[str, ...]:
    if not value or not value.strip():
        return default
    return tuple(item.strip() for item in value.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    app_env: str
    cors_origins: tuple[str, ...]
    max_script_chars: int
    max_csv_bytes: int
    max_csv_rows: int
    rate_limit_per_minute: int
    request_timeout_seconds: float
    database_url: str
    supabase_url: str
    supabase_jwt_secret: str
    local_demo_mode: bool
    live_llm_enabled: bool
    live_search_enabled: bool
    llm_provider: str
    llm_model: str
    llm_api_key: str
    gemini_api_key: str
    tavily_api_key: str
    sarvam_api_key: str
    llm_base_url: str
    llm_timeout_seconds: float

    @property
    def allow_fixtures(self) -> bool:
        return self.app_env.lower() != "production"

    @property
    def llm_configured(self) -> bool:
        return bool(
            self.live_llm_enabled
            and self.llm_provider
            and self.llm_model
            and self.llm_api_key
            and self.llm_base_url
        )

    @property
    def live_search_configured(self) -> bool:
        return bool(
            self.live_search_enabled
            and (self.gemini_api_key or (self.llm_provider.lower() == "gemini" and self.llm_api_key))
        )


def load_settings() -> Settings:
    return Settings(
        app_env=os.getenv("APP_ENV", "development").strip().lower() or "development",
        cors_origins=_parse_list(
            os.getenv("CORS_ORIGINS"),
            ("http://localhost:5173", "http://127.0.0.1:5173"),
        ),
        max_script_chars=_parse_int(os.getenv("MAX_SCRIPT_CHARS"), 20000),
        max_csv_bytes=_parse_int(os.getenv("MAX_CSV_BYTES"), 2 * 1024 * 1024),
        max_csv_rows=_parse_int(os.getenv("MAX_CSV_ROWS"), 500),
        rate_limit_per_minute=_parse_int(os.getenv("RATE_LIMIT_PER_MINUTE"), 30),
        request_timeout_seconds=float(_parse_int(os.getenv("REQUEST_TIMEOUT_SECONDS"), 15)),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
        supabase_jwt_secret=os.getenv("SUPABASE_JWT_SECRET", "").strip(),
        local_demo_mode=_parse_bool(os.getenv("LOCAL_DEMO_MODE"), False),
        live_llm_enabled=_parse_bool(os.getenv("LIVE_LLM_ENABLED"), False),
        live_search_enabled=_parse_bool(os.getenv("LIVE_SEARCH_ENABLED"), False),
        llm_provider=os.getenv("LLM_PROVIDER", "").strip(),
        llm_model=os.getenv("LLM_MODEL", "").strip(),
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip()
        or (
            os.getenv("LLM_API_KEY", "").strip()
            if os.getenv("LLM_PROVIDER", "").strip().lower() == "gemini"
            else ""
        ),
        tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
        sarvam_api_key=os.getenv("SARVAM_API_KEY", "").strip(),
        llm_base_url=os.getenv("LLM_BASE_URL", "").strip().rstrip("/"),
        llm_timeout_seconds=float(_parse_int(os.getenv("LLM_TIMEOUT_SECONDS"), 10)),
    )
