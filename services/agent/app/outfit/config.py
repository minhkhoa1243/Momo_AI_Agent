"""Cấu hình của module Outfit, đọc từ biến môi trường / file .env.

Mọi lựa chọn provider nằm ở đây để đổi nhà cung cấp chỉ bằng 1 dòng .env (Overview §8).
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class OutfitSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Provider
    vision_provider: Literal["auto", "gemini", "heuristic"] = "auto"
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

    # Gemini (dùng chung GEMINI_API_KEY & fallback GEMINI_MODEL từ cấu hình B)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_vision_model: str = ""
    gemini_image_model: str = ""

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

    @property
    def render_chain(self) -> list[str]:
        return [p.strip() for p in self.render_providers.split(",") if p.strip()]

    @property
    def effective_vision_model(self) -> str:
        return self.gemini_vision_model or self.gemini_model

    @property
    def gemini_vision_ready(self) -> bool:
        return bool(self.gemini_api_key and self.effective_vision_model)


@lru_cache
def get_settings() -> OutfitSettings:
    return OutfitSettings()
