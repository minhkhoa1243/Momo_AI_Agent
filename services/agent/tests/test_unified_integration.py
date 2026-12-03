from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.connectors.agentic_extractor import UnsafeURLError, validate_public_http_url
from app.connectors.serper_shopping import SerperShoppingConnector
from app.connectors.shopify_haravan import LocalBrandConfig, ShopifyHaravanConnector
from app.connectors.woocommerce import WooCommerceStoreConfig, WooCommerceStoreConnector
from app.connectors.yody import YodyPublicConnector
from app.container import build_container
from app.jobs.bootstrap_cloud import format_report, run_cloud_checks
from app.jobs.seed_demo import get_demo_products
from app.main import create_app
from app.outfit.adapters.product_search import BPipelineProductSearch
from app.outfit.colors import COLORS
from app.outfit.config import OutfitSettings
from app.outfit.deps import build_container as build_outfit_container
from app.outfit.rules import FORMALITY
from app.outfit.schemas import CandidateQuery, ComposeConstraints, ComposeRequest, GarmentItem
from app.pipeline.orchestrator import AgentOrchestrator
from app.pipeline.price_compare import group_and_compare_prices
from app.pipeline.ranking import RankingEngine
from app.schemas.chat import ChatStreamRequest
from app.schemas.intent import ParsedIntent
from app.schemas.product import MatchType, Product, ProductSource


def _local_settings(tmp_path, **overrides) -> Settings:
    base = dict(
        _env_file=None,
        app_env="local",
        local_sqlite_path=str(tmp_path / "unified.db"),
        gemini_api_key="",
        supabase_url="",
        upstash_redis_rest_url="",
        agent_api_key="",
        enable_affiliate_connectors=False,
    )
    base.update(overrides)
    return Settings(**base)


def _local_outfit_settings(tmp_path, **overrides) -> OutfitSettings:
    base = dict(
        _env_file=None,
        vision_provider="heuristic",
        render_providers="local",
        product_search="b_pipeline",
        storage_provider="local",
        job_store="memory",
        local_data_dir=tmp_path / "outfit_data",
        public_base_url="http://testserver",
        debug_trace=True,
    )
    base.update(overrides)
    return OutfitSettings(**base)


# ---------------------------------------------------------------------------
# 1. Non-Affiliate Default Mode & Live-Verified Connector Parsers
# ---------------------------------------------------------------------------


def test_non_affiliate_default_disables_affiliate_connectors(tmp_path):
    cfg = _local_settings(
        tmp_path,
        shopee_affiliate_app_id="dummy-id",
        shopee_affiliate_secret="dummy-secret",
        lazada_app_key="dummy-key",
        lazada_app_secret="dummy-secret",
        accesstrade_api_token="dummy-token",
        enable_affiliate_connectors=False,
    )
    container = build_container(cfg)
    names = [c.name for c in container.connectors]
    assert "shopee_affiliate" not in names
    assert "lazada_affiliate" not in names
    assert "accesstrade_tiktok" not in names
    assert "indexed_catalog" in names
    assert "serper_shopping" in names


