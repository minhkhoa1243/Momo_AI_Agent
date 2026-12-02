"""Cấu hình của module Outfit, đọc từ biến môi trường / file .env.

Mọi lựa chọn provider nằm ở đây để đổi nhà cung cấp chỉ bằng 1 dòng .env (Overview §8).
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class OutfitSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Provider
    vision_provider: Literal["auto", "gemini", "openai", "heuristic"] = "auto"
    render_providers: str = "local"  # danh sách cách nhau bởi dấu phẩy, thử theo thứ tự
    product_search: Literal["fixtures", "b_pipeline"] = "fixtures"
    storage_provider: Literal["local", "supabase"] = "local"
    job_store: Literal["memory", "upstash"] = "memory"
    image_embedder: Literal["color_hist", "clip"] = "color_hist"
    bg_remover: Literal["none", "rembg"] = "none"

    # Thời gian (giây)
    render_timeout_s: float = 40.0
    render_provider_timeout_s: float = 30.0
    image_fetch_timeout_s: float = 5.0

    # URL / thư mục
    public_base_url: str = "http://localhost:8000"
    local_data_dir: Path = Path(".data")

    # Gemini & Google Cloud Vertex Express ($300 free credits) — shared with B, supports multi-key rotation
    gemini_api_key: str = ""
    gemini_api_keys: str = ""
    vertex_api_key: str = ""
    vertex_api_keys: str = ""
    google_api_key: str = ""
    google_api_keys: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_vision_model: str = ""
    gemini_image_model: str = ""
    disable_gemini_api: bool = False
    llm_mode: str = "full_cloud"

    # Image-to-3D cho Studio
    meshy_api_key: str = ""

    # OpenAI / ChatGPT (dùng chung OPENAI_API_KEY & OPENAI_MODEL từ cấu hình B)
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    openai_vision_model: str = ""

    # FASHN
    fashn_api_key: str = ""
    fashn_model: str = "tryon-v1.6"

    # Supabase
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_bucket_public: str = "outfit-public"
    supabase_bucket_uploads: str = "user-uploads"

    # Upstash
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""

    # Debug
    log_level: str = "INFO"
    debug_trace: bool = True

    @model_validator(mode="after")
    def _default_public_url_on_render(self) -> "OutfitSettings":
        # Render tự cấp RENDER_EXTERNAL_URL (https://<service>.onrender.com). Không đặt PUBLIC_BASE_URL
        # thì dùng nó, để link ảnh /static/... mở được từ trình duyệt thay vì trỏ về localhost.
        render_url = os.environ.get("RENDER_EXTERNAL_URL", "")
        if "public_base_url" not in self.model_fields_set and render_url:
            self.public_base_url = render_url
        return self

    @property
    def all_vertex_api_keys(self) -> list[str]:
        """Dedicated Google Cloud Vertex AI Express keys ($300 free credits) — detects AQ.* keys in any Google env var."""
        from app.providers.api_keys import is_vertex_express_key, parse_api_keys

        explicit = parse_api_keys(self.vertex_api_key, self.vertex_api_keys, env_prefixes=("VERTEX_API_KEY",))
        detected = [k for k in self.all_google_api_keys if is_vertex_express_key(k)]
        return parse_api_keys(explicit, detected)

    @property
    def all_google_api_keys(self) -> list[str]:
        """All Google keys ordered with Vertex ($300 credits) FIRST for vision, try-on render & cutout isolation."""
        from app.providers.api_keys import parse_api_keys

        return parse_api_keys(
            self.vertex_api_key,
            self.vertex_api_keys,
            self.gemini_api_key,
            self.gemini_api_keys,
            self.google_api_key,
            self.google_api_keys,
            env_prefixes=("VERTEX_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"),
        )

    @property
    def effective_image_model(self) -> str:
        """Return configured image model, or auto-enable gemini-3.1-flash-image when any Vertex key is present."""
        if self.gemini_image_model.strip():
            return self.gemini_image_model.strip()
        if self.all_vertex_api_keys and not self.disable_gemini_api:
            return "gemini-3.1-flash-image"
        return ""

    @property
    def render_chain(self) -> list[str]:
        chain = [p.strip() for p in self.render_providers.split(",") if p.strip()]
        # When Vertex ($300 GCP credits) is configured and RENDER_PROVIDERS is still default "local",
        # automatically promote nano_banana (Vertex/Gemini AI Virtual Try-On) ahead of local fallback!
        if (
            chain == ["local"]
            and "render_providers" not in self.model_fields_set
            and self.all_vertex_api_keys
            and not self.disable_gemini_api
        ):
            return ["nano_banana", "local"]
        return chain

    @property
    def effective_vision_model(self) -> str:
        return self.gemini_vision_model or self.gemini_model

    @property
    def gemini_vision_ready(self) -> bool:
        return bool(self.all_google_api_keys and not self.disable_gemini_api and self.effective_vision_model)

    @property
    def effective_openai_vision_model(self) -> str:
        return self.openai_vision_model or self.openai_model

    @property
    def openai_vision_ready(self) -> bool:
        return bool(self.openai_api_key and self.effective_openai_vision_model)


@lru_cache
def get_settings() -> OutfitSettings:
    return OutfitSettings()
