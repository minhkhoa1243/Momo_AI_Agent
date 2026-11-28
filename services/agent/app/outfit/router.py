"""API của module Outfit (C9 — hợp đồng A ↔ C). Mọi endpoint dưới /v1.

| Method | Path                         | Pipeline            |
|--------|------------------------------|---------------------|
| POST   | /v1/outfit/decompose         | decompose.py        |
| POST   | /v1/outfit/compose           | compose.py          |
| POST   | /v1/outfit/render     (202)  | render_service.py   |
| GET    | /v1/outfit/render/{id}       | render_service.py   |
| GET    | /v1/mannequins               | mannequin.py        |
| GET    | /v1/mannequins/match         | mannequin.py        |
| GET    | /v1/outfit/config            | debug: provider đang dùng |
| POST   | /v1/outfit/dev/upload        | chỉ khi STORAGE_PROVIDER=local |

Xác thực (Bearer AGENT_API_KEY) do app/main.py của B gắn ở cấp app — router này không tự kiểm tra.
Header X-Request-Id (nếu có) được dùng làm request id trong log/trace.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, UploadFile

from .deps import OutfitContainer, get_container
from .mannequin import mannequin_id, match
from .providers.loader import ImageLoadError
from .render_service import NotFound
from .schemas import (
    BodyProfile,
    ComposeRequest,
    ComposeResponse,
    DecomposeRequest,
    DecomposeResponse,
    Gender,
    Mannequin,
    RenderJob,
    RenderRequest,
    Size,
)

router = APIRouter(prefix="/v1", tags=["outfit"])
ALLOWED_UPLOAD = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


@router.post("/outfit/decompose", response_model=DecomposeResponse, response_model_exclude_none=True)
async def decompose(
    req: DecomposeRequest, c: OutfitContainer = Depends(get_container), x_request_id: str | None = Header(default=None)
):
    try:
        return await c.decompose.run(req, x_request_id)
    except ImageLoadError as e:
        raise HTTPException(422, f"Không đọc được ảnh: {e}") from e


@router.post("/outfit/compose", response_model=ComposeResponse, response_model_exclude_none=True)
async def compose(
    req: ComposeRequest, c: OutfitContainer = Depends(get_container), x_request_id: str | None = Header(default=None)
):
    return await c.compose.run(req, x_request_id)


@router.post("/outfit/render", response_model=RenderJob, status_code=202)
async def render(req: RenderRequest, c: OutfitContainer = Depends(get_container)):
    try:
        return await c.render.start(req)
    except NotFound as e:
        raise HTTPException(404, str(e)) from e


@router.get("/outfit/render/{render_id}", response_model=RenderJob)
async def render_status(render_id: str, debug: bool = False, c: OutfitContainer = Depends(get_container)):
    job = await c.render.get(render_id)
    if not job:
        raise HTTPException(404, "render_id không tồn tại hoặc đã hết hạn (1 giờ)")
    if not (debug or c.settings.debug_trace):
        job.trace = []
    return job


@router.get("/mannequins", response_model=list[Mannequin])
async def mannequins(c: OutfitContainer = Depends(get_container)):
    return list(c.catalog.values())


@router.get("/mannequins/match", response_model=Mannequin)
async def mannequin_match(
    gender: Gender | None = None,
    height_cm: float | None = Query(None, ge=120, le=220),
    weight_kg: float | None = Query(None, ge=30, le=200),
    size: Size | None = None,
    c: OutfitContainer = Depends(get_container),
):
    g, band, shape = match(BodyProfile(gender=gender, height_cm=height_cm, weight_kg=weight_kg, size=size))
    return c.catalog[mannequin_id(g, band, shape)]


@router.get("/outfit/config")
async def outfit_config(c: OutfitContainer = Depends(get_container)) -> dict[str, str]:
    return c.describe()


@router.post("/outfit/dev/upload")
async def dev_upload(file: UploadFile, c: OutfitContainer = Depends(get_container)) -> dict[str, str]:
    """Chỉ để thử trên máy (Swagger UI). Ở cloud, trình duyệt upload thẳng lên Supabase bằng signed URL."""
    if c.settings.storage_provider != "local":
        raise HTTPException(404, "Chỉ có khi STORAGE_PROVIDER=local")
    ext = ALLOWED_UPLOAD.get(file.content_type or "")
    if not ext:
        raise HTTPException(415, "Chỉ nhận jpeg/png/webp")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "Ảnh quá 10 MB")
    url = await c.storage.put(f"uploads/{uuid.uuid4().hex}.{ext}", data, file.content_type)  # type: ignore[attr-defined]
    return {"image_url": url}