def test_haravan_and_sapo_normalizers_emit_canonical_outfit_attributes():
    connector = ShopifyHaravanConnector()

    # Haravan format (DirtyCoins /collections/all/products.json)
    haravan_brand = LocalBrandConfig(
        "DirtyCoins", "https://dirtycoins.vn", "haravan", "/collections/all/products.json", "unisex", "street"
    )
    haravan_payload = {
        "products": [
            {
                "id": 1078227108,
                "title": "Túi Bowler DCxAB Heat Reactive Grey",
                "handle": "tui-bowler-dcxab-heat-reactive-grey",
                "product_type": "BOWLER BAGS",
                "tags": "New Arrivals,Collab",
                "images": [{"src": "https://cdn.hstatic.net/sample.jpg"}],
                "variants": [{"option1": "Cái", "price": "1850000", "compare_at_price": "0"}],
            }
        ]
    }
    h_items = connector.normalize_json_products(haravan_brand, haravan_payload)
    assert len(h_items) == 1
    assert h_items[0].category == "bags"
    assert h_items[0].price == 1850000
    assert h_items[0].url == "https://dirtycoins.vn/products/tui-bowler-dcxab-heat-reactive-grey"
    assert h_items[0].attributes["color"] == "gray"
    assert h_items[0].attributes["color"] in COLORS
    assert h_items[0].attributes["style"] in FORMALITY

    # Sapo/Bizweb format (NowSaigon /products.json: name, alias, top-level price, string images)
    sapo_brand = LocalBrandConfig("NowSaigon", "https://nowsaigon.com", "sapo", "/products.json", "unisex", "street")
    sapo_payload = {
        "products": [
            {
                "id": 97723364,
                "name": "CHENILLE ICONS TEE - WASHED GREY",
                "alias": "chenille-icons-tee-washed-grey",
                "product_type": "ÁO",
                "price_min": 495000.0,
                "compare_at_price_max": 550000.0,
                "images": ["https://bizweb.dktcdn.net/tee.jpg"],
                "variants": [{"option1": "M", "price": 495000.0}],
            }
        ]
    }
    s_items = connector.normalize_json_products(sapo_brand, sapo_payload)
    assert len(s_items) == 1
    assert s_items[0].title == "CHENILLE ICONS TEE - WASHED GREY"
    assert s_items[0].category == "tops"
    assert s_items[0].price == 495000
    assert s_items[0].original_price == 550000
    assert s_items[0].url == "https://nowsaigon.com/chenille-icons-tee-washed-grey"
    assert s_items[0].images == ["https://bizweb.dktcdn.net/tee.jpg"]
    assert s_items[0].attributes["color"] == "gray"
    assert s_items[0].attributes["style"] == "street"


def test_woocommerce_yody_and_serper_normalizers():
    # WooCommerce Store API (LaForce)
    wc = WooCommerceStoreConnector()
    store = WooCommerceStoreConfig("LaForce", "https://laforce.vn", default_gender="male", default_style="formal")
    wc_items = wc.normalize_products(
        store,
        [
            {
                "id": 101002,
                "name": "Thắt lưng nam da bò LaForce màu đen",
                "permalink": "https://laforce.vn/day-lung-nam/",
                "prices": {
                    "price": "990000",
                    "regular_price": "1200000",
                    "sale_price": "990000",
                    "currency_code": "VND",
                    "currency_minor_unit": 0,
                },
                "images": [{"src": "https://laforce.vn/img.jpg"}],
                "categories": [{"name": "Thắt lưng công sở"}],
            },
            # Zero-price item must be skipped
            {"id": 101003, "name": "Hết hàng", "prices": {"price": "0"}},
        ],
    )
    assert len(wc_items) == 1
    assert wc_items[0].category == "accessories"
    assert wc_items[0].price == 990000
    assert wc_items[0].original_price == 1200000
    assert wc_items[0].attributes["color"] == "black"
    assert wc_items[0].attributes["style"] in FORMALITY

    # Yody Public API
    yody = YodyPublicConnector()
    y_items = yody.normalize_payload(
        {
            "items": [
                {
                    "select_variant": {
                        "id": 535360,
                        "slug": "ao-khoac-gio-nam?color=1",
                        "name": "Áo Khoác Gió Nam Hai Mặt Màu Xanh Navy",
                        "price": 1199200,
                        "compare_at_price": 1499000,
                        "image_url": "https://buggy.yodycdn.com/img.webp",
                    },
                    "product_colors": [{"color": {"name": "Navy"}}],
                }
            ]
        }
    )
    assert len(y_items) == 1
    assert y_items[0].category == "outerwear"
    assert y_items[0].price == 1199200
    assert y_items[0].original_price == 1499000
    assert y_items[0].url == "https://yody.vn/product/ao-khoac-gio-nam"
    assert y_items[0].attributes["color"] == "navy"

    # Serper Google Shopping VN
    serper = SerperShoppingConnector(api_key="test-key")
    assert serper.is_enabled is True
    sp_items = serper.normalize_shopping_results(
        [
            {
                "productId": "sp1",
                "title": "Áo khoác bomber nam đen Coolmate",
                "source": "Shopee.vn",
                "link": "https://shopee.vn/ao-bomber-i.123.456",
                "price": "429.000 ₫",
                "rating": 4.9,
                "ratingCount": 520,
                "imageUrl": "https://img.example/1.jpg",
            },
            {
                "productId": "tk1",
                "title": "Áo khoác bomber nam đen Tiki",
                "source": "Tiki",
                "link": "https://tiki.vn/ao-bomber-p123.html",
                "price": "419.000 ₫",
            },
        ]
    )
    assert len(sp_items) == 2
    assert sp_items[0].source == ProductSource.SHOPEE
    assert sp_items[0].price == 429000
    assert sp_items[1].source == ProductSource.TIKI
    assert sp_items[1].price == 419000


