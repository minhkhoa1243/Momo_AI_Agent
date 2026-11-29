"""Luồng đầy đủ mục 4.1 qua HTTP: upload → decompose → compose → mannequin → render → poll."""

import io
import time

from PIL import Image

from app.outfit.assets import draw_mannequin, draw_product
from app.outfit.providers.render import LocalCompositeRender


def outfit_png() -> bytes:
    m = draw_mannequin("male", "medium", "regular")
    r = LocalCompositeRender()
    return r._render(
        m,
        [
            ("tops", draw_product("tops", "white")),
            ("bottoms", draw_product("bottoms", "denim")),
            ("shoes", draw_product("shoes", "black")),
        ],
    )


def test_full_flow(client):
    assert client.get("/health").json()["status"] == "ok"
    cfg = client.get("/v1/outfit/config").json()
    assert cfg["vision"] == "heuristic" and cfg["render_chain"] == "local"

    up = client.post("/v1/outfit/dev/upload", files={"file": ("o.png", outfit_png(), "image/png")})
    assert up.status_code == 200, up.text
    image_url = up.json()["image_url"]

    dec = client.post("/v1/outfit/decompose", json={"image_url": image_url, "gender": "male"})
    assert dec.status_code == 200, dec.text
    items = dec.json()["items"]
    cats = [i["category"] for i in items]
    assert "tops" in cats and "bottoms" in cats
    assert all(i["image_url"] for i in items)  # mỗi món có ảnh cắt
    for it in items:
        it["locked"] = it["category"] == "tops"

    comp = client.post(
        "/v1/outfit/compose", json={"items": items, "gender": "male", "constraints": {"budget": 1_500_000}, "seed": 3}
    )
    assert comp.status_code == 200, comp.text
    combos = comp.json()["combos"]
    assert combos

    man = client.get("/v1/mannequins/match", params={"gender": "male", "height_cm": 170, "weight_kg": 62}).json()
    assert man["id"] == "male_medium_regular"

    start = client.post(
        "/v1/outfit/render",
        json={"combo_id": combos[0]["id"], "combo": combos[0], "mannequin_id": man["id"]},
    )
    assert start.status_code == 202, start.text
    rid = start.json()["render_id"]
    assert start.json()["fallback_flatlay_url"]

    job = None
    for _ in range(50):
        job = client.get(f"/v1/outfit/render/{rid}").json()
        if job["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert job["status"] == "done", job
    assert job["provider"] == "local"
    assert "Ảnh minh họa do AI" in job["ai_label"]
    img = client.get(job["image_url"].replace("http://testserver", ""))
    assert img.status_code == 200 and Image.open(io.BytesIO(img.content)).size[0] > 100

    # Lần 2 cùng combo + hình nhân → lấy từ cache
    again = client.post("/v1/outfit/render", json={"combo_id": combos[0]["id"], "mannequin_id": man["id"]}).json()
    assert again["status"] == "done" and again["cached"] is True


def test_errors_are_clear(client):
    r = client.post("/v1/outfit/decompose", json={"image_url": "http://testserver/static/khong-co.png"})
    assert r.status_code == 422
    r = client.post("/v1/outfit/render", json={"combo_id": "khong-co", "mannequin_id": "male_medium_regular"})
    assert r.status_code == 404
    assert client.get("/v1/outfit/render/khong-co").status_code == 404
