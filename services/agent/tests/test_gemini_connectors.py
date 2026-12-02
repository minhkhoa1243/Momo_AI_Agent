from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TypeVar

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.connectors.gemini_db import (
    GeminiDatabaseConnector,
    GeminiDBFilterDecision,
    GeminiDBQueryPlan,
    is_unrequested_intimate_or_swim,
)
from app.connectors.gemini_web_search import GeminiWebSearchConnector, _parse_vnd_price
from app.container import build_container
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LLMProvider, TokenUsage
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource

T = TypeVar("T", bound=BaseModel)


class FakeGeminiLLM(LLMProvider):
    name = "gemini"

    def __init__(self, plan: GeminiDBQueryPlan | None = None, decision: GeminiDBFilterDecision | None = None):
        self._plan = plan
        self._decision = decision
        self.embed_calls: list[str] = []

    async def generate_structured(
        self,
        prompt: str,
        response_model: type[T],
        system_instruction: str = "",
        temperature: float = 0.1,
    ) -> tuple[T | None, TokenUsage]:
        if response_model is GeminiDBQueryPlan and self._plan is not None:
            return self._plan, TokenUsage(model="gemini-test")  # type: ignore[return-value]
        if response_model is GeminiDBFilterDecision and self._decision is not None:
            return self._decision, TokenUsage(model="gemini-test")  # type: ignore[return-value]
        return None, TokenUsage(model="gemini-test")

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str = "",
        temperature: float = 0.3,
    ) -> tuple[str | None, TokenUsage]:
        return None, TokenUsage(model="gemini-test")

    async def embed_text(self, text: str) -> list[float] | None:
        self.embed_calls.append(text)
        return [0.25, 0.5, 0.75, 0.1]


def _make_product(pid: str, title: str, category: str, price: int, brand: str = "BrandX") -> Product:
    return Product(
        id=f"local_brand:{pid}",
        source=ProductSource.LOCAL_BRAND,
        external_id=pid,
        title=title,
        brand=brand,
        category=category,
        price=price,
        shop_name=f"{brand} Official",
        url=f"https://example.test/products/{pid}",
        images=[f"https://example.test/img/{pid}.jpg"],
    )


def test_unrequested_intimate_or_swim_guard():
    assert is_unrequested_intimate_or_swim("Quần Degrey Bikini Bottom Race Red", "Hãy tìm cho tôi set áo quần tầm 300k")
    assert is_unrequested_intimate_or_swim("Quần lót nam Boxer Cotton", "tìm quần mặc đi học")
    assert not is_unrequested_intimate_or_swim("Quần Degrey Bikini Bottom Race Red", "tìm bikini đi biển")
    assert not is_unrequested_intimate_or_swim("Combo 3 Quần Tây Dài Nam", "Hãy tìm cho tôi set áo quần tầm 300k")


def test_parse_vnd_price_variants():
    assert _parse_vnd_price(299000) == 299000
    assert _parse_vnd_price("299.000đ") == 299000
    assert _parse_vnd_price("300k") == 300000
    assert _parse_vnd_price("1tr5") == 1500000
    assert _parse_vnd_price("invalid") == 0


@pytest.mark.asyncio
async def test_gemini_db_connector_plans_filters_and_ingests(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "catalog.db")
    await repo.upsert_products(
        [
            _make_product("bikini-red", "Quần Degrey Bikini Bottom Race Red", "bottoms", 260000, "Degrey"),
            _make_product("tee-basic", "Áo thun cotton basic form rộng", "tops", 149000, "Coolmate"),
            _make_product("trouser-combo", "Quần tây dài nam ống côn", "bottoms", 159999, "MayBaeby"),
            _make_product("irrelevant-hat", "Mũ lưỡi trai đi nắng", "accessories", 120000, "CapCo"),
        ]
    )

    plan = GeminiDBQueryPlan(
        search_queries=["áo thun", "quần tây"],
        categories=["tops", "bottoms"],
        exclude_terms=["bikini", "mũ"],
        semantic_query="set áo thun quần tây giá 300k",
    )
    decision = GeminiDBFilterDecision(keep_indices=[1, 2], drop_indices=[])
    llm = FakeGeminiLLM(plan=plan, decision=decision)
    connector = GeminiDatabaseConnector(repo=repo, llm=llm, enabled=True)

    intent = ParsedIntent(
        raw_query="Hãy tìm cho tôi set áo quần tầm 300k",
        keywords_vi=["set áo quần"],
        price_max=300000,
    )
    results = await connector.search(intent, limit=10)
    titles = [p.title for p in results]

    assert any("Áo thun" in t for t in titles)
    assert any("Quần tây" in t for t in titles)
    assert all("Bikini" not in t for t in titles)
    assert all("Mũ lưỡi trai" not in t for t in titles)
    assert len(llm.embed_calls) >= 1

    new_web_product = _make_product("web-set-1", "Set áo thun và quần short kaki", "tops", 289000, "Routine")
    saved = await connector.ingest_products([new_web_product])
    assert saved == 1
    fetched = await repo.get_products_by_ids(["local_brand:web-set-1"])
    assert len(fetched) == 1
    assert fetched[0].text_embedding == [0.25, 0.5, 0.75, 0.1]


