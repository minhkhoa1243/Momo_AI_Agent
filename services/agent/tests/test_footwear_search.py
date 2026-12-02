from __future__ import annotations

import httpx
import pytest

from app.connectors.shopify_storefront import ShopifyStorefrontSearchConnector
from app.connectors.tiki import build_tiki_live_query
from app.jobs.seed_demo import get_demo_products
from app.pipeline.intent_parser import IntentParser
from app.pipeline.ranking import RankingEngine
from app.providers.llm import TokenUsage
from app.schemas.intent import ClarifyQuestion, ParsedIntent
from app.schemas.product import ProductSource


class ClarifyingLLM:
    async def generate_structured(self, **_):
        return (
            ParsedIntent(
                raw_query="shoe",
                category="shoes",
                keywords_vi=["giày"],
                needs_clarification=True,
                clarify=ClarifyQuestion(question="Nam hay nữ?", reason="missing_gender"),
            ),
            TokenUsage(),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "brand"), [("sneaker", None), ("giày Nike", "Nike"), ("Nike sneakers", "Nike")])
async def test_direct_footwear_search_keeps_brand_and_skips_clarifying(query, brand):
    intent, _ = await IntentParser(ClarifyingLLM()).parse(query)
    assert intent.category == "shoes"
    assert intent.brand == brand
    assert not intent.needs_clarification
    assert intent.clarify is None
    if brand:
        assert "nike" in build_tiki_live_query(intent).casefold()


def test_footwear_ranking_rejects_books_and_shoe_wipes_and_accepts_synonyms():
    template = get_demo_products()[0]
    products = [
        template.model_copy(
            update={"id": f"tiki:{index}", "title": title, "brand": brand, "category": "shoes", "attributes": {}}
        )
        for index, (title, brand) in enumerate(
            [
                ("Giày thể thao nam màu trắng", "Nike"),
                ("Gã Nghiện Giày - Tự Truyện Của Nhà Sáng Lập Nike", None),
                ("Giấy lau giày sneaker Nike", None),
                ("Giày sneaker trắng", "Ananas"),
                ("Giày sneaker nam hiệu Nikeland", "Nikeland"),
            ],
        )
    ]
    intent = ParsedIntent(raw_query="Nike sneakers", category="shoes", brand="Nike", keywords_vi=["sneakers"])
    assert [p.id for p in RankingEngine().rank(products, intent)] == ["tiki:0"]


@pytest.mark.asyncio
async def test_shopify_storefront_keeps_source_brand_price_and_available_product_link(monkeypatch):
    def respond(request):
        assert request.url.host == "supersports.com.vn"
        assert request.url.params["q"] == "giày Nike"
        row = {
            "id": 123,
            "title": "Giày Sneaker Nike Dunk Low",
            "vendor": "NIKE",
            "price": "2535000",
            "available": True,
            "url": "/products/nike-dunk-low?_pos=1",
        }
        return httpx.Response(
            200,
            json={
                "resources": {
                    "results": {
                        "products": [
                            row,
                            {**row, "id": 124, "available": False},
                            {**row, "id": 125, "url": "https://example.com/products/other"},
                        ]
                    }
                }
            },
        )

    http_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: http_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    connector = ShopifyStorefrontSearchConnector()
    intent = ParsedIntent(raw_query="giày Nike", category="shoes", brand="Nike", keywords_vi=["giày"])
    [product] = await connector.search(intent)
    assert (product.source, product.brand, product.price) == (ProductSource.LOCAL_BRAND, "NIKE", 2535000)
    assert product.url == "https://supersports.com.vn/products/nike-dunk-low"
    assert await connector.search(intent.model_copy(update={"include_sources": [ProductSource.TIKI]})) == []
