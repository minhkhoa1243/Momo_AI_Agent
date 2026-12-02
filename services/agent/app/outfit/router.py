"""API của module Outfit (C9 — hợp đồng A ↔ C). Mọi endpoint dưới /v1.

| Method | Path                         | Pipeline            |
|--------|------------------------------|---------------------|
| POST   | /v1/outfit/decompose         | decompose.py        |
| POST   | /v1/outfit/product-cutout    | product_cutout.py   |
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

import re
import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, HttpUrl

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
from .studio_generation import STUDIO_ID, StudioJob, StudioRequest

router = APIRouter(prefix="/v1", tags=["outfit"])
ALLOWED_UPLOAD = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def _record_outfit_trace(request: Request, component: str, trace: dict[str, Any]) -> None:
    obs = getattr(getattr(request.app.state, "container", None), "observability", None)
    if obs is None:
        return
    obs.record_trace({"component": component, "trace_id": obs.new_trace_id(), **trace})


class ProductCutoutRequest(BaseModel):
    image_url: HttpUrl
    candidate_urls: list[HttpUrl] = []
    slot: str | None = None
    title: str | None = None
    product_id: str | None = None
    fast_only: bool = False


class ProductCutoutResponse(BaseModel):
    image_url: str | None
    render_as_pair: bool | None = None
    quality: str | None = None


class ProductCutoutBatchRequest(BaseModel):
    items: list[ProductCutoutRequest]
    fast_only: bool = False


class ProductCutoutBatchResponse(BaseModel):
    results: list[ProductCutoutResponse]


@router.post("/outfit/product-cutout", response_model=ProductCutoutResponse)
async def product_cutout(
    req: ProductCutoutRequest,
    request: Request,
    c: OutfitContainer = Depends(get_container),
):
    t0 = time.perf_counter()
    try:
        outcome = await c.product_cutout.run_smart(
            str(req.image_url),
            candidate_urls=[str(u) for u in req.candidate_urls],
            slot=req.slot,
            title=req.title,
            product_id=req.product_id,
            fast_only=req.fast_only,
        )
        latency_ms = int((time.perf_counter() - t0) * 1000)
        _record_outfit_trace(
            request,
            "outfit_cutout",
            {
                "pipeline_mode": outcome.quality or "cutout",
                "latency_ms": latency_ms,
                "result_count": 1 if outcome.image_url else 0,
                "error": None if outcome.image_url else f"rejected:{outcome.quality}",
                "steps": [
                    {
                        "stage": "product_cutout",
                        "result_count": 1 if outcome.image_url else 0,
                        "latency_ms": latency_ms,
                        "error": None if outcome.image_url else outcome.quality,
                    }
                ],
            },
        )
        return ProductCutoutResponse(
            image_url=outcome.image_url,
            render_as_pair=outcome.render_as_pair,
            quality=outcome.quality,
        )
    except ImageLoadError as e:
        _record_outfit_trace(
            request,
            "outfit_cutout",
            {
                "pipeline_mode": "cutout",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "result_count": 0,
                "error": f"ImageLoadError: {e}",
            },
        )
        raise HTTPException(422, "Không đọc được ảnh sản phẩm.") from e


@router.post("/outfit/product-cutout/batch", response_model=ProductCutoutBatchResponse)
async def product_cutout_batch(
    req: ProductCutoutBatchRequest,
    request: Request,
    c: OutfitContainer = Depends(get_container),
):
    t0 = time.perf_counter()
    outcomes = await c.product_cutout.run_batch(
        [
            {
                "image_url": str(item.image_url),
                "candidate_urls": [str(u) for u in item.candidate_urls],
                "slot": item.slot,
                "title": item.title,
                "product_id": item.product_id,
            }
            for item in req.items[:8]
        ],
        fast_only=req.fast_only,
    )
    ok_count = sum(1 for out in outcomes if out.image_url)
    latency_ms = int((time.perf_counter() - t0) * 1000)
    _record_outfit_trace(
        request,
        "outfit_cutout",
        {
            "pipeline_mode": "cutout_batch",
            "latency_ms": latency_ms,
            "result_count": ok_count,
            "steps": [
                {"stage": "product_cutout_batch", "result_count": ok_count, "latency_ms": latency_ms, "error": None}
            ],
        },
    )
    return ProductCutoutBatchResponse(
        results=[
            ProductCutoutResponse(
                image_url=out.image_url,
                render_as_pair=out.render_as_pair,
                quality=out.quality,
            )
            for out in outcomes
        ]
    )


@router.post("/outfit/decompose", response_model=DecomposeResponse, response_model_exclude_none=True)
async def decompose(
    req: DecomposeRequest,
    request: Request,
    c: OutfitContainer = Depends(get_container),
    x_request_id: str | None = Header(default=None),
):
    t0 = time.perf_counter()
    try:
        resp = await c.decompose.run(req, x_request_id)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        _record_outfit_trace(
            request,
            "outfit_decompose",
            {
                "pipeline_mode": c.decompose.vision.name,
                "latency_ms": latency_ms,
                "result_count": len(resp.items),
                "steps": [
                    {"stage": "decompose", "result_count": len(resp.items), "latency_ms": latency_ms, "error": None}
                ],
            },
        )
        return resp
    except ImageLoadError as e:
        _record_outfit_trace(
            request,
            "outfit_decompose",
            {
                "pipeline_mode": c.decompose.vision.name,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "result_count": 0,
                "error": f"ImageLoadError: {e}",
            },
        )
        raise HTTPException(422, f"Không đọc được ảnh: {e}") from e


@router.post("/outfit/compose", response_model=ComposeResponse, response_model_exclude_none=True)
async def compose(
    req: ComposeRequest,
    request: Request,
    c: OutfitContainer = Depends(get_container),
    x_request_id: str | None = Header(default=None),
):
    t0 = time.perf_counter()
    resp = await c.compose.run(req, x_request_id)
    latency_ms = int((time.perf_counter() - t0) * 1000)
    _record_outfit_trace(
        request,
        "outfit_compose",
        {
            "query": req.style_query or f"gender={req.gender} fast={req.fast_mode}",
            "pipeline_mode": "compose_fast" if req.fast_mode else "compose_full",
            "latency_ms": latency_ms,
            "result_count": len(resp.combos),
            "relaxed_constraints": resp.relaxed_constraints,
            "steps": [
                {
                    "stage": "compose",
                    "result_count": len(resp.combos),
                    "latency_ms": latency_ms,
                    "error": resp.reference_status if resp.reference_status == "unavailable" else None,
                }
            ],
        },
    )
    return resp


@router.post("/outfit/render", response_model=RenderJob, status_code=202)
async def render(req: RenderRequest, request: Request, c: OutfitContainer = Depends(get_container)):
    t0 = time.perf_counter()
    try:
        job = await c.render.start(req)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        _record_outfit_trace(
            request,
            "outfit_render",
            {
                "pipeline_mode": job.provider or "render_start",
                "latency_ms": latency_ms,
                "result_count": 1,
                "steps": [{"stage": "render_start", "result_count": 1, "latency_ms": latency_ms, "error": job.error}],
            },
        )
        return job
    except NotFound as e:
        _record_outfit_trace(
            request,
            "outfit_render",
            {
                "pipeline_mode": "render_start",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "result_count": 0,
                "error": f"NotFound: {e}",
            },
        )
        raise HTTPException(404, str(e)) from e


@router.post("/outfit/studio-ai", response_model=StudioJob, status_code=202)
async def studio_ai(req: StudioRequest, request: Request, c: OutfitContainer = Depends(get_container)):
    t0 = time.perf_counter()
    try:
        job = await c.studio_generation.start(req)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        _record_outfit_trace(
            request,
            "outfit_studio_ai",
            {
                "pipeline_mode": c.settings.effective_image_model or "studio_ai_start",
                "latency_ms": latency_ms,
                "result_count": 1,
                "steps": [
                    {"stage": "studio_ai_start", "result_count": 1, "latency_ms": latency_ms, "error": job.error}
                ],
            },
        )
        return job
    except ValueError as exc:
        _record_outfit_trace(
            request,
            "outfit_studio_ai",
            {
                "pipeline_mode": "studio_ai_start",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "result_count": 0,
                "error": f"ValueError: {exc}",
            },
        )
        raise HTTPException(422, "Ảnh tham chiếu phải là JPEG hợp lệ, tối đa 768 px mỗi chiều.") from exc


@router.get("/outfit/studio-ai/{job_id}", response_model=StudioJob)
async def studio_ai_status(job_id: str, c: OutfitContainer = Depends(get_container)):
    job = await c.studio_generation.get(job_id) if re.fullmatch(STUDIO_ID, job_id) else None
    if not job:
        raise HTTPException(404, "Lượt tạo outfit đã hết hạn hoặc không tồn tại.")
    return job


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
