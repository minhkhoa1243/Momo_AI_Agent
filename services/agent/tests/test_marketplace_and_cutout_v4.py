from __future__ import annotations

from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

from app.connectors.agentic_extractor import AgenticWebExtractor
from app.connectors.marketplace_search import (
    MarketplacePublicSearchConnector,
    infer_marketplace_source,
)
from app.outfit.adapters.product_search import BPipelineProductSearch
from app.outfit.compose import ComposeService
from app.outfit.product_cutout import (
    ProductCutoutService,
    cut_out_product,
    inspect_cutout_quality,
    is_current_cutout_url,
    upgrade_product_image_url,
)
from app.outfit.providers.embedding import NoBackgroundRemover
from app.outfit.providers.jobstore import MemoryJobStore
from app.outfit.providers.storage import LocalStorage
from app.outfit.schemas import CandidateProduct, CandidateQuery, ComposeConstraints, ComposeRequest, GarmentItem
from app.outfit.style_inspiration import StyleInspiration
from app.pipeline.intent_parser import IntentParser
from app.pipeline.orchestrator import AgentOrchestrator
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.ranking import RankingEngine
from app.providers.cache import InMemoryTTLCache
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LLMProvider, LocalHeuristicProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.extract import ExtractedProduct
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource, SearchRequest


def test_infer_marketplace_source_supports_shopee_tiktok_and_grounding_redirects():
    assert infer_marketplace_source("https://shopee.vn/Ao-Thun-Nam-i.123.456") == ProductSource.SHOPEE
    assert infer_marketplace_source("https://s.shopee.vn/abc123") == ProductSource.SHOPEE
    assert infer_marketplace_source("https://shop-vn.tiktok.com/view/product/1729384") == ProductSource.TIKTOK_SHOP
    assert infer_marketplace_source("https://www.tiktok.com/shop/pdp/1729384") == ProductSource.TIKTOK_SHOP
    assert infer_marketplace_source("https://vt.tiktok.com/ZSYabc/") == ProductSource.TIKTOK_SHOP
    assert (
        infer_marketplace_source(
            "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQ123",
            grounding_title="shopee.vn",
        )
        == ProductSource.SHOPEE
    )
    assert (
        infer_marketplace_source(
            "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQ999",
            grounding_title="shop-vn.tiktok.com",
        )
        == ProductSource.TIKTOK_SHOP
    )


