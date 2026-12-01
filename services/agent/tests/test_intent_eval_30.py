from __future__ import annotations

import json
from pathlib import Path

from app.pipeline.intent_parser import IntentParser
from app.providers.llm import LLMProvider, LocalHeuristicProvider, TokenUsage
from app.schemas.intent import ClarifyQuestion, ParsedIntent
from app.schemas.product import ProductSource

EVAL_FILE = Path(__file__).resolve().parents[3] / "eval" / "eval_queries.json"


def test_30_eval_queries_intent_accuracy():
    """B6 & B14 Acceptance Gate: must accurately parse at least 27/30 queries in eval/eval_queries.json."""
    queries = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    assert len(queries) == 30

    parser = IntentParser(llm=LocalHeuristicProvider())
    passed = 0
    failures: list[str] = []

    for case in queries:
        intent = parser.parse_deterministic(case["query"], locale=case.get("locale", "vi"))
        exp = case["expected"]
        errs: list[str] = []

        if "needs_clarification" in exp and intent.needs_clarification != exp["needs_clarification"]:
            errs.append(f"clarify={intent.needs_clarification} != {exp['needs_clarification']}")
        if "category" in exp and intent.category != exp["category"]:
            errs.append(f"category={intent.category} != {exp['category']}")
        if "gender" in exp and intent.gender != exp["gender"]:
            errs.append(f"gender={intent.gender} != {exp['gender']}")
        if "color" in exp and intent.color != exp["color"]:
            errs.append(f"color={intent.color} != {exp['color']}")
        if "material" in exp and intent.material != exp["material"]:
            errs.append(f"material={intent.material} != {exp['material']}")
        if "brand" in exp and intent.brand != exp["brand"]:
            errs.append(f"brand={intent.brand} != {exp['brand']}")
        if "price_min" in exp and intent.price_min != exp["price_min"]:
            errs.append(f"price_min={intent.price_min} != {exp['price_min']}")
        if "price_max" in exp and intent.price_max != exp["price_max"]:
            errs.append(f"price_max={intent.price_max} != {exp['price_max']}")
        if "chips" in exp:
            got_chips = {c.value for c in intent.chips}
            for ch in exp["chips"]:
                if ch not in got_chips:
                    errs.append(f"missing chip {ch} (got {got_chips})")
        if "include_sources" in exp:
            got_inc = {s.value for s in intent.include_sources}
            for src in exp["include_sources"]:
                if src not in got_inc:
                    errs.append(f"missing include_source {src}")
        if "exclude_sources" in exp:
            got_exc = {s.value for s in intent.exclude_sources}
            for src in exp["exclude_sources"]:
                if src not in got_exc:
                    errs.append(f"missing exclude_source {src}")

        if not errs:
            passed += 1
        else:
            failures.append(f"{case['id']}: {'; '.join(errs)}")

    assert passed >= 27, f"Passed only {passed}/30 queries. Failures:\n" + "\n".join(failures)


def test_multiturn_query_refinement():
    """Overview §3.1: follow-up messages refine previous_intent instead of restarting from scratch."""
    parser = IntentParser(llm=LocalHeuristicProvider())
    first = parser.parse_deterministic("áo khoác bomber nam màu rêu dưới 500k")
    refined = parser.parse_deterministic("màu đen thôi", previous_intent=first.model_dump(mode="json"))

    assert refined.is_refinement is True
    assert refined.category == "outerwear"
    assert refined.gender == "male"
    assert refined.color == "black"
    assert refined.price_max == 500000


def test_party_dress_and_clarification_reply_keep_search_scope():
    parser = IntentParser(llm=LocalHeuristicProvider())
    first = parser.parse_deterministic("Red party dress under 1 million", locale="en")
    assert first.category == "dresses"
    assert first.color == "red"
    assert first.price_max == 1_000_000
    assert not first.needs_clarification

    # A user may click a chip from a conversation created before the price parser was fixed.
    previous = first.model_dump(mode="json")
    previous.update(needs_clarification=True, price_max=None)
    replied = parser.parse_deterministic("Men · under 500k", locale="en", previous_intent=previous)
    assert replied.is_refinement
    assert replied.category == "dresses"
    assert replied.color == "red"
    assert replied.occasion == "party"
    assert replied.gender == "male"
    assert replied.price_max == 500_000
    assert replied.keywords_vi == first.keywords_vi

    assert parser.parse_deterministic("tìm một bộ đồ đi đám cưới").category is None
    assert parser.parse_deterministic("chân váy đen nữ").category == "bottoms"


