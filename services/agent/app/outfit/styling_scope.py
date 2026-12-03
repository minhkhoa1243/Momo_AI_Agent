"""Deterministic Style Studio scopes shared by slot retrieval and final assembly.

Hard guardrails (reject): wrong slot, opposite-gender or kids' items, utility gear (raincoats, protective
wear), style-incompatible garments, and — for occasion themes only — a garment that is not that occasion.
Style relevance is otherwise a soft ranking signal (``style_score``), never a substring requirement.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace

from app.connectors.context_enrichment import is_multipack_title
from app.connectors.gemini_db import is_placeholder_product, is_unrequested_intimate_or_swim
from app.connectors.normalizers import classify_fashion_title
from app.pipeline.ranking import is_unrequested_childrenswear
from app.search_constraints import price_bounds

from .schemas import CandidateProduct, Category, ComposeRequest, Gender, Occasion, StylingTheme
from .style_blueprints import (
    _OCCASION_ALIASES,
    PRESETS,
    StyleBlueprint,
    fold,
    free_text,
    heuristic_blueprint,
    match_occasion,
    match_style,
    style_label,
)

CORE_SLOTS: tuple[Category, ...] = ("tops", "bottoms", "shoes")
_UTILITY = (
    r"ao mua|ao khoac (?:di mua|chong mua)|quan ao mua|rain ?coats?|ponchos?|bao ho|protective gear|safety boots?|school uniform|"
    r"dong phuc|ao phan quang|reflective vest"
)
_AGE = (
    r"infant|child|childrenswear|youth|teen|juvenile|em be|hoc sinh tieu hoc|tre em|thieu nhi|be gai|be trai|"
    r"kids?|girls?|boys?|so sinh|junior"
)
# Gender markers. Vietnamese words are matched with diacritics so "đậm" (dark) is not "đầm" (dress)
# and "nam nữ" (unisex) is not read as women's wear.
_FEMALE_VI = r"nữ|váy|đầm|cao gót|búp bê|croptop|crop top|bầu|hai dây"
_FEMALE_EN = r"women(?:s)?|woman|female|ladies|lady|heels?|ballet flats?"
_FEMALE_ASCII = r"nu|vay|dam"  # only when the seller typed the title without diacritics
_MALE_VI = r"nam"
_MALE_EN = r"men(?:s)?|man|male"
_UNISEX_VI = r"unisex|nam nữ|nam/nữ|nam & nữ|nam và nữ|nam-nữ|cặp đôi|couple"
_UNISEX_ASCII = r"unisex|nam nu|cap doi|couple"
# Layering garments that the title classifier files under outerwear but that work as the top of an outfit.
_LAYER_TOP = r"hoodie|sweat\w*|sweater|ao ni|cardigan|bomber|ao khoac|jacket|ao len"
_OPTIONAL = {
    "sport": r"ao khoac the thao|ao khoac chay bo|track jacket|training jacket",
    "work": r"blazer|vest|ao khoac cong so",
    "old_money": r"blazer|cardigan|vest|trench",
    "party": r"blazer|vest|tuxedo",
    "date": r"cardigan|blazer|ao khoac nhe",
    "casual": r"ao khoac|jacket|cardigan",
    "streetwear": r"bomber|denim jacket|ao khoac jean|hoodie",
    "minimalist": r"ao khoac tron|blazer|cardigan|trench",
}
_THEME_OCCASION: dict[str, Occasion] = {"old_money": "work", "streetwear": "casual", "minimalist": "casual"}


def _matches(text: str, pattern: str) -> bool:
    return bool(pattern) and bool(re.search(rf"\b(?:{pattern})\b", text))


def _scope_text(raw: str) -> str:
    return fold(raw)


def _raw_text(raw: str) -> str:
    text = unicodedata.normalize("NFC", raw or "").lower()
    text = re.sub(r"\bviệt\s*nam\b|\bviet\s*nam\b|\bvn\b", " ", text)
    return re.sub(r"[^\w/&\-]+", " ", text).strip()


def _gender_markers(raw: str, folded: str) -> tuple[bool, bool, bool]:
    """(female, male, unisex) markers found in a product's title or metadata."""
    ascii_only = raw.isascii()
    unisex = _matches(raw, _UNISEX_VI) or (ascii_only and _matches(folded, _UNISEX_ASCII))
    female = (
        _matches(raw, _FEMALE_VI) or _matches(folded, _FEMALE_EN) or (ascii_only and _matches(folded, _FEMALE_ASCII))
    )
    male = _matches(raw, _MALE_VI) or _matches(folded, _MALE_EN)
    return female, male, unisex


