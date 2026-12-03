import base64
import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image

from app.jobs.seed_demo import get_demo_products
from app.pipeline.intent_parser import IntentParser
from app.pipeline.orchestrator import AgentOrchestrator
from app.pipeline.parallel_search import ParallelSearchResult
from app.pipeline.ranking import RankingEngine
from app.providers.llm import GeminiProvider, LocalHeuristicProvider, TokenUsage
from app.schemas.chat import ChatStreamRequest


def _photo() -> str:
    output = io.BytesIO()
    Image.new("RGB", (64, 96), "white").save(output, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode()


class VisionLLM(LocalHeuristicProvider):
    async def generate_vision_structured(self, *, images, prompt, response_model, **kwargs):
        assert images[0].startswith(b"\xff\xd8\xff")
        assert "dưới 500k" in json.loads(prompt)["shopper_request"]
        return response_model(items=[_vision_item()]), TokenUsage()


def _service(search, llm=None) -> AgentOrchestrator:
    llm = llm or VisionLLM()
    return AgentOrchestrator(
        IntentParser(llm),
        search,
        RankingEngine(),
        SimpleNamespace(name="sqlite"),
        llm,
        SimpleNamespace(new_trace_id=lambda: "test-photo"),
    )


def _event(chunk: str):
    event, data = chunk.strip().splitlines()
    return event.removeprefix("event: "), json.loads(data.removeprefix("data: "))


@pytest.mark.asyncio
async def test_chat_photo_selects_real_products_and_keeps_explicit_budget():
    template = get_demo_products()[0]

    def product(pid, title, price):
        return template.model_copy(
            update={
                "id": pid,
                "title": title,
                "category": "shoes",
                "price": price,
                "images": ["https://example.test/item.jpg"],
            }
        )

    class Search:
        async def search(self, intent, **kwargs):
            assert intent.category == "shoes" and intent.raw_query == "giày sneaker trắng"
            assert intent.price_max == 500_000
            return ParallelSearchResult(
                products=[
                    product("valid", "Giày sneaker trắng", 490_000),
                    product("over-budget", "Giày sneaker trắng", 510_000),
                    product("wipes", "Khăn giấy vệ sinh giày sneaker", 20_000),
                ],
                failed_sources=[],
                cache_hit=False,
            )

    req = ChatStreamRequest(message="Món trong ảnh dưới 500k", image_data=_photo())
    events = dict([_event(chunk) async for chunk in _service(Search()).stream_chat(req)])
    assert [p["id"] for p in events["products"]["items"]] == ["valid"]
    assert "sneaker trắng" in events["token"]["text"]
    assert events["done"]["total_found"] == 1


@pytest.mark.asyncio
async def test_chat_photo_rejects_invalid_bytes_before_search():
    req = ChatStreamRequest(message="Tìm theo ảnh", image_data="data:image/jpeg;base64,AAAA")
    events = dict([_event(chunk) async for chunk in _service(None).stream_chat(req)])
    assert events["error"]["code"] == "IMAGE_INVALID"


@pytest.mark.asyncio
@pytest.mark.parametrize("has_brand_match", [True, False])
async def test_chat_photo_searches_readable_devotus_brand_before_alternatives(has_brand_match):
    template = get_demo_products()[0]
    matched = template.model_copy(
        update={
            "id": "devotus",
            "title": "RIPPLE JEAN - BLUE",
            "category": "bottoms",
            "attributes": {},
            "brand": "Devotus",
            "price": 400_000,
            "images": ["https://example.test/brand.jpg"],
        }
    )
    other = matched.model_copy(update={"id": "other", "title": "Quần dài jean Hades", "brand": "Hades"})
    shorts = matched.model_copy(update={"id": "shorts", "title": "BASIC SHORT JEANS"})
    other_devotus = matched.model_copy(
        update={
            "id": "jeans",
            "title": "Baggy washed jeans Devotus",
            "url": "https://example.test/products/baggy-jeans",
        }
    )
    calls = []

    class BrandedVision(VisionLLM):
        async def generate_vision_structured(self, *, response_model, **kwargs):
            return response_model(
                items=[
                    _vision_item(
                        "jeans",
                        vietnameseType="quần jean",
                        label="quần jean ống rộng",
                        primaryColor="xanh dương",
                        visibleBrand="DEVOTUS",
                        brandEvidence="readable_text",
                        garmentLength="full_length",
                        listedName="RIPPLE JEAN - BLUE",
                    )
                ]
            ), TokenUsage()

    class Search:
        async def search(self, intent, **kwargs):
            calls.append(intent.brand)
            assert intent.price_max == 500_000
            products = [other, other_devotus, shorts, matched] if has_brand_match else [other, shorts]
            return ParallelSearchResult(products=products, failed_sources=[], cache_hit=False)

    req = ChatStreamRequest(message="Tìm món trong ảnh dưới 500k", image_data=_photo())
    events = dict([_event(chunk) async for chunk in _service(Search(), BrandedVision()).stream_chat(req)])
    assert calls[0] == "Devotus"
    assert [p["id"] for p in events["products"]["items"]] == (["devotus", "jeans"] if has_brand_match else ["other"])
    if not has_brand_match:
        assert calls[-1] is None and "Chưa tìm được món đúng hãng Devotus" in events["token"]["text"]


def _vision_item(garment="shoes", **details):
    return {
        "garmentCategory": garment,
        "vietnameseType": "giày sneaker",
        "collarOrNeckline": "unknown",
        "sleeveLength": "not_applicable",
        "garmentLength": None,
        "pattern": None,
        "primaryColor": "trắng",
        "fit": "unknown",
        "gender": "unisex",
        "visibleBrand": None,
        "queries": ["", "", ""],
        "label": "sneaker trắng",
        **details,
    }


def _catalog(*items):
    products = []
    for index, (title, category) in enumerate(items):
        products.append(
            get_demo_products()[0].model_copy(
                update={
                    "id": f"photo-{index}",
                    "category": category,
                    "title": title,
                    "brand": None,
                    "attributes": {},
                    "url": f"https://shopee.vn/item-i.1.{index}",
                    "images": [f"https://example.test/item-{index}.jpg"],
                }
            )
        )
    return products


class StubVision(LocalHeuristicProvider):
    def __init__(self, item):
        self.item = item

    async def generate_vision_structured(self, *, response_model, **kwargs):
        if self.item is None:
            return None, TokenUsage()
        return response_model(items=[self.item] if self.item else []), TokenUsage()


class CatalogStub:
    def __init__(self, products, *, live_only=False, fail_first=False):
        self.products = products
        self.live_only = live_only
        self.fail_first = fail_first
        self.calls = []

    async def search(self, intent, *, all_sources, **kwargs):
        self.calls.append((intent.raw_query, all_sources))
        if self.fail_first and len(self.calls) == 1:
            raise RuntimeError("temporary provider failure")
        products = self.products if all_sources or not self.live_only else self.products[1:]
        return ParallelSearchResult(products=products, failed_sources=[], cache_hit=False)


async def _events_for(search, item, message="Tìm món này"):
    req = ChatStreamRequest(message=message, image_data=_photo())
    return dict([_event(chunk) async for chunk in _service(search, StubVision(item)).stream_chat(req)])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("garment", "term", "collar", "sleeve", "expected_id"),
    [
        ("t-shirt", "áo thun", "crew_neck", "short_sleeve", "photo-0"),
        ("polo", "áo polo", "polo_collar", "short_sleeve", "photo-1"),
        ("t-shirt", "áo thun", "crew_neck", "long_sleeve", "photo-2"),
    ],
)
async def test_photo_subtype_sleeve_color_and_pattern_are_not_relaxed(garment, term, collar, sleeve, expected_id):
    search = CatalogStub(
        _catalog(
            ("Áo thun trơn đen cổ tròn tay ngắn nam", "tops"),
            ("Áo polo trơn đen tay ngắn nam", "tops"),
            ("Áo thun trơn đen tay dài cổ tròn nam", "tops"),
            ("Áo thun đen cổ tròn tay ngắn in hình nam", "tops"),
            ("Áo thun trơn trắng cổ tròn tay ngắn nam", "tops"),
            ("Áo thun trơn đen cổ tim tay ngắn nam", "tops"),
            ("Áo sơ mi đen tay dài nam", "tops"),
        )
    )
    item = _vision_item(
        garment,
        vietnameseType=term,
        primaryColor="đen",
        pattern="plain_solid",
        collarOrNeckline=collar,
        sleeveLength=sleeve,
        gender="nam",
        queries=["áo cho thú cưng", "a long sleeve shirt", "polo"],
    )
    events = await _events_for(search, item)
    assert [result["id"] for result in events["products"]["items"]] == [expected_id]
    assert search.calls == [
        (f"{term} trơn đen {'tay ngắn' if sleeve == 'short_sleeve' else 'tay dài'} nam", False),
        (f"{term} đen {'tay ngắn' if sleeve == 'short_sleeve' else 'tay dài'}", False),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("garment", "details", "valid", "wrong"),
    [
        (
            "trousers",
            {"fit": "wide_leg", "garmentLength": "full_length"},
            ("Quần dài ống rộng đen", "bottoms"),
            ("Quần jean skinny đen", "bottoms"),
        ),
        (
            "cardigan",
            {"sleeveLength": "long_sleeve", "pattern": "textured"},
            ("Áo cardigan đen tay dài", "outerwear"),
            ("Áo hoodie đen tay dài", "outerwear"),
        ),
        (
            "skirt",
            {"garmentLength": "midi", "pattern": "plaid"},
            ("Chân váy midi caro đen", "bottoms"),
            ("Chân váy maxi trơn đen", "bottoms"),
        ),
        (
            "jacket",
            {"sleeveLength": "long_sleeve", "pattern": "plain_solid"},
            ("Áo khoác gió đen tay dài", "outerwear"),
            ("Áo khoác cardigan đen", "outerwear"),
        ),
        (
            "shorts",
            {"garmentLength": "short", "fit": "regular", "pattern": "plain_solid", "gender": "nam"},
            ("Quần short thể thao đen", "bottoms"),
            ("Quần dài thể thao đen", "bottoms"),
        ),
    ],
)
async def test_photo_live_fallback_only_counts_valid_matches(garment, details, valid, wrong):
    search = CatalogStub(_catalog(valid, wrong), live_only=True)
    events = await _events_for(search, _vision_item(garment, primaryColor="đen", **details))
    assert [card["id"] for card in events["products"]["items"]] == ["photo-0"]
    assert [live for _, live in search.calls] == [False, False, True]
    assert search.calls[-1][0].endswith("đen")


