from __future__ import annotations

from app.connectors.base import BaseConnector
from app.providers.database import CatalogRepository
from app.providers.llm import LLMProvider
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product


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

        # Hybrid retrieval: SQLite falls back to lexical scoring when no embedding is available,
        # while Supabase uses the same vector through the pgvector RPC.
        query_embedding: list[float] | None = None
        if terms:
            query_embedding = await self._llm.embed_text(" ".join(terms))

        return await self._repo.search_products(
            query_terms=terms,
            category=intent.category,
            sources=intent.include_sources or None,
            exclude_sources=intent.exclude_sources or None,
            price_min=intent.price_min,
            price_max=intent.price_max,
            query_embedding=query_embedding,
            limit=limit,
        )