@dataclass(frozen=True)
class StylingScope:
    theme: StylingTheme
    occasion: Occasion
    gender: Gender | None
    budget: int | None
    utility: bool
    blueprint: StyleBlueprint | None = None
    dynamic_prompt: str | None = None  # set when the style came from free text (LLM planner may refine it)

    @property
    def bp(self) -> StyleBlueprint:
        return self.blueprint or PRESETS.get(self.theme) or PRESETS["casual"]

    @property
    def label(self) -> str | None:
        return self.bp.label

    def with_blueprint(self, blueprint: StyleBlueprint) -> StylingScope:
        theme = blueprint.theme
        return replace(self, theme=theme, occasion=_THEME_OCCASION.get(theme, theme), blueprint=blueprint)

    def tiers(self, category: Category) -> list[list[str]]:
        return self.bp.tiers(category, self.gender)

    def query(self, category: Category, *, alternate: bool = False) -> str:
        """Primary (or secondary) garment query for a slot. Kept for callers of the previous API."""
        strict, medium, broad = self.tiers(category)
        if alternate:
            return (medium or broad or strict)[0]
        return (strict or medium or broad)[0]

    def _slot_ok(self, item: CandidateProduct, category: Category) -> bool:
        classified = classify_fashion_title(item.title)
        if category == "tops" and item.category in {"tops", "outerwear"}:
            return classified == "tops" or (classified == "outerwear" and _matches(_scope_text(item.title), _LAYER_TOP))
        return item.category == category and classified == category

    def accepts_audience(self, item: CandidateProduct) -> bool:
        attributes = item.attributes
        evidence = " ".join(
            str(attributes.get(key) or "")
            for key in (
                "category",
                "subcategory",
                "source_category",
                "tags",
                "gender",
                "age_group",
                "audience",
            )
        )
        text = _scope_text(f"{item.title} {evidence}")
        age_text = re.sub(r"\bbaby tees?\b", "tee", text)
        return (
            not is_unrequested_childrenswear(age_text, "")
            and not _matches(age_text, _AGE)
            and self._gender_ok(item, f"{_raw_text(item.title)} {_raw_text(evidence)}", text)
        )

    def accepts_garment(self, item: CandidateProduct, category: Category) -> bool:
        if (
            item.source == "demo"
            or item.price <= 0
            or is_placeholder_product(item)
            or item.attributes.get("studio_ready") is False
            or not self._slot_ok(item, category)
            or is_multipack_title(item.title)
            or is_unrequested_intimate_or_swim(item.title, "")
        ):
            return False
        # Preserve the distinction between đẹp (pretty) and dép (slippers).
        title = _scope_text(re.sub(r"\bđẹp\b", " ", item.title, flags=re.IGNORECASE))
        evidence = _scope_text(
            " ".join(
                str(item.attributes.get(key) or "")
                for key in (
                    "category",
                    "subcategory",
                    "source_category",
                    "tags",
                )
            )
        )
        text = f"{title} {evidence}"
        if _matches(text, _UTILITY):
            return False
        if category == "shoes" and _matches(title, r"giay (?:da bong|bong da|golf)|football boots?|soccer cleats?"):
            return False
        if category == "outerwear":
            return _matches(title, _OPTIONAL.get(self.theme, ""))
        if category not in CORE_SLOTS:
            return False
        rule = self.bp.slots[category]
        if rule.exclude and _matches(text, rule.exclude) and not (rule.unless and _matches(title, rule.unless)):
            return False
        return not rule.require or _matches(title, rule.require)

    def accepts(self, item: CandidateProduct, category: Category) -> bool:
        return self.accepts_audience(item) and self.accepts_garment(item, category)

    def _gender_ok(self, item: CandidateProduct, raw: str, folded: str) -> bool:
        """Blocklist, not allowlist: keep explicit and neutral/unisex items, reject the opposite gender."""
        if self.gender not in {"male", "female"}:
            return True
        female, male, unisex = _gender_markers(raw, folded)
        meta = (item.gender or "").lower()
        if self.gender == "male":
            return meta != "female" and (unisex or not female)
        return meta != "male" and (unisex or not male)

    def style_score(self, item: CandidateProduct, category: Category) -> float:
        """Soft rank: style cues in the title, then explicit gender over unisex. Never used to reject."""
        title = _scope_text(item.title)
        pattern = self.bp.boost_pattern(category) if category in self.bp.slots else ""
        hits = len(set(re.findall(rf"\b(?:{pattern})\b", title))) if pattern else 0
        score = min(hits, 3) / 3
        if self.gender in {"male", "female"}:
            female, male, unisex = _gender_markers(_raw_text(item.title), title)
            explicit = (male if self.gender == "male" else female) and not unisex
            score += 0.25 if explicit or item.gender == self.gender else 0.0
        return score


def resolve_scope(req: ComposeRequest) -> StylingScope:
    prompt = req.style_query or ""
    text = _scope_text(prompt)
    style = match_style(prompt)
    prompt_occasion = match_occasion(prompt)
    leftover = free_text(_strip_occasions(prompt))
    dynamic = None
    if req.constraints.occasion == "sport":
        blueprint = PRESETS["sport"]
    elif style:
        blueprint = PRESETS[style]
    elif leftover:
        # Free text outside the curated map: heuristic now, the LLM planner may refine it in compose.
        dynamic = prompt
        blueprint = heuristic_blueprint(prompt, style_label(prompt) or None)
    else:
        occasion = req.constraints.occasion or prompt_occasion or "casual"
        blueprint = PRESETS[occasion]
    theme: StylingTheme = blueprint.theme
    female = _matches(text, r"nu|women(?:s)?|woman|female|ladies")
    male = _matches(text, r"nam|men(?:s)?|man|male")
    prompt_gender = ("female" if female else "male") if female != male else None
    gender = req.gender or prompt_gender or (req.user_preferences.gender if req.user_preferences else None)
    _, prompt_budget = price_bounds(prompt)
    clear_budget = _matches(text, r"no budget|bo ngan sach|khong gioi han")
    amounts = [value for value in (prompt_budget, req.constraints.budget) if value is not None]
    budget = None if clear_budget else min(amounts, default=None)
    if budget is None and req.user_preferences and not clear_budget:
        budget = req.user_preferences.default_budget
    occasion: Occasion = _THEME_OCCASION.get(theme, theme)  # type: ignore[assignment]
    return StylingScope(theme, occasion, gender, budget, _matches(text, _UTILITY), blueprint, dynamic)


def _strip_occasions(prompt: str) -> str:
    text = fold(prompt)
    for _, pattern in _OCCASION_ALIASES:
        text = re.sub(rf"\b(?:{pattern})\b", " ", text)
    return text
