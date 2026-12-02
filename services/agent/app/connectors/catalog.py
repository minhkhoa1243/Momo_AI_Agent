from __future__ import annotations

import asyncio
import logging

from app.connectors.base import BaseConnector
from app.providers.database import CatalogRepository
from app.providers.llm import LLMProvider
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product

logger = logging.getLogger(__name__)


class IndexedCatalogConnector(BaseConnector):
    """Fast real-time search over pre-indexed Supabase pgvector / local SQLite catalog (< 150ms)."""

    name = "indexed_catalog"

    def __init__(self, repo: CatalogRepository, llm: LLMProvider):
        self._repo = repo
        self._llm = llm

    async def search(self, intent: ParsedIntent, limit: int = 80) -> list[Product]:
        terms = list(dict.fromkeys([*intent.keywords_vi, *intent.keywords_en]))
        if not terms and not intent.category and intent.raw_query.strip():
            terms = [intent.raw_query]
        if intent.brand:
            terms.append(intent.brand)

        # Hybrid retrieval: embed the full natural-language query + key intent attributes so
        # semantic vector search captures meaning even when phrasing doesn't match product titles.
        embed_parts: list[str] = []
        if intent.raw_query.strip():
            embed_parts.append(intent.raw_query.strip())
        elif terms:
            embed_parts.append(" ".join(terms))
        if intent.category and intent.category not in intent.raw_query.lower():
            embed_parts.append(intent.category)
        if intent.occasion:
            embed_parts.append(intent.occasion)
        if intent.material:
            embed_parts.append(intent.material)
        embed_input = " ".join(embed_parts).strip()

        query_embedding: list[float] | None = None
        skip_remote_embed = bool(intent.require_studio_ready and intent.category)
        if embed_input and not skip_remote_embed:
            try:
                query_embedding = await asyncio.wait_for(self._llm.embed_text(embed_input), timeout=2.5)
            except Exception as exc:
                logger.debug("Catalog query embedding skipped (%s); using lexical search.", exc)

        from app.connectors.context_enrichment import OCCASION_FORBIDDEN_SUBCATEGORIES, canonical_occasion
        from app.connectors.gemini_db import is_placeholder_product, is_unrequested_intimate_or_swim

        occ = canonical_occasion(intent.occasion)
        excl_subcats = list(intent.exclude_subcategories)
        if occ and not terms:
            excl_subcats.extend(OCCASION_FORBIDDEN_SUBCATEGORIES.get(occ, ()))

        products = await self._repo.search_products(
            query_terms=terms,
            category=intent.category,
            sources=intent.include_sources or None,
            exclude_sources=intent.exclude_sources or None,
            price_min=intent.price_min,
            price_max=intent.price_max,
            query_embedding=query_embedding,
            limit=limit,
            brand=intent.brand,
            gender=intent.gender,
            occasions=[occ] if occ else None,
            climate=intent.climate,
            style=intent.style,
            exclude_subcategories=excl_subcats or None,
            require_studio_ready=intent.require_studio_ready or intent.forbid_multipack,
        )
        return [
            p
            for p in products
            if not (self._repo.name == "supabase" and is_placeholder_product(p))
            and not is_unrequested_intimate_or_swim(p.title, intent.raw_query)
        ]
