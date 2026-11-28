# 04 — Kiến trúc & Framework vai trò C (ảnh, hình nhân, outfit)

Tài liệu nền cho phần việc của C: kiến trúc, từng pipeline chạy ra sao, cách debug và cách cải tiến. Code nằm ở [`role-c-outfit/`](role-c-outfit/); cách chạy xem [`role-c-outfit/README.md`](role-c-outfit/README.md).

Liên quan:
- [`03 - Phân tích vai trò B.md`](03%20-%20Phân%20tích%20vai%20trò%20B.md): những gì C nhận từ B và giao lại cho B.
- [`ARCHITECTURE.md`](ARCHITECTURE.md): kiến trúc chung cả đội.

---

## 1. Vai trò C trong một trang

C làm **tính năng 2 — phối outfit từ ảnh mẫu và mặc thử trên hình nhân** (Overview §4). Đây là điểm "wow" thứ hai của bài thi. Ba nguyên tắc định hình toàn bộ kiến trúc:

1. **Luôn có ảnh để hiện.** Render bằng AI có thể chậm, hỏng hoặc hết quota, nên flat-lay (ghép ảnh phẳng, 0 đồng, dưới 3 giây) luôn được tạo trước và là phương án dự phòng cuối cùng.
2. **Chỉ một bước tốn tiền.** Tách món (1 lần gọi vision) và render (1 lần gọi model ảnh). Mọi thứ khác là code thường: chọn hình nhân, luật phối, xáo combo, flat-lay. Render được cache theo (hình nhân, tập món), nên cùng combo không bao giờ render hai lần.
3. **Đổi nhà cung cấp bằng 1 dòng `.env`.** Mọi model và dịch vụ nằm sau interface (`ports.py`). Không có key thì tự chạy bản local.

| Mã | Việc | File chính | Trạng thái framework |
| --- | --- | --- | --- |
| C1 | Thử Nano Banana / FASHN / model HF | `providers/render.py` (`NanoBananaRender`, `FashnRender`) | Có provider. C1 là việc **thử và chọn**; dùng `jobs/benchmark_render.py` để so |
| C2 | 24 hình nhân lên Storage + bảng | `jobs/generate_mannequins.py`, `assets.py` (prompt), `002_outfit.sql` | Chạy được (Pillow); `--ai` cần key |
| C3 | Chiều cao/cân nặng/size → hình nhân | `mannequin.py` | Xong + test |
| C4 | Tách món bằng vision LLM | `providers/vision.py`, `decompose.py`, `jobs/eval_decompose.py` | Pipeline + eval xong; **cần key Gemini + 5 ảnh thật** để đạt 5/5 |
| C5 | Tách nền + embedding ảnh (job cloud) | `providers/embedding.py`, `jobs/embed_images.py` | Xong (color_hist); CLIP/rembg cần extra `ml` |
| C6 | Luật phối + shuffle kèm lý do | `rules.py`, `compose.py` | Xong + test |
| C7 | Flat-lay dưới 3 giây | `flatlay.py` | Xong, khoảng 140 ms |
| C8 | `render_outfit` + cache + timeout + fallback | `render_service.py` | Xong + test fallback và timeout |
| C9 | API contract outfit + mock cho A | `schemas.py`, `router.py` | Xong; cần chép sang `contracts/openapi.yaml` |
| C10 | Đo thời gian, nhãn "ảnh minh họa AI" | `jobs/benchmark_render.py`, `schemas.AI_LABEL_VI` | Xong |
| C11 | Render sẵn combo demo | `jobs/prerender_demo.py`, `fixtures/demo_scenarios.json` | Xong (3 kịch bản) |
| C12 | Slide AI | — | Dùng ảnh từ `.data/reports/prerender.json` |

---

## 2. Kiến trúc

Module Outfit là một **package bên trong FastAPI service của B** (`services/agent/app/outfit/`), không phải service riêng. Lý do: phần chạy real-time của C chỉ gọi API cloud và Pillow, đều nhẹ. Phần nặng (rembg, CLIP) nằm trong job cron. Gộp chung service thì bớt một lần deploy, một bộ secrets và một chỗ có thể sập.

Bên trong module dùng kiểu **ports & adapters**:
- Pipeline (`decompose`, `compose`, `render_service`, `flatlay`) chỉ biết interface.
- `deps.py` quyết định cắm implementation nào.

