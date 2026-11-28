"""C5 — Tách nền + embedding ảnh sản phẩm, chạy như job cloud (GitHub Actions cron sau sync_catalog của B).

    uv run python -m app.jobs.outfit.embed_images --source fixtures            # local: kiểm tra embedder trên dữ liệu giả
    uv run --extra ml --extra cloud python -m app.jobs.outfit.embed_images --source supabase --limit 2000
    ... --force                                                                # tính lại tất cả (sau khi đổi IMAGE_EMBEDDER)

Supabase: chỉ xử lý sản phẩm có image_embedding IS NULL (idempotent). Ghi vector dạng chuỗi
"[0.1,0.2,...]" — PostgREST tự ép sang kiểu vector(512).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time

from app.outfit.adapters.product_search import FixtureProductSearch
from app.outfit.assets import ensure_local_assets
from app.outfit.deps import get_embedder
from app.outfit.providers.embedding import build_bg_remover, cosine

from .common import boot, table


async def from_fixtures(c, embedder, bg) -> None:
    prods = getattr(c.search, "products", None)
    if not prods:
        prods = FixtureProductSearch(image_url_for=lambda pid: c.storage.public_url(f"products/{pid}.png")).products
        if c.settings.storage_provider == "local":
            await ensure_local_assets(c.storage, prods)
    vecs: dict[str, list[float]] = {}
    for p in prods:
        img = await c.loader.load(p.images[0])
        vecs[p.id] = embedder.embed(bg.remove(img))
    out = c.settings.local_data_dir / "embeddings.json"
    out.write_text(json.dumps({"model": embedder.name, "dim": embedder.dim, "vectors": vecs}))
    # Kiểm tra nhanh: mỗi sản phẩm giống nhất với sản phẩm nào?
    rows = []
    for p in prods[:10]:
        best = max((q for q in prods if q.id != p.id), key=lambda q: cosine(vecs[p.id], vecs[q.id]))
        rows.append({"product": p.id, "giống nhất": best.id, "cosine": round(cosine(vecs[p.id], vecs[best.id]), 3)})
    print(table(rows, ["product", "giống nhất", "cosine"]))
    print(f"\nĐã ghi {len(vecs)} vector ({embedder.name}, {embedder.dim} chiều) → {out}")


async def from_supabase(c, embedder, bg, limit: int, force: bool) -> None:
    from supabase import create_client

    s = c.settings
    sb = create_client(s.supabase_url, s.supabase_service_role_key)
    q = sb.table("products").select("id,images")
    if not force:
        q = q.is_("image_embedding", "null")
    rows = q.limit(limit).execute().data
    ok = fail = 0
    t0 = time.perf_counter()
    for r in rows:
        try:
            if not r.get("images"):
                raise ValueError("không có ảnh")
            img = await c.loader.load(r["images"][0])
            vec = embedder.embed(bg.remove(img))
            payload = {
                "image_embedding": "[" + ",".join(f"{v:.6f}" for v in vec) + "]",
                "image_embedding_model": embedder.name,
            }
            sb.table("products").update(payload).eq("id", r["id"]).execute()
            ok += 1
        except Exception as e:  # 1 ảnh lỗi không dừng cả job
            fail += 1
            print(f"  lỗi {r['id']}: {e}")
    print(f"Xong: {ok} ok, {fail} lỗi, {time.perf_counter() - t0:.1f}s ({embedder.name})")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["fixtures", "supabase"], default="fixtures")
    ap.add_argument("--limit", type=int, default=2000)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    c = await boot()
    embedder, bg = get_embedder(), build_bg_remover(c.settings)
    if a.source == "fixtures":
        await from_fixtures(c, embedder, bg)
    else:
        await from_supabase(c, embedder, bg, a.limit, a.force)


if __name__ == "__main__":
    asyncio.run(main())