@pytest.mark.asyncio
async def test_photo_medium_fills_and_reranks_from_visual_evidence():
    products = _catalog(
        ("Áo thun basic đen", "tops"),
        ("Áo thun đen cổ tròn trơn tay ngắn", "tops"),
        ("Áo thun đen cổ tròn tay ngắn", "tops"),
        ("Áo thun tay ngắn basic đen", "tops"),
    )

    class ExpandingSearch(CatalogStub):
        async def search(self, intent, *, all_sources, **kwargs):
            self.calls.append((intent.raw_query, all_sources))
            return ParallelSearchResult(
                products=products[:1] if len(self.calls) == 1 else products,
                failed_sources=[],
                cache_hit=False,
            )

    search = ExpandingSearch(products)
    item = _vision_item(
        "t-shirt",
        vietnameseType="áo thun",
        collarOrNeckline="crew_neck",
        sleeveLength="short_sleeve",
        primaryColor="đen",
        pattern="plain_solid",
    )
    events = await _events_for(search, item)
    ids = [p["id"] for p in events["products"]["items"]]
    assert len(ids) == 4 and ids[0] == "photo-1" and ids[-1] == "photo-0"
    assert [live for _, live in search.calls] == [False, False]


@pytest.mark.asyncio
async def test_photo_keeps_searching_after_upstream_error_and_labels_text_fallback():
    search = CatalogStub(
        _catalog(
            ("Giày sneaker vải trắng đẹp", "shoes"),
            ("Giày sneaker tissue vệ sinh giày", "accessories"),
        ),
        fail_first=True,
    )
    events = await _events_for(search, None, "Tìm cho tôi giày sneaker tương tự")
    assert [card["id"] for card in events["products"]["items"]] == ["photo-0"]
    assert events["telemetry"]["fallback_reason"] == "photo_analysis_unavailable"
    assert "theo mô tả bạn nhập" in events["token"]["text"]
    assert search.calls == [("giày sneaker", False), ("giày sneaker", True)]


