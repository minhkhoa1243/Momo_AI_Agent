# MOMO AI Agent — Kiến trúc, công cụ và thiết lập làm việc chung

Tài liệu này nói **mỗi người dựng phần của mình bằng gì, cấu hình ra sao, và các phần nối với nhau ở đâu**. Nó bám theo bảng *Phân công*: A giữ web + tài khoản (Node.js), B giữ agent + dữ liệu (Python), C giữ ảnh + outfit (Python/AI).

Mục tiêu: ba người làm song song từ ngày đầu, ai cũng chạy được phần mình mà không phải chờ người khác. Khi ghép lại thì khớp ngay vì mọi chỗ nối đã được chốt bằng hợp đồng (contract) và có dữ liệu giả.

> **Cập nhật 28/11 — đối chiếu với code B đã build** (xem [03 - Phân tích vai trò B.md](03%20-%20Phân%20tích%20vai%20trò%20B.md)).
>
> Tài liệu này viết trước khi có code. Nơi nào khác với code B đã chạy, **lấy theo code B**:
>
> | Chủ đề | Bản đề xuất ở dưới | Theo code B (dùng cái này) |
> | --- | --- | --- |
> | Thư mục Python | `services/agent/agent/…` | `services/agent/app/…` (`app/pipeline`, `app/connectors`, `app/providers`, `app/jobs`) |
> | Module của C | `agent/outfit/` | `app/outfit/` + `app/jobs/outfit/`. Xem [04 - Kiến trúc & Framework vai trò C.md](04%20-%20Kiến%20trúc%20&%20Framework%20vai%20trò%20C.md) |
> | Event SSE | `status, clarify, text, products, price_compare, suggestions, error, done` | `status, intent, clarify, products, token, done`. So sánh giá nằm trong `products`. **Cần thêm `error`** |
> | Endpoint "Xem tất cả" | `POST /v1/products/search` | `POST /v1/search` |
> | Redis | `redis` asyncio | `upstash-redis` (REST) |
> | Model sinh mã Pydantic | datamodel-codegen từ `openapi.yaml` | B viết tay `app/schemas/*.py`. Giữ nguyên, nhưng CI nên so `openapi.json` sinh ra với `contracts/openapi.yaml` |
>
> Các phần còn lại vẫn áp dụng: quy tắc ghép, CODEOWNERS, CI, môi trường, biến môi trường, lịch ghép nối.

---

## 0. Năm quy tắc để ghép không vỡ

1. **Một repo, một nhánh `main` luôn deploy được.** Push vào `main` thì Vercel, Railway và migration Supabase tự cập nhật. Không ai demo bằng máy cá nhân.
2. **Mọi chỗ nối giữa hai người phải là một file hợp đồng nằm trong repo.** Có 4 chỗ nối, xem mục 3:
   - A↔B và A↔C nối qua HTTP: `contracts/openapi.yaml`.
   - B↔C nối qua code Python: `agent/core/interfaces.py`.
   - Cả đội dùng chung cơ sở dữ liệu: `supabase/migrations/`.
3. **Code dùng chung được sinh từ hợp đồng, không viết tay.** Kiểu TypeScript cho web và model Pydantic cho agent đều sinh từ `openapi.yaml`. CI báo lỗi nếu file sinh ra bị cũ.
4. **Mỗi chỗ nối đều có bản giả (mock) chạy từ ngày đầu.** Agent có chế độ `AGENT_MOCK=true` trả dữ liệu mẫu cố định. Phía Python có các class giả (fake) cho từng interface.
5. **Hợp đồng chỉ được mở rộng, không được sửa cũ.** Được thêm field hoặc endpoint mới. Muốn đổi tên hay xóa một field thì cả 3 người phải cùng duyệt (CODEOWNERS bắt buộc điều này).

> Theo kế hoạch, G1 (chốt API contract) hạn 24/11, nhưng bảng vẫn ghi "Chưa bắt đầu". Nếu G1 chưa làm thì làm **ngay hôm nay**: mọi việc A4, B9, C9, A7, A9 đều đứng chờ nó.

---

## 1. Sơ đồ kiến trúc

