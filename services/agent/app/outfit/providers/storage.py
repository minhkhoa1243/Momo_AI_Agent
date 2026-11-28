"""Lưu ảnh: local (thư mục .data, phục vụ qua /static) hoặc Supabase Storage (cloud).

Quy ước đường dẫn (giống nhau ở cả 2 provider):
    mannequins/{mannequin_id}.png      — C2
    products/{product_id}.png          — ảnh placeholder (chỉ local) / ảnh đã tách nền (C5)
    crops/{hash}/{item_id}.png         — ảnh cắt từng món từ ảnh mẫu (C4)
    flatlays/{combo_id}.png            — C7
    renders/{cache_key}.png            — C8
    uploads/{uuid}.{ext}               — chỉ local dev; cloud dùng bucket private user-uploads
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from ..config import OutfitSettings


class LocalStorage:
    name = "local"

    def __init__(self, root: Path, public_base_url: str):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.base = public_base_url.rstrip("/") + "/static/"

    async def put(self, path: str, data: bytes, content_type: str = "image/png") -> str:
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(p.write_bytes, data)
        return self.public_url(path)

    async def exists(self, path: str) -> bool:
        return (self.root / path).exists()

    def public_url(self, path: str) -> str:
        return self.base + path

    def local_path_for_url(self, url: str) -> str | None:
        for prefix in (self.base, "/static/"):
            if url.startswith(prefix):
                p = self.root / url[len(prefix) :]
                return str(p)
        return None


class SupabaseStorage:
    """Supabase Storage. Bucket public phải được tạo trước (migration 002_outfit.sql)."""

    name = "supabase"

    def __init__(self, s: OutfitSettings):
        from supabase import create_client  # extra "cloud"

        if not (s.supabase_url and s.supabase_service_role_key):
            raise RuntimeError("STORAGE_PROVIDER=supabase cần SUPABASE_URL và SUPABASE_SERVICE_ROLE_KEY")
        self.client = create_client(s.supabase_url, s.supabase_service_role_key)
        self.bucket = s.supabase_bucket_public
        self.base = f"{s.supabase_url.rstrip('/')}/storage/v1/object/public/{self.bucket}/"

    async def put(self, path: str, data: bytes, content_type: str = "image/png") -> str:
        def _upload() -> None:
            self.client.storage.from_(self.bucket).upload(path, data, {"content-type": content_type, "upsert": "true"})

        await asyncio.to_thread(_upload)
        return self.public_url(path)

    async def exists(self, path: str) -> bool:
        folder, _, name = path.rpartition("/")

        def _list() -> bool:
            items = self.client.storage.from_(self.bucket).list(folder, {"search": name})
            return any(i.get("name") == name for i in items)

        return await asyncio.to_thread(_list)

    def public_url(self, path: str) -> str:
        return self.base + path

    def local_path_for_url(self, url: str) -> str | None:
        return None


def build_storage(s: OutfitSettings):
    if s.storage_provider == "supabase":
        return SupabaseStorage(s)
    return LocalStorage(s.local_data_dir, s.public_base_url)
