"""Canonical fashion attribute normalizers shared across Role B connectors and Role C outfit rules.

Keys match Role C's `app/outfit/colors.py` (16 English color keys) and `app/outfit/rules.py`
(5 formality style keys: sporty, street, casual, smart_casual, formal) so synced catalog
products plug directly into outfit composition without translation mismatches.
"""

from __future__ import annotations

import re
import unicodedata

from app.providers.database import normalize_vi

CANONICAL_COLORS: frozenset[str] = frozenset(
    {
        "black",
        "white",
        "gray",
        "beige",
        "cream",
        "navy",
        "denim",
        "brown",
        "olive",
        "green",
        "blue",
        "red",
        "pink",
        "yellow",
        "orange",
        "purple",
    }
)

CANONICAL_STYLES: frozenset[str] = frozenset({"sporty", "street", "casual", "smart_casual", "formal"})

_COLOR_ALIASES: dict[str, str] = {
    "grey": "gray",
    "charcoal": "gray",
    "silver": "gray",
    "ivory": "cream",
    "khaki": "beige",
    "sand": "beige",
    "camel": "brown",
    "tan": "brown",
    "maroon": "red",
    "burgundy": "red",
    "wine": "red",
    "lavender": "purple",
    "violet": "purple",
    "mint": "green",
    "moss": "olive",
    "army": "olive",
}

# Accented Vietnamese whole-word color patterns (avoids homograph collisions:
# "trắng" != "thời trang", "đen" != "đến", "hồng" != "chống/không", "đỏ" != "đồ", "tím" != "tìm", "cát" != "cắt").
_ACCENTED_VI_COLORS: list[tuple[str, tuple[str, ...]]] = [
    ("olive", ("xanh rêu", "màu rêu", "rêu")),
    ("navy", ("xanh navy", "xanh than", "xanh đen")),
    ("denim", ("xanh denim",)),
    ("cream", ("trắng kem", "màu kem", "kem")),
    ("beige", ("màu be", "be nhạt", "be đậm", "màu cát")),
    ("black", ("màu đen", "đen tuyền", "đen")),
    ("white", ("màu trắng", "trắng")),
    ("gray", ("màu xám", "xám", "màu ghi")),
    ("brown", ("màu nâu", "nâu")),
    ("green", ("xanh lá", "xanh ngọc", "xanh lục")),
    ("blue", ("xanh dương", "xanh nhạt", "xanh đậm", "xanh da trời", "xanh biển")),
    ("red", ("màu đỏ", "đỏ đô", "đỏ đậm", "đỏ tươi", "đỏ")),
    ("pink", ("màu hồng", "hồng")),
    ("yellow", ("màu vàng", "vàng")),
    ("orange", ("màu cam", "cam đất", "cam cháy")),
    ("purple", ("màu tím", "tím")),
]

# Token-padded accentless Vietnamese explicit phrases + English exact color tokens.
_PADDED_COLORS: list[tuple[str, tuple[str, ...]]] = [
    ("olive", (" xanh reu ", " mau reu ", " olive ", " army ", " moss ")),
    ("navy", (" xanh navy ", " navy ", " xanh than ", " xanh den ")),
    ("denim", (" xanh denim ", " denim ", " wash blue ", " indigo ")),
    ("cream", (" mau kem ", " trang kem ", " cream ", " ivory ")),
    ("beige", (" mau be ", " beige ", " be nhat ", " be dam ", " mau cat ", " sand ", " camel ")),
    ("black", (" mau den ", " black ", " wash black ", " jet black ")),
    ("white", (" mau trang ", " white ", " off white ")),
    ("gray", (" mau xam ", " mau ghi ", " grey ", " gray ", " washed grey ", " washed gray ", " charcoal ")),
    ("brown", (" mau nau ", " brown ", " chocolate ", " mocha ", " tan ")),
    ("green", (" xanh la ", " green ", " mint ", " emerald ")),
    ("blue", (" xanh duong ", " xanh nhat ", " xanh dam ", " xanh da troi ", " blue ", " sky blue ", " cobalt ")),
    ("red", (" mau do ", " do do ", " do dam ", " do tuoi ", " red ", " burgundy ", " maroon ", " wine ")),
    ("pink", (" mau hong ", " pink ", " pastel pink ", " rose ")),
    ("yellow", (" mau vang ", " yellow ", " mustard ")),
    ("orange", (" mau cam ", " orange ", " terracotta ")),
    ("purple", (" mau tim ", " purple ", " violet ", " lavender ")),
]