```mermaid
flowchart LR
  subgraph Browser["Trình duyệt (điện thoại / laptop)"]
    UI["Next.js UI<br/>shadcn/ui · AI SDK useChat<br/>next-intl · next-themes"]
  end

  subgraph Vercel["Vercel — A"]
    BFF["BFF: Route Handlers<br/>/api/chat · /api/outfit/* · /api/products/*<br/>xác thực · quota khách · lưu messages"]
  end

  subgraph Railway["Railway (luôn bật) — B + C"]
    AG["FastAPI agent<br/>/v1/chat/stream (SSE)<br/>/v1/products/* · /v1/outfit/*"]
    SR["search/ (B)<br/>intent · connectors · rank · compare"]
    OF["outfit/ (C)<br/>decompose · compose · render · mannequin"]
    AG --> SR
    AG --> OF
    SR <-->|interfaces.py| OF
  end

  subgraph GHA["GitHub Actions cron — B + C"]
    J1["sync_catalog (B4, B5)"]
    J2["embed_images (C5)"]
    J3["seed_demo / prerender (B15, C11)"]
  end

  subgraph Supabase["Supabase — cả đội"]
    AUTH["Auth (Google + email)"]
    PG[("Postgres + pgvector<br/>RLS")]
    ST[("Storage<br/>uploads · mannequins · renders")]
  end

  RED[("Upstash Redis<br/>quota · cache")]
  EXT["Gemini · Nano Banana · FASHN<br/>Shopee/Lazada/ACCESSTRADE · Haravan/Shopify"]
  OBS["Langfuse · Sentry · UptimeRobot"]

  UI -->|fetch / SSE| BFF
  UI -->|upload ảnh bằng signed URL| ST
  UI <-->|đăng nhập| AUTH
  BFF -->|Bearer AGENT_API_KEY<br/>X-User-Id · X-Request-Id| AG
  BFF --> RED
  BFF -->|supabase-js + RLS| PG
  AG -->|asyncpg, service role| PG
  AG --> ST
  AG --> RED
  AG --> EXT
  J1 --> PG
  J2 --> PG
  J3 --> ST
  AG -.-> OBS
  BFF -.-> OBS
```

**Phân quyền ghi dữ liệu.** Mỗi bảng chỉ có một phía được ghi, nên hai người không bao giờ giẫm lên dữ liệu của nhau:

| Bảng / bucket | Ai ghi | Ai đọc |
| --- | --- | --- |
| `profiles`, `conversations`, `messages` | Web (A), qua RLS | Web; agent đọc `profiles` |
| `products`, `product_groups`, `events` | Agent + job (B) | Agent |
| cột `products.image_embedding` | Job C5 (C) | Agent |
| `mannequins`, `outfits`, bucket `mannequins`, `renders` | Agent + job (C) | Agent, web (qua URL công khai) |
| bucket `user-uploads` (private) | Trình duyệt, qua signed URL do BFF cấp | Agent |

Web **không bao giờ** gọi thẳng FastAPI từ trình duyệt; mọi lời gọi đi qua BFF. Agent **không** lưu tin nhắn; BFF nhận toàn bộ stream nên tự lưu `messages` sau khi stream xong.

---

## 2. Cấu trúc repo (monorepo)

