from __future__ import annotations

import time

from fastapi import APIRouter, Request

from app.schemas.outfit import FindAlternativesRequest, FindAlternativesResponse

router = APIRouter(prefix="/v1/outfit", tags=["outfit-tools"])


@router.post("/alternatives", response_model=FindAlternativesResponse)
async def find_alternatives(payload: FindAlternativesRequest, request: Request) -> FindAlternativesResponse:
    """
    B11 (with C): Find replacement candidates from user wardrobe first, then indexed marketplaces.
    Note: `/v1/outfit/compose`, `/v1/outfit/decompose`, `/v1/outfit/render`, and `/v1/mannequins/*`
    are owned by Role C's `app.outfit.router` mounted on the same FastAPI app (zero route collision).
    """
    t0 = time.perf_counter()
    container = request.app.state.container
    resp = await container.outfit_tools.find_alternatives(payload)
    latency_ms = int((time.perf_counter() - t0) * 1000)
    container.observability.record_trace(
        {
            "component": "outfit_alternatives",
            "trace_id": container.observability.new_trace_id(),
            "query": f"slot={payload.slot} occ={payload.occasion}",
            "pipeline_mode": "outfit_alternatives",
            "latency_ms": latency_ms,
            "result_count": len(resp.candidates),
            "steps": [
                {
                    "stage": "find_alternatives",
                    "result_count": len(resp.candidates),
                    "latency_ms": latency_ms,
                    "error": None,
                }
            ],
        }
    )
    return resp