# ---------------------------------------------------------------------------
# 2. SSRF Protection & Bearer Auth Middleware (Review #2 & #3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:8000/health",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://10.0.0.1/internal",
        "http://192.168.1.1/router",
        "file:///etc/passwd",
        "ftp://example.com/file.txt",
    ],
)
async def test_ssrf_guard_blocks_unsafe_urls(bad_url: str):
    with pytest.raises(UnsafeURLError):
        await validate_public_http_url(bad_url)


def test_bearer_auth_and_ssrf_http_endpoints(tmp_path):
    cfg = _local_settings(tmp_path, agent_api_key="momo-cloud-secret-123")
    o_cfg = _local_outfit_settings(tmp_path)
    app = create_app(cfg, o_cfg)

    with TestClient(app) as client:
        # /health MUST stay public for Railway / UptimeRobot
        h = client.get("/health")
        assert h.status_code == 200
        hdata = h.json()
        assert hdata["auth_enabled"] is True
        assert hdata["non_affiliate_mode"] is True
        assert hdata["outfit"]["product_search"] == "b_pipeline"

        # /v1/* without Bearer token -> 401
        assert client.get("/v1/metrics/unit-economics").status_code == 401
        assert client.get("/v1/outfit/config").status_code == 401
        assert client.post("/v1/extract/url", json={"url": "http://127.0.0.1/secret"}).status_code == 401

        # /v1/* with wrong Bearer token -> 401
        bad_hdr = {"Authorization": "Bearer wrong-key"}
        assert client.get("/v1/metrics/unit-economics", headers=bad_hdr).status_code == 401

        # /v1/* with valid Bearer token -> succeeds, and SSRF URL returns 400
        good_hdr = {"Authorization": "Bearer momo-cloud-secret-123"}
        m = client.get("/v1/metrics/unit-economics", headers=good_hdr)
        assert m.status_code == 200
        assert m.json()["monetization_model"] == "non_affiliate_direct_storefront"

        ssrf = client.post(
            "/v1/extract/url", json={"url": "http://169.254.169.254/latest/meta-data/"}, headers=good_hdr
        )
        assert ssrf.status_code == 400
        assert "Blocked unsafe URL" in ssrf.json()["detail"]


# ---------------------------------------------------------------------------
# 3. B ↔ C Integration: BPipelineProductSearch + ComposeService + Coexisting Routes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_b_pipeline_product_search_and_role_c_compose_end_to_end(tmp_path):
    cfg = _local_settings(tmp_path)
    b_container = build_container(cfg)
    await b_container.repo.upsert_products(get_demo_products())

    search = BPipelineProductSearch(
        search_engine=b_container.search_engine,
        ranking_engine=b_container.ranking_engine,
    )
    cands = await search.search(CandidateQuery(category="outerwear", gender="male", price_max=500_000, limit=8))
    assert len(cands) >= 3
    for c in cands:
        assert c.category == "outerwear"
        assert c.price <= 500_000
        assert c.attributes.get("style") in FORMALITY
        if c.attributes.get("color"):
            assert c.attributes["color"] in COLORS

    # Run full Role C ComposeService backed by live B catalog
    o_cfg = _local_outfit_settings(tmp_path, product_search="b_pipeline")
    o_container = build_outfit_container(o_cfg, b_container=b_container)
    comp = await o_container.compose.run(
        ComposeRequest(
            gender="male",
            seed=7,
            items=[
                GarmentItem(id="outerwear_0", category="outerwear", color="olive", style="street", locked=True),
                GarmentItem(id="tops_1", category="tops", color="white", style="casual", locked=False),
                GarmentItem(id="bottoms_2", category="bottoms", color="black", style="casual", locked=False),
            ],
            constraints=ComposeConstraints(budget=1_200_000, occasion="casual"),
            num_combos=3,
        )
    )
    assert len(comp.combos) >= 1
    assert comp.combos[0].within_budget is True
    assert comp.combos[0].flatlay_url is not None