```
momo-ai-agent/
├─ apps/
│  └─ web/                     # A — Next.js (App Router, TS)
│     ├─ src/app/              # trang + route handlers (/api/*)
│     ├─ src/lib/agent/        # client gọi agent + adapter SSE → AI SDK
│     ├─ src/lib/contracts.ts  # SINH TỰ ĐỘNG từ openapi.yaml
│     ├─ src/lib/database.types.ts  # SINH TỰ ĐỘNG từ Supabase
│     ├─ messages/{vi,en}.json # next-intl
│     └─ .env.example
├─ services/
│  └─ agent/                   # B + C — FastAPI, một service duy nhất
│     ├─ pyproject.toml        # uv; nhóm deps "ml" chỉ cho jobs
│     ├─ Dockerfile
│     ├─ agent/
│     │  ├─ main.py            # tạo app, gắn router, /health
│     │  ├─ settings.py        # pydantic-settings, đọc env
│     │  ├─ contracts.py       # SINH TỰ ĐỘNG từ openapi.yaml
│     │  ├─ core/              # dùng chung B + C
│     │  │  ├─ interfaces.py   # Protocol: ProductSearch, ImageEmbedder, LLMProvider, ImageProvider…
│     │  │  ├─ fakes.py        # bản giả của mọi interface
│     │  │  ├─ providers/      # gemini.py, nano_banana.py, fashn.py
│     │  │  ├─ db.py · cache.py · tracing.py
│     │  ├─ api/               # router HTTP mỏng: chat.py, products.py, outfit.py
│     │  ├─ search/            # B — intent, connectors/, retrieve, rank, compare
│     │  ├─ outfit/            # C — decompose, compose, render, mannequin, flatlay
│     │  └─ mock/              # trả fixtures khi AGENT_MOCK=true
│     ├─ jobs/                 # chạy bằng cron, không nằm trong service luôn bật
│     │  ├─ sync_catalog.py    # B4/B5
│     │  ├─ embed_images.py    # C5 (rembg + open_clip, nhóm deps "ml")
│     │  ├─ seed_demo.py       # B15
│     │  └─ prerender_demo.py  # C11
│     └─ tests/
├─ contracts/                  # CẢ ĐỘI — nguồn sự thật của API
│  ├─ openapi.yaml
│  ├─ fixtures/                # JSON mẫu dùng chung cho mock + test
│  │  ├─ products_sample.json  # ~200 sản phẩm thật (đủ field)
│  │  ├─ chat_stream_bomber.jsonl
│  │  ├─ outfit_decompose.json · outfit_compose.json · outfit_render.json
│  └─ bruno/                   # bộ request Bruno để thử từng endpoint
├─ supabase/                   # CẢ ĐỘI — Supabase CLI
│  ├─ config.toml
│  ├─ migrations/              # YYYYMMDDHHMMSS_ten.sql
│  └─ seed.sql
├─ evals/                      # G3 — 30 câu + 5 ảnh outfit + script chấm
│  ├─ queries.yaml
│  ├─ outfits/
│  └─ run.py
├─ .github/
│  ├─ workflows/ci.yml · contracts.yml · migrate.yml · jobs-cron.yml · eval.yml · smoke.yml
│  ├─ CODEOWNERS
│  └─ pull_request_template.md
├─ .pre-commit-config.yaml
├─ .editorconfig · .nvmrc (22) · .python-version (3.12)
├─ pnpm-workspace.yaml · package.json   # script chung: gen, lint, dev
└─ README.md                   # cách deploy lại từ đầu (yêu cầu 7.1)
```

Vì sao C không có service riêng: ở lúc chạy thật, phần outfit chủ yếu gọi API cloud (vision LLM, Nano Banana, FASHN) và ghép ảnh bằng Pillow, đều nhẹ. Phần nặng là `rembg` và CLIP, nên chỉ nằm trong `jobs/embed_images.py` chạy theo cron. Gộp chung service thì bớt một lần deploy, một bộ secrets và một chỗ có thể sập. Ranh giới giữa B và C được giữ bằng thư mục, CODEOWNERS và `interfaces.py`.

**`.github/CODEOWNERS`** (thay `@A` `@B` `@C` bằng username GitHub thật):

```
/apps/web/                      @A
/services/agent/agent/search/   @B
/services/agent/agent/api/      @B
/services/agent/jobs/sync_*     @B
/services/agent/agent/outfit/   @C
/services/agent/jobs/embed_*    @C
/services/agent/agent/core/     @B @C
/contracts/                     @A @B @C
/supabase/migrations/           @A @B
/evals/                         @B @C
```

---

## 3. Bốn chỗ nối và hợp đồng của từng chỗ

### 3.1 A ↔ B: chat stream và tìm kiếm (G1, A4, B9, A7)

**Endpoint của agent** (ghi đầy đủ trong `contracts/openapi.yaml`, tiền tố `/v1`):

| Method | Path | Dùng cho | Chủ |
| --- | --- | --- | --- |
| GET | `/health` | uptime, smoke test | B |
| POST | `/v1/chat/stream` | Chat. Trả `text/event-stream` | B |
| POST | `/v1/products/search` | Trang "Xem tất cả": lọc, sắp xếp, phân trang bằng cursor | B |
| GET | `/v1/products/{id}` | Chi tiết, bảng size, ảnh | B |
| GET | `/v1/product-groups/{id}/prices` | So sánh giá giữa sàn | B + C |

**Header mọi request từ BFF gửi sang agent:**

```
Authorization: Bearer ${AGENT_API_KEY}   # agent từ chối nếu sai → không ai gọi thẳng agent được
X-User-Id: <uuid user hoặc guest:<id>>
X-Request-Id: <uuid>                     # BFF tạo; agent gắn vào log, Langfuse, Sentry
X-Contract-Version: 1
Accept-Language: vi | en
```

**Body `POST /v1/chat/stream`:**

```json
{
  "conversation_id": "uuid",
  "messages": [{ "role": "user", "content": "áo khoác bomber nam dưới 500k" }],
  "previous_query": null,
  "chips": { "price": "cheapest", "top_rated": true, "best_selling": false },
  "filters": { "price_max": 500000, "sources": ["shopee", "lazada", "tiki"] },
  "locale": "vi"
}
```

