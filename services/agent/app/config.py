from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    app_port: int = 8000
    cors_origins: str = "http://localhost:3000,https://momo-ai-agent.vercel.app"

    # Cloud BFF -> Agent shared secret (Review #2 & #3).
    # When non-empty, ALL /v1/* endpoints require `Authorization: Bearer <AGENT_API_KEY>`.
    agent_api_key: str = ""

    # Gemini API (google-genai)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    # Review #5: text-embedding-004 is deprecated; use gemini-embedding-001 with MRL 768 dims.
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768

    # Supabase Postgres + pgvector (falls back to SQLite when empty)
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    local_sqlite_path: str = "data/local_catalog.db"

    # Upstash Redis (falls back to in-memory TTL cache when empty)
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""
    search_cache_ttl_seconds: int = 300
    source_timeout_seconds: float = 5.0

    # Langfuse Observability
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    # Non-Affiliate Live & Ingestion Connectors (Default Strategy)
    enable_live_tiki: bool = False
    enable_live_woocommerce: bool = False
    serper_api_key: str = ""
    apify_api_token: str = ""

    # Agentic Web Extractor
    enable_crawl4ai: bool = True
    enable_jina_reader: bool = False
    extractor_timeout_seconds: float = 15.0

    # Optional Legacy Affiliate Connectors — DISABLED by default (non-affiliate-first architecture)
    enable_affiliate_connectors: bool = False
    shopee_affiliate_app_id: str = ""
    shopee_affiliate_secret: str = ""
    lazada_app_key: str = ""
    lazada_app_secret: str = ""
    accesstrade_api_token: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def uses_supabase(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def uses_upstash(self) -> bool:
        return bool(self.upstash_redis_rest_url and self.upstash_redis_rest_token)

    @property
    def uses_gemini(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def resolved_sqlite_path(self) -> Path:
        p = Path(self.local_sqlite_path)
        if not p.is_absolute():
            p = Path(__file__).resolve().parent.parent / p
        p.parent.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
