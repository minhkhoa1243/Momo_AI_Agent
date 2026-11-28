from __future__ import annotations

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
    container = request.app.state.container
    return await container.outfit_tools.find_alternatives(payload)
