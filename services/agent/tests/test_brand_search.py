from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app import container as container_module
from app.config import Settings
from app.connectors.affiliate import ShopeeAffiliateConnector
from app.connectors.hi_store import HiStoreConnector
from app.connectors.normalizers import classify_fashion_title
from app.connectors.rvb_store import RVBStoreConnector
from app.connectors.shopify_haravan import ShopifyHaravanConnector
from app.connectors.woocommerce import WooCommerceStoreConnector
from app.jobs.seed_demo import get_demo_products
from app.pipeline.intent_parser import IntentParser
from app.pipeline.ranking import RankingEngine
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LocalHeuristicProvider
from app.schemas.intent import ParsedIntent
from app.schemas.product import ProductSource


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "brand", "category"),
    [
        ("Devotus", "Devotus", None),
        ("Hades Studio", "Hades", None),
        ("áo Hades", "Hades", "tops"),
        ("local brand Devotus", "Devotus", None),
        ("Levents", "Levents", None),
        ("fnos", "FNOS", None),
        ("FNOS Official", "FNOS", None),
        ("RVB", "RVB", None),
        ("Ranverbae", "RVB", None),
        ("giày Adidas", "Adidas", "shoes"),
    ],
)
async def test_store_directory_supplies_brand_to_intent_without_llm(query, brand, category):
    intent, _ = await IntentParser(LocalHeuristicProvider()).parse(query)
    assert (intent.brand, intent.category) == (brand, category)
    assert not intent.needs_clarification


@pytest.mark.asyncio
async def test_search_resolves_newly_indexed_brand_without_changing_parser(tmp_path: Path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "catalog.sqlite")
    existing = get_demo_products()[0].model_copy(update={"brand": "Garden Archive"})
    short_brand = existing.model_copy(update={"id": "local_brand:veya", "external_id": "veya", "brand": "Veya"})
    await repo.upsert_products([existing, short_brand])
    parser = IntentParser(LocalHeuristicProvider(), find_brand=repo.find_brand)
    intent, _ = await parser.parse("garden archive")
    assert intent.brand == "Garden Archive"
    assert intent.needs_clarification is False
    short, _ = await parser.parse("veya")
    assert short.brand == "Veya" and not short.is_conversational
    assert (await parser.parse("thương hiệu New Label"))[0].brand == "New Label"


@pytest.mark.asyncio
async def test_known_brand_search_does_not_inject_irrelevant_model_keywords():
    class UnexpectedLLM:
        async def generate_structured(self, **kwargs):
            pytest.fail("The catalog already resolves this brand and its filters")

    parser = IntentParser(UnexpectedLLM())
    first, _ = await parser.parse("áo Hades dưới 700k")
    assert (first.brand, first.category, first.price_max) == ("Hades", "tops", 700_000)
    assert first.keywords_en == []
    alias, _ = await parser.parse("Hades Studio")
    assert alias.keywords_vi == ["Hades"]


@pytest.mark.asyncio
async def test_live_official_brand_search_respects_category_availability_and_source(monkeypatch):
    def respond(request):
        assert request.url.host == "devotus.vn"
        assert request.url.path == "/collections/all/products.json"
        return httpx.Response(
            200,
            json={
                "products": [
                    {
                        "id": 1,
                        "title": "Ripple Jacket",
                        "handle": "ripple-jacket",
                        "variants": [{"price": "400000", "available": False}, {"price": "900000", "available": True}],
                    },
                    {"id": 2, "title": "Ripple Jacket Sold Out", "variants": [{"price": "300000", "available": False}]},
                    {"id": 3, "title": "Ripple Jeans", "variants": [{"price": "700000", "available": True}]},
                ]
            },
        )

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    connector = ShopifyHaravanConnector(enabled_live=True)
    intent = ParsedIntent(raw_query="Devotus jacket", brand="Devotus", category="outerwear")
    [product] = await connector.search(intent)
    assert (product.brand, product.title, product.price) == ("Devotus", "Ripple Jacket", 900_000)
    assert product.url == "https://devotus.vn/products/ripple-jacket"
    assert await connector.search(intent.model_copy(update={"include_sources": [ProductSource.TIKI]})) == []