_STYLE_ALIASES: dict[str, str] = {
    "sport": "sporty",
    "athletic": "sporty",
    "gym": "sporty",
    "active": "sporty",
    "streetwear": "street",
    "hiphop": "street",
    "oversize": "street",
    "basic": "casual",
    "minimal": "casual",
    "minimalist": "casual",
    "daily": "casual",
    "vintage": "casual",
    "office": "smart_casual",
    "work": "smart_casual",
    "cong_so": "smart_casual",
    "business_casual": "smart_casual",
    "elegant": "formal",
    "luxury": "formal",
    "party": "formal",
    "suit": "formal",
}


def _pad_ascii(text: str) -> str:
    """Fold accents and replace punctuation with spaces for exact token/phrase boundary matching."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", normalize_vi(text)).strip()
    return f" {cleaned} " if cleaned else " "


_DRESS_WORD_VARIANTS = re.compile(r"\b(?:[dđ][aàáảãạăằắẳẵặâầấẩẫậ]m|v[aàáảãạăằắẳẵặâầấẩẫậ]y)\b", re.IGNORECASE)
_DRESS_WORDS = {"dam", "đầm", "vay", "váy"}


def remove_dress_homographs(text: str) -> str:
    """Keep garment words and remove collisions such as đậm, đám and vậy before accent folding."""
    return _DRESS_WORD_VARIANTS.sub(
        lambda match: match[0] if match[0].lower() in _DRESS_WORDS else " ",
        unicodedata.normalize("NFC", text),
    )


def has_shorts_phrase(text: str) -> bool:
    """Recognize shorts without confusing quần đùi with quần đũi (linen trousers)."""
    padded = _pad_ascii(re.sub(r"\bđũi\b", "linen", text, flags=re.IGNORECASE))
    return any(f" {term} " in padded for term in ("quan dui", "quan ngan", "quan short", "shorts", "jort", "jorts"))


def _pad_lower(text: str) -> str:
    """Keep Vietnamese diacritics intact while normalizing punctuation to spaces for boundary matching."""
    cleaned = re.sub(r"[^\w]+", " ", text.lower(), flags=re.UNICODE).replace("_", " ").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return f" {cleaned} " if cleaned else " "


def _match_color(text: str) -> str | None:
    vi_padded = _pad_lower(text)
    for key, phrases in _ACCENTED_VI_COLORS:
        if any(f" {p} " in vi_padded for p in phrases):
            return key
    ascii_padded = _pad_ascii(text)
    for key, patterns in _PADDED_COLORS:
        if any(p in ascii_padded for p in patterns):
            return key
    return None


def normalize_color(raw: str | None) -> str | None:
    """Normalize a raw color name (VN or EN) into one of Role C's 16 canonical color keys."""
    if not raw:
        return None
    norm = normalize_vi(raw)
    if norm in CANONICAL_COLORS:
        return norm
    if norm in _COLOR_ALIASES:
        return _COLOR_ALIASES[norm]
    # Also accept bare Vietnamese color names passed directly as a color field (e.g. "den", "trang", "xam")
    bare_vi = {
        "den": "black",
        "trang": "white",
        "xam": "gray",
        "ghi": "gray",
        "be": "beige",
        "kem": "cream",
        "nau": "brown",
        "reu": "olive",
        "do": "red",
        "hong": "pink",
        "vang": "yellow",
        "cam": "orange",
        "tim": "purple",
    }
    if norm in bare_vi:
        return bare_vi[norm]
    return _match_color(raw)


def infer_color(text: str, fallback: str | None = None) -> str | None:
    """Infer canonical English color key from Vietnamese/English product title & tags."""
    found = _match_color(text)
    if found:
        return found
    return normalize_color(fallback)


def normalize_style(raw: str | None, fallback: str = "casual") -> str:
    """Normalize style into Role C's 5 formality levels: sporty, street, casual, smart_casual, formal."""
    if not raw:
        return fallback
    norm = normalize_vi(raw).replace(" ", "_").replace("-", "_")
    if norm in CANONICAL_STYLES:
        return norm
    if norm in _STYLE_ALIASES:
        return _STYLE_ALIASES[norm]
    return fallback


def infer_style(text: str, default: str = "casual") -> str:
    """Infer canonical formality style from Vietnamese/English product title, tags & type."""
    t = _pad_ascii(text)
    if any(
        k in t for k in (" vest ", " suit ", " tuxedo ", " da hoi ", " du tiec ", " formal ", " ca vat ", " cravat ")
    ):
        return "formal"
    if any(
        k in t
        for k in (
            " cong so ",
            " blazer ",
            " so mi ",
            " quan tay ",
            " loafer ",
            " oxford ",
            " polo ",
            " smart ",
            " lich lam ",
            " office ",
        )
    ):
        return "smart_casual"
    if any(
        k in t
        for k in (
            " the thao ",
            " chay bo ",
            " gym ",
            " running ",
            " active ",
            " sport ",
            " sporty ",
            " chong uv ",
            " excool ",
            " tap luyen ",
        )
    ):
        return "sporty"
    if any(
        k in t
        for k in (
            " streetwear ",
            " oversize ",
            " oversized ",
            " boxy ",
            " cargo ",
            " hoodie ",
            " bomber ",
            " washed ",
            " graphic ",
            " jort ",
            " street ",
        )
    ):
        return "street"
    return normalize_style(default)