def test_possessive_english_gender_and_conversational_stopwords():
    parser = IntentParser(llm=LocalHeuristicProvider())
    jeans = parser.parse_deterministic("Men's straight black jeans", locale="en")
    assert jeans.gender == "male"
    assert jeans.category == "bottoms"
    assert jeans.color == "black"
    assert "Men's" not in jeans.keywords_vi
    assert "quan jean" in jeans.keywords_vi

    vague = parser.parse_deterministic("nào ok bạn")
    assert vague.needs_clarification is True
    assert vague.keywords_vi == []

    after_chip = parser.parse_deterministic(
        "Men · under 500k",
        locale="en",
        previous_intent=vague.model_dump(mode="json"),
    )
    assert after_chip.gender == "male"
    assert after_chip.price_max == 500_000
    assert after_chip.keywords_vi == []


def test_english_well_reviewed_query_sets_top_rated_without_keyword_noise():
    parser = IntentParser(llm=LocalHeuristicProvider())
    intent = parser.parse_deterministic("Men’s bomber jacket under 500k, well reviewed", locale="en")

    assert intent.category == "outerwear"
    assert intent.gender == "male"
    assert intent.price_max == 500_000
    assert intent.material is None
    assert [chip.value for chip in intent.chips] == ["top_rated"]
    assert intent.keywords_vi == ["bomber jacket", "bomber", "jacket"]
    assert intent.keywords_en == ["bomber jacket"]

    for phrase in ("well-reviewed", "well rated", "highly rated", "good reviews"):
        parsed = parser.parse_deterministic(f"men's bomber under 500k, {phrase}", locale="en")
        assert any(chip.value == "top_rated" for chip in parsed.chips), phrase


def test_rule_detected_top_rated_chip_is_merged_with_llm_intent():
    class _IntentWithoutChipLLM(LLMProvider):
        name = "test"

        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            return (
                ParsedIntent(
                    raw_query="Men's bomber jacket under 500k, well reviewed",
                    locale="en",
                    category="outerwear",
                    gender="male",
                    price_max=500_000,
                ),
                TokenUsage(model=self.name),
            )

        async def generate_text(self, prompt, system_instruction="", temperature=0.3):
            return None, TokenUsage(model=self.name)

        async def embed_text(self, text):
            return None

    import asyncio

    intent, _ = asyncio.run(
        IntentParser(_IntentWithoutChipLLM()).parse(
            "Men's bomber jacket under 500k, well reviewed",
            locale="en",
        )
    )
    assert [chip.value for chip in intent.chips] == ["top_rated"]


async def test_explicit_shorts_query_keeps_budget_and_skips_unnecessary_clarification():
    class ClarifyingLLM(LocalHeuristicProvider):
        async def generate_structured(self, prompt, response_model, system_instruction="", temperature=0.1):
            return (
                ParsedIntent(
                    raw_query="quần dài",
                    category="bottoms",
                    price_max=600_000,
                    material="linen",
                    needs_clarification=True,
                    clarify=ClarifyQuestion(question="Nam hay nữ?", reason="missing_gender", quick_replies=[]),
                ),
                TokenUsage(),
            )

    query = "Tìm quần đùi dưới 500k"
    intent, _ = await IntentParser(ClarifyingLLM()).parse(query)
    assert intent.raw_query == query
    assert intent.price_max == 500_000
    assert intent.material is None
    assert not intent.needs_clarification
    assert intent.clarify is None


def test_marketplace_list_and_follow_up_keep_product_and_budget():
    parser = IntentParser(LocalHeuristicProvider())
    first = parser.parse_deterministic("Quần đùi dưới 500k trên Shopee, TikTok Shop và Lazada")
    assert first.category == "bottoms"
    assert first.price_max == 500_000
    assert first.include_sources == [ProductSource.SHOPEE, ProductSource.TIKTOK_SHOP, ProductSource.LAZADA]
    assert "Shopee" not in first.keywords_vi

    next_intent = parser.parse_deterministic(
        "Thử ở Lazada, không tìm ở TikTok Shop",
        previous_intent=first.model_dump(mode="json"),
    )
    assert next_intent.is_refinement
    assert next_intent.category == first.category
    assert next_intent.price_max == first.price_max
    assert next_intent.keywords_vi == first.keywords_vi
    assert next_intent.include_sources == [ProductSource.LAZADA]
    assert next_intent.exclude_sources == [ProductSource.TIKTOK_SHOP]