def test_unified_app_exposes_both_b_alternatives_and_c_outfit_routes(tmp_path):
    app = create_app(_local_settings(tmp_path), _local_outfit_settings(tmp_path))
    with TestClient(app) as client:
        # B11 endpoint
        alt = client.post(
            "/v1/outfit/alternatives",
            json={"slot": "bottoms", "target_attributes": {"keyword": "quần"}, "gender": "male", "budget_max": 600000},
        )
        assert alt.status_code == 200
        assert len(alt.json()["candidates"]) >= 1

        # C3 endpoint
        man = client.get("/v1/mannequins/match", params={"gender": "male", "height_cm": 170, "weight_kg": 62})
        assert man.status_code == 200
        assert man.json()["id"] == "male_medium_regular"

        # C6 endpoint backed by b_pipeline
        comp = client.post(
            "/v1/outfit/compose",
            json={
                "gender": "male",
                "seed": 1,
                "items": [
                    {"id": "tops_0", "category": "tops", "color": "white", "locked": False},
                    {"id": "bottoms_1", "category": "bottoms", "color": "black", "locked": False},
                ],
                "constraints": {"budget": 1_200_000, "occasion": "casual"},
            },
        )
        assert comp.status_code == 200, comp.text
        assert len(comp.json()["combos"]) >= 1


# ---------------------------------------------------------------------------
# 4. B10 + C5 Image Cosine Price Compare + SSE Error Event + Cloud Bootstrap
# ---------------------------------------------------------------------------


def test_price_compare_uses_role_c_image_cosine_embedding_boost():
    p1 = Product(
        id="shopee:cm-1",
        source=ProductSource.SHOPEE,
        external_id="cm-1",
        title="Áo Khoác Bomber Coolmate Excool Chống Tia UV",
        brand="Coolmate",
        category="outerwear",
        price=429000,
        shop_name="Coolmate Shopee",
        url="https://shopee.vn/cm-1",
    )
    p2 = Product(
        id="tiki:cm-2",
        source=ProductSource.TIKI,
        external_id="cm-2",
        title="Bomber Nam Coolmate Vải Mỏng Nhẹ Phiên Bản Mới",
        brand="Coolmate",
        category="outerwear",
        price=419000,
        shop_name="Coolmate Tiki",
        url="https://tiki.vn/cm-2",
    )
    intent = ParsedIntent(raw_query="bomber coolmate", category="outerwear", brand="Coolmate", keywords_vi=["bomber"])
    cards = RankingEngine().rank([p1, p2], intent)
    assert len(cards) == 2

    # Without image embeddings, title Jaccard (~0.36) < 0.55 so they do NOT cluster
    grouped_text_only, groups_text_only = group_and_compare_prices(cards)
    assert len(groups_text_only) == 0
    assert len(grouped_text_only) == 2

    # With identical 512-dim Role C image embeddings (cosine = 1.0 >= 0.90), they cluster as exact_product!
    vec = [1.0 if i == 0 else 0.0 for i in range(512)]
    grouped_vis, groups_vis = group_and_compare_prices(cards, image_embeddings={p1.id: vec, p2.id: vec})
    assert len(groups_vis) == 1
    assert groups_vis[0].match_type == MatchType.EXACT_PRODUCT
    assert len(grouped_vis) == 1
    assert "419.000đ" in (grouped_vis[0].price_comparison_summary or "")


@pytest.mark.asyncio
async def test_sse_stream_emits_error_event_on_unexpected_exception(tmp_path):
    container = build_container(_local_settings(tmp_path))

    class _ExplodingParser:
        async def parse(self, **kwargs):
            raise RuntimeError("simulated upstream crash")

    orch = AgentOrchestrator(
        intent_parser=_ExplodingParser(),  # type: ignore[arg-type]
        search_engine=container.search_engine,
        ranking_engine=container.ranking_engine,
        repo=container.repo,
        llm=container.llm,
        observability=container.observability,
    )
    chunks = [chunk async for chunk in orch.stream_chat(ChatStreamRequest(message="áo khoác bomber nam"))]
    raw = "".join(chunks)
    assert "event: error" in raw
    assert "simulated upstream crash" in raw
    assert '"retryable": true' in raw


