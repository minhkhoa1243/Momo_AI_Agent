from __future__ import annotations

import io
from types import SimpleNamespace
from typing import TypeVar

import pytest
from PIL import Image, ImageDraw
from pydantic import BaseModel

from app.connectors.context_enrichment import (
    check_context_compatibility,
    compute_product_content_hash,
    enrich_product_deterministic,
    enrich_products_with_gemini_batch,
    is_multipack_title,
    select_clean_gallery_url,
)
from app.outfit.compose import ComposeService
from app.outfit.product_cutout import (
    ProductCutoutService,
    _GeminiCutoutAudit,
    cut_out_product,
    inspect_cutout_quality,
)
from app.outfit.providers.embedding import NoBackgroundRemover
from app.outfit.providers.jobstore import MemoryJobStore
from app.outfit.providers.storage import LocalStorage
from app.outfit.schemas import CandidateProduct, ComposeConstraints, ComposeRequest, GarmentItem
from app.outfit.style_inspiration import StyleInspiration
from app.pipeline.intent_parser import IntentParser
from app.pipeline.ranking import RankingEngine
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import GeminiProvider, LLMProvider, LocalHeuristicProvider, TokenUsage
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

T = TypeVar("T", bound=BaseModel)


def _prod(
    pid: str,
    title: str,
    category: str,
    price: int = 299_000,
    brand: str = "Coolmate",
    images: list[str] | None = None,
) -> Product:
    return Product(
        id=f"local_brand:{pid}",
        source=ProductSource.LOCAL_BRAND,
        external_id=pid,
        title=title,
        brand=brand,
        category=category,
        price=price,
        rating=4.8,
        rating_count=120,
        sold_count=450,
        shop_name=f"{brand} Official",
        url=f"https://example.test/products/{pid}",
        images=images or [f"https://example.test/img/{pid}.jpg"],
    )


def test_multipack_and_clean_gallery_selection():
    assert is_multipack_title("Combo 4 Áo Thun Cotton Compact Nam Đủ Màu")
    assert is_multipack_title("Set 3 áo phông basic form rộng")
    assert not is_multipack_title("Áo Thun Cotton Compact Nam Màu Trắng")

    picked = select_clean_gallery_url(
        [
            "https://cdn.shop.vn/combo-sale-banner-cover.jpg",
            "https://cdn.shop.vn/ao-thun-trang-flatlay-front.jpg",
            "https://cdn.shop.vn/bang-size-chart.jpg",
        ],
        title="Combo 4 Áo Thun Cotton Nam",
    )
    assert picked == "https://cdn.shop.vn/ao-thun-trang-flatlay-front.jpg"


@pytest.mark.asyncio
async def test_incremental_upsert_preserves_cutout_and_filters_wearing_context(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "context_scale.db")
    p_oxford = _prod("oxford-1", "Áo Sơ Mi Oxford Dài Tay Công Sở Nam Trắng", "tops", 349_000, "Routine")
    p_shorts = _prod("short-1", "Quần Short Thể Thao Mặc Nhà Nam", "bottoms", 149_000, "Coolmate")
    p_trouser = _prod("trouser-1", "Quần Tây Âu Ống Đứng Nam Đen", "bottoms", 399_000, "Routine")
    p_multipack = _prod("pack-4", "Combo 4 Áo Thun Nam Tiết Kiệm", "tops", 399_000, "Coolmate")

    await repo.upsert_products([p_oxford, p_shorts, p_trouser, p_multipack])
    await repo.update_product_fields(
        p_oxford.id,
        attributes_patch={"cutout_url": "https://cdn.example/cutouts/oxford-1.png", "studio_ready": True},
    )

    # Incremental price update must NOT wipe pre-baked Studio cutout_url
    updated_price = p_oxford.model_copy(update={"price": 319_000})
    await repo.upsert_products([updated_price])
    reloaded = await repo.get_product(p_oxford.id)
    assert reloaded is not None
    assert reloaded.price == 319_000
    assert reloaded.attributes["cutout_url"] == "https://cdn.example/cutouts/oxford-1.png"
    assert reloaded.attributes["content_hash"] == compute_product_content_hash(p_oxford)

    # Faceted DB search for office bottoms + studio_ready excludes shorts & multipacks
    work_bottoms = await repo.search_products(
        query_terms=[],
        category="bottoms",
        occasions=["work"],
        exclude_subcategories=["shorts", "jogger_sweatpants"],
        require_studio_ready=True,
    )
    assert [p.id for p in work_bottoms] == [p_trouser.id]

    studio_tops = await repo.search_products(
        query_terms=[],
        category="tops",
        occasions=["work"],
        require_studio_ready=True,
    )
    assert [p.id for p in studio_tops] == [p_oxford.id]

    # RankingEngine rejects shorts for office/party context while boosting formal trousers
    ranker = RankingEngine()
    office_intent = ParsedIntent(
        raw_query="quần mặc đi làm công sở",
        category="bottoms",
        occasion="office",
        forbid_multipack=True,
    )
    ranked = ranker.rank(
        [enrich_product_deterministic(p_shorts), enrich_product_deterministic(p_trouser)], office_intent
    )
    assert [c.id for c in ranked] == [p_trouser.id]