```mermaid
flowchart LR
  BFF["Next.js BFF (A)"] -->|"/v1/outfit/* · /v1/mannequins/*"| R[router.py]
  subgraph OUT["app/outfit/ — vai trò C"]
    R --> D[decompose.py]
    R --> C[compose.py]
    R --> RS[render_service.py]
    R --> MQ[mannequin.py]
    C --> RU[rules.py]
    C --> FL[flatlay.py]
    RS --> FL
    D & C & RS --> TR[trace.py]
    subgraph PORTS["ports.py — interface"]
      VP[VisionProvider]
      PS[ProductSearch]
      RP[RenderProvider]
      ST[Storage]
      JS[JobStore]
      BG[BackgroundRemover]
      EM[ImageEmbedder]
    end
    D --> VP
    C --> PS
    RS --> RP
    D & FL & RS --> ST
    C & RS --> JS
    D & RS --> BG
  end
  VP -.-> V1["GeminiVision | HeuristicVision"]
  PS -.-> S1["BPipelineProductSearch (B) | FixtureProductSearch"]
  RP -.-> R1["NanoBananaRender → FashnRender | LocalCompositeRender"]
  ST -.-> T1["SupabaseStorage | LocalStorage"]
  JS -.-> J1["UpstashJobStore | MemoryJobStore"]
  BG -.-> B1["RembgRemover | NoBackgroundRemover"]
  EM -.-> E1["ClipEmbedder | ColorHistogramEmbedder"]
  subgraph JOBS["jobs/ — GitHub Actions"]
    J_C2[generate_mannequins] & J_C5[embed_images] & J_C11[prerender_demo] & J_C10[benchmark_render] & J_C4[eval_decompose]
  end
  J_C5 -->|"products.image_embedding"| DB[(Supabase)]
  DB -->|"price_compare (B10)"| B["Pipeline của B"]
```

### 2.1 Cấu trúc thư mục

```
role-c-outfit/
├─ app/
│  ├─ main.py                  # server chạy riêng (port 8001); KHÔNG chép sang repo B
│  └─ outfit/                  # ← chép nguyên thư mục này vào services/agent/app/outfit/
│     ├─ config.py             # OutfitSettings — mọi lựa chọn provider + timeout
│     ├─ schemas.py            # Pydantic: hợp đồng API A ↔ C
│     ├─ ports.py              # interface (Protocol)
│     ├─ deps.py               # lắp ráp: settings → provider → service; /v1/outfit/config
│     ├─ router.py             # endpoint /v1/outfit/*, /v1/mannequins/*
│     ├─ trace.py              # đo + log từng bước pipeline
│     ├─ decompose.py          # pipeline 1 — tách món
│     ├─ compose.py            # pipeline 2 — phối đồ / shuffle
│     ├─ flatlay.py            # pipeline phụ — ảnh ghép phẳng
│     ├─ render_service.py     # pipeline 3 — render lên hình nhân (job nền)
│     ├─ mannequin.py          # 24 hình nhân + hàm chọn gần nhất
│     ├─ rules.py              # luật phối: màu, độ trang trọng, dịp
│     ├─ colors.py             # bảng màu chuẩn + tên tiếng Việt
│     ├─ assets.py             # vẽ hình nhân/sản phẩm giả (local) + prompt sinh hình nhân
│     ├─ fonts.py              # font tiếng Việt cho flat-lay
│     ├─ providers/            # vision, render, storage, loader, jobstore, embedding
│     ├─ adapters/             # product_search: fixtures | pipeline của B
│     └─ fixtures/             # products_sample.json (GIẢ), demo_scenarios.json
├─ jobs/                       # ← chép vào services/agent/app/jobs/outfit/
├─ tests/                      # 15 test, không gọi mạng
├─ eval/outfits/               # 5 ảnh mẫu + expected.json (G3 thay ảnh thật)
├─ supabase/migrations/002_outfit.sql
├─ deploy/outfit-jobs.yml      # workflow GitHub Actions cho job của C
├─ pyproject.toml · .env.example · .python-version (3.12)
└─ README.md                   # hướng dẫn chạy
```

---

## 3. Các pipeline chi tiết

Mỗi bước có **tên trong trace** (cột 1). Tên này xuất hiện trong `response.trace`, trong log console và trong `.data/reports/*.json`. Khi debug, cứ tìm theo tên bước.

### 3.1 Pipeline 1 — Tách món (C4) · `POST /v1/outfit/decompose`

```
image_url ─► load_image ─► vision ──(lỗi)──► vision_fallback ─► normalize ─► crop_items ─► items[]
```

