"""Cloud Bootstrap & Readiness Verification CLI for Role B + Role C.

Run after configuring `.env` (or Railway / GitHub Secrets) to verify that every shared cloud
resource Role C and Role A depend on is live, migrated, and ready:
    uv run --extra cloud python -m app.jobs.bootstrap_cloud
    uv run --extra cloud python -m app.jobs.bootstrap_cloud --seed --init-mannequins
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from dataclasses import dataclass

from app.config import Settings, get_settings
from app.jobs.seed_demo import get_demo_products
from app.outfit.assets import draw_mannequin
from app.outfit.config import OutfitSettings
from app.outfit.config import get_settings as get_outfit_settings
from app.outfit.mannequin import all_specs, mannequin_id
from app.outfit.providers.loader import to_png_bytes
from app.outfit.providers.storage import build_storage
from app.providers.cache import build_cache_provider
from app.providers.database import build_catalog_repository
from app.providers.llm import build_llm_provider

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


@dataclass
class CheckResult:
    component: str
    status: str  # OK | WARN | FAIL
    detail: str


async def run_cloud_checks(
    b_cfg: Settings | None = None,
    c_cfg: OutfitSettings | None = None,
    seed: bool = False,
    init_mannequins: bool = False,
    probe_llm: bool = False,
) -> list[CheckResult]:
    b_cfg = b_cfg or get_settings()
    c_cfg = c_cfg or get_outfit_settings()
    results: list[CheckResult] = []

    # 1. Non-affiliate & Auth mode
    results.append(
        CheckResult(
            "mode",
            "OK",
            f"app_env={b_cfg.app_env}, non_affiliate={not b_cfg.enable_affiliate_connectors}, "
            f"agent_api_key={'SET' if b_cfg.agent_api_key else 'UNSET (local open)'}",
        )
    )

    # 2. Catalog Database (Supabase or SQLite)
    repo = build_catalog_repository(b_cfg)
    try:
        count = await repo.count_products()
        if seed and count == 0:
            seeded = await repo.upsert_products(get_demo_products())
            count = await repo.count_products()
            results.append(CheckResult("database", "OK", f"backend={repo.name}, seeded={seeded}, total={count}"))
        else:
            status = "OK" if repo.name == "supabase" else "WARN"
            note = "" if repo.name == "supabase" else " (local SQLite fallback; set SUPABASE_URL & KEY for cloud)"
            results.append(CheckResult("database", status, f"backend={repo.name}, products={count}{note}"))
    except Exception as exc:
        results.append(CheckResult("database", "FAIL", f"backend={repo.name} error: {exc}"))

    # 3. Supabase Outfit Tables & Storage Buckets (needed by Role C)
    if b_cfg.uses_supabase:
        try:
            from supabase import create_client

            sb = create_client(b_cfg.supabase_url, b_cfg.supabase_service_role_key)
            for tbl in ("products", "product_groups", "events", "mannequins", "outfits"):
                try:
                    r = sb.table(tbl).select("id", count="exact").limit(1).execute()
                    results.append(CheckResult(f"table:{tbl}", "OK", f"rows={r.count or 0}"))
                except Exception as exc:
                    results.append(
                        CheckResult(
                            f"table:{tbl}",
                            "FAIL",
                            f"missing or inaccessible ({exc}) — run migrations 001 & 002",
                        )
                    )

            buckets = {b.id for b in (sb.storage.list_buckets() or [])}
            for bucket in (c_cfg.supabase_bucket_public, c_cfg.supabase_bucket_uploads):
                if bucket in buckets:
                    results.append(CheckResult(f"bucket:{bucket}", "OK", "exists"))
                else:
                    results.append(
                        CheckResult(
                            f"bucket:{bucket}",
                            "FAIL",
                            "missing — run supabase/migrations/002_outfit.sql",
                        )
                    )

            if init_mannequins and c_cfg.supabase_bucket_public in buckets:
                storage = build_storage(c_cfg.model_copy(update={"storage_provider": "supabase"}))
                rows = []
                uploaded = 0
                for g, band, shape in all_specs():
                    mid = mannequin_id(g, band, shape)
                    path = f"mannequins/{mid}.png"
                    if not await storage.exists(path):
                        await storage.put(path, to_png_bytes(draw_mannequin(g, band, shape)), "image/png")
                        uploaded += 1
                    rows.append(
                        {
                            "id": mid,
                            "gender": g,
                            "height_band": band,
                            "body_shape": shape,
                            "image_url": storage.public_url(path),
                        }
                    )
                sb.table("mannequins").upsert(rows).execute()
                results.append(CheckResult("mannequins_init", "OK", f"24 rows upserted, {uploaded} new PNGs uploaded"))
        except Exception as exc:
            results.append(CheckResult("supabase_storage", "FAIL", str(exc)))
    else:
        results.append(
            CheckResult(
                "supabase_storage",
                "WARN",
                "SUPABASE_URL/KEY unset — Role C needs Supabase Storage (outfit-public, user-uploads) on cloud",
            )
        )

    # 4. Upstash Redis (shared by B search cache + C render job store)
    cache = build_cache_provider(b_cfg)
    try:
        test_key = "momo:bootstrap:healthcheck"
        await cache.set_json(test_key, {"ok": True}, ttl_seconds=30)
        got = await cache.get_json(test_key)
        ok = isinstance(got, dict) and got.get("ok") is True
        status = "OK" if (ok and cache.name == "upstash_redis") else ("WARN" if ok else "FAIL")
        note = "" if cache.name == "upstash_redis" else " (in-memory fallback; set UPSTASH_* for multi-worker Railway)"
        results.append(CheckResult("cache_and_jobstore", status, f"backend={cache.name}, roundtrip={ok}{note}"))
    except Exception as exc:
        results.append(CheckResult("cache_and_jobstore", "FAIL", str(exc)))

    # 5. Gemini & Render Keys (shared by B + C)
    llm = build_llm_provider(b_cfg)
    if b_cfg.uses_gemini and llm.name == "gemini":
        detail = (
            f"llm={b_cfg.gemini_model}, embed={b_cfg.gemini_embedding_model}({b_cfg.gemini_embedding_dimensions}d), "
            f"vision={c_cfg.effective_vision_model}, image={c_cfg.gemini_image_model or 'UNSET'}"
        )
        if probe_llm:
            vec = await llm.embed_text("áo khoác bomber nam")
            detail += f", embed_probe={'OK(' + str(len(vec)) + 'd)' if vec else 'FAIL'}"
        results.append(CheckResult("gemini", "OK", detail))
    elif b_cfg.uses_gemini:
        results.append(
            CheckResult(
                "gemini",
                "WARN",
                "GEMINI_API_KEY is set but google-genai is unavailable (install with `uv sync --extra cloud`)",
            )
        )
    else:
        results.append(CheckResult("gemini", "WARN", "GEMINI_API_KEY unset (running local heuristic fallback)"))

    results.append(
        CheckResult(
            "render_providers",
            "OK" if (c_cfg.gemini_image_model or c_cfg.fashn_api_key) else "WARN",
            f"chain={c_cfg.render_providers}, fashn={'SET' if c_cfg.fashn_api_key else 'UNSET'}",
        )
    )
    results.append(
        CheckResult(
            "non_affiliate_connectors",
            "OK",
            f"tiki_live={b_cfg.enable_live_tiki}, woocommerce_live={b_cfg.enable_live_woocommerce}, "
            f"serper={'SET' if b_cfg.serper_api_key else 'UNSET'}, "
            f"jina_reader={b_cfg.enable_jina_reader}",
        )
    )
    return results


def format_report(results: list[CheckResult]) -> str:
    lines = ["| Component | Status | Detail |", "|---|---|---|"]
    for r in results:
        lines.append(f"| `{r.component}` | **{r.status}** | {r.detail} |")
    return "\n".join(lines)


async def _main() -> None:
    ap = argparse.ArgumentParser(description="Verify and bootstrap shared cloud infrastructure for Role B + C")
    ap.add_argument("--seed", action="store_true", help="Seed curated demo products if catalog is empty")
    ap.add_argument("--init-mannequins", action="store_true", help="Upload 24 baseline mannequins to Supabase Storage")
    ap.add_argument("--probe-llm", action="store_true", help="Send 1 live embedding probe to Gemini API")
    args = ap.parse_args()
    results = await run_cloud_checks(
        seed=args.seed,
        init_mannequins=args.init_mannequins,
        probe_llm=args.probe_llm,
    )
    print(format_report(results))


if __name__ == "__main__":
    asyncio.run(_main())
