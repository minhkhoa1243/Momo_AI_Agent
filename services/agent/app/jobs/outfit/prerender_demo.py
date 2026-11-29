"""C11 — Render sẵn mọi combo của kịch bản demo để ngày pitch ảnh nằm sẵn trong cache cloud.

    uv run python -m app.jobs.outfit.prerender_demo                       # tất cả kịch bản
    uv run python -m app.jobs.outfit.prerender_demo --only bomber_nam_170_62 --force

Chạy lại sau MỖI lần đổi luật phối (rules.py), kho sản phẩm hay provider render — vì combo/khóa cache đổi.
Yêu cầu khi chạy trên cloud: JOB_STORE=upstash (cache dùng chung với service), STORAGE_PROVIDER=supabase.
"""

from __future__ import annotations

import argparse
import asyncio
import json

from app.outfit.mannequin import mannequin_id, match
from app.outfit.schemas import RenderRequest

from .common import boot, table
from .scenarios import resolve_scenarios


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--force", action="store_true", help="render lại dù đã có cache")
    a = ap.parse_args()
    c = await boot()
    rows, dump = [], []
    for name, req, body in await resolve_scenarios(c, a.only):
        res = await c.compose.run(req)
        if not res.combos:
            raise SystemExit(f"{name}: không tạo được combo để render")
        mid = mannequin_id(*match(body))
        for i, combo in enumerate(res.combos, 1):
            job = await c.render.run_blocking(RenderRequest(combo=combo, mannequin_id=mid, force=a.force))
            rows.append(
                {
                    "kịch bản": name,
                    "#": i,
                    "mannequin": mid,
                    "tổng": f"{combo.total_price:,}",
                    "điểm": combo.score.total,
                    "status": job.status,
                    "provider": job.provider or "-",
                    "cache": job.cached,
                    "ms": job.duration_ms,
                }
            )
            dump.append({"scenario": name, "combo": combo.model_dump(), "render": job.model_dump()})
        if res.relaxed_constraints:
            print(f"[{name}] nới tiêu chí: {res.relaxed_constraints}")
    print(table(rows, ["kịch bản", "#", "mannequin", "tổng", "điểm", "status", "provider", "cache", "ms"]))
    out = c.settings.local_data_dir / "reports" / "prerender.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(dump, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nChi tiết (kèm trace từng bước) → {out}")
    if any(row["status"] != "done" for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