| Bước trong trace | Làm gì | Khi lỗi | Chỉnh ở đâu |
| --- | --- | --- | --- |
| `load_image` | Tải ảnh (http, `data:`, file, storage local); xoay theo EXIF; thu nhỏ còn tối đa 1600 px | 422 "Không đọc được ảnh" | `providers/loader.py` (`MAX_SIDE`, `MAX_BYTES`) |
| `vision` | Gemini Structured Output trả `{gender, items[{category, color, style, bbox, confidence…}]}` | Chuyển sang heuristic, `provider = "heuristic(fallback)"` | Prompt + schema ở `providers/vision.py` |
| `vision_fallback` | Chia ảnh thành 3 dải (áo / quần / giày), lấy màu chủ đạo sau khi trừ màu nền | — | `BANDS`, ngưỡng 45 và 12% trong `dominant_color` |
| `normalize` | Bỏ món có confidence < 0.3; mỗi danh mục giữ 1 món (riêng phụ kiện được nhiều); đầm + áo + quần cùng lúc thì giữ bên tin cậy hơn; sắp theo `SLOT_ORDER`; đặt lại id | — | `decompose.py` (`MIN_CONFIDENCE`, `MULTI_ALLOWED`) |
| `crop_items` | Cắt từng món theo bbox (đệm 3%), tách nền nếu bật, lưu `crops/{hash}/{id}.png` → `item.image_url` | Món không có bbox thì không có ảnh cắt | `CROP_PAD` |

**Ảnh cắt dùng để làm gì?** Khi người dùng **khóa** một món từ ảnh mẫu, món đó không có ảnh sản phẩm. Flat-lay và render dùng ảnh cắt này thay thế.

### 3.2 Pipeline 2 — Phối đồ / Shuffle (C6, B11) · `POST /v1/outfit/compose`

```
items (có locked) + constraints + seed
  ─► plan_slots ─► search_candidates (song song) ─► relax? ─► enumerate ─► score ─► budget_filter
  ─► select_diverse ─► flatlay (song song) ─► save_combos ─► combos[3–4]
```

| Bước trong trace | Làm gì | Hằng số / chỗ chỉnh |
| --- | --- | --- |
| `plan_slots` | Tách món khóa / chưa khóa. Món khóa có thể là ảnh cắt (không giá) hoặc **sản phẩm thật** (`item.product`, khi bấm "Phối đồ với món này" trên thẻ) | — |
| `search_candidates` | Với mỗi slot chưa khóa, gọi `ProductSearch` song song: cùng danh mục, cùng giới, `style` theo dịp (đi làm → smart_casual…), `price_max` = ngân sách | `CANDIDATES_PER_SLOT = 12`, `OCCASION_STYLE` |
| `search_slot` (chỉ khi lỗi) | Một slot lỗi được ghi lại và coi như rỗng, không làm hỏng cả lượt | — |
| `relax` | Slot rỗng → tìm lại không giới hạn giá/style. Vẫn rỗng → giữ món gốc (coi như khóa). Mọi lần nới đều ghi vào `relaxed_constraints[]` | — |
| `enumerate` | Mỗi slot lấy 2 ứng viên tốt nhất + mẫu ngẫu nhiên theo `seed` cho đủ 6, rồi lấy tích Đề-các | `KEEP_TOP = 2`, `SAMPLE_PER_SLOT = 6`, `MAX_ENUM = 3000` |
| `score` | `rules.score_combo` → `{color, formality, occasion, total}` + câu lý do tiếng Việt; cộng nhiễu nhỏ theo seed | `JITTER = 0.03`; trọng số ở `rules.py` |
| `budget_filter` | Ngân sách chỉ áp cho **phần mua thêm** (không tính món đã khóa). Không combo nào vừa → lấy combo rẻ nhất, `within_budget = false` + ghi chú | — |
| `select_diverse` | Chọn tham lam: điểm trừ phạt trùng món với combo đã chọn, nên ra 3–4 combo khác nhau | `DIVERSITY_PENALTY = 0.25` |
| `flatlay` | Vẽ flat-lay cho từng combo (song song, cache theo `combo.id`) | xem 3.4 |
| `save_combos` | Lưu combo vào JobStore với key `combo:{id}`, TTL 2 giờ, để `render` chỉ cần gửi `combo_id` | `COMBO_TTL_S` |

**"Shuffle lại"** = gọi lại với `seed` khác. Cùng `seed` thì luôn ra cùng kết quả (có test), nên lỗi của người dùng tái hiện được.

**Luật phối (`rules.py`):**

```
total = 0.45 · color + 0.30 · formality + 0.25 · occasion

color:     toàn trung tính 0.85 · 1 màu nhấn 0.95 · 2 màu nhấn cùng tông (lệch hue ≤ 45°) 0.8
           · 2 màu bổ túc (150–210°) 0.75 · 2 màu lệch 0.4 · ≥ 3 màu nhấn 0.25
formality: 1 − (max − min)/4   với  sporty 0 · street 1 · casual 1.5 · smart_casual 2.5 · formal 4
occasion:  1 − |trung bình − mục tiêu| / 4 · 1.5   với  sport 0 · casual 1.5 · date 2.5 · work 2.8 · party 3.2
```

Trung tính gồm: black, white, gray, beige, cream, navy, denim, brown.

