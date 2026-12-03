from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.connectors.catalog import IndexedCatalogConnector
from app.connectors.gemini_web_search import verify_or_hydrate_product_image
from app.connectors.normalizers import (
    classify_fashion_title,
    is_suspicious_image_url,
    normalize_product_images,
)
from app.pipeline.agent_runtime import AgentDecision, MomoAgentRuntime, ToolCallRequest
from app.pipeline.intent_parser import IntentParser
from app.pipeline.orchestrator import AgentOrchestrator, is_outfit_request
from app.pipeline.outfit_tools import OutfitToolsService, complementary_slots_for
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.ranking import RankingEngine
from app.providers.cache import InMemoryTTLCache
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LLMProvider, LocalHeuristicProvider, TokenUsage
from app.providers.observability import ObservabilityService
from app.schemas.chat import ChatStreamRequest, PreviousProductContext
from app.schemas.product import Product, ProductSource


def _make_item(
    pid: str,
    title: str,
    category: str,
    price: int,
    *,
    gender: str = "male",
    color: str | None = None,
    brand: str = "LocalBrand",
    source: ProductSource = ProductSource.LOCAL_BRAND,
    images: list[str] | None = None,
) -> Product:
    return Product(
        id=f"{source.value}:{pid}",
        source=source,
        external_id=pid,
        title=title,
        brand=brand,
        category=category,
        attributes={"gender": gender, "color": color, "style": "casual"},
        price=price,
        shop_name=f"{brand} Official",
        shop_badge="Official Local Brand",
        url=f"https://example.test/products/{pid}",
        images=images if images is not None else [f"https://cdn.example.test/{pid}.jpg"],
    )


def test_normalize_product_images_upgrades_tiki_and_demotes_lookbook():
    imgs = [
        "https://cdn.hstatic.net/products/1/look12_abc.webp",
        "https://cdn.hstatic.net/products/1/size_chart.jpg",
        "https://cdn.hstatic.net/products/1/clean_garment_front.jpg",
    ]
    normalized = normalize_product_images(imgs)
    assert normalized[0] == "https://cdn.hstatic.net/products/1/clean_garment_front.jpg"

    tiki = normalize_product_images(["https://salt.tikicdn.com/cache/280x280/ts/product/a/b/c.jpg"])
    assert tiki == ["https://salt.tikicdn.com/cache/750x750/ts/product/a/b/c.jpg"]

    assert is_suspicious_image_url("https://placehold.co/600x800/000/fff.png")
    assert is_suspicious_image_url("https://shop.vn/assets/logo.svg")
    assert is_suspicious_image_url("https://shop.vn/favicon.ico")
    assert not is_suspicious_image_url("https://cdn.hstatic.net/products/1/shirt.jpg")


@pytest.mark.asyncio
async def test_verify_or_hydrate_product_image_strips_404_and_uses_og_image(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/broken.jpg":
            return httpx.Response(404, text="not found")
        if request.url.path == "/products/real-shirt":
            html = (
                '<html><head><meta property="og:image" '
                'content="https://cdn.store.vn/products/real-shirt.jpg"/></head></html>'
            )
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})
        return httpx.Response(404)

    orig_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: orig_client(transport=httpx.MockTransport(handler), **kwargs),
    )

    prod = _make_item(
        "gweb-1",
        "Áo sơ mi trắng nam",
        "tops",
        320_000,
        images=["https://store.vn/broken.jpg"],
    ).model_copy(update={"url": "https://store.vn/products/real-shirt"})

    verified = await verify_or_hydrate_product_image(prod)
    assert verified.images == ["https://cdn.store.vn/products/real-shirt.jpg"]


