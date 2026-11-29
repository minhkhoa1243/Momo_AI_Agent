from __future__ import annotations

import json
from pathlib import Path

from app.pipeline.intent_parser import IntentParser
from app.providers.llm import LocalHeuristicProvider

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


def test_clarification_reply_and_source_switch_keep_product_context():
    parser = IntentParser(llm=LocalHeuristicProvider())
    first = parser.parse_deterministic("giày sneaker trắng dưới 600k chỉ Shopee")
    assert first.locale == "vi"
    assert first.clarify is not None and first.clarify.reason == "missing_gender"

    answered = parser.parse_deterministic("Nữ", previous_intent=first.model_dump(mode="json"))
    assert not answered.needs_clarification
    assert answered.category == "shoes"
    assert answered.gender == "female"
    assert answered.color == "white"
    assert answered.price_max == 600000

    switched = parser.parse_deterministic("chỉ xem Tiki", previous_intent=answered.model_dump(mode="json"))
    assert switched.category == "shoes"
    assert switched.include_sources == ["tiki"]


def test_wedding_clarification_reply_preserves_occasion_and_price_range():
    parser = IntentParser(llm=LocalHeuristicProvider())
    first = parser.parse_deterministic("tìm giúp mình một bộ đồ đi đám cưới")
    assert first.clarify is not None and first.clarify.reason == "missing_gender_and_budget"
    assert first.category is None
    assert first.color is None
    answered = parser.parse_deterministic("Nữ · 500k–1 triệu", previous_intent=first.model_dump(mode="json"))
    assert answered.occasion == "party"
    assert answered.gender == "female"
    assert answered.price_min == 500000
    assert answered.price_max == 1000000
    assert not answered.needs_clarification