def test_marketplace_connector_normalizes_serper_google_cse_and_gemini_grounding():
    conn = MarketplacePublicSearchConnector(gemini_api_key="test-key", serper_api_key="serper-key")
    assert conn.is_enabled is True
    assert conn.active_backends == ["serper_web", "gemini_grounding"]

    intent = ParsedIntent(raw_query="áo thun nam trắng", category="tops", gender="male", price_max=400_000)

    # 1. Serper organic rich snippet normalization (Shopee + TikTok Shop)
    serper_shopee = conn._normalize_serper_organic(
        [
            {
                "title": "Áo Thun Nam Cotton Trắng Basic | Shopee Việt Nam",
                "link": "https://shopee.vn/Ao-Thun-Nam-Cotton-i.101.202",
                "snippet": "Áo thun cotton 100% giá chỉ 189.000₫ Shopee Mall",
                "rating": 4.9,
                "ratingCount": 420,
                "imageUrl": "https://cf.shopee.vn/file/abc123",
            }
        ],
        intent=intent,
        target=ProductSource.SHOPEE,
        limit=5,
    )
    assert len(serper_shopee) == 1
    assert serper_shopee[0].source == ProductSource.SHOPEE
    assert serper_shopee[0].price == 189_000
    assert serper_shopee[0].shop_badge == "Shopee Mall"
    assert serper_shopee[0].images == ["https://cf.shopee.vn/file/abc123"]

    # 2. Google CSE pagemap normalization (TikTok Shop)
    cse_tiktok = conn._normalize_google_cse(
        [
            {
                "title": "Áo Thun Boxy Nam Cotton Trắng - TikTok Shop",
                "link": "https://shop-vn.tiktok.com/view/product/172999888",
                "snippet": "Mua ngay trên TikTok Shop",
                "pagemap": {
                    "offer": [{"price": "159000"}],
                    "metatags": [{"og:image": "https://p16-oec-va.ibyteimg.com/tee.jpg"}],
                },
            }
        ],
        intent=intent,
        target=ProductSource.TIKTOK_SHOP,
        limit=5,
    )
    assert len(cse_tiktok) == 1
    assert cse_tiktok[0].source == ProductSource.TIKTOK_SHOP
    assert cse_tiktok[0].price == 159_000
    assert cse_tiktok[0].images == ["https://p16-oec-va.ibyteimg.com/tee.jpg"]

    # 3. Gemini Search Grounding with vertexaisearch redirect chunk
    fake_chunk = SimpleNamespace(
        web=SimpleNamespace(
            uri="https://vertexaisearch.cloud.google.com/grounding-api-redirect/XYZ",
            title="shop-vn.tiktok.com - Áo Thun Nam Trắng",
        )
    )
    fake_resp = SimpleNamespace(
        parsed=None,
        text=(
            '{"products": [{"title": "Áo Thun Nam Cotton Trắng Form Rộng", "price_vnd": 175000, '
            '"shop_name": "Local Tee TikTok Shop", "url": "", "category": "tops", "gender": "male"}]}'
        ),
        candidates=[SimpleNamespace(grounding_metadata=SimpleNamespace(grounding_chunks=[fake_chunk]))],
    )
    grounded = conn._normalize_gemini_response(fake_resp, intent=intent, target=ProductSource.TIKTOK_SHOP, limit=5)
    assert len(grounded) == 1
    assert grounded[0].source == ProductSource.TIKTOK_SHOP
    assert grounded[0].price == 175_000
    assert "vertexaisearch.cloud.google.com" in grounded[0].url


@pytest.mark.asyncio
async def test_parallel_search_promotes_shopee_tiktok_connector_and_skips_in_studio_mode():
    called: list[str] = []

    class FakeCatalog:
        name = "gemini_db"
        source = None
        is_enabled = True
        timeout_seconds = 5.0

        async def search(self, intent, limit=20):
            called.append("gemini_db")
            return []

    class FakeMarketplace(MarketplacePublicSearchConnector):
        async def _search_single_marketplace(self, intent, target, limit):
            called.append(f"{self.name}:{target.value}")
            return [
                Product(
                    id=f"{target.value}:live-1",
                    source=target,
                    external_id="live-1",
                    title="Áo Thun Nam Trắng",
                    category="tops",
                    price=199_000,
                    shop_name=target.value,
                    url=f"https://{'shopee.vn' if target == ProductSource.SHOPEE else 'shop-vn.tiktok.com'}/p1",
                    images=["https://cdn.example/tee.jpg"],
                )
            ]

    mkt = FakeMarketplace(gemini_api_key="test-key")
    engine = ParallelSearchEngine(
        connectors=[FakeCatalog()],
        cache=InMemoryTTLCache(),
        fallback_connectors=[mkt],
    )

    # Explicit Shopee filter promotes shopee_tiktok_search even when all_sources=False!
    res = await engine.search(
        ParsedIntent(raw_query="áo thun", include_sources=[ProductSource.SHOPEE]),
        all_sources=False,
    )
    assert [p.source for p in res.products] == [ProductSource.SHOPEE]
    assert "shopee_tiktok_search:shopee" in called

    # Style Studio fast shuffle (require_studio_ready=True) NEVER invokes marketplace web search
    called.clear()
    studio_res = await mkt.search(
        ParsedIntent(raw_query="áo", category="tops", require_studio_ready=True),
        limit=10,
    )
    assert studio_res == []
    assert called == []


