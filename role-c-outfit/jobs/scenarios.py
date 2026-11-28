"""Đọc kịch bản demo (fixtures/demo_scenarios.json) thành ComposeRequest + BodyProfile."""

from __future__ import annotations

import json
from pathlib import Path

import app.outfit
from app.outfit.schemas import BodyProfile, ComposeConstraints, ComposeRequest, GarmentItem

SCENARIOS = Path(app.outfit.__file__).resolve().parent / "fixtures" / "demo_scenarios.json"


def load_scenarios(c, names: list[str] | None = None) -> list[tuple[str, ComposeRequest, BodyProfile]]:
    products = {p.id: p for p in getattr(c.search, "products", [])}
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
