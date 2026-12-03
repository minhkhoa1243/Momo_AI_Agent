from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


def _parse_api_keys(*values: str, env_prefixes: tuple[str, ...] = ()) -> list[str]:
    from app.providers.api_keys import parse_api_keys

    return parse_api_keys(*values, env_prefixes=env_prefixes)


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

    # Gemini / Google Vertex Express APIs (supports comma/newline-separated pools + numbered env vars)
    gemini_api_key: str = ""
    gemini_api_keys: str = ""
    vertex_api_key: str = ""
    vertex_api_keys: str = ""
    google_api_key: str = ""
    google_api_keys: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_models: str = "gemini-3.5-flash,gemini-2.5-flash-lite,gemini-2.5-flash"
    # Gemini 3.5 Thinking level (minimal | low | medium | high); minimal keeps <1s latency
    gemini_thinking_level: str = "minimal"
    # Review #5: text-embedding-004 is deprecated; use gemini-embedding-001 with MRL 768 dims.
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_embedding_dimensions: int = 768

    # OpenAI / ChatGPT API (REST via httpx — zero extra SDK dependency)
    openai_api_key: str = ""
    openai_api_keys: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_embedding_dimensions: int = 768
    openai_timeout_seconds: float = 12.0

    # Free-tier OpenAI-compatible AI APIs for automatic rotation when primary keys hit quota/timeout
    groq_api_key: str = ""
    groq_api_keys: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "llama-3.3-70b-versatile"

    cerebras_api_key: str = ""
    cerebras_api_keys: str = ""
    cerebras_base_url: str = "https://api.cerebras.ai/v1"
    cerebras_model: str = "llama-3.3-70b"

    openrouter_api_key: str = ""
    openrouter_api_keys: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "openrouter/free"

    mistral_api_key: str = ""
    mistral_api_keys: str = ""
    mistral_base_url: str = "https://api.mistral.ai/v1"
    mistral_model: str = "mistral-small-latest"

    sambanova_api_key: str = ""
    sambanova_api_keys: str = ""
    sambanova_base_url: str = "https://api.sambanova.ai/v1"
    sambanova_model: str = "gemma-4-31B-it"

    github_models_api_key: str = ""
    github_models_api_keys: str = ""
    github_models_base_url: str = "https://models.inference.ai.azure.com"
    github_models_model: str = "gpt-4o-mini"

    hf_api_key: str = ""
    hf_api_keys: str = ""
    hf_base_url: str = "https://router.huggingface.co/v1"
    hf_model: str = "Qwen/Qwen2.5-72B-Instruct"

    api_key_timeout_cooldown_seconds: int = 35
    api_key_auth_cooldown_seconds: int = 600
    # False (default): Google keys are prioritized first (round-robining across all Google keys inside the pool)
    # and free backup AI providers activate automatically on rate-limit/timeout failover.
    # True: proactively round-robin across every configured cloud AI provider equally.
    llm_auto_rotate_providers: bool = False
    prefer_google_first: bool = False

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
    serper_search_timeout_seconds: float = 12.0
    google_cse_api_key: str = ""
    google_cse_api_keys: str = ""
    google_cse_cx: str = ""
    enable_agent_runtime: bool = True
    agent_max_steps: int = 4
    agent_timeout_seconds: float = 22.0
    # Session & Global API Budget Governor (high defaults so normal usage never hits artificial caps)
    api_budget_session_live_limit: int = 1000
    api_budget_session_total_limit: int = 5000
    api_budget_session_window_seconds: int = 300
    api_budget_global_rpm_limit: int = 600
    api_budget_429_cooldown_seconds: int = 90
    connector_block_cooldown_seconds: int = 300
    enable_live_shopify: bool | None = None
    enable_live_local_brands: bool | None = None
    serper_api_key: str = ""
    serper_api_keys: str = ""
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
    accesstrade_pub_id: str = ""
    accesstrade_tiktok_campaign_id: str = ""
    accesstrade_tiki_campaign_id: str = ""
    accesstrade_shopee_campaign_id: str = ""
    accesstrade_lazada_campaign_id: str = ""
    # Comma-separated domain=campaign_id pairs for any brand/store v6 deep link (e.g. bitis.com.vn=5320689651876146371,adidas.com.vn=5493145244551778830)
    accesstrade_domain_campaigns: str = ""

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
    def all_vertex_api_keys(self) -> list[str]:
        """Dedicated Google Cloud Vertex AI Express keys (e.g. $300 GCP free credits pool)."""
        return _parse_api_keys(
            self.vertex_api_key,
            self.vertex_api_keys,
            env_prefixes=("VERTEX_API_KEY",),
        )

    @property
    def all_gemini_api_keys(self) -> list[str]:
        return _parse_api_keys(
            self.vertex_api_key,
            self.vertex_api_keys,
            self.gemini_api_key,
            self.gemini_api_keys,
            self.google_api_key,
            self.google_api_keys,
            env_prefixes=("VERTEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"),
        )

    @property
    def gemini_fallback_model_list(self) -> list[str]:
        models = [m.strip() for m in self.gemini_fallback_models.split(",") if m.strip()]
        return [m for m in models if m != self.gemini_model]

    @property
    def all_openai_api_keys(self) -> list[str]:
        return _parse_api_keys(
            self.openai_api_key,
            self.openai_api_keys,
            env_prefixes=("OPENAI_API_KEY",),
        )

    @property
    def all_groq_api_keys(self) -> list[str]:
        return _parse_api_keys(self.groq_api_key, self.groq_api_keys, env_prefixes=("GROQ_API_KEY",))

    @property
    def all_cerebras_api_keys(self) -> list[str]:
        return _parse_api_keys(self.cerebras_api_key, self.cerebras_api_keys, env_prefixes=("CEREBRAS_API_KEY",))

    @property
    def all_openrouter_api_keys(self) -> list[str]:
        return _parse_api_keys(self.openrouter_api_key, self.openrouter_api_keys, env_prefixes=("OPENROUTER_API_KEY",))

    @property
    def all_mistral_api_keys(self) -> list[str]:
        return _parse_api_keys(self.mistral_api_key, self.mistral_api_keys, env_prefixes=("MISTRAL_API_KEY",))

    @property
    def all_sambanova_api_keys(self) -> list[str]:
        return _parse_api_keys(self.sambanova_api_key, self.sambanova_api_keys, env_prefixes=("SAMBANOVA_API_KEY",))

    @property
    def all_github_models_api_keys(self) -> list[str]:
        return _parse_api_keys(
            self.github_models_api_key,
            self.github_models_api_keys,
            env_prefixes=("GITHUB_MODELS_API_KEY",),
        )

    @property
    def all_hf_api_keys(self) -> list[str]:
        return _parse_api_keys(self.hf_api_key, self.hf_api_keys, env_prefixes=("HF_API_KEY",))

    @property
    def all_serper_api_keys(self) -> list[str]:
        return _parse_api_keys(self.serper_api_key, self.serper_api_keys, env_prefixes=("SERPER_API_KEY",))

    @property
    def all_google_cse_api_keys(self) -> list[str]:
        return _parse_api_keys(
            self.google_cse_api_key,
            self.google_cse_api_keys,
            env_prefixes=("GOOGLE_CSE_API_KEY",),
        )

    @property
    def uses_gemini(self) -> bool:
        if self.disable_gemini_api or self.normalized_llm_mode == "full_local":
            return False
        return bool(self.all_gemini_api_keys)

    @property
    def uses_openai(self) -> bool:
        if self.normalized_llm_mode == "full_local":
            return False
        return bool(self.all_openai_api_keys)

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
