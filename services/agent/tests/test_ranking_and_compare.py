from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.connectors.agentic_extractor import AgenticWebExtractor
from app.connectors.base import BaseConnector
from app.connectors.normalizers import classify_fashion_title
from app.connectors.serper_shopping import SerperShoppingConnector
from app.jobs.seed_demo import get_demo_products
from app.pipeline.intent_parser import IntentParser
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.ranking import RankingEngine
from app.providers.cache import InMemoryTTLCache
from app.providers.llm import LocalHeuristicProvider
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


def test_search_rejects_non_fashion_titles_even_with_a_fashion_label():
    outfit = get_demo_products()[0].model_copy(
        update={"title": "Red party dress", "category": "dresses", "attributes": {"color": "red"}}
    )
    titles = [
        "Sữa Rửa Mặt NIVEA MEN Bọt Mịn",
        "Sách Chuẩn 'men'",
        "Lốc 5 Chai Sữa Uống Lên Men Yakult",
        "Prozyme for fish, men tiêu hoá cho cá",
        "Dung Dịch Vệ Sinh Chuyên Biệt Nam",
        "Áo Khoác Bomber Nam Đen",
    ]
    polluted_rows = [
        outfit.model_copy(update={"id": f"tiki:{idx}", "title": title}) for idx, title in enumerate(titles)
    ]
    engine = RankingEngine()
    for category in (None, "dresses"):
        intent = ParsedIntent(raw_query="red party dress", category=category, keywords_vi=["dress"])
        cards = engine.rank([*polluted_rows, outfit], intent)
        assert [c.id for c in cards] == [outfit.id]


@pytest.mark.parametrize(
    ("title", "category"),
    [
        ("Giày Thể Thao Bé Trai Biti's Soul Màu Xanh Dương Đậm BSB012300XDD", "shoes"),
        ("Chân váy xếp ly xanh đậm", "bottoms"),
        ("Đầm dự đám cưới màu xanh đậm", "dresses"),
        ("Váy hoa nữ đi tiệc", "dresses"),
        ("Oxford dress shoes", "shoes"),
    ],
)
def test_fashion_title_distinguishes_dress_words_from_modifiers(title, category):
    assert classify_fashion_title(title) == category


def test_dress_search_keeps_vay_and_rejects_dark_shoes_with_a_stale_dress_label():
    parser = IntentParser(LocalHeuristicProvider())
    intent = parser.parse_deterministic("tôi muốn mua váy đẹp budget dưới 500k")
    assert intent.category == "dresses"
    assert intent.price_max == 500_000
    assert intent.keywords_vi == ["váy"]

    shoe_query = parser.parse_deterministic("vậy tìm giày xanh dương đậm")
    assert shoe_query.category == "shoes"
    assert "vậy" not in shoe_query.keywords_vi

    dress = get_demo_products()[0].model_copy(
        update={"id": "tiki:dress", "title": "Váy hoa xanh dương đậm", "category": "dresses", "price": 469_000}
    )
    mislabeled_shoe = dress.model_copy(
        update={
            "id": "tiki:shoe",
            "title": "Giày Thể Thao Bé Trai Biti's Soul Màu Xanh Dương Đậm BSB012300XDD",
            "price": 495_000,
        }
    )
    expensive_dress = dress.model_copy(update={"id": "tiki:above-budget", "price": 510_000})
    model_keywords = intent.model_copy(
        update={"keywords_vi": ["váy", "váy đẹp"], "keywords_en": ["dress", "beautiful dress"]}
    )
    for search_intent in (intent, model_keywords):
        ranked = RankingEngine().rank([mislabeled_shoe, expensive_dress, dress], search_intent)
        assert [(p.id, p.price) for p in ranked] == [(dress.id, 469_000)]


def test_marketplace_results_require_a_matching_fashion_category():
    results = [
        {"title": title, "link": f"https://tiki.vn/p{idx}.html", "price": "250.000 ₫", "source": "Tiki"}
        for idx, title in enumerate(("Red party dress", "Sữa Rửa Mặt NIVEA MEN", "Áo sơ mi Oxford"))
    ]
    products = SerperShoppingConnector(api_key="").normalize_shopping_results(results, category_hint="dresses")
    assert [(p.title, p.category) for p in products] == [("Red party dress", "dresses")]


