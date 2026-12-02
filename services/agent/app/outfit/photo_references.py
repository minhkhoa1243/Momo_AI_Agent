"""Discover reference photos without storing or inventing outfit images."""

from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from .schemas import Gender, OutfitPhotoReference, OutfitReference

_OUTFIT_WORDS = re.compile(r"\b(?:outfits?|lookbook|wears?|street style|attire|outfit ideas)\b", re.I)
_IGNORED_IMAGE = re.compile(r"(?:logo|banner|avatar|badge|tracking|icon|advert|sprite|pixel)", re.I)


def photo_query(keyword: str, gender: Gender | None) -> str:
    tokens = keyword.split()
    if gender in {"male", "female"}:
        tokens = [token for token in tokens if token not in {"men", "women", "mens", "womens"}]
        tokens.insert(0, "men's" if gender == "male" else "women's")
    if not {"outfit", "outfits"}.intersection(tokens):
        tokens.append("outfit")
    return " ".join(tokens)


def reference_url(raw: str) -> str | None:
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None or port not in {None, 443}:
        return None
    return raw if parsed.path and parsed.path != "/" else None


class EditorialPhotos(HTMLParser):
    def __init__(self, article: OutfitReference, query: str):
        super().__init__()
        self.article = article
        self.query = query
        self.candidates: list[tuple[int, OutfitPhotoReference]] = []

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        attributes = dict(attrs)
        source = attributes.get("data-src") or attributes.get("src") or ""
        alt = attributes.get("alt") or ""
        raw = reference_url(urljoin(self.article.url, source)) if source else None
        if not raw or _IGNORED_IMAGE.search(raw) or _IGNORED_IMAGE.search(alt):
            return

        width = attributes.get("width") or ""
        height = attributes.get("height") or ""
        if width.isdigit() and height.isdigit():
            w, h = int(width), int(height)
            if min(w, h) < 256 or w > 2 * h:
                return
        else:
            w = h = 0
        score = 2 * bool(_OUTFIT_WORDS.search(alt)) + bool(h > w > 0)
        self.candidates.append(
            (
                score,
                OutfitPhotoReference(
                    image_url=raw,
                    url=self.article.url,
                    title=(unescape(alt).strip() or self.article.title)[:180],
                    provider="editorial",
                    query=self.query,
                ),
            )
        )

    def best(self) -> list[OutfitPhotoReference]:
        ordered = [photo for _, photo in sorted(self.candidates, key=lambda entry: -entry[0])]
        seen: set[str] = set()
        selected = []
        for photo in ordered:
            if photo.image_url not in seen:
                seen.add(photo.image_url)
                selected.append(photo)
        return selected[:3]


async def google_images(client: httpx.AsyncClient, api_key: str, query: str) -> list[OutfitPhotoReference]:
    response = await client.post(
        "https://google.serper.dev/images",
        headers={"X-API-KEY": api_key},
        json={"q": query, "gl": "vn", "hl": "en", "num": 10},
    )
    response.raise_for_status()
    photos = []
    for row in response.json().get("images", []):
        image = reference_url(str(row.get("imageUrl") or "")) or reference_url(str(row.get("thumbnailUrl") or ""))
        page = reference_url(str(row.get("link") or ""))
        title = str(row.get("title") or row.get("source") or "").strip()[:180]
        if image and page and title:
            photos.append(
                OutfitPhotoReference(image_url=image, url=page, title=title, provider="google_images", query=query)
            )
    return photos[:5]
