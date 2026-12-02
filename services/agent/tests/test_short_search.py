from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from app.pipeline.intent_parser import IntentParser
from app.pipeline.ranking import RankingEngine
from app.providers.llm import LocalHeuristicProvider, TokenUsage
from app.schemas.intent import ClarifyQuestion, ParsedIntent
from app.schemas.product import Product, ProductSource


def _sample_catalog() -> list[Product]:
    now = datetime.now(UTC)
    return [
        Product(
            id="p-bomber",
            source=ProductSource.TIKI,
            external_id="1",
            title="Áo Khoác Bomber Nam Gió 2 Lớp",
            brand="4MEN",
            category="outerwear",
            attributes={"gender": "male", "color": "olive"},
            price=289_000,
            rating=4.7,
            rating_count=412,
            sold_count=1200,
            shop_name="4MEN Official",
            url="https://example.test/p1",
            images=["https://example.test/p1.jpg"],
            fetched_at=now,
        ),
        Product(
            id="p-thun",
            source=ProductSource.SHOPEE,
            external_id="2",
            title="Áo Thun Cotton Basic Trắng Unisex",
            brand="Coolmate",
            category="tops",
            attributes={"gender": "unisex", "color": "white"},
            price=149_000,
            rating=4.8,
            rating_count=800,
            sold_count=5400,
            shop_name="Coolmate Official",
            url="https://example.test/p2",
            images=["https://example.test/p2.jpg"],
            fetched_at=now,
        ),
        Product(
            id="p-sneaker",
            source=ProductSource.LAZADA,
            external_id="3",
            title="Giày Sneaker Trắng Cổ Thấp Nữ",
            brand="Biti's",
            category="shoes",
            attributes={"gender": "female", "color": "white"},
            price=650_000,
            rating=4.8,
            rating_count=310,
            sold_count=980,
            shop_name="Biti's Official",
            url="https://example.test/p3",
            images=["https://example.test/p3.jpg"],
            fetched_at=now,
        ),
        Product(
            id="p-dress",
            source=ProductSource.SHOPEE,
            external_id="4",
            title="Váy Midi Đen Dáng Chữ A Thanh Lịch",
            brand="Elpis",
            category="dresses",
            attributes={"gender": "female", "color": "black"},
            price=790_000,
            rating=4.9,
            rating_count=290,
            sold_count=840,
            shop_name="Elpis Official",
            url="https://example.test/p4",
            images=["https://example.test/p4.jpg"],
            fetched_at=now,
        ),
        Product(
            id="p-bag",
            source=ProductSource.TIKI,
            external_id="5",
            title="Túi Tote Canvas Đeo Vai Đi Học",
            brand="Degrey",
            category="bags",
            attributes={"gender": "unisex", "color": "beige"},
            price=180_000,
            rating=4.6,
            rating_count=150,
            sold_count=620,
            shop_name="Degrey Official",
            url="https://example.test/p5",
            images=["https://example.test/p5.jpg"],
            fetched_at=now,
        ),
    ]


def test_short_queries_search_directly_without_unnecessary_clarification():
    parser = IntentParser(llm=LocalHeuristicProvider())
    ranking = RankingEngine()
    catalog = _sample_catalog()

    short_cases = [
        ("áo khoác", "outerwear"),
        ("jacket", "outerwear"),
        ("áo phông", "tops"),
        ("áo", "tops"),
        ("giày", "shoes"),
        ("shoes", "shoes"),
        ("váy", "dresses"),
        ("dress", "dresses"),
        ("túi", "bags"),
        ("bag", "bags"),
    ]
    for query, expected_category in short_cases:
        intent = parser.parse_deterministic(query)
        assert intent.category == expected_category, query
        assert intent.needs_clarification is False, f"Short query '{query}' should search directly"
        cards = ranking.rank(catalog, intent)
        assert len(cards) >= 1, f"Short query '{query}' returned 0 cards"
        assert all(c.category == expected_category for c in cards), query


