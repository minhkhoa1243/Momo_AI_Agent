from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field

from app.providers.database import normalize_vi
from app.providers.llm import LLMProvider, TokenUsage
from app.schemas.intent import ChipType, ParsedIntent
from app.schemas.product import ProductCard


class RagNarrative(BaseModel):
    lead: str = Field(min_length=1, max_length=280)
    cited_product_ids: list[str] = Field(min_length=1, max_length=3)


def build_retrieved_context(cards: list[ProductCard], limit: int = 8) -> list[dict[str, object]]:
    """Return ranked, verified product facts for retrieval-augmented generation."""
    return [
        {
            "id": card.id,
            "rank": rank,
            "title": card.title,
            "brand": card.brand,
            "source": card.source.value,
            "price_vnd": card.price,
            "rating": card.rating,
            "rating_count": card.rating_count,
            "sold_count": card.sold_count,
            "why_recommended": card.why_recommended,
            "price_comparison_summary": card.price_comparison_summary,
        }
        for rank, card in enumerate(cards[:limit], start=1)
    ]


class ProductRAG:
    """Ground chat summaries in the already retrieved and ranked product catalog."""

    def __init__(self, llm: LLMProvider):
        self._llm = llm

    async def summarize(
        self,
        intent: ParsedIntent,
        cards: list[ProductCard],
        relaxed: list[str],
        failed_sources: list[str],
    ) -> tuple[str, TokenUsage]:
        if not cards:
            if intent.locale == "en":
                text = (
                    "I couldn't find a match within your budget. Would you like to change the price limit?"
                    if intent.price_max is not None
                    else "No matching products were found within your filters."
                )
                if failed_sources:
                    text += f" Some sources were unavailable: {', '.join(failed_sources)}."
            else:
                text = (
                    "Mình chưa tìm thấy món phù hợp trong ngân sách. Bạn có muốn đổi mức giá tối đa không?"
                    if intent.price_max is not None
                    else "Chưa tìm thấy sản phẩm phù hợp trong các tiêu chí bạn chọn."
                )
                if failed_sources:
                    text += f" Một số nguồn chưa phản hồi: {', '.join(failed_sources)}."
            return text, TokenUsage()

        context = build_retrieved_context(cards)
        prompt = (
            f"Write one short, natural lead-in in {'English' if intent.locale == 'en' else 'Vietnamese'}.\n"
            f"User request: {intent.raw_query}\n"
            f"Verified retrieved product context (JSON): {json.dumps(context, ensure_ascii=False)}\n"
            f"Cited product IDs must be selected only from this context.\n"
            "The lead must not contain product names, brands, prices, ratings, review/sales counts, URLs, or digits. "
            "Do not make claims about product features. The application will render all product facts from source data."
        )
        generated, usage = await self._llm.generate_structured(
            prompt=prompt,
            response_model=RagNarrative,
            system_instruction=(
                "You are a grounded shopping assistant. Use retrieved context only. "
                "Never invent or restate product facts; return a brief generic lead and valid product IDs."
            ),
            temperature=0.1,
        )

        valid_ids = {card.id for card in cards[:3]}
        lead = generated.lead.strip() if generated and self._valid_lead(generated.lead, cards) else ""
        if generated and (not generated.cited_product_ids or not set(generated.cited_product_ids).issubset(valid_ids)):
            lead = ""
        if not lead:
            lead = self._fallback_lead(intent, len(cards))

        text = f"{lead}\n\n{self._render_verified_products(cards[:3], intent.locale)}"
        if len(cards) > 3:
            if intent.locale == "en":
                text += f"\nShowing the top 3 of {len(cards)} matching items."
            else:
                text += f"\nĐang hiển thị 3 trong {len(cards)} sản phẩm phù hợp."
        if relaxed:
            text += (
                f"\n{('Relaxed constraints' if intent.locale == 'en' else 'Đã nới tiêu chí')}: {', '.join(relaxed)}."
            )
        if failed_sources:
            text += (
                f"\n{('Unavailable sources' if intent.locale == 'en' else 'Nguồn chưa phản hồi')}: "
                f"{', '.join(failed_sources)}."
            )
        return text, usage

    @staticmethod
    def _valid_lead(lead: str, cards: list[ProductCard]) -> bool:
        if not lead.strip() or len(lead) > 280 or re.search(r"\d|https?://|www\.", lead, re.IGNORECASE):
            return False
        normalized = normalize_vi(lead)
        for card in cards:
            for fact in (card.title, card.brand, card.shop_name):
                if fact and len(normalize_vi(fact)) >= 3 and normalize_vi(fact) in normalized:
                    return False
        return True

    @staticmethod
    def _fallback_lead(intent: ParsedIntent, total: int) -> str:
        if intent.locale == "en":
            quality = "well-reviewed " if ChipType.TOP_RATED in intent.chips else ""
            budget = f" under {intent.price_max:,} VND".replace(",", ".") if intent.price_max else ""
            return f"I found {total} {quality}options matching your request{budget}. Here are the top verified picks:"
        quality = "ưu tiên đánh giá tốt " if ChipType.TOP_RATED in intent.chips else ""
        budget = f" dưới {intent.price_max:,}đ".replace(",", ".") if intent.price_max else ""
        return f"Mình tìm được {total} lựa chọn {quality}phù hợp{budget}. Đây là các gợi ý nổi bật:"

    @staticmethod
    def _render_verified_products(cards: list[ProductCard], locale: str) -> str:
        lines: list[str] = []
        for rank, card in enumerate(cards, start=1):
            price = f"{card.price:,}đ".replace(",", ".")
            if card.rating is None:
                rating = "rating unavailable" if locale == "en" else "chưa có đánh giá"
            elif card.rating_count > 0:
                reviews = f"{card.rating_count:,}".replace(",", ".")
                rating = (
                    f"{card.rating:.1f}★ ({reviews} reviews)"
                    if locale == "en"
                    else f"{card.rating:.1f}★ ({reviews} đánh giá)"
                )
            else:
                rating = f"{card.rating:.1f}★"
            lines.append(f"{rank}. {card.title} — {price} — {rating} — {card.shop_name}")
        return "\n".join(lines)