### 3.3 Pipeline 3 — Render lên hình nhân (C8, C10) · `POST /v1/outfit/render` → `GET /v1/outfit/render/{id}`

```
start:  combo (theo id hoặc gửi kèm) + mannequin ─► flat-lay dự phòng ─► tra cache
        ├─ có cache  → trả 202 với status "done", cached=true (0 đồng, ~0 ms)
        └─ chưa có   → trả 202 với status "queued" + chạy nền _run
_run (giới hạn tổng RENDER_TIMEOUT_S = 40s):
        load_images ─► remove_background ─► render:<p1> ─(lỗi/timeout)─► render:<p2> … ─► upload ─► done
        hết chuỗi / quá 40s → failed + fallback_flatlay_url
```

| Bước | `job.step` mà UI thấy | Chi tiết |
| --- | --- | --- |
| `load_images` | `preparing` | Ảnh hình nhân + ảnh từng món (ảnh sản phẩm, hoặc ảnh cắt nếu món khóa) |
| `remove_background` | `removing_background` | `BG_REMOVER=rembg` ở cloud. Local không tách |
| `render:nano_banana` | `rendering:nano_banana` | 1 lần gọi, mặc cả bộ (kể cả giày, phụ kiện). Timeout riêng `RENDER_PROVIDER_TIMEOUT_S = 30` |
| `render:fashn` | `rendering:fashn` | Dự phòng: mỗi lần gọi mặc 1 món (váy → quần → áo → áo khoác), **không mặc giày/túi** |
| `render:local` | `rendering:local` | Chỉ để dev: ghép ảnh, có dòng chữ "LOCAL MOCK RENDER" |
| `upload` | `uploading` | `renders/{cache_key}.png\|jpg` → URL công khai; ghi cache 30 ngày |
| `timeout` | — | Ghi khi vượt 40 giây |

- **Khóa cache:** `sha1(mannequin_id | chuỗi provider | danh sách món đã sắp)`. Đổi chuỗi provider thì cache cũ không dùng nữa, đúng ý đồ.
- **Sự kiện đo chi phí:** khi xong, `emit_event("render", {status, provider, duration_ms, …})` được gọi. Khi ghép vào repo B, nối hàm này vào bảng `events` / Langfuse của B (B13).

**UI (A) cần làm:**
- Hỏi lại trạng thái mỗi 2 giây và hiện `step` thành chữ tiến độ (Overview §4.3 "UI hiển thị từng bước").
- `failed` thì hiện `fallback_flatlay_url`.
- Luôn hiện `ai_label`.

### 3.4 Flat-lay (C7)

- Lưới 2 cột theo thứ tự slot.
- Nhãn mỗi ô: giá, "giá (đã chọn)" cho sản phẩm đã khóa, "Giữ lại" cho ảnh cắt, "Đã có" cho đồ trong tủ.
- Dòng cuối: "Mua thêm: tổng".
- Ảnh nào tải lỗi hoặc quá 2 giây thì vẽ placeholder đúng màu. **Flat-lay không bao giờ fail.**
- Cache theo `combo.id`.

### 3.5 Hình nhân (C2, C3)

- **24 hình nhân** = 2 giới × 3 dải chiều cao × 4 vóc dáng.
  - Dải chiều cao nữ: < 155 / < 165 / còn lại. Nam: < 165 / < 175 / còn lại.
  - Vóc dáng tính từ BMI theo ngưỡng châu Á: < 18.5 slim · < 23 regular · < 27.5 broad · còn lại plus.
  - Chỉ có size thì dùng chiều cao/cân nặng trung bình của size (`SIZE_DEFAULTS`).
- UI **không** hiện BMI hay nhãn vóc dáng (Overview §4.2).
- `MANNEQUIN_PROMPT` trong `assets.py` dùng để sinh ảnh thật bằng `--ai`. Sinh 1 lần, kiểm tra bằng mắt, ảnh nào sai thì chạy lại với `--only <id> --force`.

### 3.6 Embedding ảnh (C5) — giao cho B

| Embedder | Chiều | Ưu | Nhược | Dùng khi |
| --- | --- | --- | --- | --- |
| `color_hist` | 512 | 0 phụ thuộc, chạy mọi nơi | Chỉ thấy màu: bomber đen và balo đen cho cosine ≈ 1.0 | Dev, test |
| `clip` (open_clip ViT-B-32) | 512 | Hiểu kiểu dáng, đủ để gom cùng sản phẩm hoặc tìm ảnh tương tự | Torch CPU khoảng 2 GB, chậm hơn | **Chạy thật (job cloud)** |

