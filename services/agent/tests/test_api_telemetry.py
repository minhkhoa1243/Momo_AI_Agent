from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_api_telemetry_middleware_and_diagnostics_endpoints(tmp_path):
    settings = Settings(
        _env_file=None,
        app_env="local",
        local_sqlite_path=str(tmp_path / "telemetry_api.db"),
        gemini_api_key="",
        openai_api_key="",
    )
    app = create_app(settings=settings)
    with TestClient(app) as client:
        # 1. Run /v1/search
        r_search = client.post("/v1/search", json={"query": "áo thun", "fast_mode": True})
        assert r_search.status_code == 200

        # 2. Run /v1/outfit/compose
        r_compose = client.post(
            "/v1/outfit/compose",
            json={
                "items": [
                    {"id": "top1", "category": "tops", "locked": False},
                    {"id": "bot1", "category": "bottoms", "locked": False},
                ],
                "fast_mode": True,
                "include_flatlay": False,
            },
        )
        assert r_compose.status_code == 200

        # 3. Trigger a 404 on /v1/products/{product_id}
        r_404 = client.get("/v1/products/nonexistent-id-123")
        assert r_404.status_code == 404

        # 4. Inspect /v1/diagnostics/apis
        r_apis = client.get("/v1/diagnostics/apis")
        assert r_apis.status_code == 200
        apis_data = r_apis.json()
        metrics = apis_data["api_metrics"]
        assert metrics["total_requests"] >= 3
        assert metrics["total_errors"] >= 1
        by_route = {r["route"]: r for r in metrics["routes"]}
        assert "POST /v1/search" in by_route
        assert by_route["POST /v1/search"]["last_status"] == 200
        assert "POST /v1/outfit/compose" in by_route
        assert by_route["GET /v1/products/{product_id}"]["errors_4xx"] >= 1

        comp_health = apis_data["component_health"]
        assert "search" in comp_health
        assert "outfit_compose" in comp_health

        # 5. Inspect /v1/diagnostics/traces?component=search and ?component=outfit_compose
        r_tr_search = client.get("/v1/diagnostics/traces", params={"component": "search"})
        assert r_tr_search.status_code == 200
        assert r_tr_search.json()["count"] >= 1
        tr_item = r_tr_search.json()["traces"][0]
        assert tr_item["component"] == "search"
        assert "connector_stats" in tr_item
        assert "ranking_diagnostics" in tr_item

        r_tr_compose = client.get("/v1/diagnostics/traces", params={"component": "outfit_compose"})
        assert r_tr_compose.status_code == 200
        assert r_tr_compose.json()["count"] >= 1

        # 6. /health exposes api_metrics and component_health
        r_health = client.get("/health")
        assert r_health.status_code == 200
        h = r_health.json()
        assert h["api_metrics"]["total_requests"] >= 3
        assert "search" in h["component_health"]
        assert "outfit_compose" in h["component_health"]