`previous_query` là `StructuredQuery` của lượt trước. BFF lấy nó từ event `products` cũ, để "rẻ hơn chút" chỉ tinh chỉnh truy vấn chứ không tìm lại từ đầu (mục 3.1 của đặc tả).

**Các event SSE** (`event:` là tên, `data:` là JSON). Đây là phần quan trọng nhất của G1:

| event | data | UI làm gì |
| --- | --- | --- |
| `status` | `{ "step": "understanding" \| "searching" \| "ranking", "detail"? }` | Hiện tiến độ / skeleton |
| `clarify` | `{ "question": "...", "chips": ["Nam", "Nữ"] }` | Hiện câu hỏi + chip trả lời nhanh, dừng tại đó |
| `text` | `{ "delta": "..." }` | Nối chữ vào bong bóng chat |
| `products` | `{ "query": StructuredQuery, "items": Product[], "total": 128, "sources_missing": ["tiki"] }` | Vẽ carousel thẻ; lưu `query` cho "Xem tất cả" |
| `price_compare` | `{ "group_id": "...", "offers": [{ "source", "price", "url" }], "label": "same" \| "similar" }` | Thẻ so sánh giá |
| `suggestions` | `{ "chips": ["Màu đen thôi", "Rẻ hơn"] }` | Chip gợi ý câu tiếp theo |
| `error` | `{ "code", "message", "retryable": true }` | Trạng thái lỗi |
| `done` | `{ "trace_id", "latency_ms", "cost_vnd" }` | Kết thúc; BFF lưu `messages` |

`Product` có đúng các field của bảng `products` mà UI cần (`id, source, title, brand, price, original_price, currency, rating, rating_count, sold_count, shop_name, shop_badge, url, affiliate_url, images[], fetched_at`), cộng `why` (một dòng "vì sao gợi ý"). Giá, sao, số đã bán luôn lấy từ DB, không bao giờ do LLM viết.

**Phía A:** BFF dùng một adapter khoảng 50 dòng ở `apps/web/src/lib/agent/stream.ts`. Adapter đọc SSE của agent và đổi từng event sang stream của AI SDK: `text` thành text delta, còn `products`, `clarify`, `price_compare`, `suggestions` thành data part. Nhờ vậy `useChat` vẽ được thẻ, còn agent không bị phụ thuộc vào phiên bản AI SDK.

### 3.2 A ↔ C: Studio outfit (C9, A9)

| Method | Path | Request → Response |
| --- | --- | --- |
| POST | `/v1/outfit/decompose` | `{ image_url }` → `{ items: [{ id, category, color, material, fit, style, bbox? }] }` |
| POST | `/v1/outfit/compose` | `{ items: [{ ...item, locked }], constraints: { budget, occasion, prefer_wardrobe } }` → `{ combos: [{ id, items: [{ slot, product?, wardrobe_item?, locked }], total_price, reason, flatlay_url }] }` |
| GET | `/v1/mannequins/match?gender&height_cm&weight_kg&size` | → `{ mannequin_id, image_url }` |
| POST | `/v1/outfit/render` | `{ combo_id, mannequin_id }` → **202** `{ render_id }` |
| GET | `/v1/outfit/render/{render_id}` | → `{ status: "queued" \| "running" \| "done" \| "failed", step, image_url?, fallback_flatlay_url, ai_label: true }` |

Render mất tới 40 giây nên dùng kiểu **202 + polling** (web hỏi lại mỗi 2 giây) thay vì giữ kết nối. Cách này không bị timeout của Vercel. Nếu render lỗi, `fallback_flatlay_url` luôn có sẵn.

**Upload ảnh:** trình duyệt xin BFF một signed upload URL, tải ảnh thẳng lên bucket `user-uploads`, rồi gửi `image_url` cho agent. File lớn không đi qua BFF hay agent.

### 3.3 B ↔ C: interface Python trong cùng service (B10, B11, C5, C6)

`services/agent/agent/core/interfaces.py`. Hai người chốt file này cùng lúc với G1:

