"""Regression tests for chat issues found while testing production on 2026-12-03."""

from __future__ import annotations

from app.connectors.serper_shopping import _parse_count, _parse_rating
from app.pipeline.agent_runtime import _history_snippet, strip_internal_product_ids
from app.pipeline.intent_parser import IntentParser


def test_accented_vietnamese_word_is_not_dropped_as_english_stopword():
    intent = IntentParser(llm=None).parse_deterministic("tai nghe bluetooth chống ồn dưới 1 triệu")
    assert intent.keywords_vi[0] == "tai nghe bluetooth chống ồn"


def test_plain_english_filler_is_still_dropped():
    intent = IntentParser(llm=None).parse_deterministic("áo thun for men on sale")
    assert "on" not in intent.keywords_vi[0].split()
    assert "for" not in intent.keywords_vi[0].split()


def test_serper_rating_and_count_parsing():
    assert _parse_rating("4,7") == 4.7
    assert _parse_rating("4.7") == 4.7
    assert _parse_rating("9") is None
    assert _parse_rating(None) is None
    assert _parse_count("1,234") == 1234
    assert _parse_count("1.2K") == 1200
    assert _parse_count("3,4 N") == 3400
    assert _parse_count(None) == 0


def test_internal_product_ids_are_removed_from_replies():
    reply = "* **Gian hàng:** Lazada Vietnam (`lazada:serper-1148709150767235443`)"
    assert strip_internal_product_ids(reply) == "* **Gian hàng:** Lazada Vietnam"
    assert strip_internal_product_ids("giá 225.000đ, tỉ lệ 1:2") == "giá 225.000đ, tỉ lệ 1:2"


def test_history_snippet_keeps_shown_products_list():
    content = "x" * 500 + "\n[Sản phẩm đã hiện: #1 Tai nghe A — 69.000đ; #3 Tai nghe C — 28.000đ]"
    snippet = _history_snippet(content, 100)
    assert snippet.startswith("x" * 100)
    assert "#3 Tai nghe C" in snippet
    assert _history_snippet("ngắn", 100) == "ngắn"


def test_new_source_is_not_promoted_when_its_match_is_weak():
    from datetime import UTC, datetime

    from app.pipeline.ranking import cover_product_sources
    from app.schemas.product import ProductCard, ProductSource

    def card(cid, source, score):
        return ProductCard(
            id=cid,
            source=source,
            external_id=cid,
            title=cid,
            category="accessories",
            price=100_000,
            shop_name="Shop",
            url=f"https://example.test/{cid}",
            relevance_score=score,
            fetched_at=datetime.now(UTC),
        )

    cards = [
        card("tai-nghe-1", ProductSource.TIKTOK_SHOP, 0.9),
        card("tai-nghe-2", ProductSource.TIKTOK_SHOP, 0.85),
        card("tai-nghe-3", ProductSource.LAZADA, 0.8),
        card("that-lung", ProductSource.LOCAL_BRAND, 0.2),
    ]
    ordered = [c.id for c in cover_product_sources(cards, 3)]
    assert ordered == ["tai-nghe-1", "tai-nghe-3", "tai-nghe-2"]
