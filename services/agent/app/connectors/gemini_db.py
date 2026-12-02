from __future__ import annotations

import asyncio
import logging
import re

from pydantic import BaseModel, Field

from app.connectors.base import BaseConnector
from app.providers.api_budget import ApiBudgetGovernor
from app.providers.database import CatalogRepository, normalize_vi
from app.providers.llm import LLMProvider
from app.schemas.intent import ParsedIntent
from app.schemas.product import Product

logger = logging.getLogger(__name__)

_INTIMATE_SWIM_TOKENS: tuple[str, ...] = (
    "bikini",
    "do boi",
    "quan boi",
    "ao boi",
    "swimwear",
    "swimsuit",
    "do lot",
    "quan lot",
    "ao lot",
    "noi y",
    "underwear",
    "lingerie",
    "boxer",
    "briefs",
    "thong",
    "bra ",
    " bralette",
)

_CANONICAL_CATEGORIES: frozenset[str] = frozenset(
    {"tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"}
)


_PLACEHOLDER_IMAGE_HOSTS: tuple[str, ...] = ("placehold.co", "via.placeholder.com", "dummyimage.com")


def is_placeholder_product(product: Product) -> bool:
    """Return True if a product only has synthetic demo placeholder images (e.g. placehold.co)."""
    if not product.images:
        return True
    return all(any(host in str(img).lower() for host in _PLACEHOLDER_IMAGE_HOSTS) for img in product.images)


def is_unrequested_intimate_or_swim(title: str, query: str) -> bool:
    """Return True if a product is swimwear/underwear that the user did not ask for."""
    norm_title = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(title)).strip()} "
    norm_query = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(query)).strip()} "
    if any(tok in norm_query for tok in _INTIMATE_SWIM_TOKENS) or " boi " in norm_query:
        return False
    return any(tok in norm_title for tok in _INTIMATE_SWIM_TOKENS)


class GeminiDBQueryPlan(BaseModel):
    """Structured database retrieval plan produced by Gemini."""

    search_queries: list[str] = Field(
        default_factory=list,
        description="1 to 3 focused Vietnamese/English keyword queries for database search",
    )
    categories: list[str] = Field(
        default_factory=list,
        description="Relevant canonical categories from: tops, bottoms, outerwear, dresses, shoes, bags, accessories",
    )
    exclude_terms: list[str] = Field(
        default_factory=list,
        description="Keywords that indicate mismatched products to exclude (e.g. bikini, underwear)",
    )
    semantic_query: str = Field(
        default="",
        description="Clean natural-language phrase for 768-dim vector similarity search",
    )


class GeminiDBFilterDecision(BaseModel):
    """Structured semantic relevance filter & rerank decision produced by Gemini."""

    keep_indices: list[int] = Field(
        default_factory=list,
        description="1-based indices of candidate products that genuinely match the user request, ordered best-first",
    )
    drop_indices: list[int] = Field(
        default_factory=list,
        description="1-based indices of clearly irrelevant or mismatched products (e.g. swimwear for casual outfit)",
    )