@pytest.mark.asyncio
async def test_bootstrap_cloud_checks_local_mode(tmp_path):
    results = await run_cloud_checks(
        b_cfg=_local_settings(tmp_path),
        c_cfg=_local_outfit_settings(tmp_path),
        seed=True,
    )
    report = format_report(results)
    assert "| `database` |" in report
    assert "| `supabase_storage` |" in report
    assert "| `cache_and_jobstore` |" in report
    assert "| `non_affiliate_connectors` |" in report


# ---------------------------------------------------------------------------
# 5. Regression Tests (Normalizers, Ranking, CORS, ImageLoader SSRF, Cloud Jobs, Supabase Repo)
# ---------------------------------------------------------------------------


def test_normalizers_no_vietnamese_substring_false_positives():
    from app.connectors.normalizers import infer_category, infer_color

    cases = [
        ("Áo thun nam cao cấp chất liệu cotton", "tops", None),
        ("Áo khoác nam chống nắng Nhật Bản", "outerwear", None),
        ("Quần jeans cắt gấu thời trang", "bottoms", None),
        ("Áo thun nam short sleeve basic", "tops", None),
        ("Áo sơ mi nam thời trang giảm đến 50%", "tops", None),
        ("Áo thun Embroidered Boxy Fit", "tops", None),
        ("Áo thun nam cảm giác mát mẻ", "tops", None),
        ("Quần short kaki nam màu be", "bottoms", "beige"),
        ("Áo khoác bomber nam màu rêu", "outerwear", "olive"),
        ("Túi tote vải canvas trắng kem", "bags", "cream"),
        ("Áo thun nam màu đen", "tops", "black"),
    ]
    for title, exp_cat, exp_col in cases:
        assert infer_category(title) == exp_cat, f"Category mismatch for {title!r}"
        assert infer_color(title) == exp_col, f"Color mismatch for {title!r}"


@pytest.mark.asyncio
async def test_ranking_subtype_boundary_and_b_pipeline_english_titles(tmp_path):
    from app.pipeline.ranking import compute_relevance

    dress = Product(
        id="local_brand:marc-1",
        source=ProductSource.LOCAL_BRAND,
        external_id="marc-1",
        title="Đầm Dạ Hội Đỏ Nữ",
        brand="Marc",
        category="dresses",
        price=500000,
        shop_name="Marc Official",
        url="https://marc.com.vn/1",
        attributes={"gender": "female", "color": "red", "style": "formal"},
    )
    intent = ParsedIntent(
        raw_query="mình muốn mua đầm đi tiệc nữ dưới 1 triệu",
        category="dresses",
        keywords_vi=["đầm đi tiệc nữ"],
        gender="female",
        price_max=1_000_000,
    )
    # "muốn"/"mua" must NOT trigger the "mu" (hat) subtype gate!
    assert compute_relevance(dress, intent) >= 0.55

    # BPipelineProductSearch must return English-titled outerwear, unisex accessories & dresses
    cfg = _local_settings(tmp_path)
    b_container = build_container(cfg)
    await b_container.repo.upsert_products(
        [
            Product(
                id="local_brand:dc-varsity",
                source=ProductSource.LOCAL_BRAND,
                external_id="dc-varsity",
                title="DirtyCoins Varsity Jacket Black",
                brand="DirtyCoins",
                category="outerwear",
                price=650000,
                shop_name="DirtyCoins Official",
                url="https://dirtycoins.vn/1",
                attributes={"gender": "unisex", "color": "black", "style": "street"},
            ),
            Product(
                id="local_brand:hades-hoodie",
                source=ProductSource.LOCAL_BRAND,
                external_id="hades-hoodie",
                title="Hades Zip Hoodie Grey",
                brand="Hades",
                category="outerwear",
                price=550000,
                shop_name="Hades Official",
                url="https://hades.vn/2",
                attributes={"gender": "unisex", "color": "gray", "style": "street"},
            ),
            Product(
                id="local_brand:lf-belt",
                source=ProductSource.LOCAL_BRAND,
                external_id="lf-belt",
                title="Thắt Lưng Da Bò LaForce",
                brand="LaForce",
                category="accessories",
                price=490000,
                shop_name="LaForce Official",
                url="https://laforce.vn/3",
                attributes={"gender": "unisex", "color": "black", "style": "formal"},
            ),
            Product(
                id="local_brand:marc-midi",
                source=ProductSource.LOCAL_BRAND,
                external_id="marc-midi",
                title="Marc Midi Dress Cream",
                brand="Marc",
                category="dresses",
                price=690000,
                shop_name="Marc Official",
                url="https://marc.com.vn/4",
                attributes={"gender": "female", "color": "cream", "style": "casual"},
            ),
        ]
    )
    ps = BPipelineProductSearch(search_engine=b_container.search_engine, ranking_engine=b_container.ranking_engine)
    outerwear = await ps.search(CandidateQuery(category="outerwear", gender="male", price_max=1_000_000, limit=10))
    assert len(outerwear) == 2
    accessories = await ps.search(CandidateQuery(category="accessories", gender="male", price_max=1_000_000, limit=10))
    assert len(accessories) == 1
    dresses = await ps.search(CandidateQuery(category="dresses", gender="female", price_max=1_000_000, limit=10))
    assert len(dresses) == 1


