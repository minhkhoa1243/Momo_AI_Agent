import json

import httpx
import pytest

from app.config import Settings
from app.connectors.agentic_extractor import AgenticWebExtractor
from app.connectors.base import BaseConnector
from app.connectors.catalog import IndexedCatalogConnector
from app.connectors.search_query import build_live_product_query
from app.connectors.serper_shopping import SerperShoppingConnector
from app.pipeline.intent_parser import IntentParser
from app.pipeline.orchestrator import AgentOrchestrator
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.ranking import RankingEngine, dedupe_ranked_cards
from app.providers.cache import InMemoryTTLCache
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LocalHeuristicProvider
from app.providers.observability import ObservabilityService
from app.schemas.product import Product, ProductSource, SearchRequest
from app.search_constraints import brand_evidence, matches_garment_scope, parse_vnd_price, price_bounds


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("dưới 500k", (None, 500_000)),
        ("< 500k", (None, 500_000)),
        ("tối đa 500.000đ", (None, 500_000)),
        ("under 500k", (None, 500_000)),
        ("trên 300k", (300_000, None)),
        ("> 300k", (300_000, None)),
        ("từ 300k", (300_000, None)),
        ("từ 200k đến 500k", (200_000, 500_000)),
        ("200k - 500k", (200_000, 500_000)),
        ("200.000 - 500.000", (200_000, 500_000)),
        ("dưới 1.2tr", (None, 1_200_000)),
        ("under 1m2", (None, 1_200_000)),
        ("over 1,500,000 VND", (1_500_000, None)),
        ("300k trở lên", (300_000, None)),
        ("500k trở xuống", (None, 500_000)),
    ],
)
def test_understands_budget_expressions(query, expected):
    assert price_bounds(query) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("550.000đ", 550_000),
        ("550,000 VND", 550_000),
        ("320.000đ - 550.000đ", 320_000),
        ("320 - 550k", 320_000),
        ("VND 1 200 000", 1_200_000),
        ("500000.00", 500_000),
        ("1m2", 1_200_000),
        ("$12.00", 0),
        ("450.000đ - liên hệ", 0),
        (None, 0),
        (500000.5, 0),
    ],
)
def test_normalizes_connector_vnd_offers(value, expected):
    assert parse_vnd_price(value) == expected


@pytest.mark.parametrize(
    ("query", "title", "category", "expected"),
    [
        ("quần đùi", "Quần dài nam vải mát như quần đùi", "bottoms", False),
        ("quần đùi", "Quần ống suông dáng short", "bottoms", True),
        ("quần đùi", "Quần jean dài tặng kèm quần short", "bottoms", False),
        ("quần dài", "Quần short ống rộng nam", "bottoms", False),
        ("áo thun", "Áo khoác nhẹ như áo thun", "tops", False),
        ("áo khoác", "Áo polo phối cùng áo khoác", "outerwear", False),
        ("giày lười", "Giày sneaker nam nhẹ như giày lười", "shoes", False),
        ("sneaker", "Loafer biến tấu phong cách sneaker", "shoes", False),
        ("boots", "Giày boot da cổ ngắn", "shoes", True),
    ],
)
def test_rejects_category_keyword_stuffing(query, title, category, expected):
    assert matches_garment_scope(query, title, category) is expected


@pytest.mark.parametrize(
    ("query", "fields"),
    [
        ("dirty coins", {"title": "Áo DirtyCoins Basic"}),
        ("dui viet", {"shop": "ĐŨI VIỆT Flagship Store"}),
        ("HM", {"brand": "H&M"}),
        ("hm", {"title": "Áo thun H&M Basic"}),
        ("Bitis", {"title": "Giày Biti’s Hunter"}),
        ("Garden Archive", {"url": "https://garden-archive.vn/products/ripple-t-shirt"}),
    ],
)
def test_normalizes_brands_across_fields(query, fields):
    assert brand_evidence(query, **fields) > 0


def product(
    pid,
    title,
    price=350_000,
    *,
    brand=None,
    shop="Multi-label retailer",
    source=ProductSource.LOCAL_BRAND,
    category="bottoms",
    host="fashion.example",
):
    return Product(
        id=f"{source}:{pid}",
        source=source,
        external_id=pid,
        title=title,
        price=price,
        brand=brand,
        shop_name=shop,
        category=category,
        url=f"https://{host}/products/{pid}",
        images=[f"https://{host}/img/{pid}.jpg"],
    )


