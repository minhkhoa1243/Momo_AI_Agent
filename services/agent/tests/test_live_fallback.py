from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.connectors.base import BaseConnector
from app.connectors.tiki import build_tiki_live_query
from app.container import build_container
from app.jobs import sync_catalog
from app.main import create_app
from app.pipeline.parallel_search import ParallelSearchEngine
from app.providers.cache import InMemoryTTLCache
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product, ProductSource


class _FailingCatalogConnector(BaseConnector):
    name = "indexed_catalog"

    async def search(self, intent: ParsedIntent, limit: int = 30) -> list[Product]:
        raise RuntimeError("Supabase unreachable")


class _EmptyCatalogConnector(BaseConnector):
    name = "indexed_catalog"

    async def search(self, intent: ParsedIntent, limit: int = 30) -> list[Product]:
        return []


class _LiveMockConnector(BaseConnector):
    name = "tiki_live"
    source = ProductSource.TIKI

    def __init__(self) -> None:
        self.calls = 0

    async def search(self, intent: ParsedIntent, limit: int = 30) -> list[Product]:
        self.calls += 1
        return [
            Product(
                id="tiki:live-jean-1",
                source=ProductSource.TIKI,
                external_id="live-jean-1",
                title="Quần Jean Nam Ống Suông Đen Cao Cấp",
                category="bottoms",
                attributes={"gender": "male", "color": "black"},
                price=389000,
                rating=4.8,
                rating_count=210,
                sold_count=650,
                shop_name="Tiki Official",
                url="/p/live-jean-1",
                images=["/img/live-jean-1.jpg"],
            )
        ]


def test_parallel_search_auto_falls_back_when_catalog_fails():
    live = _LiveMockConnector()
    engine = ParallelSearchEngine(
        connectors=[_FailingCatalogConnector()],
        cache=InMemoryTTLCache(),
        fallback_connectors=[live],
    )
    intent = ParsedIntent(raw_query="Men's straight black jeans", category="bottoms", gender="male", color="black")
    res = asyncio.run(engine.search(intent, use_cache=False))

    assert live.calls == 1
    assert "indexed_catalog" in res.failed_sources
    assert [p.id for p in res.products] == ["tiki:live-jean-1"]


def test_parallel_search_auto_falls_back_when_catalog_empty():
    live = _LiveMockConnector()
    engine = ParallelSearchEngine(
        connectors=[_EmptyCatalogConnector()],
        cache=InMemoryTTLCache(),
        fallback_connectors=[live],
    )
    intent = ParsedIntent(raw_query="Men's straight black jeans", category="bottoms", gender="male", color="black")
    res = asyncio.run(engine.search(intent, use_cache=False))

    assert live.calls == 1
    assert [p.id for p in res.products] == ["tiki:live-jean-1"]


def test_all_sources_searches_the_live_marketplace_even_with_a_full_catalog():
    live = _LiveMockConnector()

    class FullCatalog(BaseConnector):
        async def search(self, intent, limit=30):
            [listing] = await _LiveMockConnector().search(intent)
            return [
                listing.model_copy(update={"id": f"local_brand:{idx}", "source": ProductSource.LOCAL_BRAND})
                for idx in range(5)
            ]

    engine = ParallelSearchEngine([FullCatalog()], InMemoryTTLCache(), fallback_connectors=[live])
    intent = ParsedIntent(raw_query="Quần jeans", category="bottoms")
    catalog_only = asyncio.run(engine.search(intent))
    result = asyncio.run(engine.search(intent, all_sources=True))
    assert len(catalog_only.products) == 5
    assert len(result.products) == 6
    assert live.calls == 1
    restricted = intent.model_copy(update={"include_sources": [ProductSource.LOCAL_BRAND]})
    assert len(asyncio.run(engine.search(restricted, all_sources=True)).products) == 5
    assert live.calls == 1


def test_styling_search_keeps_other_sources_when_one_connector_times_out():
    class SlowCatalog(BaseConnector):
        name = "indexed_catalog"
        timeout_seconds = 15

        async def search(self, intent, limit=30):
            await asyncio.sleep(1)
            pytest.fail("Slow connector should have been cancelled")

    live = _LiveMockConnector()
    engine = ParallelSearchEngine([SlowCatalog()], InMemoryTTLCache(), fallback_connectors=[live])
    intent = ParsedIntent(raw_query="Quần jeans nam", category="bottoms", require_studio_ready=True)
    result = asyncio.run(engine.search(intent, all_sources=True, connector_timeout_cap_seconds=0.02))

    assert live.calls == 1
    assert result.failed_sources == ["indexed_catalog"]
    assert [p.id for p in result.products] == ["tiki:live-jean-1"]