@pytest.mark.asyncio
async def test_gemini_web_search_connector_grounds_urls_and_filters():
    fake_payload = {
        "products": [
            {
                "title": "Set Áo Thun Cotton Và Quần Short Kaki Nam",
                "price_vnd": 295000,
                "original_price_vnd": 350000,
                "brand": "Coolmate",
                "shop_name": "Coolmate Official",
                "url": "",
                "image_url": "https://example.test/images/set-coolmate.jpg",
                "category": "tops",
                "color": "black",
                "gender": "male",
            },
            {
                "title": "Quần Bikini Đi Biển Nữ",
                "price_vnd": 220000,
                "brand": "SwimCo",
                "shop_name": "SwimCo",
                "url": "https://example.test/products/bikini-1",
                "category": "bottoms",
            },
            {
                "title": "Áo Sơ Mi Oxford Trắng Form Rộng",
                "price_vnd": "279.000đ",
                "brand": "Routine",
                "shop_name": "Routine Store",
                "url": "https://example.test/products/oxford-white",
                "image_url": "https://example.test/images/oxford.jpg",
                "category": "tops",
                "color": "white",
                "gender": "unisex",
            },
            {
                "title": "Áo Khoác Blocked Host",
                "price_vnd": 290000,
                "brand": "Blocked",
                "shop_name": "Blocked",
                "url": "ftp://example.test/not-http",
                "category": "outerwear",
            },
            {
                "title": "Áo Sơ Mi Oxford Cao Cấp",
                "price_vnd": 355000,
                "url": "https://example.test/products/outside-budget",
            },
            {
                "title": "Áo Thun Basic",
                "price_vnd": 220000,
                "url": "https://example.test/products/below-budget",
            },
        ]
    }

    grounding_chunk = SimpleNamespace(
        web=SimpleNamespace(
            uri="https://example.test/coolmate-set-ao-thun-quan-short",
            title="Coolmate Set Áo Thun Cotton Quần Short Kaki",
        )
    )
    fake_response = SimpleNamespace(
        text=f"```json\n{json.dumps(fake_payload, ensure_ascii=False)}\n```",
        candidates=[SimpleNamespace(grounding_metadata=SimpleNamespace(grounding_chunks=[grounding_chunk]))],
    )

    class FakeModels:
        def generate_content(self, **kwargs):
            return fake_response

    fake_client = SimpleNamespace(models=FakeModels())
    connector = GeminiWebSearchConnector(enabled=True, client=fake_client)

    intent = ParsedIntent(raw_query="Hãy tìm cho tôi set áo quần tầm 300k", price_min=275000, price_max=350000)
    products = await connector.search(intent, limit=10)

    assert len(products) == 2
    titles = [p.title for p in products]
    assert "Set Áo Thun Cotton Và Quần Short Kaki Nam" in titles
    assert "Áo Sơ Mi Oxford Trắng Form Rộng" in titles
    assert all("Bikini" not in t for t in titles)
    assert all(p.url.startswith("https://") for p in products)

    coolmate_item = next(p for p in products if "Coolmate" in (p.brand or ""))
    assert coolmate_item.url == "https://example.test/coolmate-set-ao-thun-quan-short"
    assert coolmate_item.attributes["discovery_source"] == "gemini_web_search"


def test_gemini_web_search_disabled_without_key():
    connector = GeminiWebSearchConnector(api_key="", enabled=True)
    assert connector.is_enabled is False


