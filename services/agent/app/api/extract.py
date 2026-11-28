from __future__ import annotations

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
    container = request.app.state.container
    try:
        extracted = await container.extractor.extract_url(payload.url)
    except UnsafeURLError as exc:
        raise HTTPException(status_code=400, detail=f"Blocked unsafe URL: {exc}") from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch or extract URL: {exc}") from exc

    if payload.save_to_catalog and extracted.price > 0:
        canonical = container.extractor.to_canonical_product(extracted)
        await container.repo.upsert_products([canonical])
        extracted.saved_product_id = canonical.id

    await container.observability.log_event(
        event_type="extract_url",
        payload={
            "url": payload.url,
            "engine": extracted.extraction_engine,
            "size_chart_rows": len(extracted.size_chart),
            "saved_product_id": extracted.saved_product_id,
        },
    )
    return extracted