```python
from typing import Protocol
from agent.contracts import Product, StructuredQuery, OutfitItem, Combo

class ProductSearch(Protocol):          # B cung cấp → C dùng để tìm ứng viên (C6, B11)
    async def search(self, q: StructuredQuery, limit: int = 50) -> list[Product]: ...

class ImageEmbedder(Protocol):          # C cung cấp → B dùng để gom sản phẩm (B10)
    async def embed_image(self, image_url: str) -> list[float]: ...
    def image_similarity(self, a: list[float], b: list[float]) -> float: ...

class OutfitRules(Protocol):            # C cung cấp → B11 gọi trong tool compose_outfits
    def score_combo(self, items: list[OutfitItem], occasion: str) -> tuple[float, str]: ...

class LLMProvider(Protocol):            # bọc Gemini; đổi model = đổi 1 biến env
    async def structured(self, prompt: str, schema: type, **kw): ...

class ImageProvider(Protocol):          # Nano Banana / FASHN
    async def render(self, mannequin_url: str, product_images: list[str]) -> bytes: ...
```

- `core/fakes.py` có bản giả cho mọi interface: `FakeProductSearch` đọc `contracts/fixtures/products_sample.json`, `FakeImageEmbedder` trả vector ngẫu nhiên cố định theo URL. C viết `compose` mà không cần pipeline của B chạy được; B viết so sánh giá mà không cần embedding thật của C.
- Gắn implementation bằng `Depends` của FastAPI, đọc từ `settings`. Test thì thay bằng fake qua `app.dependency_overrides`.
- Embedding ảnh dùng chung một model và một số chiều, ví dụ `open_clip ViT-B-32` 512 chiều, ghi trong `settings.IMAGE_EMBED_MODEL`. Cột `image_embedding vector(512)` phải khớp con số này. Đổi model thì phải đổi migration.

### 3.4 Cả đội ↔ Supabase (A2, B3, C2)

- Mọi thay đổi schema là **một file migration** trong `supabase/migrations/`, tạo bằng `supabase migration new <ten>`. Không bao giờ sửa bảng bằng tay trên dashboard.
- Thứ tự migration đầu tiên:
  1. `000_extensions.sql`: `vector`, `pg_trgm`.
  2. `001_auth_tables.sql` (A): `profiles`, `conversations`, `messages`, RLS `user_id = auth.uid()`.
  3. `002_catalog.sql` (B): `products` (unique `(source, external_id)`, index HNSW trên `text_embedding` và `image_embedding`), `product_groups`, `events`.
  4. `003_outfit.sql` (C): `mannequins`, `outfits`, `wardrobe_items`, các bucket Storage và policy của bucket.
- Sau mỗi migration, A chạy `pnpm gen:db` để sinh lại `database.types.ts`.

---

## 4. Công cụ và thiết lập từng phần

### 4.1 Web và BFF (A)

| Việc | Công cụ | Thiết lập chính |
| --- | --- | --- |
| Runtime, quản lý gói | Node 22 LTS, **pnpm** workspace | `.nvmrc` = `22`; `packageManager` khóa phiên bản pnpm trong `package.json` |
| Framework | Next.js (App Router) + TypeScript | `tsconfig`: `strict: true`, `noUncheckedIndexedAccess: true`; route handler chat đặt `export const runtime = "nodejs"` và `maxDuration` đủ cho stream |
| UI | Tailwind + **shadcn/ui** | Design token bằng biến CSS trong `globals.css` (`--background`, `--bubble-user`…). Theme sáng/tối và theme Messenger chỉ là các bộ giá trị khác nhau (A1, A13) |
| Chat | AI SDK UI (`useChat`) | Gọi `/api/chat` của BFF, không gọi agent |
| i18n, theme | next-intl, next-themes | `messages/vi.json` là file gốc; CI báo lỗi nếu `en.json` thiếu key |
| Auth, DB | `@supabase/ssr` + `supabase-js` | Cookie session; middleware làm mới token; RLS bật cho mọi bảng của A |
| Quota khách | `@upstash/ratelimit` + `@upstash/redis` | Khách 10 lượt tìm và 1 lượt outfit mỗi ngày, khóa theo cookie guest + IP (A3) |
| Kiểm tra kiểu từ hợp đồng | **openapi-typescript** + `openapi-fetch` | `pnpm gen:contracts` sinh ra `src/lib/contracts.ts` |
| Lint, format | **Biome** | Một tool cho cả lint lẫn format, nhanh, ít cấu hình |
| Test | Vitest (adapter SSE, quota); Playwright chạy màn 390 px (A12) | Playwright chạy trên Vercel preview URL |
| Theo dõi lỗi | `@sentry/nextjs` | Gắn `X-Request-Id` vào scope |

### 4.2 Agent (B, với phần outfit của C)

