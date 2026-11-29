from __future__ import annotations

import asyncio

import pytest

from app.connectors.base import BaseConnector
from app.jobs.seed_demo import get_demo_products
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.ranking import RankingEngine
from app.providers.cache import InMemoryTTLCache
from app.schemas.intent import ChipType, ParsedIntent
from app.schemas.product import MatchType, Product, ProductSource


class _SlowBrokenConnector(BaseConnector):
    name = "slow_source"

    async def search(self, intent: ParsedIntent, limit: int = 30) -> list[Product]:
        await asyncio.sleep(2.0)
        return []


class _FastStaticConnector(BaseConnector):
    name = "fast_source"

    async def search(self, intent: ParsedIntent, limit: int = 30) -> list[Product]:
        return get_demo_products()[:5]


@pytest.mark.asyncio
async def test_parallel_search_timeout_isolation():
    """B7: A slow/failing marketplace MUST NOT block surviving sources."""
    engine = ParallelSearchEngine(
        connectors=[_SlowBrokenConnector(), _FastStaticConnector()],
        cache=InMemoryTTLCache(),
        timeout_seconds=0.2,
    )
    intent = ParsedIntent(raw_query="áo khoác bomber nam", category="outerwear", keywords_vi=["bomber"])
    res = await engine.search(intent, use_cache=False)

    assert "slow_source" in res.failed_sources
    assert len(res.products) == 5


def test_relevance_gate_blocks_wrong_category_even_when_cheapest():
    """Overview §3: Ticking 'cheapest' must NEVER rank a cheap cap above a bomber jacket."""
    products = get_demo_products()
    intent = ParsedIntent(
        raw_query="áo khoác bomber nam rẻ thôi",
        category="outerwear",
        gender="male",
        keywords_vi=["bomber"],
        chips=[ChipType.CHEAPEST],
    )
    ranked = RankingEngine().rank(products, intent)
    assert len(ranked) >= 3
    assert all(c.category == "outerwear" for c in ranked)
    assert all("bomber" in c.title.lower() for c in ranked[:3])


def test_source_refinement_keeps_the_previous_subtype_filter():
    products = get_demo_products()
    intent = ParsedIntent(
        raw_query="chỉ xem Shopee",
        category="outerwear",
        gender="male",
        keywords_vi=["bomber"],
        include_sources=[ProductSource.SHOPEE],
        is_refinement=True,
    )
    ranked = RankingEngine().rank(products, intent)
    assert ranked
    assert all(c.source == ProductSource.SHOPEE and "bomber" in c.title.lower() for c in ranked)


def test_denim_pants_match_a_jeans_query():
    denim = get_demo_products()[0].model_copy(
        update={"title": "Wide denim pants", "category": "bottoms", "attributes": {"gender": "unisex"}, "price": 650000}
    )
    intent = ParsedIntent(
        raw_query="quần jean nam dưới 800k",
        keywords_vi=["quần jean nam"],
        keywords_en=["jeans"],
        category="bottoms",
        gender="male",
        price_max=800000,
    )
    assert [card.id for card in RankingEngine().rank([denim], intent)] == [denim.id]


def test_bayesian_rating_prevents_low_sample_5star_manipulation():
    """Overview §3.3: A 5.0★ item with 2 reviews must not beat a 4.9★ item with 2000 reviews."""
    p_few = Product(
        id="shopee:few",
        source=ProductSource.SHOPEE,
        external_id="few",
        title="Áo Khoác Bomber Nam Đen Test",
        category="outerwear",
        attributes={"gender": "male", "color": "black"},
        price=400000,
        rating=5.0,
        rating_count=2,
        sold_count=100,
        shop_name="New Shop",
        url="https://shopee.vn/few",
    )
    p_many = Product(
        id="shopee:many",
        source=ProductSource.SHOPEE,
        external_id="many",
        title="Áo Khoác Bomber Nam Đen Test",
        category="outerwear",
        attributes={"gender": "male", "color": "black"},
        price=400000,
        rating=4.9,
        rating_count=2000,
        sold_count=100,
        shop_name="Trusted Shop",
        url="https://shopee.vn/many",
    )
    intent = ParsedIntent(
        raw_query="áo khoác bomber nam đen đánh giá cao",
        category="outerwear",
        gender="male",
        color="black",
        keywords_vi=["bomber"],
        chips=[ChipType.TOP_RATED],
    )
    ranked = RankingEngine().rank([p_few, p_many], intent)
    assert ranked[0].id == "shopee:many"


def test_unbranded_products_tagged_similar_not_exact():
    """Overview §3.4: Unbranded items must be labeled 'similar_style', never falsely 'exact_product'."""
    p1 = Product(
        id="shopee:u1",
        source=ProductSource.SHOPEE,
        external_id="u1",
        title="Áo Khoác Bomber Nam Gió Trơn Đen",
        brand=None,
        category="outerwear",
        price=210000,
        shop_name="Shop A",
        url="https://shopee.vn/u1",
    )
    p2 = Product(
        id="lazada:u2",
        source=ProductSource.LAZADA,
        external_id="u2",
        title="Áo Khoác Bomber Nam Gió Trơn Đen",
        brand=None,
        category="outerwear",
        price=195000,
        shop_name="Shop B",
        url="https://lazada.vn/u2",
    )
    intent = ParsedIntent(raw_query="bomber", category="outerwear", keywords_vi=["bomber"])
    cards = RankingEngine().rank([p1, p2], intent)
    grouped, groups = group_and_compare_prices(cards)
    assert len(grouped) == 1
    assert grouped[0].match_type == MatchType.SIMILAR_STYLE
    assert groups[0].match_type == MatchType.SIMILAR_STYLE
