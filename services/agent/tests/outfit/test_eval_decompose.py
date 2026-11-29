from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.jobs.outfit.eval_decompose import evaluate_images, score_items
from app.outfit.schemas import DecomposeResponse, GarmentItem


def test_eval_counts_repeated_categories_and_matches_colors_without_order():
    expected = [
        {"category": "accessories", "color": "black"},
        {"category": "accessories", "color": "brown"},
    ]
    actual = [
        GarmentItem(id="hat", category="accessories", color="brown"),
        GarmentItem(id="belt", category="accessories", color="black"),
    ]

    assert score_items(expected, actual) == (1.0, 1.0, 1.0, [])
    assert score_items(expected, actual[1:]) == (0.5, 1.0, 1.0, ["thiếu 1 accessories/brown"])


def test_eval_records_extra_items_even_if_expected_category_and_color_match():
    expected = [{"category": "tops", "color": "white"}]
    actual = [
        GarmentItem(id="shirt", category="tops", color="white"),
        GarmentItem(id="bag", category="bags", color="black"),
    ]

    assert score_items(expected, actual) == (1.0, 0.5, 1.0, ["thừa 1 bags"])


async def test_acceptance_rejects_correct_labels_returned_by_fallback(tmp_path):
    expected = {"source.png": {"items": [{"category": "tops", "color": "white"}]}}
    result = DecomposeResponse(
        source_image_url="source.png",
        items=[GarmentItem(id="top", category="tops", color="white")],
        provider="heuristic(fallback)",
        latency_ms=2,
    )
    decompose = SimpleNamespace(run=AsyncMock(return_value=result))

    rows, passed = await evaluate_images(decompose, tmp_path, expected, acceptance=True)
    assert passed == 0
    assert "fallback" in rows[0]["sai"]