async def make_search(tmp_path, items=(), connectors=()):
    repo = LocalSQLiteCatalogRepo(tmp_path / "catalog.sqlite")
    await repo.upsert_products(list(items))
    llm = LocalHeuristicProvider()
    parser = IntentParser(llm, find_brand=repo.find_brand)
    return AgentOrchestrator(
        parser,
        ParallelSearchEngine([IndexedCatalogConnector(repo, llm), *connectors], InMemoryTTLCache()),
        RankingEngine(),
        repo,
        llm,
        ObservabilityService(Settings(_env_file=None), repo),
    )


@pytest.mark.asyncio
async def test_search_enforces_shorts_and_budget_in_api(tmp_path):
    service = await make_search(
        tmp_path,
        [
            product("valid", "Quần short nam Coolmate", 350_000, shop="Coolmate Official Store"),
            product("boundary", "Quần đùi kaki Coolmate", 500_000, brand="Coolmate"),
            product("long", "Quần dài nam vải mát như quần đùi", 300_000, brand="Coolmate"),
            product("over", "Quần đùi nam Coolmate giá 510k", 510_000, brand="Coolmate"),
            product("unset", "Quần đùi nam không rõ giá", 0),
            product("retailer", "Quần short vải kaki", 390_000),
        ],
    )
    result = await service.run_search(SearchRequest(query="quần đùi dưới 500k", group_by_product=False))
    assert {item.external_id for item in result.items} == {"valid", "boundary", "retailer"}
    assert all(0 < item.price <= 500_000 for item in result.items)

    result = await service.run_search(SearchRequest(query="quần đùi Coolmate dưới 400k", price_max=700_000))
    assert result.intent["brand"] == "Coolmate"
    assert result.intent["price_max"] == 400_000
    assert [item.external_id for item in result.items] == ["valid"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "pid"),
    [
        ("Uniqlo", "uniqlo"),
        ("Coolmate", "coolmate"),
        ("DirtyCoins", "dirty"),
        ("Routine", "routine"),
        ("dirty coins", "dirty"),
        ("dui viet", "duiviet"),
        ("Veya Atelier", "veya"),
    ],
)
async def test_brand_only_returns_catalog_matches_without_category(tmp_path, query, pid):
    service = await make_search(
        tmp_path,
        [
            product("uniqlo", "Quần dài linen", brand="UNIQLO"),
            product("coolmate", "Quần short chạy bộ", shop="Coolmate Official Store"),
            product("dirty", "Quần short Graphic Basic", shop="DirtyCoins Official Store"),
            product("routine", "Quần kaki Basic", host="routine.vn"),
            product("duiviet", "Quần dài ĐŨI VIỆT", brand="ĐŨI VIỆT"),
            product("veya", "Quần short Veya Atelier"),
        ],
    )
    result = await service.run_search(SearchRequest(query=query))
    assert result.intent["category"] is None
    assert [item.external_id for item in result.items] == [pid]


@pytest.mark.asyncio
async def test_new_lowercase_brand_stays_in_mixed_storefront_query():
    intent, _ = await IntentParser(LocalHeuristicProvider()).parse("quần đùi aster atelier dưới 400k")
    assert (intent.brand, intent.category, intent.price_max) == ("aster atelier", "bottoms", 400_000)
    assert build_live_product_query(intent).lower() == "quần đùi aster atelier"