def test_intent_parser_extracts_weather_and_date_context():
    parser = IntentParser(llm=LocalHeuristicProvider())
    hot = parser.parse_deterministic("Tìm áo sơ mi mặc mùa hè Sài Gòn dưới 500k")
    assert hot.climate == "hot"
    assert hot.category == "tops"
    assert hot.price_max == 500_000

    cold = parser.parse_deterministic("Áo khoác nam đi Đà Lạt trời lạnh dưới 800k")
    assert cold.climate == "cold"
    assert cold.occasion == "cold_weather"

    date_q = parser.parse_deterministic("Đầm nữ mặc đi hẹn hò dưới 700k")
    assert date_q.occasion == "date"

    ok_fleece, _ = check_context_compatibility(
        enrich_product_deterministic(_prod("hoodie-1", "Áo Khoác Phao Mùa Đông Giữ Nhiệt", "outerwear")),
        climate="hot",
    )
    assert ok_fleece is False


def test_white_shirt_cutout_preserves_white_fabric_with_dark_collar_tag():
    # Pure #FFFFFF studio background + off-white cotton t-shirt (#F3F3F0) + dark neck label (#1E1E1E)
    img = Image.new("RGB", (300, 320), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    # T-shirt torso + sleeves in realistic light white cotton
    draw.polygon(
        [
            (95, 55),
            (205, 55),
            (255, 110),
            (230, 145),
            (205, 125),
            (205, 275),
            (95, 275),
            (95, 125),
            (70, 145),
            (45, 110),
        ],
        fill=(242, 242, 239),
    )
    # Small black neck tag inside collar (used to trick old `_foreground_mask` into cropping ONLY the tag!)
    draw.rectangle((140, 62, 160, 74), fill=(25, 25, 25))

    cutout = cut_out_product(img, NoBackgroundRemover())
    assert cutout is not None
    # Must preserve the full shirt width (~210px) and height (~220px), NOT just the 20x12 neck tag!
    assert cutout.width >= 180 and cutout.height >= 190
    # Center of white cotton chest is opaque
    assert cutout.getpixel((cutout.width // 2, cutout.height // 2))[3] >= 245
    q = inspect_cutout_quality(cutout, "tops")
    assert q.is_valid is True and q.is_single_garment is True


def _draw_four_stacked_shirts() -> Image.Image:
    """Replicate the diagonal 4-shirt multi-color fan stack from Style Studio Shuffle."""
    img = Image.new("RGB", (360, 360), (244, 243, 239))
    draw = ImageDraw.Draw(img)
    colors = [(30, 30, 32), (132, 128, 114), (186, 181, 170), (246, 246, 244)]
    offsets = [(155, 35), (115, 75), (75, 115), (35, 155)]
    for (ox, oy), col in zip(offsets, colors, strict=True):
        draw.rectangle((ox, oy, ox + 135, oy + 155), fill=col)
    return img


def _draw_solo_shirt(color: tuple[int, int, int] = (40, 62, 92)) -> Image.Image:
    img = Image.new("RGB", (320, 320), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.polygon(
        [
            (100, 50),
            (220, 50),
            (265, 105),
            (240, 140),
            (215, 120),
            (215, 270),
            (105, 270),
            (105, 120),
            (80, 140),
            (55, 105),
        ],
        fill=color,
    )
    return img


@pytest.mark.asyncio
async def test_cutout_rejects_four_shirt_stack_and_picks_solo_gallery_or_gemini_isolates(tmp_path):
    stack_img = _draw_four_stacked_shirts()
    stack_cut = cut_out_product(stack_img, NoBackgroundRemover())
    assert stack_cut is not None
    stack_q = inspect_cutout_quality(stack_cut, "tops")
    assert stack_q.is_valid is False
    assert stack_q.reason == "asymmetric_multipack_or_pose"

    # Case 1: Gallery has [4-shirt stack cover, clean solo variant] -> automatically picks solo variant & writes to DB!
    solo_img = _draw_solo_shirt()
    images_by_url = {
        "https://shop.example/cover-4-pack.jpg": stack_img,
        "https://shop.example/variant-front-solo.jpg": solo_img,
    }

    class FakeLoader:
        async def load_public(self, url: str) -> Image.Image:
            return images_by_url[url]

    repo = LocalSQLiteCatalogRepo(tmp_path / "cutout_writeback.db")
    prod = _prod("tee-solo", "Áo Thun Basic Nam", "tops", 199_000)
    await repo.upsert_products([prod])

    storage = LocalStorage(tmp_path / "static", "http://localhost:8000")
    svc = ProductCutoutService(FakeLoader(), storage, NoBackgroundRemover(), repo=repo)  # type: ignore[arg-type]
    outcome = await svc.run_smart(
        "https://shop.example/cover-4-pack.jpg",
        candidate_urls=["https://shop.example/variant-front-solo.jpg"],
        slot="tops",
        title=prod.title,
        product_id=prod.id,
    )
    assert outcome.image_url is not None
    assert outcome.quality in {"cv_clean", "cv_clean_gallery"}

    # Case 2: ALL gallery images are 4-shirt stacks -> Gemini AI Studio Vision + Image Isolation extracts 1 shirt!
    class FakeGeminiAuditLLM(LLMProvider):
        name = "gemini"

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            return None, TokenUsage(model="gemini-2.5-flash")

        async def generate_vision_structured(
            self, prompt, images, response_model, system_instruction="", temperature=0.1
        ):
            return (
                _GeminiCutoutAudit(
                    best_index=-1,
                    is_multipack_or_stack=True,
                    primary_garment_description="single white crew-neck cotton t-shirt",
                ),
                TokenUsage(model="gemini-2.5-flash"),
            )

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            return None, TokenUsage(model="gemini-2.5-flash")

        async def embed_text(self, text: str):
            return None

    isolated_buf = io.BytesIO()
    _draw_solo_shirt((45, 85, 120)).save(isolated_buf, format="PNG")
    isolated_png = isolated_buf.getvalue()

    class FakeAioModels:
        async def generate_content(self, **kwargs):
            part = SimpleNamespace(inline_data=SimpleNamespace(data=isolated_png))
            return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])

    svc_gemini = ProductCutoutService(
        FakeLoader(),  # type: ignore[arg-type]
        storage,
        NoBackgroundRemover(),
        llm=FakeGeminiAuditLLM(),
        settings=SimpleNamespace(
            gemini_api_key="ai-studio-key", gemini_image_model="gemini-2.5-flash-image", disable_gemini_api=False
        ),
    )
    svc_gemini._genai_client = SimpleNamespace(aio=SimpleNamespace(models=FakeAioModels()))

    iso_outcome = await svc_gemini.run_smart(
        "https://shop.example/cover-4-pack.jpg",
        slot="tops",
        title="Combo 4 Áo Thun Cotton",
    )
    assert iso_outcome.image_url is not None
    assert iso_outcome.quality == "gemini_isolated_single"


def test_shoe_single_vs_pair_detection_prevents_four_shoe_duplication():
    # 1 single side-profile sneaker -> render_as_pair=True
    one_shoe = Image.new("RGBA", (220, 140), (0, 0, 0, 0))
    ImageDraw.Draw(one_shoe).rounded_rectangle((30, 40, 190, 115), radius=14, fill=(25, 25, 28, 255))
    q_one = inspect_cutout_quality(one_shoe, "shoes")
    assert q_one.is_valid is True
    assert q_one.render_as_pair is True

    # 2 separated shoes in the same product photo -> render_as_pair=False (do NOT mirror into 4 shoes!)
    two_shoes = Image.new("RGBA", (300, 160), (0, 0, 0, 0))
    d = ImageDraw.Draw(two_shoes)
    d.rounded_rectangle((25, 35, 125, 130), radius=12, fill=(25, 25, 28, 255))
    d.rounded_rectangle((175, 35, 275, 130), radius=12, fill=(25, 25, 28, 255))
    q_two = inspect_cutout_quality(two_shoes, "shoes")
    assert q_two.is_valid is True
    assert q_two.render_as_pair is False


@pytest.mark.asyncio
async def test_fast_mode_outfit_shuffle_skips_flatlay_and_enforces_context():
    flatlay_called = False

    class FastFlatlay:
        async def build(self, combo):
            nonlocal flatlay_called
            flatlay_called = True
            return "https://cdn.example/flatlay.png"

    class ContextSearch:
        name = "b_pipeline"

        async def search(self, q):
            assert q.fast_mode is True
            assert q.forbid_multipack is True
            pool = {
                "tops": [
                    CandidateProduct(
                        id="pack4", title="Combo 4 Áo Thun Nam", category="tops", source="local_brand", price=299_000
                    ),
                    CandidateProduct(
                        id="shirt1",
                        title="Áo Sơ Mi Dài Tay Công Sở Trắng",
                        category="tops",
                        source="local_brand",
                        price=299_000,
                        attributes={"color": "white", "style": "smart_casual"},
                    ),
                ],
                "bottoms": [
                    CandidateProduct(
                        id="short1",
                        title="Quần Short Đùi Đi Biển",
                        category="bottoms",
                        source="local_brand",
                        price=149_000,
                        attributes={"color": "beige", "style": "casual"},
                    ),
                    CandidateProduct(
                        id="pant1",
                        title="Quần Tây Âu Ống Đứng Đen",
                        category="bottoms",
                        source="local_brand",
                        price=349_000,
                        attributes={"color": "black", "style": "smart_casual"},
                    ),
                ],
                "shoes": [
                    CandidateProduct(
                        id="flip1",
                        title="Dép Xỏ Ngón Đi Biển",
                        category="shoes",
                        source="local_brand",
                        price=89_000,
                        attributes={"color": "black", "style": "casual"},
                    ),
                    CandidateProduct(
                        id="loaf1",
                        title="Giày Loafer Da Nam Đen",
                        category="shoes",
                        source="local_brand",
                        price=449_000,
                        attributes={"color": "black", "style": "smart_casual"},
                    ),
                ],
            }
            return pool[q.category]

    svc = ComposeService(
        ContextSearch(),
        FastFlatlay(),
        MemoryJobStore(),
        SimpleNamespace(debug_trace=False),
        StyleInspiration(None),
    )
    req = ComposeRequest(
        gender="male",
        style_query="old money đi làm",
        constraints=ComposeConstraints(budget=1_200_000, occasion="work"),
        items=[GarmentItem(id=c, category=c) for c in ("tops", "bottoms", "shoes")],
        include_flatlay=False,
        fast_mode=True,
    )
    res = await svc.run(req)
    assert flatlay_called is False
    assert len(res.combos) >= 1
    chosen_ids = {it.product.id for it in res.combos[0].items if it.product}
    assert chosen_ids == {"shirt1", "pant1", "loaf1"}


@pytest.mark.asyncio
async def test_gemini_provider_auto_heals_invalid_model_404_to_gemini_3_5_flash_lite():
    seen_models: list[str] = []

    class HealingModels:
        def generate_content(self, **kwargs):
            seen_models.append(kwargs["model"])
            if kwargs["model"] == "gemini-2.5-flash":
                raise RuntimeError("404 NOT_FOUND: models/gemini-2.5-flash is no longer available to new users")
            return SimpleNamespace(
                text="Xin chào từ Google AI Studio Gemini 3.5 Flash-Lite!",
                usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=8),
            )

    provider = GeminiProvider.__new__(GeminiProvider)
    provider._client = SimpleNamespace(models=HealingModels())
    provider._model = "gemini-2.5-flash"
    provider._embed_cache = {}
    provider._embed_cache_max = 16

    text, usage = await provider.generate_text("Chào bạn")
    assert text == "Xin chào từ Google AI Studio Gemini 3.5 Flash-Lite!"
    assert provider._model == "gemini-3.5-flash-lite"
    assert usage.model == "gemini-3.5-flash-lite"
    assert seen_models == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]

    # Enrich batch withLocalHeuristic stays fast & deterministic
    tagged = await enrich_products_with_gemini_batch(
        [_prod("linen-1", "Áo Sơ Mi Đũi Đi Biển Thoáng Mát", "tops")],
        LocalHeuristicProvider(),
    )
    assert "hot" in tagged[0].attributes["climate"]
