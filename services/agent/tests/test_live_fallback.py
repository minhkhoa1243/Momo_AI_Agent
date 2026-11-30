from __future__ import annotations

import asyncio
from pathlib import Path

from app.config import Settings
from app.connectors.base import BaseConnector
from app.connectors.tiki import build_tiki_live_query
from app.container import build_container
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