@pytest.mark.asyncio
@pytest.mark.parametrize("use_flight", [False, True])
async def test_unseen_brand_search_uses_verified_listing_when_gemini_fails(monkeypatch, tmp_path, use_flight):
    url = "https://aster-atelier.example/products/linen-shorts"
    searched = []

    def respond(request):
        query = json.loads(request.content)["q"]
        searched.append((request.url.path, query))
        if request.url.path == "/shopping":
            return httpx.Response(200, json={"shopping": []})
        if "site:aster-atelier.example" in query:
            path = "https://aster-atelier.example/collections/all"
            wrapped = str(httpx.URL("https://www.google.com/goto", params={"url": path}))
            return httpx.Response(200, json={"organic": [{"link": wrapped}]})
        return httpx.Response(200, json={"organic": [{"link": "https://aster-atelier.example/"}]})

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs)
    )

    class UnavailableGrounding(BaseConnector):
        name = "gemini_web_search"

        async def search(self, intent, limit=20):
            raise RuntimeError("UNAUTHENTICATED")

    extractor = AgenticWebExtractor(LocalHeuristicProvider())

    async def read_listing(link, *, same_store):
        assert same_store
        if link != url:
            assert link == "https://aster-atelier.example/collections/all"
            return '<a href="/products/linen-shorts?utm_source=collection">Linen shorts</a>'
        node = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Quần short linen",
            "offers": [
                {"priceCurrency": "USD", "price": 50},
                {"priceCurrency": "VND", "price": "150.000đ", "availability": "https://schema.org/OutOfStock"},
                {"priceCurrency": "VND", "@type": "AggregateOffer", "lowPrice": "550.000đ"},
                {"priceCurrency": "VND", "price": "320.000đ - 550.000đ", "seller": {"name": "Aster Atelier Flagship"}},
            ],
        }
        og = '<meta property="og:image" content="/images/shorts.jpg">'
        if use_flight:
            group = {**node, "@type": "ProductGroup", "hasVariant": [{"offers": node["offers"]}]}
            group.pop("offers")
            text = json.dumps(group, ensure_ascii=False)
            frames = f"a:T{len(text.encode('utf-8')):x},{text}"
            frames += 'b:["$","script",null,{"type":"application/ld+json","dangerouslySetInnerHTML":{"__html":"$a"}}]\n'
            return og + "<script>self.__next_f.push(" + json.dumps([1, frames]) + ")</script>"
        return og + '<script type="application/ld+json">' + json.dumps(node) + "</script>"

    monkeypatch.setattr(extractor, "_safe_http_get", read_listing)
    serper = SerperShoppingConnector(api_key="test", timeout_seconds=4, extractor=extractor)
    service = await make_search(tmp_path, connectors=[serper, UnavailableGrounding()])
    result = await service.run_search(SearchRequest(query="Aster Atelier"))
    [item] = result.items
    assert item.price == 320_000
    assert item.title == "Quần short linen"
    assert item.url == url
    assert item.shop_name == "Aster Atelier Flagship"
    assert item.images == ["https://aster-atelier.example/images/shorts.jpg"]
    assert "gemini_web_search" in result.failed_sources
    assert all("aster atelier" in query.lower() for _, query in searched)
    assert any("site:aster-atelier.example" in query for _, query in searched)
    assert any("site:shopee.vn" in query for _, query in searched)
    assert any("site:lazada.vn" in query for _, query in searched)
    assert any("site:tiktok.com/shop" in query for _, query in searched)
    assert any("site:tiki.vn" in query for _, query in searched)


@pytest.mark.asyncio
async def test_coolmate_collection_returns_only_verified_in_stock_shorts_alongside_marketplace(monkeypatch, tmp_path):
    def respond(request):
        query = json.loads(request.content)["q"]
        if request.url.path == "/shopping" and "Lazada" in query:
            return httpx.Response(
                200,
                json={
                    "shopping": [
                        {
                            "title": "Quần đùi thể thao Coolmate",
                            "price": "189.000đ",
                            "source": "Lazada",
                            "link": "https://www.lazada.vn/products/quan-dui-coolmate-i123.html",
                        }
                    ]
                },
            )
        return httpx.Response(200, json={"shopping": [], "organic": []})

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    extractor = AgenticWebExtractor(LocalHeuristicProvider())
    base = {
        "title": "Quần Shorts Chạy Bộ Coolmate",
        "active": True,
        "href": "/product/shorts-running",
        "default_thumbnail": "/image/shorts.webp",
        "regular_price": 329_000,
        "compare_price": 450_000,
        "in_stock": 14,
    }

    fetched = []

    async def fetch_public_page(url, *, same_store):
        fetched.append(url)
        assert url == "https://www.coolmate.me/collection/quan-short-nam" and same_store
        products = [
            {**base, "href": "/product/over-budget", "regular_price": 410_000},
            {**base, "href": "/product/out-of-stock", "in_stock": 0},
            {**base, "href": "/product/coming-soon", "coming_soon": True},
            {**base, "href": "/product/long-pants", "title": "Quần dài thể thao Coolmate"},
            {**base, "href": "https://fake-shop.example/product/shorts"},
            base,
        ]
        stream = '77:["$","$L21",null,' + json.dumps({"serverData": {"products": products}}) + "]\n"
        return "<script>self.__next_f.push(" + json.dumps([1, stream]) + ")</script>"

    monkeypatch.setattr(extractor, "_safe_http_get", fetch_public_page)
    connector = SerperShoppingConnector(api_key="test", timeout_seconds=4, extractor=extractor)
    service = await make_search(tmp_path, connectors=[connector])
    result = await service.run_search(
        SearchRequest(
            query="quần đùi Coolmate dưới 400k",
            sources=[ProductSource.LOCAL_BRAND, ProductSource.LAZADA],
            group_by_product=False,
        )
    )

    assert {item.source for item in result.items} == {ProductSource.LOCAL_BRAND, ProductSource.LAZADA}
    [official] = [item for item in result.items if item.source == ProductSource.LOCAL_BRAND]
    assert official.shop_name == "Coolmate Official Store"
    assert official.price == 329_000
    assert official.url == "https://www.coolmate.me/product/shorts-running"
    assert official.images == ["https://www.coolmate.me/image/shorts.webp"]

    official_only = await service.run_search(
        SearchRequest(query="quần đùi Coolmate dưới 350k", sources=[ProductSource.LOCAL_BRAND])
    )
    assert [item.url for item in official_only.items] == [official.url]
    assert len(fetched) == 1


