"""Tải ảnh từ URL (http/https, data:, hoặc file trong storage local) thành PIL.Image."""

from __future__ import annotations

import asyncio
import base64
import io
import os
from urllib.parse import urljoin

import httpx
from PIL import Image, ImageOps

from app.connectors.agentic_extractor import MAX_REDIRECTS, UnsafeURLError, validate_public_http_url

MAX_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_SIDE = 1600  # thu nhỏ ảnh quá lớn để tiết kiệm token / thời gian
_USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"


class ImageLoadError(Exception):
    pass


class HttpImageLoader:
    def __init__(self, storage, timeout_s: float = 5.0):
        self.storage = storage
        self.timeout_s = timeout_s
        self._client: httpx.AsyncClient | None = None

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            # Manual redirect loop validates every hop against SSRF rules
            self._client = httpx.AsyncClient(
                timeout=self.timeout_s,
                follow_redirects=False,
                headers={"User-Agent": _USER_AGENT, "Accept": "image/*,*/*;q=0.8"},
            )
        return self._client

    async def load_bytes(self, url: str) -> bytes:
        local = self.storage.local_path_for_url(url)
        if local:
            try:
                return await asyncio.to_thread(lambda: open(local, "rb").read())
            except FileNotFoundError as e:
                raise ImageLoadError(f"Không thấy file local: {local}") from e
        # Local file path reads are permitted ONLY in local dev storage mode (never on cloud/Supabase)
        if getattr(self.storage, "name", "") == "local" and (
            url.startswith("file://") or (not url.startswith(("http", "data:")) and os.path.isfile(url))  # noqa: ASYNC240
        ):
            path = url.removeprefix("file://")
            try:
                return await asyncio.to_thread(lambda: open(path, "rb").read())
            except OSError as e:
                raise ImageLoadError(f"Không đọc được file: {path}") from e
        if url.startswith("data:"):
            try:
                return base64.b64decode(url.split(",", 1)[1])
            except Exception as e:
                raise ImageLoadError("data URL hỏng") from e
        if not url.startswith(("http://", "https://")):
            raise ImageLoadError(f"URL không hỗ trợ: {url[:60]}")
        return await self._load_public_bytes(url)

    async def _load_public_bytes(self, url: str) -> bytes:
        try:
            current = await validate_public_http_url(url)
            client = self._http()
            for _ in range(MAX_REDIRECTS + 1):
                async with client.stream("GET", current) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        current = await validate_public_http_url(urljoin(current, r.headers["location"]))
                        continue
                    r.raise_for_status()
                    data = bytearray()
                    async for chunk in r.aiter_bytes():
                        if len(data) + len(chunk) > MAX_BYTES:
                            raise ImageLoadError("Ảnh quá 10 MB")
                        data.extend(chunk)
                    return bytes(data)
            raise ImageLoadError(f"Quá nhiều redirect khi tải ảnh (>{MAX_REDIRECTS})")
        except UnsafeURLError as e:
            raise ImageLoadError(f"URL ảnh bị chặn (SSRF): {e}") from e
        except httpx.HTTPError as e:
            raise ImageLoadError(f"Tải ảnh lỗi: {e}") from e

    async def load(self, url: str) -> Image.Image:
        return self._decode(await self.load_bytes(url))

    async def load_public(self, url: str) -> Image.Image:
        """Fetch a marketplace image without using the local-file shortcuts."""
        return self._decode(await self._load_public_bytes(url))

    @staticmethod
    def _decode(data: bytes) -> Image.Image:
        try:
            img = Image.open(io.BytesIO(data))
            if img.width * img.height > 25_000_000:
                raise ImageLoadError("Ảnh vượt quá kích thước cho phép")
            img = ImageOps.exif_transpose(img)  # ảnh chụp điện thoại hay bị xoay
            img.load()
        except Exception as e:
            raise ImageLoadError(f"Không đọc được ảnh: {e}") from e
        if max(img.size) > MAX_SIDE:
            img.thumbnail((MAX_SIDE, MAX_SIDE))
        return img


def to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def to_jpeg_bytes(img: Image.Image, quality: int = 90) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def pixels(img: Image.Image) -> list:
    """Danh sách pixel; tương thích Pillow cũ (getdata) và mới (get_flattened_data, Pillow ≥ 12)."""
    fn = getattr(img, "get_flattened_data", None)
    return list(fn() if fn else img.getdata())