@pytest.mark.asyncio
@pytest.mark.parametrize(("analysis", "expected"), [(None, "IMAGE_SEARCH_UNAVAILABLE"), ({}, "chưa nhận ra")])
async def test_photo_no_usable_attributes_has_actionable_message(analysis, expected):
    search = CatalogStub([])
    events = await _events_for(search, analysis)
    assert not search.calls and "products" not in events
    if analysis is None:
        assert events["error"]["code"] == expected
    else:
        assert expected in events["token"]["text"]


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["Tìm cho tôi đôi giày tương tự", "Tìm cho tôi một đôi giày đẹp"])
async def test_unavailable_vision_does_not_guess_from_generic_shoe_request(message):
    search = CatalogStub([])
    events = await _events_for(search, None, message)
    assert not search.calls
    assert events["error"]["code"] == "IMAGE_SEARCH_UNAVAILABLE"
    assert "nhập loại và màu" in events["error"]["message"]


@pytest.mark.asyncio
async def test_gemini_validates_fenced_photo_json_before_visual_search():
    item = _vision_item(
        "t-shirt",
        vietnameseType="áo thun",
        label="áo thun đen tay ngắn",
        primaryColor="đen",
        pattern="plain_solid",
        collarOrNeckline="crew_neck",
        sleeveLength="short_sleeve",
    )

    def generate_content(*, contents, config, **kwargs):
        assert contents[0].inline_data.mime_type == "image/jpeg"
        assert config.response_mime_type == "application/json"
        return SimpleNamespace(text="Here is the analysis:\n```json\n" + json.dumps({"items": [item]}) + "\n```")

    gemini = GeminiProvider()
    gemini._client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    search = CatalogStub(
        _catalog(
            ("Áo thun trơn đen tay ngắn", "tops"),
            ("Áo polo đen tay ngắn", "tops"),
        )
    )
    req = ChatStreamRequest(message="Tìm món này", image_data=_photo())
    events = dict([_event(chunk) async for chunk in _service(search, gemini).stream_chat(req)])
    assert [card["id"] for card in events["products"]["items"]] == ["photo-0"]
    assert events["telemetry"]["fallback_reason"] is None


@pytest.mark.parametrize("format", ["JPEG", "PNG", "WEBP"])
def test_photo_decodes_common_formats_and_downsizes(format):
    from app.pipeline.image_search import _prepare_image

    output = io.BytesIO()
    Image.new("RGB", (2048, 1536), "white").save(output, format=format)
    encoded = f"data:image/{format.lower()};base64," + base64.b64encode(output.getvalue()).decode()
    with Image.open(io.BytesIO(_prepare_image(encoded))) as image:
        assert image.size == (1024, 768) and image.format == "JPEG"