| Việc | Công cụ | Thiết lập chính |
| --- | --- | --- |
| Runtime, quản lý gói | Python 3.12, **uv** | `uv.lock` commit vào repo. Deps chạy thật nằm ở `[project.dependencies]`; `rembg`, `open_clip_torch`, `torch` (bản CPU) nằm ở `[dependency-groups] ml` |
| Framework | FastAPI + Uvicorn | `uvicorn agent.main:app --host 0.0.0.0 --port $PORT --workers 2` |
| Model dữ liệu | Pydantic v2, sinh bằng **datamodel-code-generator** | `uv run datamodel-codegen --input ../../contracts/openapi.yaml --output agent/contracts.py --output-model-type pydantic_v2.BaseModel` |
| Cấu hình | pydantic-settings | Mọi key đọc từ env; `settings.py` là danh sách đầy đủ, khớp với `.env.example` |
| SSE | `sse-starlette` (`EventSourceResponse`) | Gửi ping mỗi 15 giây để proxy không cắt kết nối |
| Gọi nguồn song song | `httpx.AsyncClient` + `asyncio.wait_for(…, 5)` | Mỗi connector timeout 5 giây; nguồn lỗi thì vào `sources_missing`, không làm hỏng cả lượt (B7) |
| DB | `asyncpg` + `pgvector` | Dùng URL **pooler** của Supabase (port 6543, transaction mode), tắt prepared statement cache (`statement_cache_size=0`) |
| Cache | `redis` (asyncio) tới Upstash | Khóa cache: `search:{hash(query)}`, `render:{mannequin_id}:{sorted product ids}` |
| LLM, ảnh | `google-genai`, HTTP client cho FASHN | Bọc sau `LLMProvider` / `ImageProvider`; chọn bằng `LLM_PROVIDER`, `IMAGE_PROVIDER` |
| Ảnh (chỉ trong job) | rembg, open_clip, Pillow | Pillow dùng được ở runtime cho flat-lay (C7) |
| Quan sát | Langfuse SDK, `sentry-sdk[fastapi]` | `trace_id` = `X-Request-Id`; ghi chi phí mỗi lượt vào `events` (B13) |
| Lint, format, test | **ruff** (lint + format), pytest + pytest-asyncio, respx (giả HTTP ngoài) | Test không bao giờ gọi API trả tiền; dùng fake + respx |

**`Dockerfile`** (agent):

```dockerfile
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY agent ./agent
RUN uv sync --frozen --no-dev
CMD ["sh", "-c", "uv run uvicorn agent.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2"]
```

### 4.3 Job cloud (B4, B5, C5, B15, C11)

- Chạy bằng **GitHub Actions cron** (`.github/workflows/jobs-cron.yml`). Runner miễn phí có khoảng 7 GB RAM, đủ cho rembg và CLIP trên CPU, và không cần máy nào bật.
  - `sync_catalog` chạy mỗi 6 giờ.
  - `embed_images` chạy sau khi `sync_catalog` xong (`needs:`), chỉ xử lý sản phẩm có `image_embedding IS NULL`.
  - `seed_demo` và `prerender_demo` chạy tay bằng `workflow_dispatch`.
- Mọi job **idempotent**: upsert theo `(source, external_id)`, chạy lại không tạo dữ liệu trùng.
- Lệnh chạy: `uv run --group ml python -m jobs.embed_images --limit 2000`.

### 4.4 Dùng chung

| Việc | Công cụ |
| --- | --- |
| Thử API bằng tay | **Bruno**: collection lưu dạng file trong `contracts/bruno/`, có 3 environment: `local`, `mock`, `prod` |
| Kiểm tra hợp đồng | **Spectral** lint `openapi.yaml`; **oasdiff** báo thay đổi phá vỡ so với `main` |
| Hook trước commit | **pre-commit**: biome, ruff, ruff-format, kiểm tra file sinh ra không bị cũ, chặn commit file `.env` |
| Quản lý việc | GitHub Projects: mỗi việc trong bảng Phân công (A1…C12, G1…G6) là 1 issue. Field `Status` khớp cột Trạng thái, field `Owner`, `Due` |
| Uptime | UptimeRobot / Better Stack kiểm tra `https://<web>/api/health` và `https://<agent>/health` mỗi 5 phút (A11) |

---

## 5. Môi trường và triển khai