def test_agentic_extractor_preserves_shopee_and_tiktok_sources():
    shopee_p = AgenticWebExtractor.to_canonical_product(
        ExtractedProduct(
            url="https://shopee.vn/Ao-So-Mi-Nam-i.11.22",
            title="Áo Sơ Mi Nam Trắng",
            category="tops",
            price=250_000,
            shop_name="Shopee Official",
        )
    )
    assert shopee_p.source == ProductSource.SHOPEE
    assert shopee_p.id.startswith("shopee:")

    tt_p = AgenticWebExtractor.to_canonical_product(
        ExtractedProduct(
            url="https://shop-vn.tiktok.com/view/product/888999",
            title="Quần Tây Nam Công Sở",
            category="bottoms",
            price=320_000,
            shop_name="TikTok Store",
        )
    )
    assert tt_p.source == ProductSource.TIKTOK_SHOP
    assert tt_p.id.startswith("tiktok_shop:")


def test_cutout_v4_rejects_rectangles_and_human_models_and_strips_promo_badges():
    assert (
        upgrade_product_image_url("https://salt.tikicdn.com/cache/280x280/ts/product/aa/bb/cc.png")
        == "https://salt.tikicdn.com/cache/750x750/ts/product/aa/bb/cc.png"
    )
    assert is_current_cutout_url("https://cdn.example/product-cutouts/v4-none-abc.png") is True
    assert is_current_cutout_url("https://cdn.example/product-cutouts/v3-none-abc.png") is False

    # 1. Woman blouse inside dark-blue studio rectangle flanked by white bars -> MUST reject rectangular_background!
    rect_photo = Image.new("RGB", (320, 320), (255, 255, 255))
    d = ImageDraw.Draw(rect_photo)
    d.rectangle((45, 0, 275, 320), fill=(52, 92, 118))  # dark blue studio wall
    d.rectangle((95, 110, 225, 310), fill=(242, 242, 242))  # blouse torso
    rect_cut = cut_out_product(rect_photo, NoBackgroundRemover(), slot="tops")
    assert rect_cut is not None
    q_rect = inspect_cutout_quality(rect_cut, "tops", title="Áo Sơ Mi Công Sở Trắng")
    assert q_rect.is_valid is False
    assert q_rect.reason == "rectangular_background"

    # 2. White-card shirt WITH 3 red marketing badges on the right (ALIGRO case) -> strips badges cleanly!
    badge_card = Image.new("RGB", (360, 360), (255, 255, 255))
    d2 = ImageDraw.Draw(badge_card)
    d2.polygon(
        [
            (95, 55),
            (185, 55),
            (235, 190),
            (210, 210),
            (185, 130),
            (185, 290),
            (95, 290),
            (95, 130),
            (70, 210),
            (45, 190),
        ],
        fill=(135, 128, 145),
    )
    # 3 red promotional circle badges on the right margin
    for by in (70, 155, 240):
        d2.ellipse((275, by, 330, by + 55), fill=(205, 25, 30))
    shirt_cut = cut_out_product(badge_card, NoBackgroundRemover(), slot="tops")
    assert shirt_cut is not None
    # Width must be ONLY the shirt (~190px), NOT spanning out to 330px badges!
    assert shirt_cut.width < 220
    q_shirt = inspect_cutout_quality(shirt_cut, "tops", title="Áo Sơ Mi Dài Tay Nam Màu Ghi")
    assert q_shirt.is_valid is True and q_shirt.component_count == 1

    # 3. Single sleek side-profile dress loafer (wide aspect ~2.5) -> render_as_pair=True!
    loafer = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
    dl = ImageDraw.Draw(loafer)
    dl.polygon([(20, 25), (95, 45), (155, 20), (265, 65), (285, 95), (20, 95)], fill=(70, 42, 28, 255))
    q_loafer = inspect_cutout_quality(loafer, "shoes", title="Giày Penny Loafer da bò")
    assert q_loafer.is_valid is True
    assert q_loafer.render_as_pair is True

    # 4. Folded tilted dress shirt packshot (Screenshot 1 Anton reproduction) -> MUST reject!
    folded_shirt = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    df = ImageDraw.Draw(folded_shirt)
    # Tilted solid rectangular folded shirt at ~28 degrees
    df.polygon([(40, 85), (145, 30), (210, 155), (105, 210)], fill=(150, 175, 220, 255))
    q_folded = inspect_cutout_quality(folded_shirt, "tops", title="Áo Sơ Mi Nam Anton")
    assert q_folded.is_valid is False
    assert q_folded.reason == "folded_or_packaged_garment"

    # 5. Waist-down model olive trousers with light-blue tucked-in shirt cuffs at top & black shoes at bottom -> MUST reject!
    model_pants = Image.new("RGBA", (180, 320), (0, 0, 0, 0))
    dp = ImageDraw.Draw(model_pants)
    # Protruding light-blue shirt sleeves/cuffs above waistband (y=0..46)
    dp.rectangle((22, 0, 158, 46), fill=(215, 224, 238, 255))
    # Olive trouser waist + legs (y=46..288)
    dp.rectangle((40, 46, 140, 130), fill=(95, 92, 62, 255))
    dp.rectangle((42, 130, 84, 288), fill=(95, 92, 62, 255))
    dp.rectangle((96, 130, 138, 288), fill=(95, 92, 62, 255))
    # Black dress shoes attached at bottom (y=288..320)
    dp.ellipse((36, 288, 86, 319), fill=(20, 20, 24, 255))
    dp.ellipse((94, 288, 144, 319), fill=(20, 20, 24, 255))
    q_model_pants = inspect_cutout_quality(model_pants, "bottoms", title="Quần Âu Nam Ống Suông Xanh Rêu")
    assert q_model_pants.is_valid is False
    assert q_model_pants.reason == "human_model_detected"

    # 6. Clean flat-lay olive trousers (no shirt cuffs, no shoes) -> MUST pass!
    clean_pants = Image.new("RGBA", (180, 300), (0, 0, 0, 0))
    dc = ImageDraw.Draw(clean_pants)
    dc.rectangle((42, 10, 138, 115), fill=(95, 92, 62, 255))
    dc.rectangle((44, 115, 84, 290), fill=(95, 92, 62, 255))
    dc.rectangle((96, 115, 136, 290), fill=(95, 92, 62, 255))
    q_clean_pants = inspect_cutout_quality(clean_pants, "bottoms", title="Quần Kaki Nam Ống Suông")
    assert q_clean_pants.is_valid is True


