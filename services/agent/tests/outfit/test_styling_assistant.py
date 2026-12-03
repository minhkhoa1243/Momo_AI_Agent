from types import SimpleNamespace

import pytest

from app.outfit.compose import ComposeService
from app.outfit.providers.jobstore import MemoryJobStore
from app.outfit.schemas import CandidateProduct, ComposeRequest, GarmentItem
from app.outfit.styling_scope import CORE_SLOTS, resolve_scope


def product(id, category, title, price, **fields):
    return CandidateProduct(
        id=id, category=category, title=title, price=price, source="local_brand",
        images=[f"https://shop.example/{id}.jpg"],
        **fields,
    )


SPORT = [
    product("raincoat", "tops", "Áo mưa thể thao nam", 40_000),
    product("wrong-top", "tops", "Áo sơ mi nam thể thao", 65_000),
    product("women", "tops", "Áo thun thể thao nữ", 75_000, gender="male"),
    product("metadata", "tops", "Áo thun thể thao", 50_000, attributes={"tags": ["Thời trang nữ"]}),
    product("premium-top", "tops", "Áo thun thể thao nam cao cấp", 650_000),
    product("top", "tops", "Áo thun thể thao nam", 280_000),
    product("jeans", "bottoms", "Quần jeans thể thao nam", 95_000),
    product("bottom", "bottoms", "Quần short thể thao nam", 280_000),
    product("joggers", "bottoms", "Quần jogger thể thao nam", 350_000),
    product("sandal", "shoes", "Giày sandal bé gái", 50_000),
    product("men-sandal", "shoes", "Giày sandal thể thao nam", 90_000),
    product("child", "shoes", "Giày chạy bộ", 100_000, attributes={"age_group": "junior"}),
    product("training", "shoes", "Giày tập gym nam", 420_000),
    product("running", "shoes", "Giày chạy bộ nam", 440_000),
]
WORK = [
    product("top", "tops", "Áo sơ mi công sở nữ", 350_000),
    product("male-shirt", "tops", "Áo sơ mi công sở", 50_000, attributes={"source_category": "Mens"}),
    product("bottom", "bottoms", "Quần tây nữ ống suông", 390_000),
    product("male-trousers", "bottoms", "Quần âu nam", 75_000),
    product("shoes", "shoes", "Giày loafer nữ công sở", 500_000),
    product("kids-shoes", "shoes", "Giày búp bê bé gái", 80_000),
]
OLD_MONEY = [
    product("top", "tops", "Áo polo dệt kim nam", 260_000),
    product("bottom", "bottoms", "Quần tây xếp ly nam", 290_000),
    product("shoes", "shoes", "Giày loafer da nam", 420_000),
    product("price", "shoes", "Giày loafer da nam cao cấp", "4.730.000 đ"),
    product("wrong", "shoes", "Giày sneaker nam", 100_000),
]


class Search:
    name = "styling-test"

    def __init__(self, products):
        self.products = products
        self.calls = []

    async def search(self, query):
        self.calls.append(query)
        # Deliberately pass through incorrect metadata and prices to exercise the final guard.
        return [entry for entry in self.products if entry.category == query.category]


def request(**extra):
    return ComposeRequest(
        items=[GarmentItem(id=cat, category=cat) for cat in CORE_SLOTS],
        styling_assistant=True,
        num_combos=4,
        include_flatlay=False,
        **extra,
    )


def service(products):
    search = Search(products)
    return search, ComposeService(search, None, MemoryJobStore(), SimpleNamespace(debug_trace=True))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("products", "audience", "occasion", "prompt", "style", "budget", "suffix"),
    [
        (SPORT, "male", "sport", None, "sport", None, "nam"),
        (SPORT, "male", "sport", "under 1 million", "sport", 1_000_000, "nam"),
        (WORK, "female", "work", "dưới 1.5tr", "work", 1_500_000, "nữ"),
        (OLD_MONEY, None, None, "Men old money under 1 million", "old_money", 1_000_000, "nam"),
    ],
)
async def test_styling_outfit_obeys_every_slot_and_total(products, audience, occasion, prompt, style, budget, suffix):
    search, engine = service(products)
    req = request(gender=audience, constraints={"occasion": occasion}, style_query=prompt)
    scope = resolve_scope(req)
    result = await engine.run(req)
    assert result.assistant_style == style
    assert result.assistant_gender == ("male" if suffix == "nam" else "female")
    assert result.assistant_budget == budget
    assert result.combos
    assert {call.category for call in search.calls} == set(CORE_SLOTS)
    assert all(call.keyword.endswith(f" {suffix}") for call in search.calls)
    if budget:
        assert all(call.price_max == budget - 1 for call in search.calls)
    for combo in result.combos:
        assert {item.slot for item in combo.items} == set(CORE_SLOTS)
        assert all(scope.accepts(item.product, item.slot) for item in combo.items)
        assert not {item.product.id for item in combo.items} & {
            "raincoat", "wrong-top", "women", "metadata", "jeans", "sandal", "men-sandal", "child",
            "male-shirt", "male-trousers", "kids-shoes", "wrong",
        }
        if budget:
            assert combo.within_budget and combo.outfit_total <= budget


@pytest.mark.asyncio
async def test_alternate_queries_find_affordable_outfit_without_relaxing_scope():
    _, engine = service(SPORT)

    async def search(query):
        if query.category == "shoes" and query.keyword != "giày thể thao nam":
            return [product("high", "shoes", "Giày chạy bộ nam", 780_000)]
        return [entry for entry in SPORT if entry.category == query.category]

    engine.search.search = search
    result = await engine.run(request(gender="male", constraints={"occasion": "sport", "budget": 1_000_000}))
    assert result.combos and result.combos[0].within_budget
    assert result.combos[0].outfit_total <= 1_000_000


@pytest.mark.asyncio
async def test_low_budget_chooses_cheapest_complete_outfit_in_the_same_scope():
    search, engine = service(SPORT)
    result = await engine.run(request(gender="male", constraints={"occasion": "sport"}, style_query="budget 10k"))
    [combo] = result.combos
    assert result.assistant_budget == 10_000
    assert not combo.within_budget
    assert combo.outfit_total == 980_000
    assert {item.product.id for item in combo.items} == {"top", "bottom", "training"}
    assert any(call.price_max is None for call in search.calls)


@pytest.mark.asyncio
async def test_locked_products_contribute_to_total_and_incompatible_locks_are_replaced():
    search, engine = service(SPORT)
    req = request(gender="male", constraints={"occasion": "sport", "budget": 1_000_000})
    req.items[0].locked = True
    req.items[0].product = next(entry for entry in SPORT if entry.id == "premium-top")
    req.items[2].locked = True
    req.items[2].product = next(entry for entry in SPORT if entry.id == "sandal")
    result = await engine.run(req)
    [combo] = result.combos
    assert combo.total_price == 700_000
    assert combo.outfit_total == 1_350_000
    assert not combo.within_budget
    assert next(item for item in combo.items if item.slot == "tops").locked
    assert next(item for item in combo.items if item.slot == "shoes").product.id == "training"
    assert all(call.category != "tops" for call in search.calls)


@pytest.mark.asyncio
async def test_styling_never_returns_partial_outfit_when_footwear_is_unavailable():
    _, engine = service([entry for entry in SPORT if entry.category != "shoes" or entry.id == "sandal"])
    result = await engine.run(request(gender="male", constraints={"occasion": "sport"}))
    assert result.combos == []
    assert result.unavailable_slot_ids == ["shoes"]
    assert OLD_MONEY[-2].price == 4_730_000