def test_chat_search_filters_noise_colors_shorts_intimate_and_kids():
    parser = IntentParser(LocalHeuristicProvider())
    ranking = RankingEngine()

    # 1. English filler words ("to match your saved style") & both jeans + trousers
    intent_jt = parser.parse_deterministic("Jeans & trousers for men under 2M, to match your saved style", "en")
    assert intent_jt.category == "bottoms"
    assert intent_jt.gender == "male"
    assert "saved" not in intent_jt.keywords_vi
    assert "match" not in intent_jt.keywords_vi

    catalog = [
        _make_item("j-black", "UNDER FORM JEAN PANTS - BLACK", "bottoms", 1_050_000, gender="unisex", color="black"),
        _make_item("t-black", "Quần Tây Nam Đen Dáng Slim Routine", "bottoms", 590_000, gender="male", color="black"),
        _make_item("j-short", "WORN SHORT JEANS", "bottoms", 800_000, gender="unisex", color="blue"),
        _make_item("j-grey", "FLARE CODE JEANS - LIGHT GREY", "bottoms", 700_000, gender="unisex", color="gray"),
        _make_item("boxer", "SWE SGNT BOXER", "bottoms", 160_000, gender="unisex", color="black"),
    ]
    ranked_jt = ranking.rank(catalog, intent_jt)
    ids_jt = [c.id for c in ranked_jt]
    assert "local_brand:j-black" in ids_jt
    assert "local_brand:t-black" in ids_jt
    assert "local_brand:j-short" not in ids_jt
    assert "local_brand:boxer" not in ids_jt

    # 2. Strict color match: "Men's straight black jeans" excludes grey and shorts
    intent_bj = parser.parse_deterministic("Men's straight black jeans", "en")
    ranked_bj = ranking.rank(catalog, intent_bj)
    assert [c.id for c in ranked_bj] == ["local_brand:j-black"]

    # 3. Casual Vietnamese rotate query ("áo đi chơi hàng ngày") no longer returns 0
    intent_casual = parser.parse_deterministic("áo đi chơi hàng ngày", "vi")
    tops = [_make_item("tee-1", "Áo Thun Nam Cotton Basic Trắng", "tops", 249_000, gender="male", color="white")]
    assert len(ranking.rank(tops, intent_casual)) == 1

    # 4. Kids' footwear & shoe boxes excluded from adult shoe search
    intent_shoes = parser.parse_deterministic("giày sneaker nam trắng", "vi")
    shoes = [
        _make_item("shoe-ok", "Giày Sneaker Nam Trắng Basic", "shoes", 550_000, gender="male", color="white"),
        _make_item("shoe-kid", "Giày Thể Thao Trẻ Em Bé Trai Trắng", "shoes", 290_000, gender="male", color="white"),
        _make_item(
            "shoe-box", "COMBO 2 HỘP ĐỰNG GIÀY SNEAKER NHỰA CỨNG", "shoes", 215_000, gender="male", color="white"
        ),
    ]
    assert classify_fashion_title(shoes[2].title) is None
    assert [c.id for c in ranking.rank(shoes, intent_shoes)] == ["local_brand:shoe-ok"]


def test_is_outfit_request_detection_and_complementary_slots():
    assert is_outfit_request("style this and make an outfit")
    assert is_outfit_request("làm cho tôi 1 outfit đi")
    assert is_outfit_request("phối đồ với món này đi")
    assert is_outfit_request("phối áo này với quần gì")
    assert is_outfit_request("outfit?", has_previous_products=True)
    assert not is_outfit_request("tìm áo thun trắng dưới 300k")
    assert complementary_slots_for("bottoms") == ["tops", "shoes"]
    assert complementary_slots_for("dresses") == ["shoes", "bags"]


@pytest.mark.asyncio
async def test_orchestrator_styles_around_previous_product_without_llm(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "outfit_chat.db")
    anchor = _make_item("jeans-1", "UNDER FORM JEAN PANTS - BLACK", "bottoms", 1_050_000, gender="male", color="black")
    male_top = _make_item("top-m", "Áo Thun Nam Cotton Basic Trắng", "tops", 249_000, gender="male", color="white")
    female_top = _make_item("top-f", "Áo Kiểu Nữ Croptop Hồng", "tops", 220_000, gender="female", color="pink")
    male_shoe = _make_item(
        "shoe-m", "Giày Sneaker Nam Trắng Minimalist", "shoes", 590_000, gender="male", color="white"
    )
    kid_shoe = _make_item("shoe-k", "Dép Evaphun Trẻ Em Biti's", "shoes", 220_000, gender="male", color="white")
    await repo.upsert_products([anchor, male_top, female_top, male_shoe, kid_shoe])

    llm = LocalHeuristicProvider()
    parser = IntentParser(llm=llm)
    search = ParallelSearchEngine(
        connectors=[IndexedCatalogConnector(repo=repo, llm=llm)],
        cache=InMemoryTTLCache(),
    )
    ranking = RankingEngine()
    outfit_tools = OutfitToolsService(search_engine=search, ranking_engine=ranking)
    orch = AgentOrchestrator(
        intent_parser=parser,
        search_engine=search,
        ranking_engine=ranking,
        repo=repo,
        llm=llm,
        observability=ObservabilityService(Settings(local_sqlite_path=str(tmp_path / "outfit_chat.db")), repo),
        outfit_tools=outfit_tools,
    )

    req = ChatStreamRequest(
        message="style this and make an outfit",
        locale="en",
        previous_products=[
            PreviousProductContext(
                id=anchor.id,
                source=anchor.source.value,
                title=anchor.title,
                brand=anchor.brand,
                category=anchor.category,
                price=anchor.price,
                shop_name=anchor.shop_name,
                url=anchor.url,
                images=anchor.images,
                attributes=anchor.attributes,
            )
        ],
    )
    events: dict[str, dict] = {}
    reply_text = ""
    async for raw in orch.stream_chat(req):
        lines = [line for line in raw.strip().splitlines() if line]
        ev_name = lines[0].split("event: ", 1)[1]
        payload = json.loads(lines[1].split("data: ", 1)[1])
        if ev_name == "token":
            reply_text += payload["text"]
        else:
            events[ev_name] = payload

    assert "clarify" not in events
    assert "products" in events
    item_ids = [it["id"] for it in events["products"]["items"]]
    assert anchor.id in item_ids
    assert male_top.id in item_ids
    assert male_shoe.id in item_ids
    assert female_top.id not in item_ids
    assert kid_shoe.id not in item_ids
    assert anchor.title in reply_text