@pytest.mark.asyncio
async def test_compose_blocks_belts_from_accessories_slot_and_deprioritizes_stiff_office_on_dates():
    class _DateSearch:
        name = "b_pipeline"

        async def search(self, q: CandidateQuery):
            data = {
                "tops": [
                    CandidateProduct(
                        id="stiff-anton",
                        title="Áo Sơ Mi Nam Công Sở Trung Niên Anton",
                        category="tops",
                        gender="male",
                        source="tiki",
                        price=390_000,
                        attributes={"color": "blue", "style": "smart_casual"},
                    ),
                    CandidateProduct(
                        id="linen-clean",
                        title="Áo Sơ Mi Linen Nam Trắng Kem",
                        category="tops",
                        gender="male",
                        source="local_brand",
                        price=450_000,
                        rating=4.9,
                        sold_count=85,
                        attributes={
                            "color": "white",
                            "style": "smart_casual",
                            "cutout_url": "https://cdn.example/product-cutouts/v4-none-linen.png",
                        },
                    ),
                ],
                "bottoms": [
                    CandidateProduct(
                        id="chino-clean",
                        title="Quần Kaki Nam Ống Suông Màu Be",
                        category="bottoms",
                        gender="male",
                        source="local_brand",
                        price=490_000,
                        attributes={
                            "color": "beige",
                            "style": "smart_casual",
                            "cutout_url": "https://cdn.example/product-cutouts/v4-none-chino.png",
                        },
                    ),
                ],
                "accessories": [
                    CandidateProduct(
                        id="belt-bad",
                        title="Thắt Lưng Da Bò Nam Cao Cấp",
                        category="accessories",
                        gender="male",
                        source="tiki",
                        price=290_000,
                        attributes={"color": "black", "style": "smart_casual"},
                    ),
                    CandidateProduct(
                        id="shades-good",
                        title="Kính Râm Gọng Đen Cổ Điển",
                        category="accessories",
                        gender="unisex",
                        source="local_brand",
                        price=320_000,
                        attributes={"color": "black", "style": "smart_casual"},
                    ),
                ],
            }
            return data.get(q.category, [])

    svc = ComposeService(
        _DateSearch(),
        None,
        MemoryJobStore(),
        SimpleNamespace(debug_trace=False),
        StyleInspiration(None),
    )
    req = ComposeRequest(
        gender="male",
        locale="en",
        constraints=ComposeConstraints(occasion="date"),
        items=[GarmentItem(id=c, category=c) for c in ("tops", "bottoms", "accessories")],
        num_combos=3,
        include_flatlay=False,
        fast_mode=True,
    )
    res = await svc.run(req)
    assert res.combos
    top_combo = res.combos[0]
    ids = {it.product.id for it in top_combo.items if it.product}
    assert "belt-bad" not in ids
    assert "shades-good" in ids
    assert "linen-clean" in ids
    # English locale emits natural English reason, not Vietnamese boilerplate
    assert "trung tính" not in top_combo.reason.lower()