def test_search_and_chat_keep_budget_when_supplementing_sparse_catalog(tmp_path: Path):
    class SparseCatalog(BaseConnector):
        name = "indexed_catalog"

        async def search(self, intent, limit=30):
            return [shorts("indexed", "Quần đùi nam", 510_000)]

    class LiveShorts(BaseConnector):
        name = "tiki_live"

        async def search(self, intent, limit=30):
            assert intent.price_max == 500_000
            return [
                shorts("nearby", "Quần short nam", 510_000),
                shorts("match", "Quần ngắn nam thể thao", 349_000),
                shorts("pants", "Quần dài nam", 289_000),
                shorts("unknown-price", "Quần short nam chưa rõ giá", 0),
            ]

    def shorts(sku, title, price):
        return Product(
            id=f"tiki:{sku}",
            source=ProductSource.TIKI,
            external_id=sku,
            title=title,
            category="bottoms",
            price=price,
            shop_name="Tiki Store",
            url=f"https://tiki.vn/{sku}",
            images=[f"https://tiki.vn/{sku}.jpg"],
        )

    settings = Settings(
        _env_file=None,
        app_env="local",
        llm_mode="full_cloud",
        disable_gemini_api=True,
        openai_api_key="",
        supabase_url="",
        local_sqlite_path=str(tmp_path / "budget.db"),
    )
    with TestClient(create_app(settings)) as client:
        orchestrator = client.app.state.container.orchestrator
        orchestrator._search = ParallelSearchEngine(
            [SparseCatalog()], InMemoryTTLCache(), fallback_connectors=[LiveShorts()]
        )
        query = "Tìm quần đùi dưới 500.000 đồng"
        search = client.post("/v1/search", json={"query": query, "price_max": 600_000}).json()
        assert search["intent"]["price_max"] == 500_000
        assert search["intent"]["material"] is None
        assert [(p["id"], p["price"]) for p in search["items"]] == [("tiki:match", 349_000)]
        assert search["relaxed_constraints"] == []

        orchestrator._search = ParallelSearchEngine([SparseCatalog()], InMemoryTTLCache())
        chat = client.post("/v1/chat/stream", json={"message": "Tìm quần đùi màu đen dưới 500.000 đồng"})
        blocks = chat.text.split("\n\n")
        event = next(block for block in blocks if block.startswith("event: products\n"))
        products = json.loads(event.split("data: ", 1)[1])
        assert products["items"] == []
        assert products["relaxed_constraints"] == []
        reply = "".join(
            json.loads(block.split("data: ", 1)[1])["text"] for block in blocks if block.startswith("event: token\n")
        )
        assert "trong ngân sách" in reply


def test_build_tiki_live_query_translates_english_intent():
    intent = ParsedIntent(
        raw_query="Men's straight black jeans",
        category="bottoms",
        gender="male",
        color="black",
        keywords_vi=["quan jean"],
    )
    q = build_tiki_live_query(intent)
    assert "quan jean" in q
    assert "nam" in q
    assert "đen" in q


def test_production_without_supabase_auto_enables_live_tiki(tmp_path: Path):
    cfg = Settings(
        _env_file=None,
        app_env="production",
        local_sqlite_path=str(tmp_path / "prod_fallback.db"),
        supabase_url="",
        supabase_service_role_key="",
        enable_live_tiki=False,
    )
    container = build_container(cfg)
    enabled = [c.name for c in container.connectors if c.is_enabled]
    assert "tiki_live" in enabled


def test_cloud_catalog_job_requires_supabase(tmp_path: Path, monkeypatch):
    config = Settings(
        _env_file=None,
        app_env="cloud",
        supabase_url="",
        supabase_service_role_key="",
        local_sqlite_path=str(tmp_path / "catalog.db"),
    )
    monkeypatch.setattr(sync_catalog, "get_settings", lambda: config)
    with pytest.raises(RuntimeError, match="Cloud catalog sync requires SUPABASE_URL"):
        asyncio.run(sync_catalog.run_sync(include_demo=False))