> **Không trộn** vector của hai embedder trong cùng cột. Cột `image_embedding_model` ghi embedder nào đã tạo vector. Đổi embedder thì chạy `embed_images --force`.
>
> B dùng trong `price_compare.py`: `cosine(img_a, img_b) ≥ ~0.9` (ngưỡng chỉnh bằng dữ liệu thật) là điều kiện cộng thêm để gom `exact_product`.

### 3.7 Job và nghiệm thu

| Job | Mục tiêu nghiệm thu (Phân công) | Lệnh đo |
| --- | --- | --- |
| `eval_decompose` | C4: JSON món + thuộc tính đúng trên 5 ảnh mẫu → **5/5** | `python -m jobs.eval_decompose` |
| `benchmark_render` | C10: ≤ 40 s từ lúc chọn combo; C7: flat-lay < 3 s | `python -m jobs.benchmark_render --runs 3` |
| `prerender_demo` | C11: ảnh kịch bản demo nằm sẵn trong cache cloud | `python -m jobs.prerender_demo` |
| `embed_images` | C5: embedding ảnh có trong bảng `products` | `python -m jobs.embed_images --source supabase` |
| `generate_mannequins` | C2: ảnh mở được qua URL công khai | `python -m jobs.generate_mannequins --ai` |

---

## 4. API (C9 — hợp đồng A ↔ C)

Mọi endpoint ở `/v1`. Xác thực bằng `Bearer AGENT_API_KEY`, do `app/main.py` của B gắn ở cấp app. Header `X-Request-Id` (nếu có) được ghi vào log và trace.

| Method | Path | Body / Query | Trả về |
| --- | --- | --- | --- |
| POST | `/v1/outfit/decompose` | `{image_url, gender?}` | `{source_image_url, items[GarmentItem], provider, latency_ms, trace?}` |
| POST | `/v1/outfit/compose` | `{items[GarmentItem + locked + product?], constraints{budget?, occasion?, prefer_wardrobe}, gender?, num_combos (1–4), seed?}` | `{combos[Combo], relaxed_constraints[], latency_ms, trace?}` |
| GET | `/v1/mannequins/match` | `?gender&height_cm&weight_kg&size` | `Mannequin` |
| GET | `/v1/mannequins` | — | `Mannequin[]` |
| POST | `/v1/outfit/render` | `{combo_id \| combo, mannequin_id, force?}` | **202** `RenderJob` |
| GET | `/v1/outfit/render/{id}` | `?debug` | `RenderJob {status, step, image_url?, fallback_flatlay_url, provider, cached, duration_ms, error?, ai_label, trace}` |
| GET | `/v1/outfit/config` | — | Provider đang dùng (debug) |
| POST | `/v1/outfit/dev/upload` | multipart `file` | Chỉ ở local |

**Mã lỗi:**
- `422`: ảnh không đọc được, hoặc body sai schema.
- `404`: combo hết hạn, mannequin hoặc render_id không tồn tại. Thông điệp nói rõ cách xử lý.

**Ví dụ `Combo` rút gọn** (kết quả thật của kịch bản `bomber_nam_170_62`, ngân sách 1.200.000đ cho phần mua thêm):

```json
{
  "id": "44ee340f4096c12a",
  "items": [
    {"slot": "outerwear", "locked": true,  "product": {"id": "m_bomber_olive", "price": 459000, "...": "..."}},
    {"slot": "tops",      "locked": false, "product": {"id": "m_tee_white", "price": 149000}},
    {"slot": "bottoms",   "locked": false, "product": {"id": "m_jeans_denim", "price": 399000}},
    {"slot": "shoes",     "locked": false, "product": {"id": "m_sneaker_white", "price": 520000}}
  ],
  "total_price": 1527000,
  "within_budget": true,
  "score": {"color": 0.95, "formality": 0.875, "occasion": 0.953, "total": 0.9283},
  "reason": "Nền trung tính với điểm nhấn xanh rêu; độ trang trọng đồng đều; hợp đi chơi",
  "flatlay_url": "https://…/flatlays/44ee340f4096c12a.png"
}
```

> Khi chốt `contracts/openapi.yaml` (G1), chép schema từ `app/outfit/schemas.py`. Cách nhanh: chạy server, lấy `http://localhost:8001/openapi.json`, rồi copy phần `components.schemas` và `paths` của outfit.

---

## 5. Cấu hình (`.env`)