@pytest.mark.asyncio
async def test_compose_enforces_gender_coherence_and_fast_archetype_skips_llm():
    llm_called = False

    class FailingLLM(LLMProvider):
        name = "gemini"

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            nonlocal llm_called
            llm_called = True
            raise AssertionError("Curated archetype must resolve in <1ms without calling Gemini LLM!")

        async def generate_vision_structured(self, *args, **kwargs):
            return None, TokenUsage(model="gemini")

        async def generate_text(self, *args, **kwargs):
            return None, TokenUsage(model="gemini")

        async def embed_text(self, text):
            return None

    class MixedGenderSearch:
        name = "b_pipeline"

        async def search(self, q: CandidateQuery):
            data = {
                "tops": [
                    CandidateProduct(
                        id="m-top",
                        title="Áo Sơ Mi Nam Trắng",
                        category="tops",
                        gender="male",
                        source="tiki",
                        price=250_000,
                        attributes={"color": "white", "style": "smart_casual"},
                    ),
                    CandidateProduct(
                        id="f-top",
                        title="Áo Sơ Mi Nữ Trắng Công Sở",
                        category="tops",
                        gender="female",
                        source="tiki",
                        price=250_000,
                        attributes={"color": "white", "style": "smart_casual"},
                    ),
                ],
                "bottoms": [
                    CandidateProduct(
                        id="m-bot",
                        title="Quần Tây Nam Đen",
                        category="bottoms",
                        gender="male",
                        source="tiki",
                        price=350_000,
                        attributes={"color": "black", "style": "smart_casual"},
                    ),
                    CandidateProduct(
                        id="f-bot",
                        title="Quần Tây Nữ Công Sở Đen",
                        category="bottoms",
                        gender="female",
                        source="tiki",
                        price=350_000,
                        attributes={"color": "black", "style": "smart_casual"},
                    ),
                ],
                "shoes": [
                    CandidateProduct(
                        id="m-shoe",
                        title="Giày Loafer Nam Nâu",
                        category="shoes",
                        gender="male",
                        source="local_brand",
                        price=490_000,
                        attributes={"color": "brown", "style": "smart_casual"},
                    ),
                    CandidateProduct(
                        id="f-shoe",
                        title="Giày Loafer Nữ Đen",
                        category="shoes",
                        gender="female",
                        source="local_brand",
                        price=490_000,
                        attributes={"color": "black", "style": "smart_casual"},
                    ),
                ],
            }
            return data[q.category]

    svc = ComposeService(
        MixedGenderSearch(),
        None,
        MemoryJobStore(),
        SimpleNamespace(debug_trace=False),
        StyleInspiration(FailingLLM()),
    )
    req = ComposeRequest(
        gender=None,  # User did NOT click Men/Women yet!
        style_query="work",
        constraints=ComposeConstraints(occasion="work"),
        items=[GarmentItem(id=c, category=c) for c in ("tops", "bottoms", "shoes")],
        num_combos=5,
        include_flatlay=False,
        fast_mode=True,
    )
    res = await svc.run(req)
    assert llm_called is False
    assert len(res.combos) >= 2
    for combo in res.combos:
        genders = {
            item.product.gender for item in combo.items if item.product and item.product.gender in {"male", "female"}
        }
        assert len(genders) <= 1, (
            f"Mixed male & female items in same outfit: {[i.product.id for i in combo.items if i.product]}"
        )


