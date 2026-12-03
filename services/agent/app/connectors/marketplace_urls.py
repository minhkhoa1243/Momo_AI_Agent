from __future__ import annotations

import ipaddress
import re
from urllib.parse import parse_qs, urlsplit

from app.schemas.product import ProductSource

MARKETPLACES = {
    ProductSource.SHOPEE: ("shopee.vn", "Shopee"),
    ProductSource.LAZADA: ("lazada.vn", "Lazada"),
    ProductSource.TIKTOK_SHOP: ("tiktok.com", "TikTok Shop"),
    ProductSource.TIKI: ("tiki.vn", "Tiki"),
}

_PRODUCT_PATHS = {
    ProductSource.SHOPEE: re.compile(r"(?:^/product/\d+/\d+/?$|^/[^/]+-i\.\d+\.\d+/?$)"),
    ProductSource.LAZADA: re.compile(r"^/products/[^/]+-i\d+(?:-s\d+)?\.html/?$"),
    ProductSource.TIKTOK_SHOP: re.compile(r"^/(?:shop/(?:[a-z]{2}/)?pdp/(?:[^/]+/)?|view/product/)\d+/?$"),
    ProductSource.TIKI: re.compile(r"^/[^/]*p\d+(?:\.html)?/?$"),
}

_NON_STORE_DOMAINS = (
    "google.com",
    "google.com.vn",
    "googleusercontent.com",
    "vertexaisearch.cloud.google.com",
    "youtube.com",
    "facebook.com",
    "instagram.com",
    "s.shopee.vn",
    "shope.ee",
)


def public_listing_url(value: str) -> str | None:
    url = value.strip()
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").rstrip(".")
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or "." not in host or parsed.username is not None:
        return None
    if port not in {None, 80, 443} or host.endswith((".local", ".internal", ".localhost")):
        return None
    try:
        if not ipaddress.ip_address(host).is_global:
            return None
    except ValueError:
        pass
    return url


def unwrap_search_result_url(value: str) -> str | None:
    url = public_listing_url(value)
    if not url:
        return None
    parsed = urlsplit(url)
    host = (parsed.hostname or "").removeprefix("www.")
    if host in {"google.com", "google.com.vn"} and parsed.path in {"/goto", "/url"}:
        params = parse_qs(parsed.query)
        target = params.get("url") or params.get("q")
        return public_listing_url(target[0]) if target else None
    return url


def listing_source(url: str) -> ProductSource | None:
    if not public_listing_url(url):
        return None
    parsed = urlsplit(url)
    host = parsed.hostname.rstrip(".")
    for source, (domain, _) in MARKETPLACES.items():
        if host == domain or host.endswith(f".{domain}"):
            return source if _PRODUCT_PATHS[source].fullmatch(parsed.path) else None
    if any(
        host == domain or host.endswith(f".{domain}") or host.startswith(f"{domain}.")
        for domain in (*_NON_STORE_DOMAINS, *(domain for domain, _ in MARKETPLACES.values()))
    ):
        return None
    path = parsed.path.strip("/")
    if not path or path.split("/")[0].lower() in {
        "search",
        "tim-kiem",
        "collection",
        "collections",
        "category",
        "danh-muc",
        "blogs",
        "blog",
        "pages",
    }:
        # Shopify can expose a product under /collections/<name>/products/<handle>.
        if "/products/" not in parsed.path:
            return None
    return ProductSource.LOCAL_BRAND
