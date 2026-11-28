from __future__ import annotations

import pytest

from app.connectors.agentic_extractor import AgenticWebExtractor
from app.connectors.shopify_haravan import LocalBrandConfig, ShopifyHaravanConnector
from app.providers.llm import LocalHeuristicProvider

SAMPLE_LOCAL_BRAND_HTML = """
<!doctype html>
<html lang="vi">
<head>
  <title>Áo Khoác Bomber Nam Excool — Coolmate</title>
  <meta property="og:image" content="https://cdn.coolmate.me/bomber.jpg" />
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "Product",
    "name": "Áo Khoác Bomber Nam Excool Chống Nước",
    "brand": {"@type": "Brand", "name": "Coolmate"},
    "offers": {"@type": "Offer", "price": "449000", "priceCurrency": "VND"}
  }
  </script>
</head>
<body>
  <h1>Áo Khoác Bomber Nam Excool Chống Nước</h1>
  <p>Chất liệu cotton pha chống nhăn. Giá: 449.000đ</p>
  <table>
    <tr><th>Size</th><th>Chiều cao (cm)</th><th>Cân nặng (kg)</th><th>Ngực (cm)</th></tr>
    <tr><td>M</td><td>165-172</td><td>58-65</td><td>106</td></tr>
    <tr><td>L</td><td>172-178</td><td>65-73</td><td>112</td></tr>
  </table>
</body>
</html>
"""


@pytest.mark.asyncio
async def test_agentic_extractor_parses_jsonld_and_size_chart():
    extractor = AgenticWebExtractor(llm=LocalHeuristicProvider(), enable_crawl4ai=False)
    extracted = await extractor.extract_from_html(
        url="https://www.coolmate.me/product/ao-khoac-bomber-excool",
        html=SAMPLE_LOCAL_BRAND_HTML,
    )
    assert extracted.title == "Áo Khoác Bomber Nam Excool Chống Nước"
    assert extracted.brand == "Coolmate"
    assert extracted.category == "outerwear"
    assert extracted.price == 449000
    assert extracted.gender == "male"
    assert extracted.sizes == ["M", "L"]
    assert len(extracted.size_chart) == 2
    assert extracted.size_chart[0].height_cm_range == "165-172"

    canonical = extractor.to_canonical_product(extracted)
    assert canonical.source.value == "local_brand"
    assert len(canonical.attributes["size_chart"]) == 2


def test_shopify_haravan_normalizer():
    connector = ShopifyHaravanConnector()
    brand = LocalBrandConfig("Levents", "https://levents.asia", platform="shopify")
    mock_payload = {
        "products": [
            {
                "id": 9901,
                "title": "Levents Classic Tee Oversize Đen",
                "handle": "levents-classic-tee",
                "product_type": "T-Shirt",
                "tags": ["streetwear", "cotton"],
                "images": [{"src": "https://levents.asia/img1.jpg"}],
                "variants": [
                    {"option1": "M", "price": "390000.00", "compare_at_price": "450000.00"},
                    {"option1": "L", "price": "390000.00", "compare_at_price": "450000.00"},
                ],
            }
        ]
    }
    items = connector.normalize_json_products(brand, mock_payload)
    assert len(items) == 1
    assert items[0].price == 390000
    assert items[0].original_price == 450000
    assert items[0].attributes["sizes"] == ["L", "M"]
    assert items[0].shop_badge == "Official Local Brand"