@pytest.mark.asyncio
async def test_b_pipeline_ignores_stale_v3_cutout_and_batch_cutout_marks_unclean_studio_ready_false(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "cutout_v4.db")
    prod = Product(
        id="local_brand:office-room-1",
        source=ProductSource.LOCAL_BRAND,
        external_id="office-room-1",
        title="Quần Dài Kẻ Sọc Nữ",
        category="bottoms",
        price=390_000,
        shop_name="Dottie",
        url="https://dottie.vn/p1",
        images=["https://cdn.dottie.vn/room.jpg"],
        attributes={"cutout_url": "https://cdn.example/product-cutouts/v3-none-stale.png", "gender": "female"},
    )
    await repo.upsert_products([prod])

    # Stale v3 cutout must be stripped by BPipelineProductSearch._from_b_card
    card = RankingEngine().rank([prod], ParsedIntent(raw_query="quần", category="bottoms"))[0]
    adapter = BPipelineProductSearch(search_engine=object(), ranking_engine=RankingEngine())
    cand = adapter._from_b_card(card)
    assert "cutout_url" not in cand.attributes
    assert cand.images == ["https://cdn.dottie.vn/room.jpg"]

    # Busy multicolored lifestyle room photo fails cutout -> batch returns image_url=None and marks studio_ready=False
    room_img = Image.new("RGB", (300, 400), (140, 120, 100))
    dr = ImageDraw.Draw(room_img)
    for x in range(0, 300, 20):
        dr.rectangle((x, 0, x + 10, 400), fill=((x * 7) % 255, (x * 3) % 255, (x * 11) % 255))

    class FakeLoader:
        async def load_public(self, url: str) -> Image.Image:
            return room_img

    svc = ProductCutoutService(
        FakeLoader(), LocalStorage(tmp_path / "st", "http://localhost:8000"), NoBackgroundRemover(), repo=repo
    )  # type: ignore[arg-type]
    outcomes = await svc.run_batch(
        [
            {
                "image_url": "https://cdn.dottie.vn/room.jpg",
                "slot": "bottoms",
                "title": prod.title,
                "product_id": prod.id,
            }
        ],
        fast_only=False,
    )
    assert len(outcomes) == 1
    assert outcomes[0].image_url is None
    assert outcomes[0].quality == "rejected_unclean"


@pytest.mark.asyncio
async def test_orchestrator_search_fast_mode_skips_slow_web_connectors(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "fast_search.db")
    await repo.upsert_products(
        [
            Product(
                id="local_brand:fast-tee-1",
                source=ProductSource.LOCAL_BRAND,
                external_id="fast-tee-1",
                title="Áo Thun Nam Trắng Basic Coolmate",
                brand="Coolmate",
                category="tops",
                price=199_000,
                shop_name="Coolmate",
                url="https://coolmate.me/p1",
                images=["https://cdn.coolmate.me/p1.jpg"],
                attributes={"gender": "male", "color": "white"},
            )
        ]
    )
    fallback_hit = False

    class SlowWebConnector:
        name = "gemini_web_search"
        source = None
        is_enabled = True
        timeout_seconds = 8.0

        async def search(self, intent, limit=10):
            nonlocal fallback_hit
            fallback_hit = True
            return []

    from app.connectors.catalog import IndexedCatalogConnector

    llm = LocalHeuristicProvider()
    engine = ParallelSearchEngine(
        connectors=[IndexedCatalogConnector(repo=repo, llm=llm)],
        cache=InMemoryTTLCache(),
        fallback_connectors=[SlowWebConnector()],  # type: ignore[list-item]
    )
    orch = AgentOrchestrator(
        intent_parser=IntentParser(llm=llm),
        search_engine=engine,
        ranking_engine=RankingEngine(),
        repo=repo,
        llm=llm,
        observability=ObservabilityService(
            SimpleNamespace(langfuse_public_key="", langfuse_secret_key="", langfuse_host=""), repo
        ),  # type: ignore[arg-type]
    )
    resp = await orch.run_search(SearchRequest(query="áo thun", category="tops", fast_mode=True))
    assert fallback_hit is False
    assert len(resp.items) == 1
    assert resp.items[0].id == "local_brand:fast-tee-1"


