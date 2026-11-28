"""Tiện ích chung cho các job: dựng container, đảm bảo ảnh local, in bảng."""

from __future__ import annotations

import logging
import statistics

from app.outfit.assets import ensure_local_assets
from app.outfit.config import get_settings
from app.outfit.deps import OutfitContainer, build_container


async def boot(quiet: bool = True) -> OutfitContainer:
    s = get_settings()
    logging.basicConfig(
        level="WARNING" if quiet else s.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    c = build_container(s)
    if s.storage_provider == "local":
        await ensure_local_assets(c.storage, getattr(c.search, "products", []))
    return c


def table(rows: list[dict], cols: list[str]) -> str:
    """Bảng Markdown — dán thẳng vào issue/slide."""
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
    return "\n".join(out)


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[int(p) - 1]