| Biến | Local (mặc định) | Cloud (demo) | Ghi chú |
| --- | --- | --- | --- |
| `VISION_PROVIDER` | `auto` → heuristic | `gemini` | `auto` = dùng gemini nếu có key + model |
| `RENDER_PROVIDERS` | `local` | `nano_banana,fashn` | Thử theo thứ tự |
| `PRODUCT_SEARCH` | `fixtures` | `b_pipeline` | Cần viết 3 hàm TODO trong `adapters/product_search.py` |
| `STORAGE_PROVIDER` | `local` (`.data/`) | `supabase` | Bucket `outfit-public` |
| `JOB_STORE` | `memory` | `upstash` | **Bắt buộc `upstash` khi uvicorn `--workers > 1`**, nếu không thì poll sẽ ra 404 ngẫu nhiên |
| `IMAGE_EMBEDDER` | `color_hist` | `clip` (chỉ trong job) | 512 chiều |
| `BG_REMOVER` | `none` | `rembg` (job/render) | rembg khá nặng; cân nhắc chỉ dùng trong job |
| `RENDER_TIMEOUT_S` / `RENDER_PROVIDER_TIMEOUT_S` | 40 / 30 | 40 / 30 | C10 |
| `DEBUG_TRACE` | `true` | `true` khi demo nội bộ | Trả trace trong response |

---

## 6. Dữ liệu và lưu trữ

- **Migration** `supabase/migrations/002_outfit.sql` (chạy sau `001` của B):
  - Bảng `products`: thêm `image_embedding vector(512)`, `image_embedding_model`, index HNSW cosine.
  - Bảng `mannequins`: ai cũng đọc được.
  - Bảng `outfits`, `wardrobe_items`: RLS, chỉ chủ sở hữu đọc/ghi.
  - Bucket `outfit-public` (công khai) và `user-uploads` (private).
- **Đường dẫn Storage:** `mannequins/`, `products/`, `crops/{hash}/`, `flatlays/{combo_id}.png`, `renders/{cache_key}.png`.
- **Khóa trong JobStore** (Upstash có tiền tố `outfit:`):

| Khóa | Nội dung | TTL |
| --- | --- | --- |
| `combo:{id}` | Combo đã phối | 2 giờ |
| `render:{render_id}` | Trạng thái render job | 1 giờ |
| `render_cache:{key}` | URL ảnh đã render | 30 ngày |

- **Dữ liệu cá nhân:** ảnh outfit người dùng tải lên có thể chứa người thật, tức là dữ liệu cá nhân (NĐ 356/2025). Bucket `user-uploads` để private, và cần job dọn sau 24 giờ (xem Backlog).

---

## 7. Hướng dẫn debug

### 7.1 Ba công cụ

1. **`trace` trong response.** Ví dụ thật từ `decompose`:
   ```json
   [{"name":"load_image","ms":22.0,"ok":true,"detail":{"size":"640x960"}},
    {"name":"vision","ms":8.4,"ok":true,"detail":{"provider":"heuristic","n":3}},
    {"name":"normalize","ms":0.1,"ok":true,"detail":{"n":3,"categories":"tops,bottoms,shoes"}},
    {"name":"crop_items","ms":59.4,"ok":true,"detail":{"cropped":3}}]
   ```
2. **Log console**, mỗi bước 1 dòng, có `rid` = `X-Request-Id`, nên lọc được toàn bộ một lượt bằng `grep rid=<id>`:
   ```
   outfit.compose step=search_candidates ms=3.1 ok=True rid=abc sizes=tops=6,bottoms=5,shoes=4
   outfit.render step=render:nano_banana ms=30001.2 ok=False rid=9f… error=TimeoutError:
   ```
3. **`GET /v1/outfit/config`**: kiểm tra trên cloud đang chạy provider nào và provider nào thiếu key.

### 7.2 Triệu chứng → nguyên nhân → cách sửa

| Triệu chứng | Nguyên nhân thường gặp | Cách kiểm tra / sửa |
| --- | --- | --- |
| Poll render trả 404 lúc có lúc không | `JOB_STORE=memory` mà Railway chạy nhiều worker | Đặt `JOB_STORE=upstash` |
| Render luôn `failed`, trace có `render:nano_banana … (chưa cấu hình)` | Thiếu `GEMINI_IMAGE_MODEL` hoặc key | `/v1/outfit/config`; điền `.env` |
| Render `failed` sau đúng 40 giây | Provider chậm; tổng thời gian vượt `RENDER_TIMEOUT_S` | Xem `ms` của `render:*` trong trace; giảm `RENDER_PROVIDER_TIMEOUT_S` để kịp thử provider kế; chạy `prerender_demo` |
| Ảnh render sai màu hoặc mất họa tiết | Model ảnh "sáng tác" lại | Bật `BG_REMOVER=rembg` (ảnh món sạch hơn); thử FASHN cho áo/quần; sửa `NANO_PROMPT` |
| `decompose` ra `provider: "heuristic(fallback)"` | Gemini lỗi (key, quota, model id, schema) | Xem `vision` trong trace, trường `error` |
| `decompose` thiếu món hoặc sai màu | Ảnh không toàn thân, nền rối; hoặc đang dùng heuristic | Chạy `eval_decompose`; dùng Gemini; chỉnh `PROMPT` |
| `compose` trả ít combo hoặc `relaxed_constraints` dài | Kho thiếu ứng viên cho slot đó (giới tính, giá) | Xem `search_candidates.sizes` trong trace; kiểm tra `attributes.color/style` bên B |
| Combo nào cũng giống nhau | Ít ứng viên hoặc `DIVERSITY_PENALTY` thấp | Tăng `SAMPLE_PER_SLOT` / `DIVERSITY_PENALTY` |
| Flat-lay mất dấu tiếng Việt | Container thiếu font | `apt-get install fonts-dejavu-core` trong Dockerfile, hoặc đặt `OUTFIT_FONT` |
| `combo ... không còn trong store` | Combo quá 2 giờ, hoặc bị xóa khi đổi store | UI gửi kèm `combo` đầy đủ thay vì chỉ `combo_id` |
| Đổi luật phối nhưng demo vẫn hiện ảnh cũ | Cache render theo tập món | `prerender_demo --force` |

