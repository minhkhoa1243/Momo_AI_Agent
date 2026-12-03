from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import sqlite3
import time
import uuid
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import Settings
from app.schemas.product import MatchType, Product, ProductGroup, ProductSource
from app.search_constraints import brand_evidence, brand_key, fold_text

logger = logging.getLogger(__name__)


normalize_vi = fold_text


def _brand_filter_value(value: str) -> str | None:
    return value if re.fullmatch(r"[^%_*\\]{1,100}", value) else None


class CatalogRepository(ABC):
    name: str = "abstract"

    @abstractmethod
    async def upsert_products(self, products: list[Product]) -> int:
        """Insert or update products keyed by (source, external_id)."""

    @abstractmethod
    async def search_products(
        self,
        query_terms: list[str],
        category: str | None = None,
        sources: list[ProductSource] | None = None,
        exclude_sources: list[ProductSource] | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        query_embedding: list[float] | None = None,
        limit: int = 80,
        brand: str | None = None,
        *,
        gender: str | None = None,
        occasions: list[str] | None = None,
        climate: str | None = None,
        style: str | None = None,
        exclude_subcategories: list[str] | None = None,
        require_studio_ready: bool = False,
    ) -> list[Product]:
        """Retrieve candidate products from the indexed catalog."""

    async def find_brand(self, name: str) -> str | None:
        """Resolve an exact user-supplied brand name when present in the catalog."""
        return None

    @abstractmethod
    async def get_product(self, product_id: str) -> Product | None:
        """Retrieve a single product by ID."""

    @abstractmethod
    async def get_products_by_ids(self, product_ids: list[str]) -> list[Product]:
        """Retrieve multiple products by IDs."""

    @abstractmethod
    async def count_products(self) -> int:
        """Return total indexed catalog count."""

    @abstractmethod
    async def upsert_product_group(self, group: ProductGroup) -> None:
        """Persist a cross-marketplace price comparison group (B10)."""

    @abstractmethod
    async def get_product_group(self, group_id: str) -> ProductGroup | None:
        """Fetch a price comparison group by ID."""

    @abstractmethod
    async def record_event(
        self,
        event_type: str,
        payload: dict[str, Any],
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> None:
        """Persist an analytics/unit-economics event (B13, B15)."""

    @abstractmethod
    async def get_event_summary(self) -> dict[str, Any]:
        """Aggregate event counts and average cost/latency for pitch slide 13.2."""

    async def query_structured(
        self,
        *,
        category: str | None = None,
        brand: str | None = None,
        gender: str | None = None,
        color: str | None = None,
        source: ProductSource | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        sort_by: str = "sold_desc",
        limit: int = 20,
    ) -> list[Product]:
        """Direct structured filter & sort query on the products table."""
        return []

    async def get_catalog_stats(self, budget_max: int | None = None) -> dict[str, Any]:
        """Return live catalog counts by category/source, price ranges, and top brands."""
        return {"total_products": await self.count_products()}

    async def update_product_fields(
        self,
        product_id: str,
        *,
        category: str | None = None,
        brand: str | None = None,
        price: int | None = None,
        attributes_patch: dict[str, Any] | None = None,
    ) -> Product | None:
        """Safely update selected metadata fields and merge attributes for an existing product."""
        return None


class LocalSQLiteCatalogRepo(CatalogRepository):
    """Zero-config local SQLite catalog mirroring the exact Supabase schema (B3)."""

    name = "sqlite"

    def __init__(self, db_path: Path):
        self._db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS products (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    search_blob TEXT NOT NULL,
                    brand TEXT,
                    category TEXT NOT NULL,
                    attributes TEXT NOT NULL DEFAULT '{}',
                    text_embedding TEXT,
                    price INTEGER NOT NULL,
                    original_price INTEGER,
                    currency TEXT NOT NULL DEFAULT 'VND',
                    rating REAL,
                    rating_count INTEGER NOT NULL DEFAULT 0,
                    sold_count INTEGER NOT NULL DEFAULT 0,
                    shop_name TEXT NOT NULL,
                    shop_badge TEXT,
                    url TEXT NOT NULL,
                    affiliate_url TEXT,
                    images TEXT NOT NULL DEFAULT '[]',
                    fetched_at TEXT NOT NULL,
                    UNIQUE(source, external_id)
                );
                CREATE INDEX IF NOT EXISTS idx_sqlite_products_category ON products(category);
                CREATE INDEX IF NOT EXISTS idx_sqlite_products_source ON products(source);
                CREATE INDEX IF NOT EXISTS idx_sqlite_products_price ON products(price);

                CREATE TABLE IF NOT EXISTS product_groups (
                    id TEXT PRIMARY KEY,
                    canonical_title TEXT NOT NULL,
                    brand TEXT,
                    match_type TEXT NOT NULL DEFAULT 'exact_product',
                    product_ids TEXT NOT NULL DEFAULT '[]',
                    match_confidence REAL NOT NULL,
                    min_price INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT,
                    session_id TEXT,
                    type TEXT NOT NULL,
                    payload TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                """
            )
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(products)").fetchall()}
            if "text_embedding" not in columns:
                # Backward-compatible migration for local catalogs created before hybrid RAG.
                conn.execute("ALTER TABLE products ADD COLUMN text_embedding TEXT")

    @staticmethod
    def _parse_text_embedding(raw: str | None) -> list[float] | None:
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return None
        return [float(value) for value in parsed] if isinstance(parsed, list) else None

    @staticmethod
    def _row_to_product(row: sqlite3.Row) -> Product:
        return Product(
            id=row["id"],
            source=ProductSource(row["source"]),
            external_id=row["external_id"],
            title=row["title"],
            brand=row["brand"],
            category=row["category"],
            attributes=json.loads(row["attributes"] or "{}"),
            text_embedding=LocalSQLiteCatalogRepo._parse_text_embedding(row["text_embedding"]),
            price=row["price"],
            original_price=row["original_price"],
            currency=row["currency"],
            rating=row["rating"],
            rating_count=row["rating_count"],
            sold_count=row["sold_count"],
            shop_name=row["shop_name"],
            shop_badge=row["shop_badge"],
            url=row["url"],
            affiliate_url=row["affiliate_url"],
            images=json.loads(row["images"] or "[]"),
            fetched_at=datetime.fromisoformat(row["fetched_at"]),
        )

    async def upsert_products(self, products: list[Product]) -> int:
        if not products:
            return 0
        from app.connectors.context_enrichment import enrich_product_deterministic

        enriched_list = [enrich_product_deterministic(p) for p in products]

        def _write() -> int:
            with self._connect() as conn:
                for p in enriched_list:
                    existing_row = conn.execute(
                        "SELECT attributes, text_embedding FROM products WHERE source = ? AND external_id = ?",
                        (p.source.value, p.external_id),
                    ).fetchone()
                    merged_attrs = dict(p.attributes)
                    if existing_row:
                        old_attrs = json.loads(existing_row["attributes"] or "{}")
                        # Preserve expensive pre-computed Gemini tags & Studio cutouts across incremental price syncs
                        for keep_key in (
                            "cutout_url",
                            "render_as_pair",
                            "studio_ready",
                            "gemini_context_tagged",
                            "occasions",
                            "climate",
                            "formality_level",
                        ):
                            if keep_key in old_attrs and keep_key not in p.attributes:
                                merged_attrs[keep_key] = old_attrs[keep_key]
                        if "cutout_url" in old_attrs and not merged_attrs.get("cutout_url"):
                            merged_attrs["cutout_url"] = old_attrs["cutout_url"]
                            if "render_as_pair" in old_attrs:
                                merged_attrs["render_as_pair"] = old_attrs["render_as_pair"]
                            if "studio_ready" in old_attrs:
                                merged_attrs["studio_ready"] = old_attrs["studio_ready"]

                    attr_text = " ".join(str(v) for v in merged_attrs.values() if v is not None)
                    search_blob = normalize_vi(f"{p.title} {p.brand or ''} {p.category} {p.shop_name} {attr_text}")
                    conn.execute(
                        """
                        INSERT INTO products (
                            id, source, external_id, title, search_blob, brand, category,
                            attributes, text_embedding, price, original_price, currency, rating, rating_count,
                            sold_count, shop_name, shop_badge, url, affiliate_url, images, fetched_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(source, external_id) DO UPDATE SET
                            title = excluded.title,
                            search_blob = excluded.search_blob,
                            brand = excluded.brand,
                            category = excluded.category,
                            attributes = excluded.attributes,
                            text_embedding = COALESCE(excluded.text_embedding, products.text_embedding),
                            price = excluded.price,
                            original_price = excluded.original_price,
                            rating = excluded.rating,
                            rating_count = excluded.rating_count,
                            sold_count = excluded.sold_count,
                            shop_name = excluded.shop_name,
                            shop_badge = excluded.shop_badge,
                            url = excluded.url,
                            affiliate_url = COALESCE(excluded.affiliate_url, products.affiliate_url),
                            images = excluded.images,
                            fetched_at = excluded.fetched_at
                        """,
                        (
                            p.id,
                            p.source.value,
                            p.external_id,
                            p.title,
                            search_blob,
                            p.brand,
                            p.category,
                            json.dumps(merged_attrs, ensure_ascii=False),
                            json.dumps(p.text_embedding) if p.text_embedding is not None else None,
                            p.price,
                            p.original_price,
                            p.currency,
                            p.rating,
                            p.rating_count,
                            p.sold_count,
                            p.shop_name,
                            p.shop_badge,
                            p.url,
                            p.affiliate_url,
                            json.dumps(p.images, ensure_ascii=False),
                            p.fetched_at.isoformat(),
                        ),
                    )
            return len(enriched_list)

        return await asyncio.to_thread(_write)

    async def search_products(
        self,
        query_terms: list[str],
        category: str | None = None,
        sources: list[ProductSource] | None = None,
        exclude_sources: list[ProductSource] | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        query_embedding: list[float] | None = None,
        limit: int = 80,
        brand: str | None = None,
        *,
        gender: str | None = None,
        occasions: list[str] | None = None,
        climate: str | None = None,
        style: str | None = None,
        exclude_subcategories: list[str] | None = None,
        require_studio_ready: bool = False,
    ) -> list[Product]:
        def _query() -> list[Product]:
            sql = "SELECT * FROM products WHERE 1=1"
            params: list[Any] = []
            if category:
                sql += " AND lower(category) = ?"
                params.append(category.lower())
            if sources:
                placeholders = ",".join("?" for _ in sources)
                sql += f" AND source IN ({placeholders})"
                params.extend(s.value for s in sources)
            if exclude_sources:
                placeholders = ",".join("?" for _ in exclude_sources)
                sql += f" AND source NOT IN ({placeholders})"
                params.extend(s.value for s in exclude_sources)
            if price_min is not None:
                sql += " AND price >= ?"
                params.append(price_min)
            if price_max is not None:
                sql += " AND price <= ?"
                params.append(price_max)

            with self._connect() as conn:
                rows = conn.execute(sql, params).fetchall()

            from app.connectors.context_enrichment import (
                canonical_occasion,
                infer_subcategory,
                is_multipack_title,
            )

            norm_terms = [normalize_vi(t) for t in query_terms if t and t.strip()]
            requested_brand = brand or ""
            req_gender = gender.strip().lower() if gender else None
            req_occasions = {c for o in occasions if (c := canonical_occasion(o))} if occasions else set()
            req_climate = climate.strip().lower() if climate else None
            req_style = style.strip().lower() if style else None
            excluded_subcats = {s.strip().lower() for s in (exclude_subcategories or []) if s and s.strip()}
            scored: list[tuple[float, Product]] = []
            for row in rows:
                product = self._row_to_product(row)
                attrs = product.attributes or {}

                # Facet gates matching migration 005 hybrid_search_products
                if req_gender in ("male", "female"):
                    prod_g = str(attrs.get("gender") or "unisex").lower()
                    if prod_g in ("male", "female") and prod_g != req_gender:
                        continue
                subcat = str(attrs.get("subcategory") or infer_subcategory(product.title, product.category)).lower()
                if excluded_subcats and subcat in excluded_subcats:
                    continue
                if require_studio_ready:
                    if bool(attrs.get("is_multipack")) or is_multipack_title(product.title):
                        continue
                    if attrs.get("studio_ready") is False:
                        continue
                if req_occasions:
                    prod_occ = {canonical_occasion(str(x)) for x in (attrs.get("occasions") or []) if x}
                    if prod_occ and not (prod_occ & req_occasions):
                        continue
                if req_climate and req_climate != "all_season":
                    prod_clim = {str(x).lower() for x in (attrs.get("climate") or []) if x}
                    if prod_clim and req_climate not in prod_clim and "all_season" not in prod_clim:
                        continue
                style_bonus = 0.0
                if req_style:
                    prod_style = str(attrs.get("style") or "").lower()
                    if prod_style == req_style or req_style in normalize_vi(product.title):
                        style_bonus = 0.45

                blob = row["search_blob"]
                if not norm_terms:
                    hit_score = 1.0
                else:
                    hits = sum(1 for t in norm_terms if t in blob)
                    # Also check individual tokens of multi-word terms
                    token_hits = 0
                    total_tokens = 0
                    for term in norm_terms:
                        for tok in term.split():
                            if len(tok) >= 2:
                                total_tokens += 1
                                if tok in blob:
                                    token_hits += 1
                    hit_score = hits * 2.0 + (token_hits / max(1, total_tokens))
                semantic_score = 0.0
                if query_embedding:
                    product_embedding = self._parse_text_embedding(row["text_embedding"])
                    if product_embedding and len(product_embedding) == len(query_embedding):
                        dot = sum(a * b for a, b in zip(query_embedding, product_embedding, strict=True))
                        q_norm = math.sqrt(sum(a * a for a in query_embedding))
                        p_norm = math.sqrt(sum(b * b for b in product_embedding))
                        if q_norm and p_norm:
                            semantic_score = max(0.0, dot / (q_norm * p_norm))
                brand_fit = brand_evidence(
                    requested_brand,
                    brand=product.brand or "",
                    title=product.title,
                    shop=product.shop_name,
                    url=product.url,
                )
                if requested_brand and not brand_fit:
                    continue
                if not brand_fit and hit_score <= 0 and semantic_score < 0.2 and not category:
                    continue
                if semantic_score > 0:
                    product.semantic_score = round(min(1.0, semantic_score), 4)
                studio_bonus = 0.35 if (require_studio_ready and attrs.get("cutout_url")) else 0.0
                scored.append(
                    (
                        hit_score + semantic_score * 3.0 + studio_bonus + style_bonus + 20 * brand_fit,
                        product,
                    )
                )

            scored.sort(key=lambda x: (x[0], x[1].sold_count), reverse=True)
            return [p for _, p in scored[:limit]]

        return await asyncio.to_thread(_query)

    async def find_brand(self, name: str) -> str | None:
        def _query():
            with self._connect() as conn:
                rows = conn.execute("SELECT DISTINCT brand FROM products WHERE brand IS NOT NULL").fetchall()
            key = brand_key(name)
            return next((row["brand"] for row in rows if key and brand_key(row["brand"]) == key), None)

        return await asyncio.to_thread(_query)

    async def get_product(self, product_id: str) -> Product | None:
        def _get() -> Product | None:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            return self._row_to_product(row) if row else None

        return await asyncio.to_thread(_get)

    async def get_products_by_ids(self, product_ids: list[str]) -> list[Product]:
        if not product_ids:
            return []

        def _get() -> list[Product]:
            placeholders = ",".join("?" for _ in product_ids)
            with self._connect() as conn:
                rows = conn.execute(f"SELECT * FROM products WHERE id IN ({placeholders})", product_ids).fetchall()
            return [self._row_to_product(r) for r in rows]

        return await asyncio.to_thread(_get)

    async def count_products(self) -> int:
        def _count() -> int:
            with self._connect() as conn:
                row = conn.execute("SELECT COUNT(*) AS c FROM products").fetchone()
            return int(row["c"]) if row else 0

        return await asyncio.to_thread(_count)

    async def upsert_product_group(self, group: ProductGroup) -> None:
        def _write() -> None:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO product_groups (id, canonical_title, brand, match_type, product_ids, match_confidence, min_price, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        canonical_title = excluded.canonical_title,
                        brand = excluded.brand,
                        match_type = excluded.match_type,
                        product_ids = excluded.product_ids,
                        match_confidence = excluded.match_confidence,
                        min_price = excluded.min_price,
                        updated_at = excluded.updated_at
                    """,
                    (
                        group.id,
                        group.canonical_title,
                        group.brand,
                        group.match_type.value,
                        json.dumps(group.product_ids),
                        group.match_confidence,
                        group.min_price,
                        datetime.now(UTC).isoformat(),
                    ),
                )

        await asyncio.to_thread(_write)

    async def get_product_group(self, group_id: str) -> ProductGroup | None:
        def _get() -> ProductGroup | None:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM product_groups WHERE id = ?", (group_id,)).fetchone()
            if not row:
                return None
            return ProductGroup(
                id=row["id"],
                canonical_title=row["canonical_title"],
                brand=row["brand"],
                match_type=MatchType(row["match_type"]),
                product_ids=json.loads(row["product_ids"] or "[]"),
                match_confidence=row["match_confidence"],
                min_price=row["min_price"],
            )

        return await asyncio.to_thread(_get)

    async def record_event(
        self,
        event_type: str,
        payload: dict[str, Any],
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> None:
        def _write() -> None:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO events (user_id, session_id, type, payload, created_at) VALUES (?, ?, ?, ?, ?)",
                    (
                        user_id,
                        session_id,
                        event_type,
                        json.dumps(payload, ensure_ascii=False, default=str),
                        datetime.now(UTC).isoformat(),
                    ),
                )

        await asyncio.to_thread(_write)

    async def get_event_summary(self) -> dict[str, Any]:
        def _agg() -> dict[str, Any]:
            with self._connect() as conn:
                rows = conn.execute("SELECT type, payload FROM events").fetchall()
            counts: dict[str, int] = {}
            latencies: list[int] = []
            costs: list[int] = []
            for r in rows:
                t = r["type"]
                counts[t] = counts.get(t, 0) + 1
                data = json.loads(r["payload"] or "{}")
                if "latency_ms" in data:
                    latencies.append(int(data["latency_ms"]))
                if "estimated_cost_vnd" in data:
                    costs.append(int(data["estimated_cost_vnd"]))
            searches = counts.get("search", 0)
            click_outs = counts.get("click_out", 0)
            return {
                "counts": counts,
                "ctr_percent": round((click_outs / searches) * 100, 2) if searches else 0.0,
                "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
                "avg_cost_vnd": round(sum(costs) / len(costs), 1) if costs else 0.0,
            }

        return await asyncio.to_thread(_agg)

    async def query_structured(
        self,
        *,
        category: str | None = None,
        brand: str | None = None,
        gender: str | None = None,
        color: str | None = None,
        source: ProductSource | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        sort_by: str = "sold_desc",
        limit: int = 20,
    ) -> list[Product]:
        def _query() -> list[Product]:
            sql = "SELECT * FROM products WHERE 1=1"
            params: list[Any] = []
            if category:
                sql += " AND lower(category) = ?"
                params.append(category.lower())
            if brand:
                sql += " AND lower(COALESCE(brand, '')) LIKE ?"
                params.append(f"%{brand.lower()}%")
            if source:
                sql += " AND source = ?"
                params.append(source.value)
            if price_min is not None:
                sql += " AND price >= ?"
                params.append(price_min)
            if price_max is not None:
                sql += " AND price <= ?"
                params.append(price_max)
            order_map = {
                "price_asc": "price ASC, sold_count DESC",
                "price_desc": "price DESC, sold_count DESC",
                "sold_desc": "sold_count DESC, COALESCE(rating, 0) DESC",
                "rating_desc": "COALESCE(rating, 0) DESC, rating_count DESC, sold_count DESC",
                "newest": "fetched_at DESC",
            }
            sql += f" ORDER BY {order_map.get(sort_by, order_map['sold_desc'])}"
            with self._connect() as conn:
                rows = conn.execute(sql, params).fetchall()
            items = [self._row_to_product(r) for r in rows]
            if gender:
                g = gender.lower()
                items = [
                    p
                    for p in items
                    if str(p.attributes.get("gender") or "unisex").lower()
                    in ({g, "unisex"} if g != "unisex" else {"unisex"})
                ]
            if color:
                c = normalize_vi(color)
                items = [
                    p
                    for p in items
                    if c in normalize_vi(str(p.attributes.get("color") or "")) or c in normalize_vi(p.title)
                ]
            return items[:limit]

        return await asyncio.to_thread(_query)

    async def get_catalog_stats(self, budget_max: int | None = None) -> dict[str, Any]:
        def _stats() -> dict[str, Any]:
            with self._connect() as conn:
                rows = conn.execute("SELECT category, source, brand, price FROM products").fetchall()
            by_category: dict[str, dict[str, int]] = {}
            by_source: dict[str, int] = {}
            brand_counts: dict[str, int] = {}
            within_budget = 0
            for r in rows:
                cat = str(r["category"] or "other")
                price = int(r["price"] or 0)
                src = str(r["source"] or "unknown")
                br = str(r["brand"] or "").strip()
                by_source[src] = by_source.get(src, 0) + 1
                if br:
                    brand_counts[br] = brand_counts.get(br, 0) + 1
                if budget_max is not None and price <= budget_max:
                    within_budget += 1
                entry = by_category.setdefault(cat, {"count": 0, "min_price": price, "max_price": price})
                entry["count"] += 1
                if price < entry["min_price"]:
                    entry["min_price"] = price
                if price > entry["max_price"]:
                    entry["max_price"] = price
            top_brands = sorted(brand_counts.items(), key=lambda kv: kv[1], reverse=True)[:15]
            out: dict[str, Any] = {
                "total_products": len(rows),
                "by_category": by_category,
                "by_source": by_source,
                "top_brands": [{"brand": b, "count": c} for b, c in top_brands],
            }
            if budget_max is not None:
                out["within_budget_count"] = within_budget
                out["budget_max"] = budget_max
            return out

        return await asyncio.to_thread(_stats)

    async def update_product_fields(
        self,
        product_id: str,
        *,
        category: str | None = None,
        brand: str | None = None,
        price: int | None = None,
        attributes_patch: dict[str, Any] | None = None,
    ) -> Product | None:
        existing = await self.get_product(product_id)
        if existing is None:
            return None
        new_attrs = dict(existing.attributes)
        if attributes_patch:
            for k, v in attributes_patch.items():
                if v is not None:
                    new_attrs[k] = v
        updated = existing.model_copy(
            update={
                "category": category or existing.category,
                "brand": brand if brand is not None else existing.brand,
                "price": price if (price is not None and price >= 0) else existing.price,
                "attributes": new_attrs,
            }
        )
        await self.upsert_products([updated])
        return updated


class SupabaseCatalogRepo(CatalogRepository):
    """Cloud Postgres + pgvector repository via Supabase Python SDK (B3)."""

    name = "supabase"

    def __init__(self, url: str, service_role_key: str):
        from supabase import create_client

        self._client = create_client(url, service_role_key)
        self._category_cache: dict[str, tuple[float, list[Product]]] = {}
        self._category_cache_ttl_s = 60.0

    @staticmethod
    def _parse_vector(raw: Any) -> list[float] | None:
        if raw is None:
            return None
        if isinstance(raw, list):
            return [float(x) for x in raw]
        if isinstance(raw, str):
            s = raw.strip()
            if not s or s == "[]":
                return None
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return [float(x) for x in parsed]
            except json.JSONDecodeError:
                return None
        return None

    @staticmethod
    def _dict_to_product(row: dict[str, Any]) -> Product:
        from app.connectors.normalizers import normalize_product_images

        fetched_raw = row.get("fetched_at")
        fetched_at = (
            datetime.fromisoformat(fetched_raw.replace("Z", "+00:00"))
            if isinstance(fetched_raw, str)
            else datetime.now(UTC)
        )
        return Product(
            id=row["id"],
            source=ProductSource(row["source"]),
            external_id=row["external_id"],
            title=row["title"],
            brand=row.get("brand"),
            category=row["category"],
            attributes=row.get("attributes") or {},
            text_embedding=SupabaseCatalogRepo._parse_vector(row.get("text_embedding")),
            price=int(row["price"]),
            original_price=int(row["original_price"]) if row.get("original_price") is not None else None,
            currency=row.get("currency", "VND"),
            rating=float(row["rating"]) if row.get("rating") is not None else None,
            rating_count=int(row.get("rating_count") or 0),
            sold_count=int(row.get("sold_count") or 0),
            shop_name=row["shop_name"],
            shop_badge=row.get("shop_badge"),
            url=row["url"],
            affiliate_url=row.get("affiliate_url"),
            images=normalize_product_images(row.get("images") or []),
            image_embedding=SupabaseCatalogRepo._parse_vector(row.get("image_embedding")),
            fetched_at=fetched_at,
        )

    async def upsert_products(self, products: list[Product]) -> int:
        if not products:
            return 0
        from app.connectors.context_enrichment import enrich_product_deterministic

        # Deduplicate by (source, external_id) to prevent Postgres 21000 ON CONFLICT errors
        deduped: dict[tuple[str, str], Product] = {}
        for p in products:
            deduped[(p.source.value, p.external_id)] = enrich_product_deterministic(p)

        # Group by exact key set so PostgREST never raises PGRST102 (All object keys must match)
        buckets: dict[tuple[str, ...], list[dict[str, Any]]] = {}
        for p in deduped.values():
            data = p.model_dump(mode="json", exclude={"text_embedding", "image_embedding", "semantic_score", "slot"})
            if p.text_embedding is not None:
                data["text_embedding"] = p.text_embedding
            if p.image_embedding is not None:
                data["image_embedding"] = p.image_embedding
            key_sig = tuple(sorted(data.keys()))
            buckets.setdefault(key_sig, []).append(data)

        batch_size = 100

        def _write() -> int:
            written = 0
            for rows in buckets.values():
                for i in range(0, len(rows), batch_size):
                    chunk = rows[i : i + batch_size]
                    self._client.table("products").upsert(chunk, on_conflict="source,external_id").execute()
                    written += len(chunk)
            return written

        result = await asyncio.to_thread(_write)
        cache = getattr(self, "_category_cache", None)
        if cache is not None:
            cache.clear()
        return result

    async def search_products(
        self,
        query_terms: list[str],
        category: str | None = None,
        sources: list[ProductSource] | None = None,
        exclude_sources: list[ProductSource] | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        query_embedding: list[float] | None = None,
        limit: int = 80,
        brand: str | None = None,
        *,
        gender: str | None = None,
        occasions: list[str] | None = None,
        climate: str | None = None,
        style: str | None = None,
        exclude_subcategories: list[str] | None = None,
        require_studio_ready: bool = False,
    ) -> list[Product]:
        from app.connectors.context_enrichment import (
            canonical_occasion,
            infer_subcategory,
            is_multipack_title,
        )

        # Use the single cleanest primary term for Postgres FTS (combining VN + EN duplicates
        # into one AND-ed tsquery breaks lexical match on Vietnamese-only titles).
        cleaned_terms = [t.strip() for t in query_terms if t and t.strip()]
        query_text = cleaned_terms[0] if cleaned_terms else ""
        brand_value = _brand_filter_value(brand) if brand else None
        norm_occasions = [c for o in (occasions or []) if (c := canonical_occasion(o))] or None
        norm_excl_subcats = [s.strip().lower() for s in (exclude_subcategories or []) if s and s.strip()] or None

        def _passes_local_facets(prod: Product) -> bool:
            if prod.price <= 0 or (prod.currency or "VND").upper() != "VND":
                return False
            if not prod.images or all("placehold.co" in str(u).lower() for u in prod.images):
                return False
            attrs = prod.attributes or {}
            if gender in ("male", "female"):
                pg = str(attrs.get("gender") or "unisex").lower()
                if pg in ("male", "female") and pg != gender:
                    return False
            subcat = str(attrs.get("subcategory") or infer_subcategory(prod.title, prod.category)).lower()
            if norm_excl_subcats and subcat in norm_excl_subcats:
                return False
            if require_studio_ready:
                if bool(attrs.get("is_multipack")) or is_multipack_title(prod.title):
                    return False
                if attrs.get("studio_ready") is False:
                    return False
            if norm_occasions:
                p_occ = {canonical_occasion(str(x)) for x in (attrs.get("occasions") or []) if x}
                if p_occ and not (p_occ & set(norm_occasions)):
                    return False
            if climate and climate != "all_season":
                p_clim = {str(x).lower() for x in (attrs.get("climate") or []) if x}
                if p_clim and climate.lower() not in p_clim and "all_season" not in p_clim:
                    return False
            return True

        def _filter_table(exact_brand: str | None = None):
            q = self._client.table("products").select("*")
            if exact_brand:
                # PostgREST OR grammar only receives Unicode letters/numbers and our wildcards.
                tokens = re.findall(r"[^\W_]+", exact_brand)
                folded = brand_key(exact_brand)
                patterns = {f"%{folded}%"} if folded else set()
                if tokens:
                    patterns.add("%" + "%".join(tokens) + "%")
                if patterns:
                    q = q.or_(
                        ",".join(
                            f"{field}.ilike.{pattern}"
                            for field in ("brand", "title", "shop_name", "url")
                            for pattern in sorted(patterns)
                        )
                    )
            if category:
                q = q.eq("category", category)
            if sources:
                q = q.in_("source", [s.value for s in sources])
            if exclude_sources:
                for source in exclude_sources:
                    q = q.neq("source", source.value)
            if price_min is not None:
                q = q.gte("price", price_min)
            if price_max is not None:
                q = q.lte("price", price_max)
            fetch_cap = max(limit, 250)
            return q.order("sold_count", desc=True).limit(fetch_cap).execute()

        # Fast-path for interactive Style Studio slot browses (generic category + facet filters,
        # no free-text query or embedding): serve from 60s per-category in-memory snapshot (<2ms warm!)
        if require_studio_ready and category and not query_text and query_embedding is None and not brand_value:
            cat_key = category.lower()
            now_m = time.monotonic()
            cat_cache = self.__dict__.setdefault("_category_cache", {})
            cat_ttl = getattr(self, "_category_cache_ttl_s", 60.0)
            cached_entry = cat_cache.get(cat_key)
            if cached_entry is not None and (now_m - cached_entry[0]) < cat_ttl:
                cat_pool = cached_entry[1]
            else:

                def _fetch_category_pool():
                    return (
                        self._client.table("products")
                        .select(
                            "id,source,external_id,title,brand,category,attributes,price,original_price,"
                            "currency,rating,rating_count,sold_count,shop_name,shop_badge,url,affiliate_url,"
                            "images,fetched_at"
                        )
                        .eq("category", cat_key)
                        .order("sold_count", desc=True)
                        .limit(250)
                        .execute()
                    )

                try:
                    res = await asyncio.to_thread(_fetch_category_pool)
                    cat_pool = [self._dict_to_product(row) for row in (res.data or [])]
                    cat_cache[cat_key] = (now_m, cat_pool)
                except Exception as exc:
                    logger.warning("Fast category snapshot failed (%s); falling back to RPC", exc)
                    cat_pool = []

            if cat_pool:
                src_allow = set(sources) if sources else None
                src_block = set(exclude_sources) if exclude_sources else None
                matched: list[Product] = []
                for prod in cat_pool:
                    if src_allow and prod.source not in src_allow:
                        continue
                    if src_block and prod.source in src_block:
                        continue
                    if price_min is not None and prod.price < price_min:
                        continue
                    if price_max is not None and prod.price > price_max:
                        continue
                    if not _passes_local_facets(prod):
                        continue
                    matched.append(prod)
                # Prioritize verified v4 cutouts + matching style so Style Studio Shuffle renders cleanly & fast!
                req_style = style.lower() if style else None
                matched.sort(
                    key=lambda p: (
                        0
                        if isinstance((p.attributes or {}).get("cutout_url"), str)
                        and "/product-cutouts/v4-" in str((p.attributes or {}).get("cutout_url"))
                        else 1,
                        0 if (req_style and str((p.attributes or {}).get("style") or "").lower() == req_style) else 1,
                        -(p.sold_count or 0),
                    )
                )
                return matched[:limit]

        exact_items = []
        if brand_value:
            try:
                res = await asyncio.to_thread(_filter_table, brand_value)
                exact_items = [p for row in (res.data or []) if _passes_local_facets(p := self._dict_to_product(row))]
            except Exception as exc:
                logger.info("Exact catalog brand lookup unavailable (%s)", type(exc).__name__)

        rpc_match_count = min(200, max(limit * 2, 160)) if category else limit
        base_rpc_params: dict[str, Any] = {
            "query_text": query_text,
            "query_embedding": query_embedding,
            "filter_category": category,
            "filter_sources": [s.value for s in sources] if sources else None,
            "price_min": price_min,
            "price_max": price_max,
            "match_count": rpc_match_count,
        }
        has_extended_facets = any((gender, norm_occasions, climate, style, norm_excl_subcats, require_studio_ready))

        def _query():
            if has_extended_facets:
                ext_params = {
                    **base_rpc_params,
                    "filter_gender": gender,
                    "filter_occasions": norm_occasions,
                    "filter_climate": climate,
                    "filter_style": style,
                    "exclude_subcategories": norm_excl_subcats,
                    "require_studio_ready": require_studio_ready,
                }
                try:
                    return self._client.rpc("hybrid_search_products", ext_params).execute()
                except Exception:
                    # Graceful fallback if remote Supabase instance has not yet applied migration 005
                    return self._client.rpc("hybrid_search_products", base_rpc_params).execute()
            return self._client.rpc("hybrid_search_products", base_rpc_params).execute()

        try:
            res = await asyncio.to_thread(_query)
            items = []
            for r in res.data or []:
                prod = self._dict_to_product(r)
                if not _passes_local_facets(prod):
                    continue
                # Preserve pgvector/RRF signal so RankingEngine doesn't discard semantic matches.
                raw_hybrid = r.get("hybrid_score")
                if query_embedding is not None and isinstance(raw_hybrid, (int, float)) and raw_hybrid >= 0.005:
                    prod.semantic_score = round(min(1.0, float(raw_hybrid) * 30.0), 4)
                items.append(prod)
        except Exception as exc:
            logger.warning("Supabase hybrid_search_products RPC failed (%s); falling back to table filter", exc)
            items = []

        # Supplement when RPC returns too few rows (e.g. accent-less short query, synonym, or
        # rows without text_embedding) so RankingEngine always sees matching catalog items.
        if not exact_items and len(items) < min(12, limit):
            try:
                res = await asyncio.to_thread(_filter_table)
                fallback_items = [p for r in (res.data or []) if _passes_local_facets(p := self._dict_to_product(r))]
            except Exception as exc:
                logger.warning("Supabase table fallback failed (%s)", exc)
                fallback_items = []

            if fallback_items:
                norm_tokens = [tok for term in cleaned_terms for tok in normalize_vi(term).split() if len(tok) >= 2]
                if not category and norm_tokens:
                    fallback_items = [
                        p
                        for p in fallback_items
                        if any(
                            tok in normalize_vi(f"{p.title} {p.brand or ''} {p.shop_name} {p.url} {p.category}")
                            for tok in norm_tokens
                        )
                    ]
                elif category and norm_tokens:
                    # Rank lexical/token matches ahead of arbitrary sold_count=0 rows so RankingEngine sees all hits!
                    def _lex_hits(prod: Product) -> int:
                        blob = normalize_vi(f"{prod.title} {prod.brand or ''} {prod.attributes.get('color') or ''}")
                        return sum(1 for tok in norm_tokens if tok in blob or (tok.endswith("s") and tok[:-1] in blob))

                    fallback_items.sort(key=lambda p: (-_lex_hits(p), -(p.sold_count or 0)))
                seen = {p.id for p in items}
                for p in fallback_items:
                    if p.id not in seen:
                        items.append(p)
                        seen.add(p.id)
                        if len(items) >= limit:
                            break

        if exact_items:
            items = list({p.id: p for p in [*exact_items, *items]}.values())
        if brand:
            matches = [
                (brand_evidence(brand, brand=p.brand or "", title=p.title, shop=p.shop_name, url=p.url), p)
                for p in items
            ]
            items = [p for score, p in sorted(matches, key=lambda entry: -entry[0]) if score]
        if exclude_sources:
            excluded = set(exclude_sources)
            items = [p for p in items if p.source not in excluded]
        return items[: max(limit, 160) if category and not require_studio_ready else limit]

    async def find_brand(self, name: str) -> str | None:
        value = _brand_filter_value(name.strip())
        if not value:
            return None

        def _query():
            return self._client.table("products").select("brand").ilike("brand", value).limit(1).execute()

        res = await asyncio.to_thread(_query)
        return res.data[0]["brand"] if res.data else None

    async def get_product(self, product_id: str) -> Product | None:
        def _get():
            return self._client.table("products").select("*").eq("id", product_id).maybe_single().execute()

        res = await asyncio.to_thread(_get)
        return self._dict_to_product(res.data) if res and res.data else None

    async def get_products_by_ids(self, product_ids: list[str]) -> list[Product]:
        if not product_ids:
            return []

        def _get():
            return self._client.table("products").select("*").in_("id", product_ids).execute()

        res = await asyncio.to_thread(_get)
        return [self._dict_to_product(r) for r in (res.data or [])]

    async def count_products(self) -> int:
        def _count():
            return self._client.table("products").select("id", count="exact").limit(1).execute()

        res = await asyncio.to_thread(_count)
        return int(res.count or 0)

    async def upsert_product_group(self, group: ProductGroup) -> None:
        data = group.model_dump(mode="json")

        def _write():
            return self._client.table("product_groups").upsert(data, on_conflict="id").execute()

        await asyncio.to_thread(_write)

    async def get_product_group(self, group_id: str) -> ProductGroup | None:
        def _get():
            return self._client.table("product_groups").select("*").eq("id", group_id).maybe_single().execute()

        res = await asyncio.to_thread(_get)
        return ProductGroup.model_validate(res.data) if res and res.data else None

    @staticmethod
    def _coerce_event_user_id(user_id: str | None) -> str | None:
        """Postgres events.user_id is UUID nullable; guest IDs like 'guest:<uuid>' must not fail with 22P02."""
        if not user_id:
            return None
        try:
            return str(uuid.UUID(user_id.strip()))
        except (ValueError, AttributeError, TypeError):
            return None

    async def record_event(
        self,
        event_type: str,
        payload: dict[str, Any],
        user_id: str | None = None,
        session_id: str | None = None,
    ) -> None:
        db_user_id = self._coerce_event_user_id(user_id)
        row_payload = dict(payload)
        if user_id and db_user_id is None and "actor_id" not in row_payload:
            row_payload["actor_id"] = user_id

        def _write():
            return (
                self._client.table("events")
                .insert(
                    {
                        "user_id": db_user_id,
                        "session_id": session_id,
                        "type": event_type,
                        "payload": row_payload,
                    }
                )
                .execute()
            )

        await asyncio.to_thread(_write)

    async def get_event_summary(self) -> dict[str, Any]:
        def _fetch():
            return self._client.table("events").select("type,payload").limit(5000).execute()

        res = await asyncio.to_thread(_fetch)
        counts: dict[str, int] = {}
        latencies: list[int] = []
        costs: list[int] = []
        for row in res.data or []:
            t = row["type"]
            counts[t] = counts.get(t, 0) + 1
            data = row.get("payload") or {}
            if "latency_ms" in data:
                latencies.append(int(data["latency_ms"]))
            if "estimated_cost_vnd" in data:
                costs.append(int(data["estimated_cost_vnd"]))
        searches = counts.get("search", 0)
        click_outs = counts.get("click_out", 0)
        return {
            "counts": counts,
            "ctr_percent": round((click_outs / searches) * 100, 2) if searches else 0.0,
            "avg_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
            "avg_cost_vnd": round(sum(costs) / len(costs), 1) if costs else 0.0,
        }

    async def query_structured(
        self,
        *,
        category: str | None = None,
        brand: str | None = None,
        gender: str | None = None,
        color: str | None = None,
        source: ProductSource | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        sort_by: str = "sold_desc",
        limit: int = 20,
    ) -> list[Product]:
        def _query():
            q = self._client.table("products").select("*")
            if category:
                q = q.eq("category", category.lower())
            if brand:
                q = q.ilike("brand", f"%{brand}%")
            if source:
                q = q.eq("source", source.value)
            if price_min is not None:
                q = q.gte("price", price_min)
            if price_max is not None:
                q = q.lte("price", price_max)
            if sort_by == "price_asc":
                q = q.order("price", desc=False)
            elif sort_by == "price_desc":
                q = q.order("price", desc=True)
            elif sort_by == "rating_desc":
                q = q.order("rating", desc=True)
            elif sort_by == "newest":
                q = q.order("fetched_at", desc=True)
            else:
                q = q.order("sold_count", desc=True)
            fetch_cap = limit * 3 if (gender or color) else limit
            return q.limit(min(fetch_cap, 150)).execute()

        res = await asyncio.to_thread(_query)
        items = [self._dict_to_product(r) for r in (res.data or [])]
        if gender:
            g = gender.lower()
            items = [
                p
                for p in items
                if str(p.attributes.get("gender") or "unisex").lower()
                in ({g, "unisex"} if g != "unisex" else {"unisex"})
            ]
        if color:
            c = normalize_vi(color)
            items = [
                p
                for p in items
                if c in normalize_vi(str(p.attributes.get("color") or "")) or c in normalize_vi(p.title)
            ]
        return items[:limit]

    async def get_catalog_stats(self, budget_max: int | None = None) -> dict[str, Any]:
        def _fetch():
            return self._client.table("products").select("category,source,brand,price").limit(2000).execute()

        res = await asyncio.to_thread(_fetch)
        rows = res.data or []
        by_category: dict[str, dict[str, int]] = {}
        by_source: dict[str, int] = {}
        brand_counts: dict[str, int] = {}
        within_budget = 0
        for r in rows:
            cat = str(r.get("category") or "other")
            price = int(r.get("price") or 0)
            src = str(r.get("source") or "unknown")
            br = str(r.get("brand") or "").strip()
            by_source[src] = by_source.get(src, 0) + 1
            if br:
                brand_counts[br] = brand_counts.get(br, 0) + 1
            if budget_max is not None and price <= budget_max:
                within_budget += 1
            entry = by_category.setdefault(cat, {"count": 0, "min_price": price, "max_price": price})
            entry["count"] += 1
            if price < entry["min_price"]:
                entry["min_price"] = price
            if price > entry["max_price"]:
                entry["max_price"] = price
        top_brands = sorted(brand_counts.items(), key=lambda kv: kv[1], reverse=True)[:15]
        out: dict[str, Any] = {
            "total_products": len(rows),
            "by_category": by_category,
            "by_source": by_source,
            "top_brands": [{"brand": b, "count": c} for b, c in top_brands],
        }
        if budget_max is not None:
            out["within_budget_count"] = within_budget
            out["budget_max"] = budget_max
        return out

    async def update_product_fields(
        self,
        product_id: str,
        *,
        category: str | None = None,
        brand: str | None = None,
        price: int | None = None,
        attributes_patch: dict[str, Any] | None = None,
    ) -> Product | None:
        existing = await self.get_product(product_id)
        if existing is None:
            return None
        new_attrs = dict(existing.attributes)
        if attributes_patch:
            for k, v in attributes_patch.items():
                if v is not None:
                    new_attrs[k] = v
        patch: dict[str, Any] = {"attributes": new_attrs}
        if category:
            patch["category"] = category
        if brand is not None:
            patch["brand"] = brand
        if price is not None and price >= 0:
            patch["price"] = price

        def _update():
            return self._client.table("products").update(patch).eq("id", product_id).execute()

        await asyncio.to_thread(_update)
        cache = getattr(self, "_category_cache", None)
        if cache is not None:
            cache.pop((category or existing.category).lower(), None)
        return existing.model_copy(update=patch)


def build_catalog_repository(settings: Settings) -> CatalogRepository:
    if settings.uses_supabase:
        try:
            return SupabaseCatalogRepo(
                url=settings.supabase_url,
                service_role_key=settings.supabase_service_role_key,
            )
        except Exception as exc:
            logger.warning("Could not initialize SupabaseCatalogRepo (%s); using local SQLite.", exc)
    return LocalSQLiteCatalogRepo(settings.resolved_sqlite_path)
