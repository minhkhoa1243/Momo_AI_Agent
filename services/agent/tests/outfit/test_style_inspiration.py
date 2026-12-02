from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image

from app.connectors.normalizers import classify_fashion_title
from app.outfit.compose import ComposeService
from app.outfit.providers.jobstore import MemoryJobStore
from app.outfit.schemas import CandidateProduct, ComposeRequest, GarmentItem, OutfitPhotoReference, OutfitReference
from app.outfit.style_inspiration import StyleInspiration, StylePlan, StyleRecommendation, StyleSlot, style_web_query


@pytest.mark.parametrize(
    "title",
    [
        "Khăn giấy tiện lợi lau sneaker, gói 30 tờ",
        "Khăn ướt đa năng dùng vệ sinh giày sneaker",
        "Sneaker Cleaning Wipes 30 Pack",
        "Giấy ướt sneaker travel",
    ],
)
def test_wipes_never_count_as_shoes(title):
    assert classify_fashion_title(title) is None


@pytest.mark.asyncio
async def test_reference_search_filters_titles_and_extracts_a_look(monkeypatch):
    def respond(request):
        assert request.url.params["search"] == "old money"
        assert request.url.params["search_columns[]"] == "post_title"
        root = f"https://{request.url.host}"
        return httpx.Response(
            200,
            json=[
                {
                    "title": {"rendered": "Old Money Outfit Ideas"},
                    "link": root + "/old-money-outfits/",
                    "content": {"rendered": "<p>Wear a knit polo with tailored trousers and leather loafers.</p>"},
                },
                {"title": {"rendered": "Dating Advice"}, "link": root + "/dating/"},
                {"title": {"rendered": "Old Money Outfit Ideas"}, "link": "https://wrong.example/outfit/"},
            ],
        )

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    assert style_web_query("phong cách old money dưới 1 triệu") == "old money"
    req = ComposeRequest(
        style_query="phong cách old money",
        items=[GarmentItem(id=category, category=category) for category in ("tops", "bottoms", "shoes")],
    )
    recommendation = await StyleInspiration(None).recommend(req)
    plan, refs = recommendation.plan, recommendation.references
    assert plan is not None
    assert {slot.keyword for slot in plan.slots} == {"áo polo dệt kim", "quần tây", "giày loafer"}
    assert len(refs) == 1 and refs[0].url.endswith("/old-money-outfits/")