def test_llm_cannot_force_clarification_on_short_direct_product_query():
    class _OverClarifyingLLM(LocalHeuristicProvider):
        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            return (
                ParsedIntent(
                    raw_query="áo khoác",
                    category="outerwear",
                    needs_clarification=True,
                    clarify=ClarifyQuestion(question="Nam hay nữ?", reason="missing_gender", quick_replies=[]),
                ),
                TokenUsage(model="mock"),
            )

    intent, _ = asyncio.run(IntentParser(_OverClarifyingLLM()).parse("áo khoác"))
    assert intent.category == "outerwear"
    assert intent.needs_clarification is False
    assert intent.clarify is None


def test_semantic_vector_match_survives_ranking_with_zero_lexical_overlap(tmp_path):
    from app.connectors.catalog import IndexedCatalogConnector
    from app.providers.database import LocalSQLiteCatalogRepo

    class _FakeEmbedLLM(LocalHeuristicProvider):
        async def embed_text(self, text: str) -> list[float] | None:
            return [1.0, 0.0, 0.0, 0.0]

    repo = LocalSQLiteCatalogRepo(tmp_path / "semantic.db")
    now = datetime.now(UTC)
    semantic_hit = Product(
        id="local_brand:linen-1",
        source=ProductSource.LOCAL_BRAND,
        external_id="linen-1",
        title="Áo Sơ Mi Linen Trắng Form Rộng",
        brand="Routine",
        category="tops",
        attributes={"gender": "unisex", "color": "white", "material": "linen"},
        price=390_000,
        rating=4.8,
        rating_count=120,
        sold_count=450,
        shop_name="Routine Official",
        url="https://example.test/linen-1",
        images=["https://example.test/linen-1.jpg"],
        text_embedding=[0.98, 0.1, 0.0, 0.0],
        fetched_at=now,
    )
    unrelated = Product(
        id="local_brand:wool-2",
        source=ProductSource.LOCAL_BRAND,
        external_id="wool-2",
        title="Áo Len Dày Cổ Lọ Mùa Đông",
        brand="Routine",
        category="tops",
        attributes={"gender": "unisex", "color": "black", "material": "wool"},
        price=450_000,
        rating=4.9,
        rating_count=500,
        sold_count=2000,
        shop_name="Routine Official",
        url="https://example.test/wool-2",
        images=["https://example.test/wool-2.jpg"],
        text_embedding=[0.0, 1.0, 0.0, 0.0],
        fetched_at=now,
    )
    asyncio.run(repo.upsert_products([semantic_hit, unrelated]))

    connector = IndexedCatalogConnector(repo=repo, llm=_FakeEmbedLLM())
    # Query shares ZERO distinctive lexical words with "Áo Sơ Mi Linen Trắng Form Rộng"
    intent = ParsedIntent(
        raw_query="đồ thoáng mát dễ chịu mùa hè",
        locale="vi",
        category=None,
        keywords_vi=["thoáng mát dễ chịu mùa hè"],
    )
    retrieved = asyncio.run(connector.search(intent))
    assert retrieved and retrieved[0].id == "local_brand:linen-1"
    assert retrieved[0].semantic_score is not None and retrieved[0].semantic_score > 0.9

    cards = RankingEngine().rank(retrieved, intent)
    assert len(cards) == 1
    assert cards[0].id == "local_brand:linen-1"
    assert cards[0].relevance_score >= 0.75


