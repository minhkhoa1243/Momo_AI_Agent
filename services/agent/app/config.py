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

    # 3-Mode LLM Runtime: full_local | hybrid | full_cloud
    # `disable_gemini_api=True` (or `llm_mode="full_local"`) guarantees zero Gemini API calls.
    llm_mode: str = "full_cloud"
    disable_gemini_api: bool = False

    # Local LLM Runtime (Ollama — auto-downloaded by local app installer)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "gemma3:4b"
    ollama_vision_model: str = ""
    ollama_embedding_model: str = "nomic-embed-text"
    ollama_timeout_seconds: float = 60.0
    auto_pull_local_model: bool = False

    # Opt-in Experimental Modules (DEACTIVATED by default so cloud A/C deployment stays unaffected)
    enable_harness2: bool = False
    harness2_mode: str = "parallel"
    harness2_recursion_k: int = 1
    harness2_store_dir: str = "data/harness2"

    enable_visual_browser_agent: bool = False
    browser_headless: bool = True
    browser_max_steps: int = 12
    browser_timeout_ms: int = 20000

    # Gemini API (google-genai — Google AI Studio primary model)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    # Gemini 3.5 Thinking level (minimal | low | medium | high); minimal keeps <1s latency
    gemini_thinking_level: str = "minimal"
    # Review #5: text-embedding-004 is deprecated; use gemini-embedding-001 with MRL 768 dims.
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768

    # OpenAI / ChatGPT API (REST via httpx — zero extra SDK dependency)
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_embedding_dimensions: int = 768
    openai_timeout_seconds: float = 12.0

    # Text-embedding backend, independent of the chat/vision provider:
    # auto (same provider as chat) | gemini | openai | ollama | none.
    # Catalog vectors and query vectors MUST come from the same backend + dimension (768),
    # so changing this requires re-embedding the Supabase catalog.
    embedding_provider: str = "auto"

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
    enable_gemini_db_connector: bool = True
    enable_gemini_web_search: bool = True
    gemini_web_search_timeout_seconds: float = 8.0
    enable_non_affiliate_marketplace_search: bool = True
    marketplace_search_timeout_seconds: float = 8.0
    google_cse_api_key: str = ""
    google_cse_cx: str = ""
    enable_agent_runtime: bool = True
    agent_max_steps: int = 4
    agent_timeout_seconds: float = 22.0
    # Session & Global API Budget Governor (live_first -> automatic switch to db_connectors when high)
    api_budget_session_live_limit: int = 4
    api_budget_session_total_limit: int = 16
    api_budget_session_window_seconds: int = 300
    api_budget_global_rpm_limit: int = 10
    api_budget_429_cooldown_seconds: int = 90
    connector_block_cooldown_seconds: int = 300
    enable_live_shopify: bool | None = None
    enable_live_local_brands: bool | None = None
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
    def normalized_llm_mode(self) -> str:
        mode = (self.llm_mode or "full_cloud").strip().lower()
        return mode if mode in {"full_local", "hybrid", "full_cloud"} else "full_cloud"

    @property
    def normalized_embedding_provider(self) -> str:
        choice = (self.embedding_provider or "auto").strip().lower()
        return choice if choice in {"auto", "gemini", "openai", "ollama", "none"} else "auto"

    @property
    def uses_gemini(self) -> bool:
        if self.disable_gemini_api or self.normalized_llm_mode == "full_local":
            return False
        return bool(self.gemini_api_key)

    @property
    def uses_openai(self) -> bool:
        if self.normalized_llm_mode == "full_local":
            return False
        return bool(self.openai_api_key)

    @property
    def uses_ollama(self) -> bool:
        return self.normalized_llm_mode in {"full_local", "hybrid"}

    @property
    def effective_ollama_vision_model(self) -> str:
        return self.ollama_vision_model.strip() or self.ollama_model

    @property
    def resolved_harness2_store_dir(self) -> Path:
        p = Path(self.harness2_store_dir)
        if not p.is_absolute():
            p = Path(__file__).resolve().parent.parent / p
        p.mkdir(parents=True, exist_ok=True)
        return p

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