@pytest.mark.asyncio
async def test_agent_runtime_compose_outfit_preserves_complementary_cards(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "runtime_outfit.db")
    anchor = _make_item(
        "jeans-1", "Quần Jeans Nam Aristino Đen", "bottoms", 945_000, gender="male", color="black", brand="Aristino"
    )
    male_top = _make_item(
        "top-m", "Áo Sơ Mi Nam Trắng Basic", "tops", 350_000, gender="male", color="white", brand="Coolmate"
    )
    male_shoe = _make_item(
        "shoe-m", "Giày Sneaker Nam Trắng", "shoes", 550_000, gender="male", color="white", brand="Biti's"
    )
    await repo.upsert_products([anchor, male_top, male_shoe])

    class ScriptedStylingLLM(LLMProvider):
        name = "scripted-test"

        def __init__(self) -> None:
            self.step = 0

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            self.step += 1
            if response_model is AgentDecision and self.step == 1:
                assert anchor.id in prompt  # Previous product context MUST be visible to the LLM!
                return (
                    AgentDecision(
                        action="call_tools",
                        tool_calls=[
                            ToolCallRequest(tool="compose_outfit", anchor_product_id=anchor.id, occasion="casual")
                        ],
                        detected_locale="en",
                    ),
                    TokenUsage(model="scripted-test"),
                )
            return (
                AgentDecision(
                    action="finish",
                    reply="Here is a clean monochrome outfit around your Aristino black jeans.",
                    selected_product_ids=[anchor.id, male_top.id, male_shoe.id],
                    detected_locale="en",
                ),
                TokenUsage(model="scripted-test"),
            )

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            return None, TokenUsage(model="scripted-test")

        async def embed_text(self, text: str) -> list[float] | None:
            return None

    llm = ScriptedStylingLLM()
    search = ParallelSearchEngine(
        connectors=[IndexedCatalogConnector(repo=repo, llm=LocalHeuristicProvider())],
        cache=InMemoryTTLCache(),
    )
    ranking = RankingEngine()
    outfit_tools = OutfitToolsService(search_engine=search, ranking_engine=ranking)
    runtime = MomoAgentRuntime(
        llm=llm,
        repo=repo,
        ranking_engine=ranking,
        observability=ObservabilityService(Settings(local_sqlite_path=str(tmp_path / "runtime_outfit.db")), repo),
        outfit_tools=outfit_tools,
        enabled=True,
        search_engine=search,
    )

    req = ChatStreamRequest(
        message="style this Aristino jeans into an outfit",
        locale="en",
        previous_products=[
            PreviousProductContext(
                id=anchor.id,
                source=anchor.source.value,
                title=anchor.title,
                brand=anchor.brand,
                category=anchor.category,
                price=anchor.price,
                shop_name=anchor.shop_name,
                url=anchor.url,
                images=anchor.images,
                attributes=anchor.attributes,
            )
        ],
    )
    products_event = None
    async for raw in runtime.run_stream(req, trace_id="tr-outfit-1"):
        if raw.startswith("event: products"):
            products_event = json.loads(raw.split("data: ", 1)[1])

    assert products_event is not None
    returned_ids = [it["id"] for it in products_event["items"]]
    # Complementary Coolmate shirt and Biti's shoes MUST NOT be dropped by Aristino/jeans single-item gates!
    assert returned_ids == [anchor.id, male_top.id, male_shoe.id]