def test_stress_test_regressions_fixed():
    parser = IntentParser(llm=LocalHeuristicProvider())
    ranking = RankingEngine()
    catalog = _sample_catalog()

    # 1. Vietnamese homograph collisions: 'đồ' != 'đỏ', 'đến' != 'đen'
    beach = parser.parse_deterministic("đồ mặc đi biển mát mẻ")
    assert beach.color is None
    price_range = parser.parse_deterministic("áo khoác nam giá từ 100k đến 500k")
    assert price_range.color is None
    assert price_range.price_min == 100_000 and price_range.price_max == 500_000

    # 2. Brand word boundary: 'sweater' must NOT match 'Swe'
    sw = parser.parse_deterministic("sweater")
    assert sw.brand is None and sw.category == "tops"

    # 3. Color negation: 'không phải màu đen' excludes black instead of filtering FOR black
    neg = parser.parse_deterministic("váy không phải màu đen")
    assert neg.color is None and "black" in neg.exclude_colors
    assert ranking.rank(catalog, neg) == []  # only dress in sample catalog is black

    # 4. Vietnamese shorthand price '1tr5' & bare price '500k'
    sh = parser.parse_deterministic("áo khoác dưới 1tr5")
    assert sh.price_max == 1_500_000
    assert "1tr5" not in sh.keywords_vi
    bare = parser.parse_deterministic("áo thun 500k")
    assert bare.price_max == 500_000

    # 5. Typos & compound words: 'bombr', 'snekers', 'ao somi', 'giay the thao'
    assert parser.parse_deterministic("bombr nam").category == "outerwear"
    assert parser.parse_deterministic("snekers trang").category == "shoes"
    assert parser.parse_deterministic("ao somi trang").category == "tops"
    sport_shoes = parser.parse_deterministic("giay the thao")
    assert sport_shoes.category == "shoes"
    assert len(ranking.rank(catalog, sport_shoes)) >= 1

    # 6. Multi-item query returns items from both categories instead of 0
    multi = parser.parse_deterministic("áo thun và giày sneaker dưới 800k")
    assert multi.category is None
    multi_cards = ranking.rank(catalog, multi)
    assert {c.category for c in multi_cards} >= {"tops", "shoes"}

    # 7. Expanded brands & 1-char noise guard
    assert parser.parse_deterministic("Zara").brand == "Zara"
    assert parser.parse_deterministic("MLB").brand == "MLB"
    assert ranking.rank(catalog, parser.parse_deterministic("a")) == []


def test_supabase_guest_user_id_coerced_and_telemetry_never_breaks_stream():
    from app.config import Settings
    from app.providers.database import SupabaseCatalogRepo
    from app.providers.observability import ObservabilityService

    assert SupabaseCatalogRepo._coerce_event_user_id("guest:2863f42f-dcac-4163-9b1d-bc4b2a42563d") is None
    assert (
        SupabaseCatalogRepo._coerce_event_user_id("2863f42f-dcac-4163-9b1d-bc4b2a42563d")
        == "2863f42f-dcac-4163-9b1d-bc4b2a42563d"
    )
    assert SupabaseCatalogRepo._coerce_event_user_id("anonymous") is None

    class _FailingRepo:
        async def record_event(self, *args, **kwargs):
            raise RuntimeError("22P02 simulated DB error")

    obs = ObservabilityService(Settings(_env_file=None), _FailingRepo())  # type: ignore[arg-type]
    # Must not raise
    asyncio.run(obs.log_search("t1", "áo khoác", 120, 1, 5, [], user_id="guest:123"))


def test_conversational_and_profanity_messages_skip_product_search():
    parser = IntentParser(llm=LocalHeuristicProvider())
    prev = {"category": "outerwear", "gender": "male", "keywords_vi": ["áo khoác"]}

    for msg, expected_locale in [
        ("Ok k", "vi"),
        ("Má mày", "vi"),
        ("cảm ơn bạn", "vi"),
        ("hello", "en"),
    ]:
        intent = parser.parse_deterministic(msg, locale="en", previous_intent=prev)
        assert intent.is_conversational is True, f"'{msg}' should be conversational"
        assert intent.locale == expected_locale, f"'{msg}' locale mismatch"
        assert intent.category is None
        assert intent.needs_clarification is False
        assert intent.conversational_reply