def infer_category(text: str, fallback: str = "tops") -> str:
    """Infer canonical 7-category value shared by Role B and Role C using token-boundary matching."""
    t = _pad_ascii(remove_dress_homographs(text))
    # Remove known false-positive modifiers before category classification
    t_clean = t.replace(" short sleeve ", " ").replace(" cao cap ", " ").replace(" cap cao ", " ")
    t_clean = re.sub(r"\bdress (shoes?|shirts?)\b", r"\1", t_clean)

    if any(
        k in t_clean
        for k in (
            " bomber ",
            " ao khoac ",
            " khoac ",
            " jacket ",
            " hoodie ",
            " blazer ",
            " cardigan ",
            " coat ",
            " mang to ",
            " gile ",
            " windbreaker ",
            " varsity ",
            " parka ",
            " trench ",
        )
    ):
        return "outerwear"
    if any(
        k in t_clean
        for k in (
            " chan vay ",
            " skirt ",
            " quan jean ",
            " quan jeans ",
            " quan tay ",
            " quan cargo ",
            " quan short ",
            " quan kaki ",
            " quan dai ",
            " quan ngan ",
            " quan au ",
            " quan ong ",
            " quan ",
            " jeans ",
            " trouser ",
            " trousers ",
            " pants ",
            " jort ",
            " jorts ",
            " short ",
            " shorts ",
            " culottes ",
            " sweatpants ",
            " sweatshorts ",
            " boxer ",
            " briefs ",
        )
    ):
        return "bottoms"
    if any(k in t_clean for k in (" dam ", " vay ", " dress ", " maxi ", " midi ")):
        return "dresses"
    if any(
        k in t_clean
        for k in (
            " giay ",
            " sneaker ",
            " sneakers ",
            " trainer ",
            " trainers ",
            " loafer ",
            " loafers ",
            " boot ",
            " boots ",
            " sandal ",
            " sandals ",
            " dep ",
            " shoe ",
            " shoes ",
            " oxford ",
            " derby ",
            " heel ",
            " heels ",
            " flats ",
        )
    ):
        return "shoes"
    if any(
        k in t_clean
        for k in (
            " tui ",
            " balo ",
            " bag ",
            " bags ",
            " tote ",
            " vi da ",
            " vi nam ",
            " vi nu ",
            " vi dung the ",
            " vi cam tay ",
            " vi card ",
            " wallet ",
            " wallets ",
            " cap da ",
            " clutch ",
            " crossbody ",
            " bowler ",
            " backpack ",
        )
    ):
        return "bags"
    if any(
        k in t_clean
        for k in (
            " ao ",
            " shirt ",
            " shirts ",
            " polo ",
            " tee ",
            " tees ",
            " so mi ",
            " thun ",
            " tank ",
            " sweatshirt ",
            " sweater ",
            " blouse ",
            " knit ",
            " longsleeve ",
            " croptop ",
            " top ",
            " jersey ",
            " tanktop ",
            " bra ",
        )
    ):
        return "tops"
    if any(
        k in t_clean
        for k in (
            " kinh mat ",
            " kinh ",
            " mu ",
            " non ",
            " that lung ",
            " day lung ",
            " belt ",
            " cap ",
            " hat ",
            " sunglasses ",
            " sunglass ",
            " ca vat ",
            " khan ",
            " vo ",
            " tat ",
            " socks ",
            " gang tay ",
            " khau trang ",
        )
    ):
        return "accessories"
    return fallback


NON_FASHION_TITLE = re.compile(
    r"\b(?:sua rua mat|sua uong|sua tuoi|len men|nuoc hoa|my pham|kem duong|dung dich ve sinh|"
    r"dau goi|prozyme|men tieu hoa|thuc an cho ca|dien thoai|op lung|"
    r"do choi|mo hinh|suu tam|mini brands?|zuru|bup be barbie|lego|"
    r"hop dung giay|sneaker box|tui giay|moc ao|qua tang khong ban|basic sample|"
    r"lot giay|day giay|xịt khu mui|xit khu mui|cay giu form|shoe tree|xi ve sinh|"
    r"face wash|cleanser|shampoo|perfume|fragrance|fish food|phone case|tu truyen|hoi ky|tieu thuyet|"
    r"khan giay|khan uot|giay uot|giay lau giay|khan lau giay|khan ve sinh giay|bo ve sinh giay|"
    r"ve sinh (?:giay|sneakers?)|bot giat giay|tham (?:tap|yoga|the duc|gym)|yoga mat|exercise mat|"
    r"paper towels?|wet wipes?|cleaning wipes?|tissues?|shoe cleaner|shoe cleaning|shoe wipes|sneaker wipes)\b"
)


