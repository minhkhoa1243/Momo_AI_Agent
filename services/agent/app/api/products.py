from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.schemas.product import EventCreateRequest, Product

router = APIRouter(prefix="/v1", tags=["products-and-events"])


@router.get("/products/{product_id}", response_model=Product)
async def get_product(product_id: str, request: Request) -> Product:
    container = request.app.state.container
    product = await container.repo.get_product(product_id)
    if not product:
        raise HTTPException(status_code=404, detail=f"Product '{product_id}' not found")
    return product


@router.get("/products/groups/{group_id}/compare")
async def compare_prices(group_id: str, request: Request) -> dict[str, Any]:
    """B10: Cross-marketplace price comparison table for a product group."""
    container = request.app.state.container
    group = await container.repo.get_product_group(group_id)
    if not group:
        raise HTTPException(status_code=404, detail=f"Product group '{group_id}' not found")
    products = await container.repo.get_products_by_ids(group.product_ids)
    products.sort(key=lambda p: p.price)
    return {
        "group": group.model_dump(mode="json"),
        "offers": [
            {
                "product_id": p.id,
                "source": p.source.value,
                "title": p.title,
                "price": p.price,
                "original_price": p.original_price,
                "rating": p.rating,
                "sold_count": p.sold_count,
                "shop_name": p.shop_name,
                "shop_badge": p.shop_badge,
                "buy_url": p.effective_buy_url,
            }
            for p in products
        ],
    }


@router.post("/events", status_code=201)
async def create_event(payload: EventCreateRequest, request: Request) -> dict[str, str]:
    """B13: Track search / click_out / render / share events."""
    container = request.app.state.container
    await container.observability.log_event(
        event_type=payload.type,
        payload=payload.payload,
        user_id=payload.user_id,
        session_id=payload.session_id,
    )
    return {"status": "recorded"}
