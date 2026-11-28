"""Server chạy RIÊNG module C để dev/test (port 8001, tránh đụng agent của B ở 8000).

Khi ghép vào repo B, KHÔNG chép file này; chỉ thêm vào app/main.py của B:
    from app.outfit.router import router as outfit_router
    app.include_router(outfit_router)
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.outfit.assets import ensure_local_assets
from app.outfit.config import get_settings
from app.outfit.deps import get_container
from app.outfit.router import router as outfit_router

settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app_: FastAPI):
    c = app_.dependency_overrides.get(get_container, get_container)()
    if settings.storage_provider == "local":
        made = await ensure_local_assets(c.storage, getattr(c.search, "products", []))
        logging.getLogger("outfit").info("local assets: %s", made)
    yield


app = FastAPI(title="MOMO Outfit (vai trò C)", version="0.1.0", lifespan=lifespan)
app.include_router(outfit_router)

if settings.storage_provider == "local":
    settings.local_data_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=settings.local_data_dir), name="static")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "module": "outfit"}
