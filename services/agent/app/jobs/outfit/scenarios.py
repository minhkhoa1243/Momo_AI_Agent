"""Đọc kịch bản demo (fixtures/demo_scenarios.json) thành ComposeRequest + BodyProfile."""

from __future__ import annotations

import json
from pathlib import Path

import app.outfit
from app.outfit.adapters.product_search import FixtureProductSearch
from app.outfit.assets import draw_product
from app.outfit.providers.loader import to_png_bytes
from app.outfit.schemas import BodyProfile, CandidateQuery, ComposeConstraints, ComposeRequest, GarmentItem

SCENARIOS = Path(app.outfit.__file__).resolve().parent / "fixtures" / "demo_scenarios.json"


def selected_scenarios(names: list[str] | None) -> list[dict]:
    all_scenarios = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    if not all_scenarios:
        raise SystemExit("Không có kịch bản outfit để chạy")
    wanted = set(names or [])
    missing = wanted - {scenario["name"] for scenario in all_scenarios}
    if missing:
        raise SystemExit(f"Không tìm thấy kịch bản: {', '.join(sorted(missing))}")
    return [scenario for scenario in all_scenarios if not wanted or scenario["name"] in wanted]


async def resolve_scenarios(c, names: list[str] | None = None) -> list[tuple[str, ComposeRequest, BodyProfile]]:
    """Load demo scenarios for BOTH fixtures and live `b_pipeline` product search."""
    direct_products = {p.id: p for p in getattr(c.search, "products", [])}
    fixture_fallback = FixtureProductSearch(image_url_for=lambda pid: c.storage.public_url(f"products/{pid}.png"))
    fixture_map = {p.id: p for p in fixture_fallback.products}

    out = []
    for sc in selected_scenarios(names):
        body = BodyProfile.model_validate(sc["body"])
        items = []
        for raw in sc["items"]:
            raw = dict(raw)
            pid = raw.pop("product_id", None)
            if pid:
                prod = direct_products.get(pid)
                if prod is None and getattr(c.search, "name", "") == "b_pipeline":
                    # Resolve a real product from B's live catalog matching the scenario's locked slot
                    cands = await c.search.search(
                        CandidateQuery(
                            category=raw["category"],
                            gender=body.gender,
                            color=raw.get("color"),
                            style=raw.get("style"),
                            limit=5,
                        )
                    )
                    if cands:
                        prod = cands[0]
                if prod is None and pid in fixture_map:
                    prod = fixture_map[pid]
                    path = f"products/{prod.id}.png"
                    if not await c.storage.exists(path):
                        img = draw_product(prod.category, prod.attributes.get("color") or "black", prod.title)
                        await c.storage.put(path, to_png_bytes(img), "image/png")
                if prod is None:
                    raise SystemExit(f"{sc['name']}: product_id {pid} không có trong nguồn sản phẩm hiện tại")
                raw["product"] = prod
                raw["image_url"] = prod.images[0] if prod.images else None
            items.append(GarmentItem.model_validate(raw))
        req = ComposeRequest(
            items=items,
            constraints=ComposeConstraints.model_validate(sc["constraints"]),
            gender=body.gender,
            seed=sc.get("seed"),
            num_combos=sc.get("num_combos", 3),
        )
        out.append((sc["name"], req, body))
    return out


def load_scenarios(c, names: list[str] | None = None) -> list[tuple[str, ComposeRequest, BodyProfile]]:
    """Synchronous scenario loader (kept for backwards compatibility when using FixtureProductSearch)."""
    products = {p.id: p for p in getattr(c.search, "products", [])}
    if not products:
        products = {
            p.id: p
            for p in FixtureProductSearch(
                image_url_for=lambda pid: c.storage.public_url(f"products/{pid}.png")
            ).products
        }
    out = []
    for sc in json.loads(SCENARIOS.read_text(encoding="utf-8")):
        if names and sc["name"] not in names:
            continue
        items = []
        for raw in sc["items"]:
            raw = dict(raw)
            pid = raw.pop("product_id", None)
            if pid:
                if pid not in products:
                    raise SystemExit(f"{sc['name']}: product_id {pid} không có trong nguồn sản phẩm hiện tại")
                raw["product"] = products[pid]
                raw["image_url"] = products[pid].images[0] if products[pid].images else None
            items.append(GarmentItem.model_validate(raw))
        body = BodyProfile.model_validate(sc["body"])
        req = ComposeRequest(
            items=items,
            constraints=ComposeConstraints.model_validate(sc["constraints"]),
            gender=body.gender,
            seed=sc.get("seed"),
            num_combos=sc.get("num_combos", 3),
        )
        out.append((sc["name"], req, body))
    return out