def classify_fashion_title(title: str) -> str | None:
    """Require evidence from the product itself before showing it in fashion search."""
    text = _pad_ascii(remove_dress_homographs(title))
    text = re.split(r"\b(?:tang kem|free gift)\b", text, maxsplit=1)[0].rstrip() + " "
    if NON_FASHION_TITLE.search(text) or text.startswith((" sach ", " book ", " yakult ")):
        return None
    # Words describing appearance and products can fold to the same Vietnamese token.
    if not re.search(r"\bdép\b", title, re.IGNORECASE) and not text.startswith(" dep "):
        text = text.replace(" dep ", " ")
    if re.search(r"\b(?:so mi|shirts?)\b", text):
        text = text.replace(" oxford ", " ").replace(" dress shirt ", " shirt ")
    category = infer_category(text, fallback="")
    if not category and " jean " in text:
        return "bottoms"
    return category or None


def infer_gender(text: str, default: str = "unisex") -> str:
    """Infer male / female / unisex from Vietnamese/English product text."""
    t = _pad_ascii(text)
    has_male = any(k in t for k in (" nam ", " men ", " mens ", " male ", " boy ", " quy ong "))
    has_female = any(
        k in t
        for k in (" nu ", " women ", " womens ", " female ", " lady ", " dam ", " vay ", " chan vay ", " blouse ")
    )
    if " unisex " in t or (has_male and has_female):
        return "unisex"
    if has_female:
        return "female"
    if has_male:
        return "male"
    return default


def infer_material(text: str) -> str | None:
    """Infer common fashion fabric/material from text."""
    t = _pad_ascii(re.sub(r"\bđũi\b", "linen", text, flags=re.IGNORECASE))
    for mat, kws in (
        ("cotton", (" cotton ",)),
        ("linen", (" linen ", " vai dui ")),
        ("denim", (" denim ", " vai bo ", " jean ", " jeans ")),
        ("leather", (" da bo ", " da that ", " da pu ", " leather ")),
        ("fleece", (" ni bong ", " ni chan cua ", " fleece ")),
        ("wool", (" len ", " det kim ", " wool ", " knit ")),
        ("khaki", (" kaki ", " khaki ")),
        ("canvas", (" canvas ",)),
        ("polyester", (" polyester ", " vai du ", " chong nuoc ", " gio ")),
    ):
        if any(k in t for k in kws):
            return mat
    return None


_TIKI_SMALL_THUMB_RE = re.compile(r"(/cache/)(?:200x200|280x280|w200|w280)(/)", re.IGNORECASE)
_SUSPICIOUS_IMAGE_RE = re.compile(
    r"(?:favicon|brand[-_]?logo|/logo[._/-]|/icons?/|sprite|placeholder|placehold\.co|via\.placeholder|"
    r"dummyimage\.com|no[-_]?image|default[-_]?avatar|vertexaisearch\.cloud\.google\.com|"
    r"google\.com/images/branding|gstatic\.com/images/branding|\.svg(?:\?|$))",
    re.IGNORECASE,
)
_DEMOTED_PRIMARY_IMAGE_RE = re.compile(
    r"(?:size[-_]?chart|bang[-_]?size|huong[-_]?dan[-_]?chon[-_]?size|lookbook|(?:^|[_/-])look\d+(?:[_.-]|$)|"
    r"banner|promo[-_]?frame|voucher|freeship|screenshot)",
    re.IGNORECASE,
)


def is_suspicious_image_url(url: str | None) -> bool:
    """Reject logos, favicons, SVGs, placeholders, or search redirect URLs that are never real product photos."""
    raw = (url or "").strip()
    if not raw:
        return True
    if not (raw.startswith(("http://", "https://")) or raw.startswith("/")):
        return True
    return bool(_SUSPICIOUS_IMAGE_RE.search(raw))


def normalize_product_images(images: list[str] | None) -> list[str]:
    """Upgrade tiny Tiki thumbnails to 750x750, dedupe, and move lookbook/size-chart shots behind clean product shots."""
    if not images:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in images:
        u = str(raw or "").strip()
        if not u:
            continue
        if "tikicdn.com" in u.lower():
            u = _TIKI_SMALL_THUMB_RE.sub(r"\g<1>750x750\g<2>", u)
        if u not in seen:
            seen.add(u)
            cleaned.append(u)
    if len(cleaned) <= 1:
        return cleaned
    preferred = [u for u in cleaned if not _DEMOTED_PRIMARY_IMAGE_RE.search(u)]
    demoted = [u for u in cleaned if _DEMOTED_PRIMARY_IMAGE_RE.search(u)]
    return [*preferred, *demoted] if preferred else cleaned
