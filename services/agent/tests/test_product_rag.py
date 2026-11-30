from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.pipeline.product_rag import ProductRAG
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LLMProvider, TokenUsage
from app.schemas.intent import ChipType, ParsedIntent
from app.schemas.product import Product, ProductCard, ProductSource


def _card(
    product_id: str,
    title: str,
    price: int,
    *,
    brand: str | None = None,
    rating: float = 4.8,
    rating_count: int = 1000,
) -> ProductCard:
    return ProductCard(
        id=product_id,
        source=ProductSource.SHOPEE,
        external_id=product_id,
        title=title,
        brand=brand,
        category="outerwear",
        price=price,
        rating=rating,
        rating_count=rating_count,
        sold_count=2000,
        shop_name="Verified Shop",
        url=f"https://example.com/{product_id}",
        fetched_at=datetime.now(UTC),
    )


class _HallucinatingLLM(LLMProvider):
    name = "hallucinating-test"

    async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
        card_id = prompt.split('"id": "', 1)[1].split('"', 1)[0]
        return (
            response_model(
                lead="The Coolmate Excool jacket costs 429000 VND and has a 4.9 rating.",
                cited_product_ids=[card_id],
            ),
            TokenUsage(model=self.name, input_tokens=10, output_tokens=5),
        )

    async def generate_text(self, prompt, system_instruction="", temperature=0.3):
        return None, TokenUsage(model=self.name)

    async def embed_text(self, text):
        return None


@pytest.mark.asyncio
async def test_rag_discards_unsupported_llm_facts_and_renders_cards_verbatim():
    cards = [
        _card("shopee:black-bomber", "Áo Khoác Bomber Nam Kaki Đen", 289000, rating=4.7, rating_count=1200),
        _card("shopee:olive-bomber", "Áo Khoác Bomber Gió Rêu", 199000, rating=4.6, rating_count=980),
    ]
    intent = ParsedIntent(
        raw_query="Men's bomber jacket under 500k, well reviewed",
        locale="en",
        category="outerwear",
        gender="male",
        price_max=500000,
        chips=[ChipType.TOP_RATED],
    )
    summary, _ = await ProductRAG(_HallucinatingLLM()).summarize(intent, cards, [], [])

    assert "Coolmate" not in summary
    assert "429000" not in summary
    assert "Áo Khoác Bomber Nam Kaki Đen" in summary
    assert "289.000đ" in summary
    assert "4.7★ (1.200 reviews)" in summary
    assert "2 well-reviewed options" in summary


@pytest.mark.asyncio
async def test_sqlite_retrieval_uses_stored_embeddings_for_semantic_candidates(tmp_path: Path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "rag.db")
    semantic = Product(
        id="shopee:semantic",
        source=ProductSource.SHOPEE,
        external_id="semantic",
        title="Áo Khoác Gió Nam Cao Cấp",
        category="outerwear",
        attributes={"gender": "male"},
        price=390000,
        sold_count=10,
        shop_name="Shop A",
        url="https://shopee.vn/semantic",
        text_embedding=[1.0, 0.0],
    )
    lexical = Product(
        id="shopee:lexical",
        source=ProductSource.SHOPEE,
        external_id="lexical",
        title="Áo Khoác Bomber Nam",
        category="outerwear",
        attributes={"gender": "male"},
        price=390000,
        sold_count=5000,
        shop_name="Shop B",
        url="https://shopee.vn/lexical",
    )
    await repo.upsert_products([semantic, lexical])

    results = await repo.search_products(
        query_terms=["cold weather layer"],
        category="outerwear",
        query_embedding=[1.0, 0.0],
    )

    assert results[0].id == semantic.id