@pytest.mark.asyncio
async def test_fnos_and_rvb_use_official_catalogs_with_current_vnd_prices(monkeypatch):
    calls = []

    def respond(request):
        calls.append(request.url.host)
        if request.url.host == "fnos.vn":
            assert request.url.path == "/wp-json/wc/store/v1/products"
            item = {
                "id": 10,
                "name": "FNOS &#8211; WASHED BASIC HOODIE",
                "prices": {
                    "price": "499000",
                    "sale_price": "299000",
                    "regular_price": "499000",
                    "currency_code": "VND",
                },
                "permalink": "https://fnos.vn/product/washed-basic-hoodie/",
                "is_in_stock": True,
            }
            wrong_currency = {**item, "id": 12, "prices": {"price": "1499", "currency_code": "USD"}}
            return httpx.Response(200, json=[item, {**item, "id": 11, "is_in_stock": False}, wrong_currency])
        assert request.url.host == "rvb.vn"
        assert request.url.path == "/vi/shop"
        return httpx.Response(
            200,
            text="""
              <a class="st" href="/product/ao-test" data-cat="tees">
                <img class="st__img" src="/assets/shop/ao-test.jpg" />
                <span class="st__name">Áo Test &amp; Co T-Shirt</span><span class="st__price">450.000 VND</span>
              </a>
              <a class="st" href="/product/ao-expensive">
                <span class="st__name">Áo Expensive T-Shirt</span><span class="st__price">650.000 VND</span>
              </a>
            """,
        )

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    fnos_intent = ParsedIntent(raw_query="fnos", brand="FNOS")
    [fnos] = await WooCommerceStoreConnector(enabled_live=True).search(fnos_intent)
    assert (fnos.brand, fnos.price, fnos.title) == ("FNOS", 499_000, "FNOS – WASHED BASIC HOODIE")
    rvb_intent = ParsedIntent(raw_query="áo RVB dưới 500k", brand="RVB", category="tops", price_max=500_000)
    [rvb] = await RVBStoreConnector(enabled=True, timeout_seconds=2).search(rvb_intent)
    assert (rvb.brand, rvb.price, rvb.title) == ("RVB", 450_000, "Áo Test & Co T-Shirt")
    assert rvb.url == "https://rvb.vn/product/ao-test"
    assert calls == ["fnos.vn", "rvb.vn"]


def test_brand_search_rejects_different_labeled_brand_even_if_title_mentions_requested_brand():
    template = get_demo_products()[0]
    branded = template.model_copy(
        update={"id": "local_brand:official", "title": "Ripple Jacket", "brand": "Devotus", "category": "outerwear"}
    )
    oem = branded.model_copy(update={"id": "tiki:oem", "title": "Áo khoác Devotus", "brand": "OEM"})
    intent = ParsedIntent(raw_query="local brand Devotus", brand="Devotus", keywords_vi=["local brand", "Devotus"])
    assert [p.id for p in RankingEngine().rank([oem, branded], intent)] == [branded.id]


def test_brand_search_ignores_complementary_item_when_classifying_product():
    assert classify_fashion_title("THẢM THỂ DỤC ADIDAS (TẶNG KÈM TÚI ĐỰNG THẢM)") is None
    assert classify_fashion_title("Áo thun Adidas (tặng kèm túi vải)") == "tops"


