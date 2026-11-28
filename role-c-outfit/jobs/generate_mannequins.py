"""C2 — Sinh thư viện 24 hình nhân và lưu lên Storage (+ bảng mannequins nếu dùng Supabase).

    uv run python -m jobs.generate_mannequins                 # local: vẽ bằng Pillow vào .data/mannequins
    uv run python -m jobs.generate_mannequins --ai            # dùng GEMINI_IMAGE_MODEL sinh ảnh thật
    uv run python -m jobs.generate_mannequins --ai --only male_medium_regular --force

Ảnh AI sinh 1 lần rồi dùng mãi (0 đồng mỗi lượt người dùng). Kiểm tra bằng mắt từng ảnh trước khi
chốt: không mặt, đứng thẳng, nền trơn, thấy cả bàn chân — sai thì chạy lại với --only <id> --force.
"""

from __future__ import annotations

import argparse
import asyncio

from app.outfit.assets import draw_mannequin, mannequin_prompt
from app.outfit.mannequin import all_specs, mannequin_id
from app.outfit.providers.loader import to_png_bytes

from .common import boot, table


async def ai_image(c, prompt: str) -> bytes:
    from google import genai
    from google.genai import types

    s = c.settings
    if not (s.gemini_api_key and s.gemini_image_model):
        raise SystemExit("--ai cần GEMINI_API_KEY và GEMINI_IMAGE_MODEL trong .env")
    client = genai.Client(api_key=s.gemini_api_key)
    resp = await client.aio.models.generate_content(
        model=s.gemini_image_model,
        contents=[prompt],
        config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
    )
    for cand in resp.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            if part.inline_data and part.inline_data.data:
                return part.inline_data.data
    raise RuntimeError("Model không trả ảnh")


def upsert_table(c, rows: list[dict]) -> None:
    if c.settings.storage_provider != "supabase":
        return
    from supabase import create_client

    sb = create_client(c.settings.supabase_url, c.settings.supabase_service_role_key)
    sb.table("mannequins").upsert(rows).execute()


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ai", action="store_true", help="sinh bằng model ảnh thay vì vẽ Pillow")
    ap.add_argument("--force", action="store_true", help="ghi đè ảnh đã có")
    ap.add_argument("--only", nargs="*", help="chỉ sinh các id này")
    a = ap.parse_args()

    c = await boot()
    rows, report = [], []
    for g, b, s in all_specs():
        mid = mannequin_id(g, b, s)
        if a.only and mid not in a.only:
            continue
        path = f"mannequins/{mid}.png"
        if await c.storage.exists(path) and not a.force:
            status = "giữ nguyên (dùng --force để ghi đè)"
        else:
            if a.ai:
                data, status = await ai_image(c, mannequin_prompt(g, b, s)), "AI"
            else:
                data, status = to_png_bytes(draw_mannequin(g, b, s)), "Pillow"
            await c.storage.put(path, data)
        url = c.storage.public_url(path)
        rows.append({"id": mid, "gender": g, "height_band": b, "body_shape": s, "image_url": url})
        report.append({"id": mid, "status": status, "url": url})
    upsert_table(c, rows)
    print(table(report, ["id", "status", "url"]))


if __name__ == "__main__":
    asyncio.run(main())