@pytest.mark.asyncio
async def test_gemini_google_search_omits_json_mime_with_tools_and_supports_pass2_structuring():
    from app.connectors.gemini_web_search import GeminiWebSearchConnector

    seen_configs: list[object] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            cfg = kwargs["config"]
            seen_configs.append(cfg)
            if getattr(cfg, "tools", None):
                # Must NEVER combine tools=[GoogleSearch()] with response_mime_type="application/json" (HTTP 400!)
                assert getattr(cfg, "response_mime_type", None) is None
                assert getattr(cfg, "response_schema", None) is None
                chunk = SimpleNamespace(
                    web=SimpleNamespace(
                        uri="https://vertexaisearch.cloud.google.com/grounding-api-redirect/SP123",
                        title="shopee.vn - Áo Thun Nam Trắng",
                    )
                )
                # Return plain prose so pass-2 structuring triggers
                return SimpleNamespace(
                    text="Tìm thấy Áo Thun Nam Cotton Trắng Coolmate trên Shopee giá 199.000đ.",
                    candidates=[SimpleNamespace(grounding_metadata=SimpleNamespace(grounding_chunks=[chunk]))],
                )
            # Pass-2 call: no tools, strict JSON schema
            assert getattr(cfg, "response_mime_type", None) == "application/json"
            return SimpleNamespace(
                text=(
                    '{"products": [{"title": "Áo Thun Nam Cotton Trắng Coolmate", "price_vnd": 199000, '
                    '"brand": "Coolmate", "shop_name": "Shopee Mall", "url": "", "category": "tops", "gender": "male"}]}'
                ),
                candidates=[],
            )

    fake_client = SimpleNamespace(models=FakeModels())

    # 1. GeminiWebSearchConnector
    gweb = GeminiWebSearchConnector(enabled=True, client=fake_client)
    res_web = await gweb.search(
        ParsedIntent(raw_query="áo thun nam trắng trên shopee", include_sources=[ProductSource.SHOPEE])
    )
    assert len(res_web) == 1
    assert res_web[0].source == ProductSource.SHOPEE
    assert res_web[0].price == 199_000
    assert len(seen_configs) == 2

    # 2. MarketplacePublicSearchConnector
    seen_configs.clear()
    mkt = MarketplacePublicSearchConnector(gemini_client=fake_client, enabled=True)
    res_mkt = await mkt.search(ParsedIntent(raw_query="áo thun nam trắng", include_sources=[ProductSource.SHOPEE]))
    assert len(res_mkt) == 1
    assert res_mkt[0].source == ProductSource.SHOPEE
    assert len(seen_configs) == 2


@pytest.mark.asyncio
async def test_tiki_connector_handles_html_gate_gracefully(monkeypatch):
    import httpx

    from app.connectors.tiki import TikiPublicConnector

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, *args, **kwargs):
            return httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                text="<!DOCTYPE html><html><body>Tiki Challenge</body></html>",
                request=httpx.Request("GET", "https://tiki.vn/api/v2/products"),
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    tiki = TikiPublicConnector(enabled=True)
    items = await tiki.fetch_by_keyword("áo thun nam")
    assert items == []
