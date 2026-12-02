from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request

from app.connectors.agentic_extractor import UnsafeURLError
from app.schemas.extract import ExtractedProduct, URLParseRequest

router = APIRouter(prefix="/v1/extract", tags=["agentic-web-extractor"])


@router.post("/url", response_model=ExtractedProduct)
async def extract_product_from_url(payload: URLParseRequest, request: Request) -> ExtractedProduct:
    """
    On-demand Agentic Web Extractor (Non-Affiliate Hybrid Architecture):
    Paste any local brand / e-commerce product URL -> SSRF-checked fetch -> clean Markdown
    + JSON-LD + Gemini Structured Output -> canonical fashion attributes & size chart.
    Protected by AGENT_API_KEY middleware in cloud mode.
    """
    t0 = time.perf_counter()
    container = request.app.state.container
    trace_id = container.observability.new_trace_id()
    try:
        extracted = await container.extractor.extract_url(payload.url)
    except UnsafeURLError as exc:
        container.observability.record_trace(
            {
                "component": "extract_url",
                "trace_id": trace_id,
                "query": payload.url,
                "pipeline_mode": "agentic_extractor",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "result_count": 0,
                "error": f"UnsafeURLError: {exc}",
                "steps": [
                    {
                        "stage": "extract_url",
                        "result_count": 0,
                        "latency_ms": int((time.perf_counter() - t0) * 1000),
                        "error": str(exc),
                    }
                ],
            }
        )
        raise HTTPException(status_code=400, detail=f"Blocked unsafe URL: {exc}") from exc
    except Exception as exc:
        container.observability.record_trace(
            {
                "component": "extract_url",
                "trace_id": trace_id,
                "query": payload.url,
                "pipeline_mode": "agentic_extractor",
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "result_count": 0,
                "error": f"{type(exc).__name__}: {exc}",
                "steps": [
                    {
                        "stage": "extract_url",
                        "result_count": 0,
                        "latency_ms": int((time.perf_counter() - t0) * 1000),
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                ],
            }
        )
        raise HTTPException(status_code=502, detail=f"Failed to fetch or extract URL: {exc}") from exc

    if payload.save_to_catalog and extracted.price > 0:
        canonical = container.extractor.to_canonical_product(extracted)
        await container.repo.upsert_products([canonical])
        extracted.saved_product_id = canonical.id

    latency_ms = int((time.perf_counter() - t0) * 1000)
    container.observability.record_trace(
        {
            "component": "extract_url",
            "trace_id": trace_id,
            "query": payload.url,
            "pipeline_mode": extracted.extraction_engine or "agentic_extractor",
            "latency_ms": latency_ms,
            "result_count": 1 if extracted.price > 0 else 0,
            "saved_product_id": extracted.saved_product_id,
            "steps": [{"stage": "extract_url", "result_count": 1, "latency_ms": latency_ms, "error": None}],
        }
    )

    await container.observability.log_event(
        event_type="extract_url",
        payload={
            "url": payload.url,
            "engine": extracted.extraction_engine,
            "size_chart_rows": len(extracted.size_chart),
            "saved_product_id": extracted.saved_product_id,
            "latency_ms": latency_ms,
        },
    )
    return extracted
