"""C10 — Đo thời gian render (bỏ qua cache) so với mục tiêu ≤ 40 giây; đo luôn flat-lay (mục tiêu < 3 giây).

    uv run python -m app.jobs.outfit.benchmark_render --runs 5
    uv run python -m app.jobs.outfit.benchmark_render --runs 3 --only bomber_nam_170_62

Render cloud có thể phát sinh chi phí. Chọn --runs nhỏ khi kiểm tra provider cloud.
In bảng p50/p95/max + thời gian trung bình từng bước (lấy từ trace) để biết chậm ở đâu.
"""

from __future__ import annotations

import argparse
import asyncio
import time
from collections import defaultdict

from app.outfit.mannequin import mannequin_id, match
from app.outfit.schemas import RenderRequest

from .common import boot, pct, table
from .scenarios import resolve_scenarios

TARGET_RENDER_S = 40
TARGET_FLATLAY_S = 3


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    if a.runs < 1:
        ap.error("--runs phải lớn hơn 0")
    c = await boot()
    render_ms, flat_ms, fails = [], [], 0
    step_ms: dict[str, list[float]] = defaultdict(list)
    for name, req, body in await resolve_scenarios(c, a.only):
        res = await c.compose.run(req)
        if not res.combos:
            raise SystemExit(f"{name}: không tạo được combo để đo")
        mid = mannequin_id(*match(body))
        combo = res.combos[0]
        for _ in range(a.runs):
            t0 = time.perf_counter()
            await c.flatlay.build(combo, force=True)
            flat_ms.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            job = await c.render.run_blocking(RenderRequest(combo=combo, mannequin_id=mid, force=True))
            render_ms.append((time.perf_counter() - t0) * 1000)
            fails += job.status != "done"
            for st in job.trace:
                step_ms[st.name].append(st.ms)
    rows = [
        {
            "đo": "render",
            "n": len(render_ms),
            "p50 ms": round(pct(render_ms, 50)),
            "p95 ms": round(pct(render_ms, 95)),
            "max ms": round(max(render_ms, default=0)),
            "mục tiêu": f"≤ {TARGET_RENDER_S}s",
            "đạt": max(render_ms, default=0) <= TARGET_RENDER_S * 1000 and fails == 0,
        },
        {
            "đo": "flat-lay",
            "n": len(flat_ms),
            "p50 ms": round(pct(flat_ms, 50)),
            "p95 ms": round(pct(flat_ms, 95)),
            "max ms": round(max(flat_ms, default=0)),
            "mục tiêu": f"< {TARGET_FLATLAY_S}s",
            "đạt": max(flat_ms, default=0) < TARGET_FLATLAY_S * 1000,
        },
    ]
    print(table(rows, ["đo", "n", "p50 ms", "p95 ms", "max ms", "mục tiêu", "đạt"]))
    print(f"\nRender lỗi: {fails}/{len(render_ms)}  · provider: {c.describe()['render_chain']}\n")
    print(
        table(
            [{"bước": k, "trung bình ms": round(sum(v) / len(v), 1), "n": len(v)} for k, v in step_ms.items()],
            ["bước", "trung bình ms", "n"],
        )
    )
    if not all(row["đạt"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