@pytest.mark.asyncio
async def test_serper_targets_requested_markets_and_checks_product_domains(monkeypatch):
    queries: list[str] = []
    listings = [
        ("Shopee", "https://shopee.vn/quan-short-i.123.456", "₫190.000"),
        ("Lazada", "https://www.lazada.vn/products/quan-short-i123.html", "220,000 VND"),
        ("TikTok Shop", "https://shop.tiktok.com/view/product/123", "150.000 đ"),
        ("Shopee", "https://shopee.vn.example.com/item", "30.000 ₫"),
        ("TikTok Shop", "https://www.tiktok.com/@shop/video/123", "30.000 ₫"),
        ("Lazada", "https://www.lazada.vn/products/other.html", "$120.000"),
    ]

    def response(request):
        assert request.url.path == "/shopping"
        data = json.loads(request.content)
        assert data["gl"] == "vn"
        queries.append(data["q"])
        return httpx.Response(
            200,
            json={
                "shopping": [
                    {"title": "Quần short nam", "source": source, "link": url, "price": price}
                    for source, url, price in listings
                ]
            },
        )

    create_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: create_client(transport=httpx.MockTransport(response), **kwargs)
    )
    connector = SerperShoppingConnector(api_key="test-only")
    intent = ParsedIntent(
        raw_query="Quần đùi dưới 500k trên Shopee, TikTok Shop và Lazada",
        category="bottoms",
        keywords_vi=["quần short", "quần đùi"],
        include_sources=[ProductSource.SHOPEE, ProductSource.TIKTOK_SHOP, ProductSource.LAZADA],
        price_max=500_000,
    )
    products = await connector.search(intent)
    assert set(queries) == {"quần short Shopee", "quần short TikTok Shop", "quần short Lazada"}
    assert {(product.source.value, product.price) for product in products} == {
        ("shopee", 190_000),
        ("lazada", 220_000),
        ("tiktok_shop", 150_000),
    }


@pytest.mark.asyncio
async def test_serper_queries_all_five_sources_and_checks_product_pages(monkeypatch):
    listings = {
        "Shopee": "https://shopee.vn/ao-thun-i.22.33",
        "Lazada": "https://www.lazada.vn/products/ao-thun-i123.html",
        "TikTok Shop": "https://www.tiktok.com/shop/vn/pdp/ao-thun/456",
        "Tiki": "https://tiki.vn/ao-thun-p78.html",
        "Local Brand": "https://shop.example/products/ao-thun",
    }
    calls = []

    async def shopping(*, query, target_source, **kwargs):
        calls.append((query, target_source))
        name = next((src for src in listings if query.endswith(src)), "Local Brand")
        return connector.normalize_shopping_results(
            [
                {"title": "Áo thun nam", "link": listings[name], "price": "250.000 ₫"},
                {"title": "Áo thun nam", "link": "https://shopee.vn/official-store", "price": "200.000 ₫"},
            ],
            target_source=target_source,
        )

    connector = SerperShoppingConnector(api_key="test-only")
    monkeypatch.setattr(connector, "fetch_by_keyword", shopping)
    products = await connector.search(ParsedIntent(raw_query="áo thun", category="tops"))
    assert len(calls) == 5
    assert {p.source for p in products} == set(ProductSource)
    assert {p.url for p in products} == set(listings.values())


@pytest.mark.asyncio
async def test_serper_organic_fallback_checks_the_exact_vnd_offer(monkeypatch):
    listing = "https://shopee.vn/ao-thun-i.22.33"
    extractor = AgenticWebExtractor(llm=None)
    requests = []

    async def fetch_offer(link, *, same_store):
        assert same_store and link == listing
        return """<script type="application/ld+json">
        {"@type":"Product","name":"Áo thun nam","offers":{"price":"259000.00","priceCurrency":"VND"}}
        </script>"""

    def response(request):
        requests.append((request.url.path, json.loads(request.content)["q"]))
        if request.url.path == "/shopping":
            return httpx.Response(200, json={"shopping": []})
        return httpx.Response(
            200,
            json={
                "organic": [
                    {"link": "https://shopee.vn/suggested-shop"},
                    {"link": listing},
                ]
            },
        )

    create_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: create_client(
            transport=httpx.MockTransport(response),
            **kwargs,
        ),
    )
    monkeypatch.setattr(extractor, "_safe_http_get", fetch_offer)
    connector = SerperShoppingConnector(api_key="test-only", extractor=extractor)
    products = await connector.search(
        ParsedIntent(
            raw_query="áo thun nam",
            category="tops",
            include_sources=[ProductSource.SHOPEE],
            price_max=300000,
        )
    )
    assert requests[-1][0] == "/search" and "site:shopee.vn" in requests[-1][1]
    assert [(item.url, item.price) for item in products] == [(listing, 259000)]



@pytest.mark.asyncio
async def test_serper_keeps_fast_marketplaces_when_another_times_out(monkeypatch):
    clients = set()
    connector = SerperShoppingConnector(api_key="test-only", timeout_seconds=0.1)
    listings = {
        ProductSource.SHOPEE: "https://shopee.vn/ao-thun-i.22.33",
        ProductSource.LAZADA: "https://www.lazada.vn/products/ao-thun-i123.html",
    }

    async def shopping(*, client, target_source, **kwargs):
        clients.add(client)
        if target_source == ProductSource.TIKTOK_SHOP:
            await asyncio.Event().wait()
        return connector.normalize_shopping_results(
            [{"title": "Áo thun nam", "link": listings[target_source], "price": "259.000 ₫"}],
            target_source=target_source,
        )

    monkeypatch.setattr(connector, "fetch_by_keyword", shopping)
    results = await connector.search(
        ParsedIntent(
            raw_query="áo thun nam dưới 300k",
            category="tops",
            include_sources=[*listings, ProductSource.TIKTOK_SHOP],
            price_max=300_000,
        )
    )
    assert len(clients) == 1
    assert {p.source for p in results} == set(listings)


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
