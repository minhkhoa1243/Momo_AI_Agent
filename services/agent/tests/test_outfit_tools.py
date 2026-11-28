from __future__ import annotations

import pytest

from app.connectors.catalog import IndexedCatalogConnector
from app.jobs.seed_demo import get_demo_products
from app.pipeline.outfit_tools import OutfitToolsService
from app.pipeline.parallel_search import ParallelSearchEngine
from app.pipeline.ranking import RankingEngine
from app.providers.cache import InMemoryTTLCache
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import LocalHeuristicProvider
from app.schemas.outfit import ComposeOutfitsRequest, FindAlternativesRequest, OutfitItemSpec


@pytest.mark.asyncio
async def test_outfit_find_alternatives_and_compose_within_budget(tmp_path):
    repo = LocalSQLiteCatalogRepo(tmp_path / "outfit_test.db")
    await repo.upsert_products(get_demo_products())

    search = ParallelSearchEngine(
        connectors=[IndexedCatalogConnector(repo=repo, llm=LocalHeuristicProvider())],
        cache=InMemoryTTLCache(),
    )
    service = OutfitToolsService(search_engine=search, ranking_engine=RankingEngine())

    # 1. Find alternatives for bottoms (includes 1 wardrobe item + marketplace candidates)
    alt_bottoms = await service.find_alternatives(
        FindAlternativesRequest(
            slot="bottoms",
            target_attributes={"keyword": "quần", "color": "black"},
            gender="male",
            budget_max=500000,
            prefer_wardrobe=True,
            wardrobe_items=[
                OutfitItemSpec(slot="bottoms", title="Quần Kaki Đen Đã Có", color="black", wardrobe_id="w_01")
            ],
        )
    )
    assert alt_bottoms.candidates[0].origin == "wardrobe"
    assert len(alt_bottoms.candidates) >= 2

    alt_shoes = await service.find_alternatives(
        FindAlternativesRequest(
            slot="shoes",
            target_attributes={"keyword": "sneaker", "color": "white"},
            gender="male",
            budget_max=750000,
        )
    )
    assert len(alt_shoes.candidates) >= 1

    # 2. Compose 3 combos locking the olive bomber jacket within 1.1M budget
    composed = service.compose_outfits(
        ComposeOutfitsRequest(
            locked_items=[
                OutfitItemSpec(
                    slot="outerwear",
                    title="Áo Khoác Bomber Nam Coolmate Màu Rêu",
                    color="olive",
                    price=419000,
                    locked=True,
                )
            ],
            candidate_slots={
                "bottoms": alt_bottoms.candidates,
                "shoes": alt_shoes.candidates,
            },
            budget_max=1_100_000,
            occasion="đi chơi",
            num_combos=3,
        )
    )
    assert len(composed.combos) >= 2
    assert all(c.total_new_price <= 1_100_000 for c in composed.combos)
    assert all(c.harmony_score >= 0.7 for c in composed.combos)