---

## 8. Ghép vào repo của B (khi repo đã lên GitHub)

1. Chép thư mục:
   - `role-c-outfit/app/outfit/` → `services/agent/app/outfit/`
   - `role-c-outfit/jobs/` → `services/agent/app/jobs/outfit/`
   - `role-c-outfit/tests/` → `services/agent/tests/outfit/`
2. Trong `app/main.py` của B, thêm:
   ```python
   from app.outfit.router import router as outfit_router
   app.include_router(outfit_router)
   ```
   Nếu chạy local mà muốn có ảnh mẫu, chép thêm `lifespan` + mount `/static` từ `role-c-outfit/app/main.py`.
3. Thêm vào `pyproject.toml` của B:
   - Dependencies: `pillow`, `python-multipart` (B đã có fastapi, httpx, pydantic-settings).
   - Extra `cloud`: `google-genai`, `supabase`, `upstash-redis`.
   - Extra `ml`: `rembg[cpu]`, `open_clip_torch`, `torch`.
4. Gộp `.env.example`. Dùng chung `GEMINI_API_KEY`, `SUPABASE_*`, `UPSTASH_*`.
5. Viết 3 hàm TODO trong `app/outfit/adapters/product_search.py` (`BPipelineProductSearch`) theo schema thật của B, rồi đặt `PRODUCT_SEARCH=b_pipeline`.
6. Chia lại B11 (xem tài liệu 03, mục 5, dòng 7):
   - `app/pipeline/outfit_tools.py` của B: tool `compose_outfits` gọi `get_container().compose.run(...)`.
   - Xóa `app/api/outfit.py` của B, hoặc cho nó gọi router của C.
7. Nối `emit_event` của `RenderService` với bảng `events` / Langfuse của B (B13).
8. Chạy `002_outfit.sql` trên Supabase dev rồi prod. Chép `deploy/outfit-jobs.yml` vào `.github/workflows/`.
9. Dockerfile của agent: thêm `fonts-dejavu-core`. **Không** cài extra `ml` vào image Railway.

---

## 9. Cải tiến sau này: làm ở đâu

| Muốn | Sửa file | Không phải sửa |
| --- | --- | --- |
| Thêm nhà cung cấp render (vd Vertex Try-On) | Thêm class có `name`, `available()`, `render()` vào `providers/render.py`, đăng ký trong `build_render_chain` | Pipeline, API, UI |
| Đổi model vision | `.env` (`GEMINI_VISION_MODEL`), hoặc thêm class vào `providers/vision.py` | Mọi thứ còn lại |
| Tinh chỉnh luật phối | Hằng số đầu `rules.py`, rồi chạy `pytest` + `prerender_demo` để so | — |
| Thêm màu | 1 dòng trong `COLORS` + 1 dòng trong `COLOR_VI` (`colors.py`) | — |
| Thêm dịp mặc | `Occasion` (schemas) + `OCCASION_TARGET`, `OCCASION_VI` (rules) + `OCCASION_STYLE` (compose) | — |
| Tủ đồ cá nhân (P1) | Thêm `WardrobeSearch` (port `ProductSearch`), gộp ứng viên trong `compose._find` khi `prefer_wardrobe`, đặt `ComboItem.owned=True` | Flat-lay đã có nhãn "Đã có" |
| LLM viết lại lý do cho mượt | Sau `select_diverse`, gọi LLM 1 lần cho 3–4 combo; giữ câu template làm dự phòng | — |
| Tìm bằng ảnh (P1) | Endpoint mới: embed ảnh truy vấn → truy vấn HNSW trên `products.image_embedding` | Job C5 đã có dữ liệu |

---

## 10. Rà soát (review) framework: kết quả đã chạy thật

Chạy ngày 28/11/2026 trên máy dev, chế độ local, Python 3.12:

