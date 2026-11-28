from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.schemas.chat import ChatStreamRequest
from app.schemas.product import SearchRequest, SearchResponse

router = APIRouter(prefix="/v1", tags=["search-and-chat"])


@router.post("/chat/stream")
async def chat_stream(payload: ChatStreamRequest, request: Request) -> StreamingResponse:
    """B9: SSE Streaming endpoint consumed by Next.js BFF (A4/A5)."""
    container = request.app.state.container
    return StreamingResponse(
        container.orchestrator.stream_chat(payload),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/search", response_model=SearchResponse)
async def search_products(payload: SearchRequest, request: Request) -> SearchResponse:
    """B8/A7: Paginated JSON search for 'Xem tất cả' grid and instant chip re-ranking."""
    container = request.app.state.container
    return await container.orchestrator.run_search(payload)