| Môi trường | Web | Agent | Supabase | Dùng để |
| --- | --- | --- | --- | --- |
| **local** | `pnpm dev` (port 3000) | `uv run fastapi dev` (port 8000) **hoặc** trỏ vào agent mock trên cloud | project `momo-dev` | Viết code hằng ngày |
| **preview** | Vercel preview, mỗi PR một URL | agent production; hợp đồng chỉ mở rộng nên vẫn tương thích | `momo-dev` | Cả đội thử PR trên điện thoại |
| **production** | Vercel, deploy khi push `main` | Railway, deploy khi push `main`, luôn bật | `momo-prod` | Demo, giám khảo, G4 |

Vì sao dùng 2 project Supabase: gói miễn phí cho phép 2 project. Thử migration hay seed hỏng trên `dev` thì không làm hỏng dữ liệu demo.

**Railway:** root directory `services/agent`, build bằng Dockerfile, health check path `/health`, watch paths `services/agent/**` và `contracts/**`. Chọn gói Hobby để không ngủ (B2). Tạo thêm một service `agent-mock` từ cùng image với `AGENT_MOCK=true`. Đây là URL mock mà A dùng từ ngày đầu.

**Vercel:** root directory `apps/web`, framework Next.js. Bật "Ignored Build Step" để chỉ build khi `apps/web/**` hoặc `contracts/**` đổi.

### Biến môi trường

Mỗi app có `.env.example` liệt kê đủ key nhưng để trống giá trị. Giá trị thật chỉ nằm trên Vercel / Railway / GitHub Secrets, và mỗi key có ít nhất 2 người biết cách lấy lại.

| Biến | Web (Vercel) | Agent (Railway) | Job (GH Actions) |
| --- | :-: | :-: | :-: |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | ✓ | | |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | ✓ (chỉ để gộp lịch sử khách) | ✓ | ✓ |
| `DATABASE_URL` (pooler) | | ✓ | ✓ |
| `AGENT_URL`, `AGENT_API_KEY` | ✓ | ✓ (`AGENT_API_KEY`) | |
| `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN` | ✓ | | |
| `REDIS_URL` (Upstash, giao thức redis) | | ✓ | |
| `GEMINI_API_KEY`, `FASHN_API_KEY` | | ✓ | ✓ |
| `LLM_PROVIDER`, `IMAGE_PROVIDER`, `IMAGE_EMBED_MODEL` | | ✓ | ✓ |
| `AGENT_MOCK` | | ✓ (`false`; `true` ở `agent-mock`) | |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | | ✓ | |
| `SENTRY_DSN` | ✓ | ✓ | |
| `SHOPEE_APP_ID`, `SHOPEE_SECRET`, `LAZADA_*`, `ACCESSTRADE_TOKEN`, `HARAVAN_TOKENS` | | ✓ | ✓ |

Đặt giới hạn chi tiêu trên Gemini và FASHN ngay khi tạo key (mục 8 của đặc tả).

---

## 6. Quy trình Git và CI

**Nhánh và PR:**

- Tên nhánh bắt đầu bằng mã việc: `A4-chat-stream`, `B7-parallel-search`, `C9-outfit-contract`.
- Tiêu đề PR: `[A4] Khung chat stream qua BFF`. Mô tả PR có `Closes #<issue>` để board tự chuyển trạng thái.
- PR nhỏ, merge trong ngày. Squash merge. Xóa nhánh sau khi merge.
- **Branch protection trên `main`:**
  - Bắt buộc qua PR, 1 người duyệt, và bắt buộc CODEOWNERS duyệt.
  - CI phải xanh, nhánh phải cập nhật với `main`.
  - Không cho force-push.

**`.github/workflows/`:**

| Workflow | Chạy khi | Làm gì |
| --- | --- | --- |
| `ci.yml` | Mỗi PR, lọc theo đường dẫn bằng `dorny/paths-filter` | **web:** `pnpm biome ci`, `tsc --noEmit`, `vitest`, `next build` · **agent:** `ruff check`, `ruff format --check`, `pytest` (dùng fake, không tốn tiền) |
| `contracts.yml` | PR đụng `contracts/**` | Spectral lint → `oasdiff breaking` so với `main` (lỗi nếu phá vỡ mà PR chưa có nhãn `contract-breaking`) → sinh lại TS + Pydantic, lỗi nếu `git diff` khác rỗng |
| `migrate.yml` | Push `main` đụng `supabase/migrations/**` | `supabase db push` lên `momo-prod` |
| `smoke.yml` | Sau khi deploy xong (`deployment_status`) + mỗi 30 phút | Gọi `/health` của web và agent, chạy 1 truy vấn demo qua BFF, lỗi thì báo về Discord/Slack |
| `jobs-cron.yml` | Cron + `workflow_dispatch` | Mục 4.3 |
| `eval.yml` | `workflow_dispatch` + mỗi tối | Chạy 30 câu kiểm thử (G3/B14) với agent thật, in điểm liên quan, comment vào issue B14 |