@pytest.mark.asyncio
async def test_samba_query_excludes_golf_and_honors_an_explicit_og_variant():
    template = get_demo_products()[0].model_copy(update={"brand": "Adidas", "category": "shoes"})
    og = template.model_copy(update={"id": "og", "title": "Giày Adidas Samba OG"})
    jane = template.model_copy(update={"id": "jane", "title": "Giày Adidas Samba Jane"})
    golf = template.model_copy(update={"id": "golf", "title": "Giày Golf Nam Adidas Samba Spike-Less"})
    gazelle = template.model_copy(update={"id": "gazelle", "title": "Giày Golf Adidas Gazelle Spike-Less"})
    parser = IntentParser(LocalHeuristicProvider())
    ranker = RankingEngine()

    generic, _ = await parser.parse("giày Adidas Samba")
    assert {p.id for p in ranker.rank([golf, jane, og], generic)} == {"jane", "og"}
    exact, _ = await parser.parse("Adidas Samba OG")
    assert [p.id for p in ranker.rank([golf, jane, og], exact)] == ["og"]
    golf_intent, _ = await parser.parse("giày golf Adidas Samba")
    assert [p.id for p in ranker.rank([golf, jane, og, gazelle], golf_intent)] == ["golf"]


@pytest.mark.asyncio
async def test_hi_store_reads_current_vnd_price_and_respects_budget_and_availability(monkeypatch):
    def item(name, path, price, sold_out=False):
        disabled = "disabled" if sold_out else ""
        return f"""
            <div class="item_product_main">
              <form action="/cart/add"><button class="btn-cart" {disabled}>Tùy chọn</button></form>
              <img src="//bizweb.dktcdn.net/giay.jpg" />
              <h3 class="product-name"><a href="{path}">{name}</a></h3>
              <div class="price-box">
                <span class="compare-price">Giá gốc: 3.500.000₫</span>
                <span class="compare-price3">Chỉ còn {price}₫</span>
              </div>
            </div>
        """

    def respond(request):
        assert (request.url.host, request.url.path) == ("historesaigon.vn", "/search")
        assert "samba" in request.url.params["q"].lower()
        cards = [
            item("11 - Giày Adidas Samba OG", "/giay-samba-og", "2.750.000"),
            item("12 - Giày Adidas Samba Trắng", "/samba-trang", "3.100.000"),
            item("13 - Giày Adidas Samba Đen", "/samba-den", "2.400.000", sold_out=True),
            item("14 - Giày Nike Cortez", "/giay-cortez", "2.800.000"),
        ]
        return httpx.Response(
            200, text=f'<section class="search-main"><div class="products-view-grid">{"".join(cards)}</div></section>'
        )

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    connector = HiStoreConnector(enabled=True, timeout_seconds=2)
    intent = ParsedIntent(raw_query="Adidas Samba", category="shoes", brand="Adidas", price_max=3_000_000)
    [offer] = await connector.search(intent)
    assert (offer.title, offer.brand, offer.price, offer.original_price) == (
        "Giày Adidas Samba OG",
        "Adidas",
        2_750_000,
        3_500_000,
    )
    assert offer.url == "https://historesaigon.vn/giay-samba-og"
    assert offer.images == ["https://bizweb.dktcdn.net/giay.jpg"]


@pytest.mark.asyncio
async def test_fnos_falls_back_to_public_storefront_when_api_is_unavailable(monkeypatch):
    def respond(request):
        if request.url.path.startswith("/wp-json/"):
            return httpx.Response(503)
        assert request.url.path == "/shop/"
        return httpx.Response(
            200,
            text="""
            <li class="wc-block-product post-12 instock purchasable">
              <img src="https://fnos.vn/wp-content/uploads/hoodie.jpg" />
              <h3 class="wp-block-post-title"><a href="https://fnos.vn/san-pham/hoodie/">FNOS Hoodie</a></h3>
              <del><bdi>650.000&nbsp;<span class="woocommerce-Price-currencySymbol">&#8363;</span></bdi></del>
              <ins><bdi>450.000&nbsp;<span class="woocommerce-Price-currencySymbol">&#8363;</span></bdi></ins>
            </li>
            <li class="wc-block-product post-13 outofstock purchasable">
              <h3 class="wp-block-post-title"><a href="https://fnos.vn/san-pham/shorts/">FNOS Shorts</a></h3>
              <bdi>250.000&nbsp;<span class="woocommerce-Price-currencySymbol">&#8363;</span></bdi>
            </li>
            """,
        )

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    [product] = await WooCommerceStoreConnector(enabled_live=True).search(ParsedIntent(raw_query="fnos", brand="FNOS"))
    assert (product.id, product.price, product.images) == (
        "local_brand:fnos-12",
        450_000,
        ["https://fnos.vn/wp-content/uploads/hoodie.jpg"],
    )


