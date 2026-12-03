"""Deterministic Style Studio scopes shared by slot retrieval and final assembly."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.connectors.context_enrichment import is_multipack_title
from app.connectors.gemini_db import is_placeholder_product, is_unrequested_intimate_or_swim
from app.connectors.normalizers import classify_fashion_title
from app.pipeline.ranking import is_unrequested_childrenswear
from app.search_constraints import fold_text, price_bounds

from .schemas import CandidateProduct, Category, ComposeRequest, Gender, Occasion, StylingTheme

CORE_SLOTS: tuple[Category, ...] = ("tops", "bottoms", "shoes")
_ALTERNATE_QUERIES = {
    "casual": ("áo polo basic", "quần short casual", "giày lười casual"),
    "work": ("áo blouse công sở", "quần âu công sở", "giày công sở đế thấp"),
    "date": ("áo polo dệt kim", "quần chinos", "giày loafer da"),
    "party": ("áo sơ mi dự tiệc", "quần ống suông dự tiệc", "giày da dự tiệc"),
    "sport": ("áo polo thể thao", "quần short chạy bộ", "giày thể thao"),
    "old_money": ("áo sơ mi linen", "quần chinos", "giày lười da"),
    "streetwear": ("áo hoodie streetwear", "quần jeans baggy", "giày thể thao streetwear"),
    "minimalist": ("áo thun basic", "quần ống suông", "giày loafer tối giản"),
}

# Each tuple gives a Vietnamese upstream query and positive garment cues.
_BLUEPRINTS = {
    "casual": (
        ("áo thun áo polo mặc hằng ngày", r"ao (?:thun|phong|polo|len|blouse|so mi)|t shirts?|tees?|polo|sweater|blouse|shirt"),
        ("quần jeans quần chinos casual", r"jeans?|quan (?:bo|kaki|chino|short|dui|dai|ong suong)|chinos?|casual pants|shorts"),
        ("giày sneaker casual", r"sneakers?|giay (?:the thao|luoi|vot)|loafer|trainers?|ballet flats?|giay bup be"),
    ),
    "work": (
        ("áo sơ mi công sở", r"so mi|blouses?|blazer|button (?:down|up)|dress shirts?|oxford shirts?"),
        ("quần tây công sở", r"quan (?:tay|au|cong so|ong suong)|tailored|trousers?|dress pants"),
        ("giày công sở loafer", r"giay (?:luoi|moi|tay|cong so|bup be|cao got)|loafer|oxford|derby|pumps?|ballet flats?"),
    ),
    "date": (
        ("áo sơ mi linen áo polo hẹn hò", r"so mi|polo|blouse|cardigan|linen shirt|knit top|ao len"),
        ("quần chinos quần tây dáng suông", r"chinos?|quan (?:kaki|tay|au|ong suong)|trousers?|tailored"),
        ("giày loafer da giày ballet", r"loafer|giay (?:luoi|moi|bup be|cao got)|ballet flats?|pumps?|derby|sneaker(?:s)? (?:da|trang)|leather sneakers?"),
    ),
    "party": (
        ("áo sơ mi satin áo kiểu dự tiệc", r"so mi|blouses?|satin|blazer|ao kieu|dress shirts?|sequin"),
        ("quần tây quần ống suông dự tiệc", r"quan (?:tay|au|ong suong|ong rong)|tailored|trousers?|dress pants"),
        ("giày da dự tiệc loafer cao gót", r"giay (?:tay|da|cao got|luoi)|oxford|derby|loafer|pumps?|heels?"),
    ),
    "sport": (
        ("áo thun thể thao", r"(?=.*\b(?:the thao|chay bo|gym|chong tham hut|training|running|activewear|athletic)\b)(?:.*\b)(?:ao (?:thun|phong|polo|tap|the thao)|tees?|t shirts?|polo|training tops?|running tops?)\b"),
        ("quần short thể thao", r"(?=.*\b(?:the thao|chay bo|gym|running|training|athletic|joggers?)\b)(?:.*\b)(?:quan (?:short|dui|ngan|jogger|the thao|tap)|shorts|joggers?|leggings)\b"),
        ("giày chạy bộ", r"giay (?:chay bo|the thao|tap gym)|running shoes?|training shoes?|gym shoes?|athletic sneakers?|sneakers? (?:the thao|chay bo|running)|trainers?"),
    ),
    "old_money": (
        ("áo polo dệt kim", r"polo|so mi|oxford shirts?|linen shirts?|knit tops?|cardigan|cashmere|ao len"),
        ("quần tây xếp ly", r"quan (?:tay|au|kaki|chino|xep ly)|chinos?|trousers?|tailored|pleated pants"),
        ("giày loafer da", r"loafer|giay (?:luoi|moi|tay|da|bup be)|oxford|derby|ballet flats?"),
    ),
    "streetwear": (
        ("áo thun oversize áo hoodie streetwear", r"ao (?:thun|phong)|hoodie|sweatshirt|graphic tee|oversize|t shirts?"),
        ("quần cargo quần jeans baggy", r"cargo|baggy|jeans?|quan bo|joggers?"),
        ("giày sneaker streetwear", r"sneakers?|giay (?:the thao|sneaker|vot)|trainers?"),
    ),
    "minimalist": (
        ("áo thun trơn áo sơ mi basic", r"ao (?:thun|phong|so mi|polo)|t shirts?|tees?|polo|blouses?|button down"),
        ("quần ống suông quần tây basic", r"quan (?:ong suong|tay|au|kaki)|straight leg|trousers?|chinos?"),
        ("giày sneaker trắng giày loafer tối giản", r"sneakers?|giay (?:the thao|luoi|moi|bup be)|loafer|ballet flats?"),
    ),
}
_THEME_RE = (
    ("old_money", r"old money|quiet luxury|co dien"),
    ("streetwear", r"streetwear|street style|duong pho"),
    ("minimalist", r"minimalist|minimalism|toi gian"),
    ("sport", r"sport(?:s|y)?|athletic|athleisure|the thao|gym|chay bo|running"),
    ("work", r"work|working|office|business casual|cong so|di lam"),
    ("date", r"date|dating|hen ho"),
    ("party", r"party|wedding|du tiec|di tiec|dam cuoi"),
    ("casual", r"casual|hang ngay|dao pho"),
)
_OCCASION: dict[str, Occasion] = {"old_money": "work", "streetwear": "casual", "minimalist": "casual"}
_SPORT_EXCLUDE = {
    "tops": r"so mi|vest|blazers?|len|sweaters?",
    "bottoms": r"quan (?:tay|au)|jeans?|kaki|chinos?",
    "shoes": r"sandals?|dep|xang dan|giay (?:tay|luoi|cao got)|loafers?|boots?|cleats?",
}
_SMART_EXCLUDE = {"bottoms": r"jeans?|quan (?:short|dui|ngan)|joggers?|leggings", "shoes": r"sandals?|dep|xang dan|sneakers?|chay bo|training"}
_UTILITY = r"ao mua|quan ao mua|rain ?coats?|ponchos?|(?:quan ao|do|ao|quan) bao ho|protective gear|dong phuc hoc sinh|school uniform"
_FEMALE = r"nu|women(?:s)?|woman|female|ladies|vay|dam|giay (?:cao got|bup be)|heels?|ballet flats?"
_MALE = r"nam|men(?:s)?|man|male"
_AGE = r"infant|child|childrenswear|youth|teen|juvenile|em be|hoc sinh tieu hoc|tre em|thieu nhi"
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


def _matches(text: str, pattern: str) -> bool:
    return bool(re.search(rf"\b(?:{pattern})\b", text))


def _scope_text(raw: str) -> str:
    text = fold_text(raw).replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@dataclass(frozen=True)
class StylingScope:
    theme: StylingTheme
    occasion: Occasion
    gender: Gender | None
    budget: int | None
    utility: bool

    def query(self, category: Category, *, alternate: bool = False) -> str:
        suffix = {"male": "nam", "female": "nữ"}.get(self.gender or "", "")
        index = CORE_SLOTS.index(category)
        terms = _BLUEPRINTS[self.theme][index][0]
        if alternate:
            terms = _ALTERNATE_QUERIES[self.theme][index]
            if self.gender == "male" and self.theme == "work" and category == "tops":
                terms = "áo sơ mi oxford công sở"
        elif self.theme == "work" and self.gender == "female":
            terms = ("áo sơ mi nữ áo blouse công sở", "quần tây ống suông công sở", "giày loafer giày búp bê công sở")[index]
        elif self.theme == "party" and self.gender == "female":
            terms = ("áo kiểu satin dự tiệc", "quần tây ống suông dự tiệc", "giày cao gót dự tiệc")[index]
        return f"{terms} {suffix}" if suffix and not terms.endswith(f" {suffix}") else terms

    def accepts(self, item: CandidateProduct, category: Category) -> bool:
        if item.category != category or item.source == "demo" or item.price <= 0 or is_placeholder_product(item):
            return False
        if (
            classify_fashion_title(item.title) != category
            or is_multipack_title(item.title)
            or is_unrequested_intimate_or_swim(item.title, "")
        ):
            return False
        title = _scope_text(item.title)
        attributes = item.attributes
        evidence = _scope_text(" ".join(str(attributes.get(k) or "") for k in (
            "category", "subcategory", "source_category", "tags", "gender", "age_group", "audience",
        )))
        text = re.sub(r"\b(?:viet nam|mau dam|dam mau)\b", " ", f"{title} {evidence}")
        if is_unrequested_childrenswear(text, "") or _matches(text, _AGE):
            return False
        blocked = _FEMALE if self.gender == "male" else _MALE if self.gender == "female" else None
        other = "female" if self.gender == "male" else "male" if self.gender == "female" else None
        if blocked and (item.gender == other or _matches(text, blocked)):
            return False
        if not self.utility and _matches(text, _UTILITY):
            return False
        if category == "outerwear":
            return _matches(title, _OPTIONAL[self.theme]) or (self.utility and _matches(title, _UTILITY))
        if category not in CORE_SLOTS:
            return False
        excluded = _SPORT_EXCLUDE if self.theme == "sport" else _SMART_EXCLUDE if self.theme in {
            "work", "party", "date", "old_money"
        } else {}
        # Rate the primary garment title, while using metadata to reject conflicting scope.
        return not (category in excluded and _matches(text, excluded[category])) and _matches(
            title, _BLUEPRINTS[self.theme][CORE_SLOTS.index(category)][1],
        )


def resolve_scope(req: ComposeRequest) -> StylingScope:
    text = _scope_text(req.style_query or "")
    found = next((theme for theme, pattern in _THEME_RE if _matches(text, pattern)), None)
    custom = found if found in _OCCASION else None
    theme = custom or req.constraints.occasion or found or "casual"
    female = _matches(text, r"nu|women(?:s)?|woman|female|ladies")
    male = _matches(text, _MALE)
    prompt_gender = ("female" if female else "male") if female != male else None
    gender = req.gender or prompt_gender or (req.user_preferences.gender if req.user_preferences else None)
    _, prompt_budget = price_bounds(req.style_query or "")
    clear_budget = _matches(text, r"no budget|bo ngan sach|khong gioi han")
    budget = None if clear_budget else prompt_budget if prompt_budget is not None else req.constraints.budget
    if budget is None and req.user_preferences and not clear_budget:
        budget = req.user_preferences.default_budget
    return StylingScope(theme, _OCCASION.get(theme, theme), gender, budget, _matches(text, _UTILITY))