def test_cors_preflight_allowed_even_with_agent_api_key(tmp_path):
    cfg = _local_settings(tmp_path, agent_api_key="momo-secret-cors-test")
    app = create_app(cfg, _local_outfit_settings(tmp_path))
    with TestClient(app) as client:
        pre = client.options(
            "/v1/search",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        assert pre.status_code == 200
        assert pre.headers.get("access-control-allow-origin") == "http://localhost:3000"

        unauth = client.get("/v1/outfit/config", headers={"Origin": "http://localhost:3000"})
        assert unauth.status_code == 401
        assert unauth.headers.get("access-control-allow-origin") == "http://localhost:3000"


@pytest.mark.asyncio
async def test_ssrf_guard_ipv6_mapped_and_image_loader_cloud_hardening():
    from app.outfit.providers.loader import HttpImageLoader, ImageLoadError

    for bad in (
        "http://[::ffff:127.0.0.1]/",
        "http://[::1]/",
        "http://0.0.0.0/",
        "http://100.64.0.1/",
        "http://[fe80::1]/",
    ):
        with pytest.raises(UnsafeURLError):
            await validate_public_http_url(bad)

    assert await validate_public_http_url("https://1.1.1.1/") == "https://1.1.1.1/"

    class _CloudStorageStub:
        name = "supabase"

        def local_path_for_url(self, _url: str) -> str | None:
            return None

    loader = HttpImageLoader(_CloudStorageStub(), timeout_s=3.0)
    for bad_img in (
        "file:///etc/passwd",
        "/etc/hosts",
        "http://127.0.0.1:8000/health",
        "http://169.254.169.254/latest/meta-data/",
    ):
        with pytest.raises(ImageLoadError):
            await loader.load_bytes(bad_img)


def test_cleanup_uploads_recursive_folders_and_pagination():
    from datetime import UTC, datetime, timedelta

    from app.jobs.outfit.cleanup_uploads import cleanup_expired_uploads

    now = datetime.now(UTC)
    old_ts = (now - timedelta(hours=30)).isoformat()
    fresh_ts = (now - timedelta(hours=2)).isoformat()

    tree = {
        "": [
            {"name": "user_a", "id": None, "metadata": None},
            {"name": "user_b", "id": None, "metadata": None},
            {"name": "root_old.jpg", "id": "f0", "created_at": old_ts, "metadata": {"size": 100}},
        ],
        "user_a": [
            {"name": "old_photo.png", "id": "f1", "created_at": old_ts, "metadata": {"size": 100}},
            {"name": "fresh_photo.png", "id": "f2", "created_at": fresh_ts, "metadata": {"size": 100}},
        ],
        "user_b": [
            {"name": "nested", "id": None, "metadata": None},
        ],
        "user_b/nested": [
            {"name": "deep_old.webp", "id": "f3", "created_at": old_ts, "metadata": {"size": 100}},
        ],
    }

    class _FakeBucket:
        def __init__(self) -> None:
            self.removed: list[str] = []

        def list(self, prefix: str, opts: dict) -> list[dict]:
            if opts.get("offset", 0) > 0:
                return []
            return tree.get(prefix, [])

        def remove(self, paths: list[str]) -> None:
            self.removed.extend(paths)

    bucket = _FakeBucket()
    deleted = cleanup_expired_uploads(max_age_hours=24, dry_run=False, storage_bucket=bucket)
    assert deleted == 3
    assert set(bucket.removed) == {"root_old.jpg", "user_a/old_photo.png", "user_b/nested/deep_old.webp"}


@pytest.mark.asyncio
async def test_supabase_repo_parses_pgvector_image_embedding_and_dedupes_upsert():
    from app.providers.database import SupabaseCatalogRepo

    # 1. Verify pgvector string parsing on read
    parsed = SupabaseCatalogRepo._dict_to_product(
        {
            "id": "tiki:123",
            "source": "tiki",
            "external_id": "123",
            "title": "Áo Bomber Nam",
            "category": "outerwear",
            "price": 399000,
            "shop_name": "Tiki",
            "url": "https://tiki.vn/p123.html",
            "images": ["https://salt.tikicdn.com/1.jpg"],
            "image_embedding": "[0.1, 0.25, -0.5]",
            "fetched_at": "2026-11-28T10:00:00Z",
        }
    )
    assert parsed.image_embedding == [0.1, 0.25, -0.5]

    # 2. Verify deduplication + uniform PostgREST key grouping
    calls: list[list[dict]] = []

    class _FakeTable:
        def upsert(self, chunk: list[dict], on_conflict: str):
            assert on_conflict == "source,external_id"
            # PostgREST PGRST102 invariant: every dict in a batch MUST have identical keys
            key_sets = {frozenset(row.keys()) for row in chunk}
            assert len(key_sets) == 1
            calls.append(chunk)
            return self

        def execute(self):
            return None

    class _FakeClient:
        def table(self, name: str):
            assert name == "products"
            return _FakeTable()

    repo = object.__new__(SupabaseCatalogRepo)
    repo._client = _FakeClient()  # type: ignore[attr-defined]

    p1 = Product(
        id="tiki:1",
        source=ProductSource.TIKI,
        external_id="1",
        title="Item 1 old",
        category="tops",
        price=100000,
        shop_name="S",
        url="https://tiki.vn/1",
    )
    p1_dup = p1.model_copy(update={"title": "Item 1 updated", "price": 120000})
    p2_emb = Product(
        id="tiki:2",
        source=ProductSource.TIKI,
        external_id="2",
        title="Item 2 embedded",
        category="tops",
        price=200000,
        shop_name="S",
        url="https://tiki.vn/2",
        text_embedding=[0.1, 0.2],
    )
    written = await repo.upsert_products([p1, p1_dup, p2_emb])
    assert written == 2
    assert len(calls) == 2  # Split into 2 uniform-key batches (without vs with text_embedding)


@pytest.mark.asyncio
async def test_demo_png_images_eval_dir_and_b_pipeline_scenarios(tmp_path):
    from app.jobs.outfit.eval_decompose import _default_eval_dir
    from app.jobs.outfit.scenarios import resolve_scenarios

    # 1. All demo product images must be PNG (never SVG) for Pillow Flatlay/Render/CLIP
    demo = get_demo_products()
    assert all(p.images and ".png" in p.images[0] for p in demo)

    # 2. eval_decompose must resolve repo-root eval/outfits/expected.json
    eval_dir = _default_eval_dir()
    assert (eval_dir / "expected.json").exists()

    # 3. resolve_scenarios must work cleanly with PRODUCT_SEARCH=b_pipeline
    cfg = _local_settings(tmp_path)
    b_container = build_container(cfg)
    await b_container.repo.upsert_products(demo)
    o_container = build_outfit_container(
        _local_outfit_settings(tmp_path, product_search="b_pipeline"), b_container=b_container
    )
    scenarios = await resolve_scenarios(o_container)
    assert len(scenarios) == 3
    by_name = {name: req for name, req, _body in scenarios}
    assert by_name["bomber_nam_170_62"].items[0].product is not None
    assert by_name["cong_so_nu_160_52"].items[0].product is not None
    assert all(len(req.items) >= 3 for req in by_name.values())
