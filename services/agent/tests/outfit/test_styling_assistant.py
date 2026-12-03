from types import SimpleNamespace

import pytest

from app.outfit.compose import ComposeService
from app.outfit.providers.jobstore import MemoryJobStore
from app.outfit.schemas import CandidateProduct, ComposeRequest, GarmentItem
from app.outfit.styling_scope import CORE_SLOTS, resolve_scope


def product(id, category, title, price, **fields):
    return CandidateProduct(
        id=id,
        category=category,
        title=title,
        price=price,
        source="local_brand",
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
        assert all(call.price_max == budget - 2 for call in search.calls)
    for combo in result.combos:
        assert {"tops" if item.slot == "outerwear" else item.slot for item in combo.items} == set(CORE_SLOTS)
        assert all(scope.accepts(item.product, item.slot) for item in combo.items)
        assert not {item.product.id for item in combo.items} & {
            "raincoat",
            "wrong-top",
            "women",
            "metadata",
            "jeans",
            "sandal",
            "men-sandal",
            "child",
            "male-shirt",
            "male-trousers",
            "kids-shoes",
            "wrong",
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
async def test_impossible_budget_never_returns_or_retrieves_an_over_budget_outfit():
    search, engine = service(SPORT)
    result = await engine.run(request(gender="male", constraints={"occasion": "sport"}, style_query="budget 10k"))
    assert result.assistant_budget == 10_000
    assert result.combos == []
    assert set(result.unavailable_slot_ids) == set(CORE_SLOTS)
    assert all(call.price_max is not None and call.price_max <= 10_000 for call in search.calls)


@pytest.mark.asyncio
async def test_locked_products_contribute_to_total_and_incompatible_locks_are_replaced():
    search, engine = service(SPORT)
    req = request(gender="male", constraints={"occasion": "sport", "budget": 1_000_000})
    req.items[0].locked = True
    req.items[0].product = next(entry for entry in SPORT if entry.id == "premium-top")
    req.items[2].locked = True
    req.items[2].product = next(entry for entry in SPORT if entry.id == "sandal")
    result = await engine.run(req)
    assert result.combos == []
    assert all(call.category != "tops" and call.price_max <= 350_000 for call in search.calls)
    assert "shoes" in result.unavailable_slot_ids

    req.constraints.budget = 1_350_000
    [combo] = (await engine.run(req)).combos
    assert combo.total_price == 700_000 and combo.outfit_total == 1_350_000 and combo.within_budget
    assert next(item for item in combo.items if item.slot == "tops").locked
    assert next(item for item in combo.items if item.slot == "shoes").product.id == "training"


@pytest.mark.asyncio
async def test_styling_never_returns_partial_outfit_when_footwear_is_unavailable():
    _, engine = service([entry for entry in SPORT if entry.category != "shoes" or entry.id == "sandal"])
    result = await engine.run(request(gender="male", constraints={"occasion": "sport"}))
    assert result.combos == []
    assert result.unavailable_slot_ids == ["shoes"]
    assert OLD_MONEY[-2].price == 4_730_000


# ---------- Free-text styles, unisex listings and per-slot fallback ----------
from app.outfit.style_blueprints import DynamicSlotQueries, DynamicStylePlan, fold  # noqa: E402
from app.outfit.styling_scope import StylingScope  # noqa: E402

# Titles as Vietnamese sellers write them: garment words, often unisex, rarely the aesthetic name.
MARKET = [
    product("u-tee", "tops", "Áo thun nam nữ unisex form rộng oversize cotton", 129_000),
    product("boxy", "tops", "Áo thun boxy local brand in hình", 189_000),
    product("hoodie", "outerwear", "Áo hoodie nỉ bông unisex nam nữ", 239_000),
    product("dark-tee", "tops", "Áo thun tay lỡ form rộng xanh đậm", 99_000),
    product("crop", "tops", "Áo croptop nữ ôm body", 79_000),
    product("raincoat-u", "tops", "Áo mưa bộ unisex", 59_000),
    product("kid-tee", "tops", "Áo thun bé trai in hình", 59_000),
    product("polo-knit", "tops", "Áo polo len nam dệt kim", 259_000),
    product("linen", "tops", "Áo sơ mi linen nam tay dài", 279_000),
    product("sweater", "tops", "Áo len cổ tròn nam giữ ấm", 249_000),
    product("w-tee", "tops", "Áo thun nữ form rộng in chữ", 99_000),
    product("w-baby", "tops", "Áo baby tee nữ cổ tròn", 89_000),
    product("w-plain", "tops", "Áo thun trơn nữ cổ tròn", 119_000),
    product("sport-tee", "tops", "Áo thun thể thao nam thoáng khí", 150_000),
    product("tui-hop", "bottoms", "Quần túi hộp kaki form rộng", 219_000),
    product("wide-jean", "bottoms", "Quần jean ống rộng nam nữ unisex", 229_000),
    product("kid-jean", "bottoms", "Quần jean bé gái", 99_000),
    product("trousers", "bottoms", "Quần tây ống suông nam", 289_000),
    product("m-jean", "bottoms", "Quần jean nam ống đứng xanh đậm", 259_000),
    product("w-flare", "bottoms", "Quần jean ống loe nữ lưng cao", 199_000),
    product("w-straight", "bottoms", "Quần ống suông nữ cạp cao", 229_000),
    product("sport-short", "bottoms", "Quần short thể thao nam chạy bộ", 120_000),
    product("dunk", "shoes", "Giày Nike Dunk Low Panda", 890_000),
    product("u-sneaker", "shoes", "Giày thể thao unisex nam nữ cổ thấp", 259_000),
    product("flats", "shoes", "Giày búp bê nữ", 159_000),
    product("kid-sandal", "shoes", "Dép sandal bé gái", 49_000),
    product("loafer", "shoes", "Giày loafer nam da bò", 459_000),
    product("boot", "shoes", "Giày boot cổ cao nam da", 499_000),
    product("w-sneaker", "shoes", "Giày sneaker trắng nữ đế độn", 229_000),
    product("run", "shoes", "Giày chạy bộ nam", 420_000),
]
_QUERY_NOISE = {"ao", "quan", "giay", "dep", "nam", "nu", "local", "brand", "the", "co"}


class Marketplace:
    """Returns listings that share a garment word with the query, like a marketplace keyword search."""

    name = "marketplace-test"

    def __init__(self, products=MARKET):
        self.products = products
        self.calls = []

    async def search(self, query):
        self.calls.append(query)
        words = {w for w in fold(query.keyword or "").split() if w not in _QUERY_NOISE and len(w) >= 3}
        return [
            entry
            for entry in self.products
            if entry.category == query.category and words & set(fold(entry.title).split())
        ]


def market_service(products=MARKET, llm=None):
    search = Marketplace(products)
    inspiration = SimpleNamespace(llm=llm) if llm else None
    return search, ComposeService(search, None, MemoryJobStore(), SimpleNamespace(debug_trace=True), inspiration)


def titles(combo):
    return {"tops" if item.slot == "outerwear" else item.slot: fold(item.product.title) for item in combo.items}


KIDS_OR_UTILITY = {"raincoat-u", "kid-tee", "kid-jean", "kid-sandal"}
WOMENS = {"crop", "w-tee", "w-baby", "w-plain", "w-flare", "w-straight", "flats", "w-sneaker"}
MENS = {"polo-knit", "linen", "sweater", "trousers", "m-jean", "loafer", "boot", "run", "sport-tee", "sport-short"}


@pytest.mark.asyncio
async def test_men_streetwear_without_occasion_uses_garment_queries_and_unisex_listings():
    search, engine = market_service()
    result = await engine.run(request(gender="male", style_query="streetwear"))
    assert result.assistant_style == "streetwear" and result.assistant_gender == "male"
    assert result.combos and not result.unavailable_slot_ids
    # The aesthetic word is never sent as a marketplace keyword.
    assert all("streetwear" not in (call.keyword or "") for call in search.calls)
    for combo in result.combos:
        assert {"tops" if item.slot == "outerwear" else item.slot for item in combo.items} == set(CORE_SLOTS)
        ids = {item.product.id for item in combo.items}
        assert not ids & (WOMENS | KIDS_OR_UTILITY)
    best = titles(result.combos[0])
    assert any(cue in best["tops"] for cue in ("oversize", "boxy", "hoodie", "form rong"))
    assert any(cue in best["bottoms"] for cue in ("cargo", "tui hop", "ong rong"))
    assert any(cue in best["shoes"] for cue in ("sneaker", "the thao", "dunk"))


@pytest.mark.asyncio
async def test_men_old_money_returns_polo_or_shirt_trousers_and_loafers():
    _, engine = market_service()
    result = await engine.run(request(gender="male", style_query="old money"))
    assert result.assistant_style == "old_money" and result.combos
    best = titles(result.combos[0])
    assert any(cue in best["tops"] for cue in ("polo", "so mi", "len"))
    assert any(cue in best["bottoms"] for cue in ("quan tay", "quan au", "kaki"))
    assert any(cue in best["shoes"] for cue in ("loafer", "giay luoi", "sneaker trang"))


@pytest.mark.asyncio
@pytest.mark.parametrize(("prompt", "label"), [("y2k", "Y2K"), ("minimalist", None)])
async def test_women_styles_never_include_mens_or_kids_items(prompt, label):
    search, engine = market_service()
    result = await engine.run(request(gender="female", style_query=prompt))
    assert result.assistant_gender == "female" and result.assistant_style_label == label
    assert result.combos and not result.unavailable_slot_ids
    assert all(call.keyword.endswith(" nữ") for call in search.calls if "local brand" not in call.keyword)
    for combo in result.combos:
        assert {"tops" if item.slot == "outerwear" else item.slot for item in combo.items} == set(CORE_SLOTS)
        assert not {item.product.id for item in combo.items} & (MENS | KIDS_OR_UTILITY)


@pytest.mark.asyncio
async def test_unseen_vietnamese_prompt_without_llm_uses_weather_blueprint():
    _, engine = market_service()
    result = await engine.run(request(gender="male", style_query="đi Đà Lạt"))
    assert result.assistant_style_label == "Đi Đà Lạt" and result.combos
    plan = next(step for step in result.trace if step.name == "plan_dynamic_style")
    assert plan.detail["planner"] == "heuristic" and plan.detail["blueprint"] == "dynamic:cold"
    for combo in result.combos:
        slots = titles(combo)
        assert any(cue in slots["tops"] for cue in ("len", "hoodie", "ni", "sweater"))
        assert "short" not in slots["bottoms"]
        assert any(cue in slots["shoes"] for cue in ("sneaker", "boot", "the thao", "co cao"))


class PlannerLLM:
    name = "gemini"

    def __init__(self):
        self.calls = 0

    async def generate_structured(self, **_):
        self.calls += 1
        return DynamicStylePlan(
            label="Grunge",
            base_theme="streetwear",
            tops=DynamicSlotQueries(strict="áo flannel grunge", medium="áo len rộng", broad="áo thun"),
            bottoms=DynamicSlotQueries(strict="grunge", medium="quần jean rách", broad="quần jean"),
            shoes=DynamicSlotQueries(strict="giày boot cổ cao", medium="giày sneaker cổ cao", broad="giày sneaker"),
        ), None


@pytest.mark.asyncio
async def test_unseen_prompt_uses_llm_tiers_and_drops_bare_aesthetic_labels():
    llm = PlannerLLM()
    search, engine = market_service(llm=llm)
    result = await engine.run(request(gender="male", style_query="grunge"))
    assert llm.calls == 1 and result.assistant_style == "streetwear" and result.assistant_style_label == "Grunge"
    keywords = [call.keyword for call in search.calls]
    assert "áo flannel nam" in keywords and "giày boot cổ cao nam" in keywords
    assert not any("grunge" in keyword for keyword in keywords)  # label stripped, label-only query rejected
    assert result.combos and not result.unavailable_slot_ids


@pytest.mark.asyncio
async def test_each_slot_falls_back_through_tiers_independently():
    # No cargo, no sneaker listing: tier 1 is empty for bottoms and shoes, the other slots are unaffected.
    search, engine = market_service()
    result = await engine.run(request(gender="male", style_query="streetwear"))
    tiers = next(step for step in result.trace if step.name == "search_styling_candidates").detail["tiers"]
    assert "bottoms:t1=0,t2=" in tiers and "shoes:t1=0" in tiers
    assert result.combos


@pytest.mark.asyncio
async def test_broad_tier_rescues_a_slot_but_keeps_guardrails():
    only_broad = [entry for entry in MARKET if entry.id not in {"u-sneaker", "w-sneaker"}] + [
        product("plain-sneaker", "shoes", "Giày sneaker nam", 300_000),
    ]
    search, engine = market_service(only_broad)
    req = request(gender="male", style_query="streetwear")
    result = await engine.run(req)
    assert "giày sneaker nam" in [call.keyword for call in search.calls]
    assert result.combos and not result.unavailable_slot_ids
    assert not any(item.product.id in KIDS_OR_UTILITY for combo in result.combos for item in combo.items)


@pytest.mark.asyncio
async def test_men_sport_budget_still_strict_with_market_listings():
    _, engine = market_service()
    result = await engine.run(request(gender="male", constraints={"occasion": "sport"}, style_query="under 1 million"))
    assert result.assistant_style == "sport" and result.assistant_budget == 1_000_000 and result.combos
    for combo in result.combos:
        assert combo.within_budget and combo.outfit_total <= 1_000_000
        ids = {item.product.id for item in combo.items}
        assert ids <= {"sport-tee", "sport-short", "run", "u-sneaker"}


@pytest.mark.parametrize(
    ("gender", "title", "kept"),
    [
        ("male", "Áo thun nam nữ unisex form rộng", True),
        ("male", "Áo thun boxy local brand", True),
        ("male", "Quần jean nam xanh đậm", True),
        ("male", "Áo croptop nữ", False),
        ("male", "Ao thun nu form rong", False),
        ("male", "Giày búp bê", False),
        ("male", "Quần jean bé trai", False),
        ("male", "Áo thun girls", False),
        ("female", "Áo thun nam nữ unisex", True),
        ("female", "Áo baby tee nữ", True),
        ("female", "Áo thun basic", True),
        ("female", "Áo thun nam cổ tròn", False),
        ("female", "Áo thun bé gái", False),
    ],
)
def test_gender_filter_blocks_opposite_and_kids_but_keeps_unisex(gender, title, kept):
    scope = StylingScope("casual", "casual", gender, None, False)
    assert (
        scope.accepts(
            product(
                "x",
                "tops" if title.startswith(("Áo", "Ao")) else "bottoms" if title.startswith("Quần") else "shoes",
                title,
                100_000,
            ),
            "tops" if title.startswith(("Áo", "Ao")) else "bottoms" if title.startswith("Quần") else "shoes",
        )
        is kept
    )


def test_hoodie_filed_as_outerwear_can_fill_the_top_slot():
    scope = StylingScope("streetwear", "casual", "male", None, False)
    assert scope.accepts(product("h", "outerwear", "Áo hoodie nỉ bông unisex nam nữ", 239_000), "tops")
    assert not scope.accepts(product("p", "outerwear", "Áo khoác phao nữ dáng dài", 459_000), "tops")


def test_styling_rejects_explicit_opposite_gender_despite_neutral_metadata():
    scope = StylingScope("casual", "casual", "male", None, False)
    assert not scope.accepts(product("w", "tops", "Áo thun nữ", 100_000, gender="unisex"), "tops")


@pytest.mark.asyncio
async def test_styling_uses_catalog_for_narrow_queries_and_live_for_missing_slot():
    from app.outfit.adapters.product_search import BPipelineProductSearch
    from app.pipeline.parallel_search import ParallelSearchResult
    from app.pipeline.ranking import RankingEngine
    from app.schemas.product import Product

    def stored(row):
        return Product(
            id=row.id,
            source=row.source,
            external_id=row.id,
            title=row.title,
            category=row.category,
            price=row.price,
            images=row.images,
            attributes=row.attributes,
            shop_name="test",
            url=f"https://shop.example/products/{row.id}",
        )

    class Catalog:
        async def search_products(self, *, query_terms, category, **kwargs):
            assert all("streetwear" not in query and not query.endswith(" nam") for query in query_terms)
            assert "gender" not in kwargs
            ids = {"boxy", "tui-hop", "kid-sandal"}
            return [stored(row) for row in MARKET if row.id in ids and row.category == category]

        async def query_structured(self, **kwargs):
            return []

    class Connectors:
        def __init__(self):
            self.calls = []

        async def search(self, intent, *, all_sources, **kwargs):
            assert all_sources and intent.category == "shoes" and intent.gender is None
            self.calls.append(intent)
            rows = [stored(row) for row in MARKET if row.id in {"dunk", "kid-sandal"}]
            return ParallelSearchResult(products=rows, failed_sources=[], cache_hit=False)

    connectors = Connectors()
    engine = ComposeService(
        BPipelineProductSearch(connectors, RankingEngine(), repo=Catalog()),
        None,
        MemoryJobStore(),
        SimpleNamespace(debug_trace=True),
    )
    result = await engine.run(request(gender="male", style_query="streetwear"))
    assert len(connectors.calls) == 1
    assert {item.product.id for item in result.combos[0].items} == {"boxy", "tui-hop", "dunk"}
    steps = [
        step.detail for step in result.trace if step.name == "search_styling_slot" and step.detail["slot"] == "shoes"
    ]
    assert steps[-1]["tier"] == 3 and steps[-1]["fetched"] == 2 and steps[-1]["after_gender"] == 1