def test_deduplicates_tracked_and_repeated_offers():
    original = product("store-item", "Quần đùi ĐŨI VIỆT", shop="ĐŨI VIỆT Official Store")
    tracked = original.model_copy(update={"id": "tracked", "url": original.url + "?utm_source=serper&spm=1"})
    same_offer = product("different-slug", "Quần đùi Dui Viet", price=360_000, shop="Dui Viet")
    other_shop = same_offer.model_copy(update={"id": "other", "shop_name": "Another store", "url": original.url + "-2"})
    cards = RankingEngine().rank(
        [original, tracked, same_offer, other_shop],
        IntentParser(LocalHeuristicProvider()).parse_deterministic("quần đùi"),
    )
    assert len(cards) == 4
    assert len(dedupe_ranked_cards(cards)) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "expected_include", "expected_exclude", "expected_live_query"),
    [
        ("áo ren tiktokshop", [ProductSource.TIKTOK_SHOP], [], "áo ren"),
        ("áo thun shopee", [ProductSource.SHOPEE], [], "áo thun"),
        ("quần jean lazada", [ProductSource.LAZADA], [], "quần jean"),
        ("áo thun lzd", [ProductSource.LAZADA], [], "áo thun"),
        ("giày tiki", [ProductSource.TIKI], [], "giày"),
        ("áo khoác local brand", [ProductSource.LOCAL_BRAND], [], "áo khoác"),
        ("áo sơ mi tts", [ProductSource.TIKTOK_SHOP], [], "áo sơ mi"),
        ("áo thun trên shopee và tiktokshop", [ProductSource.SHOPEE, ProductSource.TIKTOK_SHOP], [], "áo thun"),
        ("áo thun không lấy shopee", [], [ProductSource.SHOPEE], "áo thun"),
        ("quần jean trừ lazada", [], [ProductSource.LAZADA], "quần jean"),
        ("áo thun shopee không lấy lazada", [ProductSource.SHOPEE], [ProductSource.LAZADA], "áo thun"),
    ],
)
async def test_platform_specific_search_extracts_sources_and_strips_keywords(
    query, expected_include, expected_exclude, expected_live_query
):
    intent, _ = await IntentParser(LocalHeuristicProvider()).parse(query)
    assert intent.include_sources == expected_include
    assert intent.exclude_sources == expected_exclude
    assert build_live_product_query(intent).lower() == expected_live_query
    for kw in intent.keywords_vi:
        low = kw.lower()
        assert not any(tok in low for tok in ("tiktok", "shopee", "lazada", "tiki", "localbrand", "lzd"))


@pytest.mark.asyncio
async def test_parallel_search_promotes_platform_connectors_when_user_targets_platform():
    called: list[str] = []

    class _StubConnector(BaseConnector):
        def __init__(self, name: str, source: ProductSource | None):
            self.name = name
            self.source = source

        async def search(self, intent, limit: int = 20):
            called.append(self.name)
            return [
                product(
                    f"{self.name}-1",
                    "Áo thun basic",
                    source=self.source or ProductSource.SHOPEE,
                    category="tops",
                )
            ]

    primary = [_StubConnector("gemini_db", None)]
    fallbacks = [
        _StubConnector("tiki_live", ProductSource.TIKI),
        _StubConnector("shopee_tiktok_search", None),
        _StubConnector("shopify_storefront", ProductSource.LOCAL_BRAND),
    ]
    engine = ParallelSearchEngine(primary, InMemoryTTLCache(), fallback_connectors=fallbacks)

    tiki_intent, _ = await IntentParser(LocalHeuristicProvider()).parse("áo thun tiki")
    await engine.search(tiki_intent, use_cache=False, strategy="db_connectors")
    assert "tiki_live" in called

    called.clear()
    tts_intent, _ = await IntentParser(LocalHeuristicProvider()).parse("áo ren tiktokshop")
    await engine.search(tts_intent, use_cache=False, strategy="db_connectors")
    assert "shopee_tiktok_search" in called

    called.clear()
    lb_intent, _ = await IntentParser(LocalHeuristicProvider()).parse("áo khoác local brand")
    await engine.search(lb_intent, use_cache=False, strategy="db_connectors")
    assert "shopify_storefront" in called