@pytest.mark.asyncio
async def test_compose_uses_reference_keywords_and_keeps_wipes_and_over_budget_out():
    calls = []

    class Search:
        name = "fixtures"

        async def search(self, q):
            calls.append(q)
            titles = {
                "tops": [
                    ("Áo polo dệt kim cộc tay", 50_000),
                    ("Áo polo dệt kim tay dài màu đen", 70_000),
                    ("Áo polo dệt kim tay dài màu trắng", 120_000),
                ],
                "bottoms": [("Quần tây", 160_000)],
                "shoes": [("Khăn giấy ướt lau sneaker", 25_000), ("Giày loafer da", 200_000)],
            }
            return [
                CandidateProduct(id=f"{q.category}:{i}", title=title, category=q.category, source="tiki", price=price)
                for i, (title, price) in enumerate(titles[q.category])
            ]

    class Inspiration:
        async def recommend(self, req):
            return StyleRecommendation(
                StylePlan(
                    summary="Polo, tailored trousers and loafers.",
                    slots=[
                        StyleSlot(category=cat, keyword=kw, color="white" if cat == "tops" else None)
                        for cat, kw in (("tops", "áo polo dài tay"), ("bottoms", "quần tây"), ("shoes", "giày loafer"))
                    ],
                    source_indexes=[1],
                ),
                [OutfitReference(title="Old Money Outfit Ideas", url="https://example.com/old-money")],
                OutfitPhotoReference(
                    title="Old Money Outfit Ideas",
                    url="https://example.com/old-money",
                    image_url="https://example.com/old-money.jpg",
                    provider="google_images",
                    query="old money outfit",
                ),
            )

    class FlatLay:
        async def build(self, combo):
            return None

    service = ComposeService(Search(), FlatLay(), MemoryJobStore(), SimpleNamespace(debug_trace=False), Inspiration())
    req = ComposeRequest(
        style_query="old money",
        constraints={"budget": 500_000},
        items=[GarmentItem(id=category, category=category) for category in ("tops", "bottoms", "shoes")],
    )
    response = await service.run(req)
    assert response.reference_status == "used" and response.references
    assert response.reference_photo and response.reference_photo.provider == "google_images"
    assert [q.keyword for q in calls] == ["áo polo dài tay", "quần tây", "giày loafer"]
    assert all(q.price_max == 500_000 for q in calls)
    [combo] = response.combos
    assert combo.total_price == 480_000
    assert (
        next(item for item in combo.items if item.slot == "tops").product.title == "Áo polo dệt kim tay dài màu trắng"
    )
    assert next(item for item in combo.items if item.slot == "shoes").product.title == "Giày loafer da"
    too_small = req.model_copy(update={"constraints": req.constraints.model_copy(update={"budget": 450_000})})
    assert (await service.run(too_small)).combos == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("gender", "query", "serper_key", "provider"),
    [
        ("male", "men's work outfit", "test-key", "google_images"),
        ("female", "women's work outfit", "test-key", "google_images"),
        ("female", "women's work outfit", "", "editorial"),
    ],
)
async def test_reference_photo_flows_from_search_through_vision(monkeypatch, gender, query, serper_key, provider):
    photo_url = "https://images.example/outfit.jpg"
    page_url = "https://magazine.example/work-outfit"
    google_calls = []
    loaded = []

    def respond(request):
        if request.url.path == "/images":
            assert request.headers["X-API-KEY"] == serper_key
            google_calls.append(json.loads(request.content)["q"])
            return httpx.Response(
                200,
                json={
                    "images": [
                        {"title": "Blocked result", "imageUrl": "https://images.example/blocked.jpg", "link": page_url},
                        {"title": "Work outfit", "imageUrl": photo_url, "link": page_url},
                    ]
                },
            )
        if request.url.path == "/search":
            return httpx.Response(200, json={})
        assert request.url.params["search"] == "business casual"
        audience = "Women" if gender == "female" else "Men"
        return httpx.Response(
            200,
            json=[
                {
                    "title": {"rendered": f"Business Casual Outfits for {audience}"},
                    "link": f"https://{request.url.host}/business-casual/",
                    "content": {"rendered": f'<img src="{photo_url}" alt="Work outfit" width="640" height="800">'},
                }
            ],
        )

    class Loader:
        async def load_public(self, url):
            loaded.append(url)
            if url.endswith("/blocked.jpg"):
                raise OSError()
            return Image.new("RGB", (640, 800))

    class Vision:
        async def generate_vision_structured(self, *, prompt, images, response_model, **kwargs):
            assert json.loads(prompt)["audience"] == gender
            assert len(images) == 1 and images[0].startswith(b"\x89PNG")
            return response_model(
                image_index=1,
                summary="Sơ mi trắng và quần tây đen.",
                slots=[
                    StyleSlot(category="tops", keyword="áo sơ mi", color="white"),
                    StyleSlot(category="bottoms", keyword="quần tây", color="black"),
                    StyleSlot(category="bags", keyword="túi tote"),
                ],
            ), None

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs)
    )
    req = ComposeRequest(
        gender=gender,
        style_query="work",
        items=[GarmentItem(id=category, category=category) for category in ("tops", "bottoms", "shoes")],
    )
    recommendation = await StyleInspiration(Vision(), serper_key, Loader()).recommend(req)
    assert google_calls == ([query] if serper_key else [])
    assert recommendation.photo and recommendation.photo.provider == provider
    assert recommendation.photo.query == query and recommendation.photo.image_url == photo_url
    assert photo_url in loaded
    assert recommendation.plan and [slot.category for slot in recommendation.plan.slots] == ["tops", "bottoms"]
