# role-c-outfit — Module Outfit của MOMO AI Agent (vai trò C)

Phần việc của C: tách món từ ảnh mẫu, chọn hình nhân, phối đồ (shuffle combo), ảnh flat-lay, render lên hình nhân, embedding ảnh sản phẩm.

Module viết theo đúng quy ước repo của B (`services/agent/app/...`, FastAPI + Pydantic v2 + uv, provider bọc sau interface, chạy được khi chưa có key). Khi ghép, chép vào repo B theo [mục 9 của tài liệu kiến trúc C](../04%20-%20Kiến%20trúc%20&%20Framework%20vai%20trò%20C.md).

> **Chế độ local (mặc định):** không cần key, không mạng, không tốn tiền.
> - Tách món bằng heuristic màu.
> - Hình nhân và ảnh sản phẩm được vẽ bằng Pillow.
> - Render bằng cách ghép ảnh.
>
> Chế độ này đủ để dev, test và chạy trọn luồng; nó **không** cho chất lượng thật. Muốn chất lượng thật, bật Gemini / Nano Banana / FASHN trong `.env`.

---

## 1. Cài đặt

Yêu cầu: [uv](https://docs.astral.sh/uv/) và Python 3.12 (uv tự tải nếu máy chưa có).

```bash
cd role-c-outfit
uv sync --extra dev                    # thư viện chạy + pytest/ruff
cp .env.example .env                   # không sửa gì vẫn chạy được (chế độ local)
```

Các gói tùy chọn (extras):

| Lệnh | Khi nào cần |
| --- | --- |
| `uv sync --extra dev --extra cloud` | Gọi Gemini, Supabase, Upstash |
| `uv sync --extra dev --extra ml` | Tách nền (rembg) + CLIP. Nặng khoảng 2 GB, chỉ dùng cho job |

> Nếu đang bật một môi trường conda/venv khác, uv sẽ in cảnh báo `VIRTUAL_ENV ... does not match`. Chạy `unset VIRTUAL_ENV` (hoặc `conda deactivate`) trước để uv dùng đúng `.venv` của dự án.

## 2. Chạy server

```bash
uv run uvicorn app.main:app --reload --port 8001
```

- **Swagger UI** (bấm thử từng API): http://localhost:8001/docs
- **Provider đang dùng:** http://localhost:8001/v1/outfit/config
- **Ảnh sinh ra:** được lưu trong `.data/` và xem được qua `http://localhost:8001/static/...`
- **Cổng 8001** để không đụng agent của B, vốn chạy ở 8000.

Lần chạy đầu, server tự vẽ 24 hình nhân và 39 ảnh sản phẩm mẫu vào `.data/`.

### Thử trọn luồng bằng curl

Dưới đây là luồng mục 4.1 của Overview.

```bash
# 0. Tạo 5 ảnh outfit mẫu (ảnh tổng hợp) nếu chưa có
uv run python -m jobs.make_sample_outfits

# 1. Upload ảnh outfit mẫu (chỉ có ở local; ở cloud, trình duyệt upload thẳng lên Supabase)
curl -s -F "file=@eval/outfits/sample_01.png;type=image/png" localhost:8001/v1/outfit/dev/upload
# → {"image_url": "http://localhost:8001/static/uploads/<id>.png"}

# 2. Tách món
curl -s localhost:8001/v1/outfit/decompose -H 'Content-Type: application/json' \
  -d '{"image_url":"<image_url ở bước 1>","gender":"male"}'

# 3. Phối đồ: sửa "locked": true cho món muốn giữ, rồi gửi lại danh sách items
curl -s localhost:8001/v1/outfit/compose -H 'Content-Type: application/json' \
  -d '{"items":[...], "gender":"male", "constraints":{"budget":1200000,"occasion":"casual"}, "seed":1}'

# 4. Chọn hình nhân theo số đo
curl -s "localhost:8001/v1/mannequins/match?gender=male&height_cm=170&weight_kg=62"

# 5. Render (trả 202 + render_id), rồi hỏi lại trạng thái tới khi status = done | failed
curl -s localhost:8001/v1/outfit/render -H 'Content-Type: application/json' \
  -d '{"combo_id":"<id của combo>","mannequin_id":"male_medium_regular"}'
curl -s localhost:8001/v1/outfit/render/<render_id>
```

## 3. Kiểm thử

```bash
uv run pytest -v            # 15 test, khoảng 20 giây, không gọi mạng
uv run ruff check .         # lint
uv run ruff format .        # format
```

| File test | Kiểm tra gì |
| --- | --- |
| `tests/test_mannequin_rules.py` | Chọn hình nhân (24 mẫu, 1m70/62kg → male_medium_regular), luật màu, độ trang trọng, dịp mặc |
| `tests/test_compose.py` | Giữ món khóa, ngân sách, không trùng combo, cùng seed thì cùng kết quả, nới ngân sách khi không có combo nào vừa, trace đủ các bước |
| `tests/test_api_flow.py` | Trọn luồng qua HTTP: upload → decompose → compose → mannequin → render → poll → cache; lỗi 404/422 rõ ràng |
| `tests/test_render_fallback.py` | Provider lỗi thì sang provider kế; tất cả lỗi thì `failed` + flat-lay; timeout tổng; embedding |

## 4. Các job

Chạy từ thư mục `role-c-outfit/`.

| Lệnh | Việc | Ghi chú |
| --- | --- | --- |
| `uv run python -m jobs.generate_mannequins [--ai] [--force] [--only <id>...]` | C2: sinh 24 hình nhân | `--ai` dùng `GEMINI_IMAGE_MODEL`. Không có `--ai` thì vẽ bằng Pillow |
| `uv run python -m jobs.embed_images --source fixtures` | C5: thử embedder trên dữ liệu giả | Ghi kết quả vào `.data/embeddings.json` |
| `uv run --extra ml --extra cloud python -m jobs.embed_images --source supabase` | C5: chạy thật trên kho của B | Chỉ xử lý sản phẩm có `image_embedding IS NULL`; thêm `--force` để tính lại tất cả |
| `uv run python -m jobs.make_sample_outfits` | Tạo 5 ảnh mẫu tổng hợp + `expected.json` | G3 phải thay bằng 5 ảnh thật |
| `uv run python -m jobs.eval_decompose` | C4: nghiệm thu tách món | Tiêu chí: 5/5 ảnh đạt |
| `uv run python -m jobs.prerender_demo [--force]` | C11: render sẵn các combo của kịch bản demo | Kịch bản lấy từ `app/outfit/fixtures/demo_scenarios.json` |
| `uv run python -m jobs.benchmark_render --runs 3` | C10: đo p50/p95 của render và flat-lay | Bỏ qua cache. Render thật **tốn tiền**, nên để `--runs` nhỏ |

Kết quả đo trên máy dev ở chế độ local (28/11/2026):

| Đo | Kết quả |
| --- | --- |
| Tách món | khoảng 90 ms |
| Flat-lay | khoảng 140 ms (mục tiêu < 3 s) |
| Render local | khoảng 120 ms (mục tiêu ≤ 40 s) |
| Eval tách món bằng heuristic | 1/5 ảnh đạt |

Eval heuristic thấp là đúng dự kiến: heuristic chỉ là bản thay thế để dev. C4 phải dùng Gemini vision để đạt 5/5.

## 5. Bật chế độ cloud

Điền vào `.env` (danh sách đầy đủ ở `.env.example`):

```dotenv
VISION_PROVIDER=gemini
GEMINI_API_KEY=...
GEMINI_VISION_MODEL=...           # cùng model id B dùng trong app/config.py
GEMINI_IMAGE_MODEL=...            # id của Nano Banana 2.1 (xem docs Gemini API)
FASHN_API_KEY=...
RENDER_PROVIDERS=nano_banana,fashn
STORAGE_PROVIDER=supabase
SUPABASE_URL=...
SUPABASE_SERVICE_ROLE_KEY=...
JOB_STORE=upstash                 # BẮT BUỘC khi uvicorn chạy > 1 worker
UPSTASH_REDIS_REST_URL=...
UPSTASH_REDIS_REST_TOKEN=...
```

Rồi chạy `uv sync --extra dev --extra cloud`, chạy migration `supabase/migrations/002_outfit.sql`, và kiểm tra lại `GET /v1/outfit/config`.

> Đặt **giới hạn chi tiêu** trên Gemini và FASHN trước khi bật. Không gửi ảnh người dùng thật lên gói miễn phí (Overview §8).

## 6. Debug nhanh

- **Mỗi response có `trace`:** danh sách bước, số ms, ok/lỗi và chi tiết. Render job cũng có trace riêng ở `GET /v1/outfit/render/{id}`. Muốn tắt thì đặt `DEBUG_TRACE=false`.
- **Log console:** mỗi bước in ra 1 dòng, ví dụ `outfit.compose step=search_candidates ms=3.1 ok=True sizes=tops=6,bottoms=5`. Bước lỗi in ở mức WARNING.
- **Xem provider đang dùng:** `GET /v1/outfit/config`. Provider thiếu key sẽ hiện kèm `(chưa cấu hình)`.
- **Báo cáo prerender:** `.data/reports/prerender.json` chứa đủ combo, render và trace.

Bảng "triệu chứng → nguyên nhân → cách sửa" nằm ở mục 8 của tài liệu kiến trúc C.

## 7. Lưu ý

- `app/outfit/fixtures/products_sample.json` là **dữ liệu giả để dev**. Tên brand chỉ để dữ liệu trông thật; giá và số liệu là bịa, link trỏ về `example.com`. Không dùng cho demo hay pitch.
- Không commit `.venv/`, `.data/` và `.env`. Khi tạo `.gitignore` cho repo chung, hãy thêm 3 dòng này.
