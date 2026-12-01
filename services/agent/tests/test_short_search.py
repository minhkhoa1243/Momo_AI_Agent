from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from app.pipeline.intent_parser import IntentParser
from app.pipeline.ranking import RankingEngine
from app.providers.llm import LocalHeuristicProvider, TokenUsage
from app.schemas.intent import ClarifyQuestion, ParsedIntent
from app.schemas.product import Product, ProductSource


def _sample_catalog() -> list[Product]:
    now = datetime.now(UTC)
    return [
        Product(
            id="p-bomber",
            source=ProductSource.TIKI,
            external_id="1",
            title="Áo Khoác Bomber Nam Gió 2 Lớp",
            brand="4MEN",
            category="outerwear",
            attributes={"gender": "male", "color": "olive"},
            price=289_000,
            rating=4.7,
            rating_count=412,
            sold_count=1200,
            shop_name="4MEN Official",
            url="https://example.test/p1",
            images=["https://example.test/p1.jpg"],
            fetched_at=now,
        ),
        Product(
            id="p-thun",
            source=ProductSource.SHOPEE,
            external_id="2",
            title="Áo Thun Cotton Basic Trắng Unisex",
            brand="Coolmate",
            category="tops",
            attributes={"gender": "unisex", "color": "white"},
            price=149_000,
            rating=4.8,
            rating_count=800,
            sold_count=5400,
            shop_name="Coolmate Official",
            url="https://example.test/p2",
            images=["https://example.test/p2.jpg"],
            fetched_at=now,
        ),
        Product(
            id="p-sneaker",
            source=ProductSource.LAZADA,
            external_id="3",
            title="Giày Sneaker Trắng Cổ Thấp Nữ",
            brand="Biti's",
            category="shoes",
            attributes={"gender": "female", "color": "white"},
            price=650_000,
            rating=4.8,
            rating_count=310,
            sold_count=980,
            shop_name="Biti's Official",
            url="https://example.test/p3",
            images=["https://example.test/p3.jpg"],
            fetched_at=now,
        ),
        Product(
            id="p-dress",
            source=ProductSource.SHOPEE,
            external_id="4",
            title="Váy Midi Đen Dáng Chữ A Thanh Lịch",
            brand="Elpis",
            category="dresses",
            attributes={"gender": "female", "color": "black"},
            price=790_000,
            rating=4.9,
            rating_count=290,
            sold_count=840,
            shop_name="Elpis Official",
            url="https://example.test/p4",
            images=["https://example.test/p4.jpg"],
            fetched_at=now,
        ),
        Product(
            id="p-bag",
            source=ProductSource.TIKI,
            external_id="5",
            title="Túi Tote Canvas Đeo Vai Đi Học",
            brand="Degrey",
            category="bags",
            attributes={"gender": "unisex", "color": "beige"},
            price=180_000,
            rating=4.6,
            rating_count=150,
            sold_count=620,
            shop_name="Degrey Official",
            url="https://example.test/p5",
            images=["https://example.test/p5.jpg"],
            fetched_at=now,
        ),
    ]


def test_short_queries_search_directly_without_unnecessary_clarification():
    parser = IntentParser(llm=LocalHeuristicProvider())
    ranking = RankingEngine()
    catalog = _sample_catalog()

    short_cases = [
        ("áo khoác", "outerwear"),
        ("jacket", "outerwear"),
        ("áo phông", "tops"),
        ("áo", "tops"),
        ("giày", "shoes"),
        ("shoes", "shoes"),
        ("váy", "dresses"),
        ("dress", "dresses"),
        ("túi", "bags"),
        ("bag", "bags"),
    ]
    for query, expected_category in short_cases:
        intent = parser.parse_deterministic(query)
        assert intent.category == expected_category, query
        assert intent.needs_clarification is False, f"Short query '{query}' should search directly"
        cards = ranking.rank(catalog, intent)
        assert len(cards) >= 1, f"Short query '{query}' returned 0 cards"
        assert all(c.category == expected_category for c in cards), query


def test_llm_cannot_force_clarification_on_short_direct_product_query():
    class _OverClarifyingLLM(LocalHeuristicProvider):
        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            return (
                ParsedIntent(
                    raw_query="áo khoác",
                    category="outerwear",
                    needs_clarification=True,
                    clarify=ClarifyQuestion(question="Nam hay nữ?", reason="missing_gender", quick_replies=[]),
                ),
                TokenUsage(model="mock"),
            )

    intent, _ = asyncio.run(IntentParser(_OverClarifyingLLM()).parse("áo khoác"))
    assert intent.category == "outerwear"
    assert intent.needs_clarification is False
    assert intent.clarify is None