| Hạng mục | Kết quả |
| --- | --- |
| `pytest` | **15/15 đạt** (khoảng 19 giây) |
| `ruff check` / `ruff format --check` | Sạch |
| Server: `/health`, `/v1/outfit/config`, upload, decompose, match | Chạy đúng qua curl |
| Luồng HTTP đầy đủ (upload → decompose → compose → render → poll → cache) | Đạt (test `test_full_flow`) |
| Fallback provider, tất cả lỗi → flat-lay, timeout tổng | Đạt (`test_render_fallback.py`) |
| `prerender_demo`: 3 kịch bản × 3 combo | 9/9 `done`, mỗi combo trong ngân sách |
| `benchmark_render` (local) | Render khoảng 122 ms, flat-lay khoảng 142 ms |
| `eval_decompose` với heuristic | **1/5** (áo trắng bị đọc thành be vì lẫn màu thân hình nhân; thiếu giày ở 2 ảnh). Đúng dự kiến: cần Gemini |

### Những gì framework CHƯA chứng minh được (phải kiểm tra khi có key / repo B)

- **`GeminiVision`, `NanoBananaRender`, `FashnRender`, `SupabaseStorage`, `UpstashJobStore`, `ClipEmbedder`, `RembgRemover`** chưa được gọi thật (không có key và mạng ở môi trường dev này). Code viết theo SDK hiện hành nhưng **phải chạy thử từng cái** khi bật. Nên bắt đầu với:
  1. `generate_mannequins --ai --only male_medium_regular`
  2. `eval_decompose` với Gemini
  3. `benchmark_render --runs 1`
- **Endpoint và tên field của FASHN** cần đối chiếu với docs FASHN hiện hành trước khi bật.
- **Model id** của Gemini vision và Nano Banana 2.1 để trống có chủ đích. Lấy từ docs Gemini API, hoặc dùng cùng id với B.
- **`BPipelineProductSearch`** là khung có TODO; phụ thuộc schema thật của B.
- **Chất lượng luật phối** mới được kiểm bằng test logic, chưa được người thật chấm. Cần cả đội xem `prerender_demo` và chỉnh hằng số.

### Backlog đề xuất (theo thứ tự)

1. [C4] 5 ảnh outfit thật (G3) + chạy `eval_decompose` với Gemini cho tới 5/5.
2. [C1] Chạy `benchmark_render` với Nano Banana và FASHN trên 3 kịch bản; chọn chuỗi provider; cập nhật `RENDER_PROVIDERS`.
3. [C2] Sinh 24 hình nhân thật bằng `--ai`, duyệt bằng mắt.
4. [Ghép] Đưa module vào repo B (mục 8), viết `BPipelineProductSearch`.
5. [Dữ liệu cá nhân] Job dọn bucket `user-uploads` sau 24 giờ (GitHub Actions cron mỗi giờ: list → xóa file cũ hơn 24 giờ).
6. [C11] `prerender_demo` trên cloud (`JOB_STORE=upstash`, `STORAGE_PROVIDER=supabase`) trước ngày G4.
7. [P1] Tủ đồ cá nhân; LLM viết lại lý do combo.

---

## 11. Tài liệu gốc của các thư viện C dùng

| Thư viện / dịch vụ | Dùng ở | Đọc trước |
| --- | --- | --- |
| FastAPI | `router.py`, `main.py` | https://fastapi.tiangolo.com/ (Dependencies, Background tasks, Testing) |
| Pydantic v2 + pydantic-settings | `schemas.py`, `config.py` | https://docs.pydantic.dev/latest/ · https://docs.pydantic.dev/latest/concepts/pydantic_settings/ |
| Pillow | `assets.py`, `flatlay.py`, `render.py`, `vision.py` | https://pillow.readthedocs.io/ (Image, ImageDraw, ImageChops) |
| Google GenAI SDK: Structured Output, sinh/sửa ảnh | `providers/vision.py`, `providers/render.py` | https://ai.google.dev/gemini-api/docs/structured-output · https://ai.google.dev/gemini-api/docs/image-generation |
| FASHN API | `providers/render.py` (`FashnRender`) | https://docs.fashn.ai/ |
| rembg | `providers/embedding.py` (`RembgRemover`) | https://github.com/danielgatis/rembg |
| OpenCLIP | `providers/embedding.py` (`ClipEmbedder`) | https://github.com/mlfoundations/open_clip |
| Supabase Storage + pgvector | `providers/storage.py`, `002_outfit.sql` | https://supabase.com/docs/guides/storage · https://supabase.com/docs/guides/ai/vectors |
| Upstash Redis (Python) | `providers/jobstore.py` | https://upstash.com/docs/redis/sdks/py/overview |
| uv | cài đặt, chạy | https://docs.astral.sh/uv/ |