---

## 7. Làm song song từ ngày đầu: ai dựa vào mock nào

| Người | Làm ngay được, không chờ ai | Dựa vào |
| --- | --- | --- |
| **A** | Khung web, auth, lịch sử, hồ sơ, theme, i18n, chat stream, thẻ sản phẩm, Studio outfit | `agent-mock` URL (B dựng trong G1/B2) phát lại `contracts/fixtures/*`; kiểu TS sinh từ hợp đồng |
| **B** | Connector, kho sản phẩm, intent, rank, endpoint stream | `FakeImageEmbedder`; `products_sample.json`; 30 câu kiểm thử |
| **C** | Thử model try-on, hình nhân, decompose, luật phối, render | `FakeProductSearch` đọc `products_sample.json`; 5 ảnh outfit mẫu |

**Chế độ mock của agent** (`agent/mock/`): khi `AGENT_MOCK=true`, mọi endpoint trả fixtures theo đúng schema.

- `/v1/chat/stream` phát lại `chat_stream_bomber.jsonl`, mỗi event cách nhau khoảng 50 ms, giống stream thật.
- `/v1/outfit/render` trả `queued`, sau 3 lần hỏi lại thì trả `done`, để A dựng UI tiến độ.

Mock và bản thật dùng chung model Pydantic, nên mock không thể lệch hợp đồng.

---

## 8. Lịch ghép nối (khớp với hạn trong bảng Phân công)

| Mốc | Ghép gì | Kiểm tra bằng |
| --- | --- | --- |
| **G1** (càng sớm càng tốt) | Repo + CI + `openapi.yaml` v1 + fixtures + `interfaces.py` + `agent-mock` lên Railway + web rỗng lên Vercel | Mở URL Vercel, gửi 1 câu, thấy stream giả và thẻ giả |
| A2 + B3 + C2 | 3 migration đầu chạy trên `momo-dev` rồi `momo-prod` | Đăng nhập được; `select count(*) from products` > 0; ảnh hình nhân mở được |
| **A4 ↔ B9** | Đổi `AGENT_URL` của web từ `agent-mock` sang `agent` thật | Bruno collection `prod` xanh; câu "áo khoác bomber…" ra thẻ thật |
| **30/11 — cổng G1 của đặc tả** | Luồng tìm kiếm chạy trọn chat → thẻ sản phẩm trên URL công khai | `eval.yml` ≥ 8/10 đúng loại |
| **A9 ↔ C9/C8** | Studio outfit nối agent thật | Chạy trọn luồng mục 4.1; render ≤ 40 giây |
| B10, B11 (B + C) | `ProductSearch` thật ↔ `ImageEmbedder` thật | Thẻ so sánh giá hiện; compose trả 3–4 combo trong ngân sách |
| **G4 (04/12)** | Tắt cả 3 laptop | Chạy trọn kịch bản 14.1 trên điện thoại bằng 4G |

Cuối mỗi giai đoạn, demo nội bộ trên URL production, không demo trên máy cá nhân.

---

## 9. Thứ tự dựng trong ngày đầu (người làm ghi bên cạnh)

1. **B** tạo repo GitHub, bật branch protection, thêm 2 người còn lại, dựng cấu trúc thư mục ở mục 2, thêm `.pre-commit-config.yaml` và `CODEOWNERS`.
2. **Cả đội** (1–2 giờ, ngồi chung) viết `contracts/openapi.yaml` v1 (mục 3.1, 3.2), `interfaces.py` (mục 3.3), và `fixtures/` (tối thiểu 1 stream mẫu, 30 sản phẩm, 1 bộ outfit).
3. **A** tạo project Vercel + 2 project Supabase (`momo-dev`, `momo-prod`), bật Google OAuth, mời B và C làm thành viên.
4. **B** tạo Railway project với 2 service `agent` và `agent-mock`, Upstash Redis, Langfuse; điền biến môi trường.
5. **C** tạo key Gemini và FASHN (đặt giới hạn chi tiêu), tạo bucket Storage.
6. **Mỗi người** clone repo, chạy `pnpm i && pnpm gen` (sinh kiểu từ hợp đồng) và `cd services/agent && uv sync`, rồi mở PR đầu tiên của mình để chắc chắn CI và preview đều chạy.
7. Tạo issue cho mọi việc trong bảng Phân công trên GitHub Projects.
