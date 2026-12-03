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
from app.providers.llm import LocalHeuristicProvider, TokenUsage
from app.schemas.chat import ChatStreamRequest


def _photo() -> str:
    output = io.BytesIO()
    Image.new("RGB", (64, 96), "white").save(output, format="JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode()


class VisionLLM(LocalHeuristicProvider):
    async def generate_vision_structured(self, *, images, prompt, response_model, **kwargs):
        assert images[0].startswith(b"\x89PNG")
        assert "dưới 500k" in json.loads(prompt)["shopper_request"]
        return response_model(
            items=[{"category": "shoes", "keyword": "giày sneaker", "label": "sneaker trắng", "color": "white"}]
        ), TokenUsage()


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
            assert intent.category == "shoes" and intent.raw_query == "giày sneaker" and intent.price_max == 500_000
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
                    {
                        "category": "bottoms",
                        "keyword": "quần jean",
                        "label": "quần jean ống rộng",
                        "color": "blue",
                        "brand": "DEVOTUS",
                        "brand_evidence": "readable_text",
                        "bottom_length": "full_length",
                        "listed_name": "RIPPLE JEAN - BLUE",
                    }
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
