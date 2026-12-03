import pytest
from pydantic import ValidationError

from app.outfit.schemas import CandidateProduct, Combo, ComposeConstraints, ComposeRequest, GarmentItem
from app.schemas.chat import UserProfileContext


def demo_request(container, seed=1, budget=1_200_000):
    bomber = next(p for p in container.search.products if p.id == "m_bomber_olive")
    return ComposeRequest(
        gender="male",
        seed=seed,
        num_combos=3,
        constraints=ComposeConstraints(budget=budget, occasion="casual"),
        items=[
            GarmentItem(
                id="outerwear_0",
                category="outerwear",
                color="olive",
                style="street",
                locked=True,
                product=bomber,
                image_url=bomber.images[0],
            ),
            GarmentItem(id="tops_1", category="tops", color="white", style="casual"),
            GarmentItem(id="bottoms_2", category="bottoms", color="black", style="street"),
            GarmentItem(id="shoes_3", category="shoes", color="white", style="casual"),
        ],
    )


async def test_compose_keeps_locked_item_and_budget(container):
    res = await container.compose.run(demo_request(container))
    assert 1 <= len(res.combos) <= 3
    for combo in res.combos:
        locked = [i for i in combo.items if i.locked]
        assert len(locked) == 1 and locked[0].product.id == "m_bomber_olive"
        assert {i.slot for i in combo.items} == {"outerwear", "tops", "bottoms", "shoes"}
        new_cost = sum(i.product.price for i in combo.items if not i.locked)
        assert combo.within_budget and new_cost <= 1_200_000
        assert combo.total_price == new_cost  # không tính áo bomber đã khóa
        assert all(i.product.gender in ("male", "unisex") for i in combo.items)
        assert combo.flatlay_url and combo.reason
    assert len({c.id for c in res.combos}) == len(res.combos)  # không trùng combo


def test_compose_rejects_duplicate_slots_and_dress_conflicts():
    def item(category, title=None):
        product = (
            None
            if title is None
            else CandidateProduct(
                id=title,
                title=title,
                category=category,
                source="local_brand",
                price=100000,
            )
        )
        return GarmentItem(id=category, category=category, product=product)

    with pytest.raises(ValidationError, match="one garment"):
        ComposeRequest(items=[item("bags"), item("accessories")])
    with pytest.raises(ValidationError, match="full-body"):
        ComposeRequest(items=[item("dresses", "Đầm dự tiệc"), item("tops")])
    valid = ComposeRequest(items=[item("dresses", "Chân váy midi"), item("tops")])
    assert valid.items[0].product.slot == "bottom"


async def test_studio_reuses_only_occasion_compatible_items(container, monkeypatch):
    async def no_results(_query):
        return []

    monkeypatch.setattr(container.compose.search, "search", no_results)
    shoes = CandidateProduct(
        id="test:loafers",
        source="local_brand",
        title="Giày loafer nam đen",
        category="shoes",
        gender="male",
        price=350000,
        attributes={"style": "smart_casual", "color": "black"},
    )
    req = ComposeRequest(
        items=[GarmentItem(id="shoes", category="shoes", product=shoes)],
        constraints=ComposeConstraints(occasion="work"),
        user_preferences=UserProfileContext(gender="male", default_budget=400000),
        include_flatlay=False,
    )
    office = await container.compose.run(req)
    assert office.combos[0].items[0].product.id == shoes.id
    assert office.combos[0].items[0].locked and office.combos[0].total_price == 0
    sport = await container.compose.run(
        req.model_copy(
            update={
                "constraints": ComposeConstraints(occasion="sport"),
            }
        )
    )
    assert not sport.combos
    assert sport.unavailable_slot_ids == ["shoes"]


async def test_compose_is_deterministic_per_seed(container):
    a = await container.compose.run(demo_request(container, seed=7))
    b = await container.compose.run(demo_request(container, seed=7))
    assert [c.id for c in a.combos] == [c.id for c in b.combos]


async def test_legacy_combo_total_is_recomputed_from_items(container):
    combo = (await container.compose.run(demo_request(container))).combos[0]
    legacy = combo.model_dump()
    owned = next(item for item in legacy["items"] if not item["locked"])
    owned["owned"] = True
    legacy["total_price"] += 459_000

    restored = Combo.model_validate(legacy)
    assert restored.total_price == combo.total_price - owned["product"]["price"]
    assert restored.model_dump()["total_price"] == restored.total_price


async def test_impossible_budget_is_relaxed_not_empty(container):
    res = await container.compose.run(demo_request(container, budget=10_000))
    assert res.combos
    assert not res.combos[0].within_budget
    assert any("ngân sách" in r for r in res.relaxed_constraints)


async def test_trace_lists_every_step(container):
    res = await container.compose.run(demo_request(container))
    names = [s.name for s in res.trace]
    for step in (
        "plan_slots",
        "search_candidates",
        "enumerate",
        "score",
        "budget_filter",
        "select_diverse",
        "flatlay",
        "save_combos",
    ):
        assert step in names
