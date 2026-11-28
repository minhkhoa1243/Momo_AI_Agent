from app.outfit.mannequin import all_specs, match
from app.outfit.rules import color_score, score_combo
from app.outfit.schemas import BodyProfile


def test_catalog_has_24_mannequins():
    assert len(all_specs()) == 24


def test_demo_body_maps_to_male_medium_regular():
    # §14.1: hình nhân 1m70 / 62kg — BMI 21.5 → regular
    assert match(BodyProfile(gender="male", height_cm=170, weight_kg=62)) == ("male", "medium", "regular")


def test_size_only_and_empty_profile():
    assert match(BodyProfile(gender="female", size="S")) == ("female", "medium", "regular")  # 155cm/45kg
    assert match(BodyProfile(gender="male", size="XL")) == ("male", "tall", "broad")  # 178cm/85kg
    assert match(BodyProfile()) == ("female", "medium", "regular")
    assert match(BodyProfile(gender="male", height_cm=182, weight_kg=95))[2] == "plus"


def test_color_rules():
    neutral, _ = color_score(["black", "white", "gray"])
    one_accent, _ = color_score(["black", "white", "olive"])
    clash, _ = color_score(["red", "green", "purple"])
    assert one_accent > neutral > clash


def test_occasion_and_formality_affect_score():
    work, _ = score_combo(["navy", "white", "black"], ["formal", "smart_casual", "formal"], "work")
    gym_for_work, _ = score_combo(["navy", "white", "black"], ["sporty", "sporty", "sporty"], "work")
    assert work.total > gym_for_work.total
    mixed, reason = score_combo(["black", "black"], ["sporty", "formal"], None)
    assert mixed.formality == 0 and "lệch phong cách" in reason