class GeminiDatabaseConnector(BaseConnector):
    """
    Gemini-powered database connector wrapping Supabase pgvector / local SQLite.

    Capabilities:
    1. Query Planning: turns natural-language or multi-item requests (e.g. 'set áo quần tầm 300k')
       into structured DB queries + vector embeddings.
    2. Semantic Sanity Filtering: drops mismatched catalog candidates (e.g. Bikini Bottom for casual sets)
       and orders the most relevant DB items first.
    3. Catalog Enrichment (`ingest_products`): embeds and upserts web-discovered products back into the DB.
    """

    name = "gemini_db"

    def __init__(
        self,
        repo: CatalogRepository,
        llm: LLMProvider,
        enabled: bool = True,
        timeout_seconds: float = 6.0,
        api_budget: ApiBudgetGovernor | None = None,
    ):
        self._repo = repo
        self._llm = llm
        self._enabled = enabled
        self.timeout_seconds = timeout_seconds
        self._api_budget = api_budget

    @property
    def is_enabled(self) -> bool:
        return bool(self._enabled and self._llm.name != "local-heuristic")

    async def plan_queries(self, intent: ParsedIntent) -> GeminiDBQueryPlan | None:
        """Use Gemini to expand natural-language / multi-item intent into clean DB queries."""
        raw = intent.raw_query.strip()
        if not raw:
            return None

        system_instruction = (
            "You are a Vietnamese fashion database query planner. "
            "Given a shopping request, output a compact JSON plan to query a fashion catalog database. "
            "If the user asks for a set/outfit (e.g. 'set áo quần', 'phối đồ'), generate separate queries for "
            "each garment type (e.g. tops and bottoms) and include 'bikini', 'đồ lót', 'quần lót' in exclude_terms "
            "unless the user explicitly requested swimwear or underwear."
        )
        prompt = (
            f"User query: {raw}\n"
            f"Detected category: {intent.category or 'none'}\n"
            f"Keywords VI: {intent.keywords_vi}\n"
            f"Keywords EN: {intent.keywords_en}\n"
            f"Gender: {intent.gender or 'any'}, Color: {intent.color or 'any'}, "
            f"Budget: {intent.price_min or 0} - {intent.price_max or 'unlimited'} VND.\n"
            "Return 1-3 short database search queries, matching canonical categories, exclude_terms, and a semantic_query."
        )
        try:
            plan, _ = await asyncio.wait_for(
                self._llm.generate_structured(
                    prompt=prompt,
                    response_model=GeminiDBQueryPlan,
                    system_instruction=system_instruction,
                    temperature=0.1,
                ),
                timeout=3.0,
            )
            return plan
        except Exception as exc:
            logger.debug("Gemini DB query planning skipped (%s); using intent terms.", exc)
            return None

    async def filter_and_rerank(
        self,
        intent: ParsedIntent,
        candidates: list[Product],
        max_candidates: int = 24,
    ) -> list[Product]:
        """Use Gemini to drop clearly irrelevant DB matches and boost semantic order."""
        if len(candidates) <= 1 or not intent.raw_query.strip():
            return candidates

        head = candidates[:max_candidates]
        tail = candidates[max_candidates:]

        lines = [
            f"{idx}. [{p.category}] {p.title} | {p.price:,}đ | {p.brand or p.shop_name}"
            for idx, p in enumerate(head, start=1)
        ]
        system_instruction = (
            "You are a strict fashion relevance filter for a Vietnamese shopping database. "
            "Keep only products that genuinely fit the user's request. "
            "Drop clearly irrelevant items (for example: swimwear/bikini/underwear when the user asks for "
            "casual outfits, sets, trousers, or tops; wrong product type). "
            "Order keep_indices from most relevant to least relevant."
        )
        prompt = (
            f"User request: {intent.raw_query}\n"
            f"Category: {intent.category or 'any'} | Gender: {intent.gender or 'any'} | "
            f"Budget max: {intent.price_max or 'none'}\n"
            "Candidates:\n" + "\n".join(lines)
        )
        try:
            decision, _ = await asyncio.wait_for(
                self._llm.generate_structured(
                    prompt=prompt,
                    response_model=GeminiDBFilterDecision,
                    system_instruction=system_instruction,
                    temperature=0.0,
                ),
                timeout=3.0,
            )
        except Exception as exc:
            logger.debug("Gemini DB semantic filter skipped (%s).", exc)
            return candidates

        if decision is None or (not decision.keep_indices and not decision.drop_indices):
            return candidates

        dropped = {i for i in decision.drop_indices if 1 <= i <= len(head)}
        ordered: list[Product] = []
        seen: set[int] = set()

        total_kept = max(len(decision.keep_indices), 1)
        for rank_pos, idx in enumerate(decision.keep_indices):
            if 1 <= idx <= len(head) and idx not in dropped and idx not in seen:
                seen.add(idx)
                prod = head[idx - 1]
                # Blend Gemini rerank confidence into semantic_score without overwriting stronger pgvector scores.
                llm_score = max(0.55, round(0.95 - (rank_pos / total_kept) * 0.35, 4))
                if prod.semantic_score is None:
                    prod = prod.model_copy(update={"semantic_score": llm_score})
                else:
                    prod = prod.model_copy(update={"semantic_score": round(max(prod.semantic_score, llm_score), 4)})
                ordered.append(prod)

        # Preserve any unmentioned non-dropped items at the end so valid results aren't accidentally lost.
        for idx, prod in enumerate(head, start=1):
            if idx not in seen and idx not in dropped:
                ordered.append(prod)

        ordered.extend(tail)
        return ordered

    @staticmethod
    def _matches_exclude_terms(title: str, exclude_terms: list[str]) -> bool:
        if not exclude_terms:
            return False
        norm_title = f" {re.sub(r'[^a-z0-9]+', ' ', normalize_vi(title)).strip()} "
        for term in exclude_terms:
            norm_term = re.sub(r"[^a-z0-9]+", " ", normalize_vi(term)).strip()
            if norm_term and f" {norm_term} " in norm_title:
                return True
        return False

    @staticmethod
    def _needs_llm_query_expansion(intent: ParsedIntent) -> bool:
        """
        Skip expensive multi-second LLM `plan_queries` & `filter_and_rerank` roundtrips when the
        request is already a structured category/slot lookup (e.g. Outfit Shuffle, `< >` slot rotate,
        or clear single-category search), keeping DB retrieval < 120ms!
        """
        if intent.category:
            # Structured category/slot query already knows exact category & filters
            return False
        words = intent.raw_query.strip().split()
        # Only invoke LLM query expansion on open-ended multi-word styling/concept prompts without a category
        return len(words) >= 3

    async def search(self, intent: ParsedIntent, limit: int = 80) -> list[Product]:
        base_terms = list(dict.fromkeys([*intent.keywords_vi, *intent.keywords_en]))
        if not base_terms and not intent.category and intent.raw_query.strip():
            base_terms = [intent.raw_query.strip()]
        if intent.brand:
            base_terms.append(intent.brand)

        budget_allows_llm = (
            self._api_budget is None or not self._api_budget.is_provider_cooled_down("gemini")
        )
        use_llm_planner = self.is_enabled and budget_allows_llm and self._needs_llm_query_expansion(intent)
        plan = await self.plan_queries(intent) if use_llm_planner else None

        embed_input = (plan.semantic_query if plan and plan.semantic_query.strip() else "") or intent.raw_query.strip()
        if not embed_input and base_terms:
            embed_input = " ".join(base_terms)

        query_embedding: list[float] | None = None
        # Skip expensive external embedding API calls for generic Style Studio category/facet slot browses
        # (e.g. raw_query="áo" with category="tops" & require_studio_ready=True) so Shuffle stays <150ms!
        is_generic_studio_slot = bool(
            intent.require_studio_ready and intent.category and not base_terms and not intent.brand
        )
        if embed_input and not is_generic_studio_slot:
            try:
                query_embedding = await asyncio.wait_for(self._llm.embed_text(embed_input), timeout=2.5)
            except Exception as exc:
                logger.debug("Gemini DB embedding skipped (%s); using lexical search.", exc)

        # Build parallel DB sub-queries: primary intent query + up to 2 Gemini-planned sub-queries.
        sub_calls: list[tuple[list[str], str | None]] = [(base_terms, intent.category)]
        if plan:
            valid_cats = [c.strip().lower() for c in plan.categories if c.strip().lower() in _CANONICAL_CATEGORIES]
            planned_queries = [q.strip() for q in plan.search_queries if q.strip()][:3]
            for idx, q_text in enumerate(planned_queries):
                cat = valid_cats[idx] if idx < len(valid_cats) else (valid_cats[0] if len(valid_cats) == 1 else None)
                sub_calls.append(([q_text], cat))

        per_call_limit = max(20, limit // max(len(sub_calls), 1))

        from app.connectors.context_enrichment import OCCASION_FORBIDDEN_SUBCATEGORIES, canonical_occasion

        occ = canonical_occasion(intent.occasion)
        excl_subcats = list(intent.exclude_subcategories)
        if occ and not base_terms:
            excl_subcats.extend(OCCASION_FORBIDDEN_SUBCATEGORIES.get(occ, ()))

        async def _run_sub_query(terms: list[str], cat: str | None) -> list[Product]:
            return await self._repo.search_products(
                query_terms=terms,
                category=cat,
                sources=intent.include_sources or None,
                exclude_sources=intent.exclude_sources or None,
                price_min=intent.price_min,
                price_max=intent.price_max,
                query_embedding=query_embedding,
                limit=per_call_limit,
                brand=intent.brand,
                gender=intent.gender,
                occasions=[occ] if occ else None,
                climate=intent.climate,
                style=intent.style,
                exclude_subcategories=excl_subcats or None,
                require_studio_ready=intent.require_studio_ready or intent.forbid_multipack,
            )

        batches = await asyncio.gather(*(_run_sub_query(t, c) for t, c in sub_calls), return_exceptions=True)

        deduped: dict[str, Product] = {}
        exclude_terms = list(plan.exclude_terms) if plan else []
        for batch in batches:
            if isinstance(batch, BaseException):
                logger.debug("Gemini DB sub-query failed: %s", batch)
                continue
            for prod in batch:
                if self._repo.name == "supabase" and is_placeholder_product(prod):
                    continue
                if is_unrequested_intimate_or_swim(prod.title, intent.raw_query):
                    continue
                if self._matches_exclude_terms(prod.title, exclude_terms):
                    continue
                existing = deduped.get(prod.id)
                if existing is None or (prod.semantic_score or 0.0) > (existing.semantic_score or 0.0):
                    deduped[prod.id] = prod

        candidates = list(deduped.values())
        if use_llm_planner and candidates:
            candidates = await self.filter_and_rerank(intent, candidates)

        return candidates[:limit]

    async def ingest_products(self, products: list[Product], generate_embeddings: bool = True) -> int:
        """
        Enrich newly discovered products with Gemini batch context tags + contextual text embeddings
        and upsert them incrementally into Supabase/SQLite.
        """
        if not products:
            return 0
        from app.connectors.context_enrichment import (
            build_contextual_embedding_text,
            enrich_products_with_gemini_batch,
        )

        tagged = await enrich_products_with_gemini_batch(products, self._llm)
        sem = asyncio.Semaphore(6)

        async def _prepare(p: Product) -> Product:
            if not generate_embeddings or p.text_embedding or self._llm.name == "local-heuristic":
                return p
            async with sem:
                text = build_contextual_embedding_text(p)
                try:
                    vec = await asyncio.wait_for(self._llm.embed_text(text), timeout=2.5)
                    if vec:
                        return p.model_copy(update={"text_embedding": vec})
                except Exception as exc:
                    logger.debug("Embedding enrichment skipped for %s: %s", p.id, exc)
                return p

        enriched = list(await asyncio.gather(*(_prepare(p) for p in tagged)))
        return await self._repo.upsert_products(enriched)

    async def query_structured(
        self,
        *,
        category: str | None = None,
        brand: str | None = None,
        gender: str | None = None,
        color: str | None = None,
        source: str | None = None,
        price_min: int | None = None,
        price_max: int | None = None,
        sort_by: str = "sold_desc",
        limit: int = 20,
        raw_query: str = "",
    ) -> list[Product]:
        """Execute a direct structured filter & sort query against Supabase/SQLite."""
        from app.schemas.product import ProductSource

        parsed_source: ProductSource | None = None
        if source:
            try:
                parsed_source = ProductSource(source.strip().lower())
            except ValueError:
                parsed_source = None

        items = await self._repo.query_structured(
            category=category,
            brand=brand,
            gender=gender,
            color=color,
            source=parsed_source,
            price_min=price_min,
            price_max=price_max,
            sort_by=sort_by,
            limit=limit,
        )
        return [
            p
            for p in items
            if not (self._repo.name == "supabase" and is_placeholder_product(p))
            and not is_unrequested_intimate_or_swim(p.title, raw_query)
        ]

    async def get_catalog_stats(self, budget_max: int | None = None) -> dict[str, object]:
        """Return live catalog inventory summary (counts, price ranges, top brands)."""
        return await self._repo.get_catalog_stats(budget_max=budget_max)

    async def update_product_fields(
        self,
        product_id: str,
        *,
        category: str | None = None,
        brand: str | None = None,
        price: int | None = None,
        attributes_patch: dict[str, object] | None = None,
    ) -> Product | None:
        """Update metadata/attributes for an existing product in Supabase/SQLite."""
        return await self._repo.update_product_fields(
            product_id,
            category=category,
            brand=brand,
            price=price,
            attributes_patch=attributes_patch,
        )
