from __future__ import annotations

import json
from asyncio import run

from fastapi.testclient import TestClient

from app.config import Settings
from app.jobs.seed_demo import get_demo_products
from app.main import create_app
from app.schemas.product import ProductSource


def _make_client(tmp_path) -> TestClient:
    cfg = Settings(
        app_env="local",
        local_sqlite_path=str(tmp_path / "test_catalog.db"),
        gemini_api_key="",
        supabase_url="",
        upstash_redis_rest_url="",
    )
    app = create_app(cfg)
    return TestClient(app)


def test_health_and_autoseed(tmp_path):
    with _make_client(tmp_path) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["db_backend"] == "sqlite"
        assert data["catalog_count"] >= 35


def test_demo_search_and_price_comparison(tmp_path):
    """Verifies Hackathon Demo Step 2 & 3: bomber jacket under 500k + price compare + Best Selling flip."""
    with _make_client(tmp_path) as client:
        # Demo Step 2: top_rated bomber under 500k
        resp = client.post(
            "/v1/search",
            json={
                "query": "áo khoác bomber nam dưới 500k, đánh giá cao",
                "chips": ["top_rated"],
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] >= 3
        top_item = body["items"][0]
        assert top_item["price"] <= 500000
        assert "bomber" in top_item["title"].lower()

        # Verify at least one grouped item has cross-platform price comparison (Coolmate across Tiki/Shopee/Local Brand)
        compared = [it for it in body["items"] if it["price_comparison_summary"]]
        assert len(compared) >= 1
        assert "Từ " in compared[0]["price_comparison_summary"]
        assert len(compared[0]["other_offers"]) >= 2

        # Fetch price compare endpoint directly
        group_id = compared[0]["price_group_id"]
        cmp_resp = client.get(f"/v1/products/groups/{group_id}/compare")
        assert cmp_resp.status_code == 200
        offers = cmp_resp.json()["offers"]
        assert offers[0]["price"] <= offers[-1]["price"]

        # Demo Step 3: tick "best_selling" -> high-volume item rises to top
        resp_hot = client.post(
            "/v1/search",
            json={
                "query": "áo khoác bomber nam dưới 500k",
                "chips": ["best_selling"],
            },
        )
        assert resp_hot.status_code == 200
        hot_top = resp_hot.json()["items"][0]
        assert hot_top["sold_count"] >= 20000


def test_sse_chat_stream_and_clarify_branch(tmp_path):
    with _make_client(tmp_path) as client:
        # 1. Standard product search stream
        with client.stream(
            "POST",
            "/v1/chat/stream",
            json={"message": "áo khoác bomber nam dưới 500k, đánh giá cao"},
        ) as resp:
            assert resp.status_code == 200
            raw = "".join(resp.iter_text())
        assert "event: status" in raw
        assert "event: intent" in raw
        assert "event: products" in raw
        assert "event: token" in raw
        assert "event: done" in raw

        # 2. Ambiguous query -> clarify branch (max 1 question + quick replies)
        with client.stream(
            "POST",
            "/v1/chat/stream",
            json={"message": "tìm giúp mình một bộ đồ đi đám cưới"},
        ) as resp:
            assert resp.status_code == 200
            raw_clarify = "".join(resp.iter_text())
        assert "event: clarify" in raw_clarify
        assert "quick_replies" in raw_clarify

        # 3. Record click_out event & check unit economics endpoint
        ev = client.post(
            "/v1/events", json={"type": "click_out", "payload": {"product_id": "shopee:cm-bomber-olive-sp"}}
        )
        assert ev.status_code == 201
        metrics = client.get("/v1/metrics/unit-economics").json()
        assert metrics["metrics"]["counts"]["search"] >= 1
        assert metrics["metrics"]["counts"]["click_out"] >= 1
        assert isinstance(json.dumps(metrics), str)


def test_dress_search_keeps_scope_after_replying_to_a_legacy_chip(tmp_path):
    q = "Red party dress under 1 million"
    with _make_client(tmp_path) as client:
        product = get_demo_products()[0]
        dress = product.model_copy(
            update={
                "id": "tiki:scope-dress",
                "source": ProductSource.TIKI,
                "external_id": "scope-dress",
                "title": "Red party dress",
                "category": "dresses",
                "attributes": {"gender": "female", "color": "red"},
                "price": 450000,
            }
        )
        unrelated = dress.model_copy(
            update={
                "id": "tiki:scope-cleanser",
                "external_id": "scope-cleanser",
                "title": "Sữa Rửa Mặt NIVEA MEN Red",
                "attributes": {"gender": "male", "color": "red"},
                "price": 67000,
            }
        )
        run(client.app.state.container.repo.upsert_products([dress, unrelated]))
        search = client.post("/v1/search", json={"query": q, "locale": "en"}).json()
        assert search["intent"]["price_max"] == 1000000
        assert dress.id in {p["id"] for p in search["items"]}
        assert unrelated.id not in {p["id"] for p in search["items"]}

        previous = {**search["intent"], "price_max": None, "needs_clarification": True}
        reply = client.post(
            "/v1/chat/stream",
            json={"message": "Men · under 500k", "locale": "en", "previous_intent": previous},
        )
        events = {
            lines[0].removeprefix("event: "): json.loads(lines[1].removeprefix("data: "))
            for block in reply.text.strip().split("\n\n")
            if len(lines := block.splitlines()) >= 2
        }
        assert events["intent"]["category"] == "dresses"
        assert events["intent"]["price_max"] == 500000
        assert events["products"]["items"] == []
        assert "done" in events