def test_container_wiring_offline_vs_gemini_enabled(tmp_path):
    offline_cfg = Settings(
        gemini_api_key="",
        openai_api_key="",
        supabase_url="",
        supabase_service_role_key="",
        local_sqlite_path=str(tmp_path / "offline.db"),
    )
    offline_container = build_container(offline_cfg)
    connector_names = [c.name for c in offline_container.connectors]
    assert "indexed_catalog" in connector_names
    assert "gemini_db" not in connector_names
    assert all(c.name != "gemini_web_search" for c in offline_container.search_engine._fallback_connectors)

    online_cfg = Settings(
        gemini_api_key="unit_test_placeholder",
        openai_api_key="",
        supabase_url="",
        supabase_service_role_key="",
        local_sqlite_path=str(tmp_path / "online.db"),
    )
    online_container = build_container(online_cfg)
    online_names = [c.name for c in online_container.connectors]
    assert "gemini_db" in online_names
    assert any(c.name == "gemini_web_search" for c in online_container.search_engine._fallback_connectors)


@pytest.mark.asyncio
async def test_agentic_extractor_gemini_url_context_native():
    from app.connectors.agentic_extractor import AgenticWebExtractor, _LLMExtractedSchema
    from app.providers.llm import GeminiProvider

    seen_configs: list[object] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            seen_configs.append(kwargs["config"])
            return SimpleNamespace(
                parsed=_LLMExtractedSchema(
                    title="Áo Khoác Bomber Gió Nam Coolmate",
                    brand="Coolmate",
                    category="outerwear",
                    price=449000,
                    shop_name="Coolmate Official",
                    color="olive",
                    material="polyester",
                    gender="male",
                    sizes=["M", "L", "XL"],
                ),
                text="",
            )

    fake_gemini = GeminiProvider.__new__(GeminiProvider)
    fake_gemini._client = SimpleNamespace(models=FakeModels())
    fake_gemini._model = "gemini-3.5-flash-lite"

    extractor = AgenticWebExtractor(llm=fake_gemini, enable_crawl4ai=False)
    extracted = await extractor.extract_via_gemini_url_context("https://example.test/coolmate-bomber")
    assert extracted is not None
    assert extracted.extraction_engine == "gemini_url_context"
    assert extracted.price == 449000
    assert extracted.brand == "Coolmate"
    assert seen_configs and getattr(seen_configs[0], "tools", None) is not None


@pytest.mark.asyncio
async def test_gemini_db_structured_query_stats_and_update(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "db_ops.db")
    p_male_top = _make_product("m-top", "Áo Thun Polo Nam Basic", "tops", 115000, "Coolmate")
    p_male_top.attributes = {"gender": "male", "color": "white"}
    p_male_top.sold_count = 500
    p_female_bot = _make_product("f-bot", "Quần Tây Nữ Công Sở", "bottoms", 139000, "Routine")
    p_female_bot.attributes = {"gender": "female", "color": "black"}
    p_female_bot.sold_count = 120
    p_male_bot = _make_product("m-bot", "Quần Short Kaki Nam", "bottoms", 85000, "Coolmate")
    p_male_bot.attributes = {"gender": "male", "color": "beige"}
    p_male_bot.sold_count = 300
    await repo.upsert_products([p_male_top, p_female_bot, p_male_bot])

    llm = FakeGeminiLLM()
    db_conn = GeminiDatabaseConnector(repo=repo, llm=llm, enabled=True)

    male_bottoms = await db_conn.query_structured(
        category="bottoms", gender="male", price_max=150000, sort_by="price_asc"
    )
    assert [p.id for p in male_bottoms] == ["local_brand:m-bot"]

    stats = await db_conn.get_catalog_stats(budget_max=120000)
    assert stats["total_products"] == 3
    assert stats["within_budget_count"] == 2
    assert stats["by_category"]["tops"]["count"] == 1
    assert stats["by_category"]["bottoms"]["min_price"] == 85000

    updated = await db_conn.update_product_fields(
        "local_brand:m-bot",
        price=79000,
        attributes_patch={"material": "khaki", "style": "casual"},
    )
    assert updated is not None
    assert updated.price == 79000
    assert updated.attributes["material"] == "khaki"
    refetched = await repo.get_product("local_brand:m-bot")
    assert refetched is not None and refetched.price == 79000
