"""C6 — Luật phối đồ: chấm 1 combo theo 3 tiêu chí, mỗi tiêu chí ∈ [0, 1].

    total = W_COLOR·color + W_FORMALITY·formality + W_OCCASION·occasion

- color     : hài hòa màu. Trung tính phối được mọi thứ; tối đa 1–2 màu nhấn; 2 màu nhấn phải
              tương đồng (lệch hue < 45°) hoặc bổ túc (150°–210°).
- formality : các món cùng mức trang trọng (sporty 0 … formal 4).
- occasion  : mức trang trọng trung bình gần mức mục tiêu của dịp.

Mọi hằng số nằm ở đầu file để tinh chỉnh khi chạy eval (jobs/eval_compose.py). Hàm trả kèm
"lý do" ngắn tiếng Việt — UI hiện nguyên văn, không cần LLM (LLM chỉ là tùy chọn viết lại cho mượt).
"""

from __future__ import annotations

from collections.abc import Sequence

from .colors import COLOR_VI, hue_deg, is_neutral
from .schemas import Occasion, ScoreBreakdown

W_COLOR, W_FORMALITY, W_OCCASION = 0.45, 0.30, 0.25

FORMALITY = {"sporty": 0, "street": 1, "casual": 1.5, "smart_casual": 2.5, "formal": 4}
FORMALITY_MAX = 4
OCCASION_TARGET: dict[str, float] = {"sport": 0, "casual": 1.5, "date": 2.5, "work": 2.8, "party": 3.2}
OCCASION_VI = {"sport": "đi tập", "casual": "đi chơi", "date": "hẹn hò", "work": "đi làm", "party": "dự tiệc"}

ANALOGOUS_MAX_DEG = 45
COMPLEMENT_RANGE = (150, 210)


def color_score(colors: Sequence[str | None]) -> tuple[float, str]:
    known = [c for c in colors if c]
    accents = list(dict.fromkeys(c for c in known if not is_neutral(c)))
    if not known:
        return 0.6, "chưa rõ màu"
    if not accents:
        return 0.85, "toàn tông trung tính, dễ mặc"
    if len(accents) == 1:
        return 0.95, f"nền trung tính với điểm nhấn {COLOR_VI.get(accents[0], accents[0])}"
    if len(accents) == 2:
        d = abs(hue_deg(accents[0]) - hue_deg(accents[1]))
        d = min(d, 360 - d)
        names = " + ".join(COLOR_VI.get(a, a) for a in accents)
        if d <= ANALOGOUS_MAX_DEG:
            return 0.8, f"{names} cùng tông"
        if COMPLEMENT_RANGE[0] <= d <= COMPLEMENT_RANGE[1]:
            return 0.75, f"{names} tương phản bổ túc"
        return 0.4, f"{names} hơi lệch tông"
    return 0.25, "quá nhiều màu nhấn"


def formality_level(style: str | None) -> float:
    return FORMALITY.get(style or "casual", FORMALITY["casual"])


def formality_score(styles: Sequence[str | None]) -> float:
    levels = [formality_level(s) for s in styles]
    return 1 - (max(levels) - min(levels)) / FORMALITY_MAX if levels else 0.5


def occasion_score(styles: Sequence[str | None], occasion: Occasion | None) -> float:
    if occasion is None or not styles:
        return 0.75  # không chọn dịp → trung lập
    avg = sum(formality_level(s) for s in styles) / len(styles)
    return max(0.0, 1 - abs(avg - OCCASION_TARGET[occasion]) / FORMALITY_MAX * 1.5)


def score_combo(
    colors: Sequence[str | None], styles: Sequence[str | None], occasion: Occasion | None
) -> tuple[ScoreBreakdown, str]:
    c, c_reason = color_score(colors)
    f = formality_score(styles)
    o = occasion_score(styles, occasion)
    total = round(W_COLOR * c + W_FORMALITY * f + W_OCCASION * o, 4)
    parts = [c_reason.capitalize()]
    if f >= 0.75:
        parts.append("độ trang trọng đồng đều")
    elif f < 0.5:
        parts.append("lệch phong cách giữa các món")
    if occasion and o >= 0.7:
        parts.append(f"hợp {OCCASION_VI[occasion]}")
    return ScoreBreakdown(color=round(c, 3), formality=round(f, 3), occasion=round(o, 3), total=total), "; ".join(parts)