@pytest.mark.asyncio
async def test_fnos_shopee_search_checks_seller_and_preserves_brand_without_title_prefix(monkeypatch):
    item = {
        "itemId": 123,
        "productName": "Áo thun WASHED BASIC",
        "priceMin": "490000",
        "shopName": "FNOS",
        "productLink": "https://shopee.vn/ao-thun-washed-basic-i.416042653.123",
        "imageUrl": "https://down-vn.img.susercontent.com/file/fixture",
    }

    def respond(request):
        assert request.url.host == "open-api.affiliate.shopee.vn"
        assert "FNOS" in json.loads(request.content)["variables"]["keyword"]
        unrelated = [
            {**item, "itemId": 456, "productLink": "https://shopee.vn/product/111/456"},
            {**item, "itemId": 789, "productLink": "https://shopee.vn.example.test/product/416042653/789"},
            {**item, "itemId": 101, "productLink": "https://shopee.vn/product/416042653/13"},
        ]
        return httpx.Response(200, json={"data": {"productOfferV2": {"nodes": [item, *unrelated]}}})

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    connector = ShopeeAffiliateConnector(app_id="fixture-app", secret="fixture-secret")
    intent = ParsedIntent(raw_query="FNOS", brand="FNOS", include_sources=[ProductSource.SHOPEE])
    cards = RankingEngine().rank(await connector.search(intent), intent)
    assert [(p.brand, p.source, p.price, p.url) for p in cards] == [
        ("FNOS", ProductSource.SHOPEE, 490_000, item["productLink"])
    ]


@pytest.mark.asyncio
async def test_cloud_catalog_keeps_named_brand_search_without_querying_stores_for_generic_requests(
    tmp_path, monkeypatch
):
    class IndexedCloudCatalog(LocalSQLiteCatalogRepo):
        name = "supabase"

    repo = IndexedCloudCatalog(tmp_path / "products.sqlite")
    monkeypatch.setattr(container_module, "build_catalog_repository", lambda _: repo)
    config = Settings(
        _env_file=None,
        app_env="production",
        gemini_api_key="",
        openai_api_key="",
        enable_live_shopify=False,
    )
    calls: list[str] = []

    def respond(request):
        calls.append(request.url.host)
        if request.url.host == "fnos.vn":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 25,
                        "name": "FNOS Hoodie",
                        "prices": {"price": "499000"},
                        "permalink": "https://fnos.vn/san-pham/hoodie/",
                        "is_in_stock": True,
                    }
                ],
            )
        if request.url.host == "rvb.vn":
            return httpx.Response(
                200,
                text='<a class="st" href="/product/ao-rvb"><span class="st__name">Áo RVB T-Shirt</span>'
                '<span class="st__price">450.000 VND</span></a>',
            )
        assert request.url.host == "devotus.vn"
        return httpx.Response(
            200,
            json={
                "products": [
                    {
                        "id": 55,
                        "title": "Devotus Jacket",
                        "handle": "jacket",
                        "variants": [{"price": "499000", "available": True}],
                    }
                ]
            },
        )

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    engine = container_module.build_container(config).search_engine
    generic = ParsedIntent(raw_query="Áo khoác", include_sources=[ProductSource.LOCAL_BRAND])
    assert (await engine.search(generic, all_sources=True)).products == []
    assert calls == []
    stores = {"FNOS": "fnos.vn", "RVB": "rvb.vn", "Devotus": "devotus.vn"}
    for brand in stores:
        intent = generic.model_copy(update={"raw_query": brand, "brand": brand})
        [card] = (await engine.search(intent, all_sources=True)).products
        assert card.brand == brand
    assert calls == list(stores.values())
