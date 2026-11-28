# 05 — Cloud Handoff (B ↔ C) & Non-Affiliate Connectors

Tài liệu này chốt 3 việc sau khi thống nhất code B và C vào chung `services/agent/`:
1. **Hướng dữ liệu Không Dùng Affiliate (Non-Affiliate-First)** và danh sách connector công khai đã kiểm chứng sống thực tế (200 OK JSON).
2. **Bàn giao hạ tầng Cloud của B cho C** (Railway + Supabase + Upstash + GitHub Secrets + CLI `bootstrap_cloud`) để C bật chế độ cloud và chạy các job `generate_mannequins`, `embed_images`, `prerender_demo`.
3. **Trả lời đầy đủ Checklist §7 và 13 mục Rà soát §5** trong [`03 - Phân tích vai trò B.md`](03%20-%20Phân%20tích%20vai%20trò%20B.md).

---

## 1. Hướng Non-Affiliate & Danh sách Connector có thể dùng ngay

Thay vì phụ thuộc thời gian duyệt hồ sơ Shopee Affiliate / Lazada Affiliate / ACCESSTRADE (`ENABLE_AFFILIATE_CONNECTORS=false` mặc định), hệ thống dùng **trực tiếp các nguồn công khai & storefront chính hãng** (trả link mua thẳng về shop/sàn, giữ trường `affiliate_url: null` để không phá vỡ hợp đồng với A và C).

### 1.1 Các Connector đã kiểm chứng sống thực tế (200 OK JSON — 0 API key)

| Connector | Nền tảng / Endpoint | Thương hiệu / Nguồn đã test sống (200 OK) | Chế độ | Ghi chú kỹ thuật |
| --- | --- | --- | --- | --- |
| `IndexedCatalogConnector` | Supabase `pgvector` HNSW + FTS RRF (local: SQLite) | Toàn bộ kho đã nạp | **Real-time (< 150ms)** | Nguồn phục vụ chính cho chat SSE & `BPipelineProductSearch` |
| `TikiPublicConnector` | `https://tiki.vn/api/v2/products` | Sàn Tiki (Uniqlo, Coolmate, Biti's, Ananas, Routine, v.v.) | **Offline sync + tùy chọn Real-time** | Có sẵn `rating`, `review_count`, `quantity_sold`, nhãn `Tiki Chính Hãng` |
| `ShopifyHaravanConnector` (Haravan) | `{domain}/collections/all/products.json` | **13+ brand VN đã kiểm chứng:** DirtyCoins, Degrey, Levents, Hades, SWE, Yame, Icondenim, Biluxury, Aristino, Polomanor, Marc, Dottie, CoupleTX, Biti's *(+ Torano, 160Store, BadHabits, Lider, Clownz, TSUN, Outerity, Fapas)* | **Offline sync (cron 6h)** | **Lưu ý đã sửa:** Haravan dùng `/collections/all/products.json` (không phải `/products.json`) |
| `ShopifyHaravanConnector` (Sapo/Bizweb) | `{domain}/products.json` | **3 brand VN đã kiểm chứng:** NowSaigon, Davies, Hiddle | **Offline sync (cron 6h)** | Sapo trả `name` + `alias` + mảng string `images` (khác Haravan) — connector đã tự chuẩn hóa |
| `WooCommerceStoreConnector` | `{domain}/wp-json/wc/store/v1/products` | **2 brand đồ da/công sở VN đã kiểm chứng:** LaForce, Gento | **Offline sync + tùy chọn Real-time** | Store API v1 công khai không cần consumer key; có giá VND & ảnh HD |
| `YodyPublicConnector` | `https://yody.vn/api/products` | **Yody** (áo khoác, polo, đồ gia đình/công sở) | **Offline sync (cron 6h)** | Có sẵn màu + hex + giá khuyến mãi + tồn kho |
| `AgenticWebExtractor` | Crawl4AI (GH Actions) / `httpx` + JSON-LD + tùy chọn Jina Reader (`r.jina.ai`) + Gemini Structured Output | Bất kỳ web local brand tự code nào (Coolmate, Routine, Zara, Uniqlo...) | **On-demand `POST /v1/extract/url` + Offline sync** | Đã bổ sung **chống SSRF** (chặn IP nội bộ/metadata/redirect) + trích xuất **bảng size** |

### 1.2 Các Connector mở rộng (Non-Affiliate, cần Free/Freemium API key nếu muốn phủ Shopee/Lazada)

| Connector | Dịch vụ | Chi phí / Hạn mức | Dùng khi nào |
| --- | --- | --- | --- |
| `SerperShoppingConnector` | `https://google.serper.dev/shopping` (`gl=vn`, `hl=vi`) | 2.500 query miễn phí khi đăng ký `SERPER_API_KEY` | Muốn tìm **đa sàn thực tế** (Shopee, Lazada, Tiki, local brand) trong 1 lần gọi mà **không cần duyệt Affiliate** |
| `Jina Reader` (trong `AgenticWebExtractor`) | `https://r.jina.ai/{url}` (`ENABLE_JINA_READER=true`) | Miễn phí có rate-limit | Fallback đọc trang SPA/JS nặng trên Railway mà **không cần cài Chromium 500MB** |
| `ApifyManagedConnector` | Apify Dataset API (`APIFY_API_TOKEN`) | $5 credit miễn phí/tháng | Nạp snapshot Shopee/Lazada/TikTok offline nếu thể lệ G2 cho phép |

> **Chuẩn hóa thuộc tính cho C:** Mọi connector trên đều đi qua `app/connectors/normalizers.py`, tự động chuẩn hóa `attributes.color` về đúng 16 khóa tiếng Anh của `app/outfit/colors.py` (`black`, `white`, `gray`, `olive`, ...) và `attributes.style` về đúng 5 mức của `app/outfit/rules.py` (`sporty`, `street`, `casual`, `smart_casual`, `formal`).

---

## 2. Bàn giao Cloud từ B cho C (Checklist Setup & Bootstrap)

Vai trò C chạy chung **trong cùng 1 FastAPI service (`services/agent/`) trên Railway** và dùng chung Supabase + Upstash + Gemini với B. Dưới đây là 5 bước dựng cloud một lần duy nhất:

### Bước 1 — Supabase (`momo-dev` / `momo-prod`)
Chạy lần lượt 2 file migration trong **Supabase SQL Editor** (hoặc `supabase db push`):
1. [`supabase/migrations/001_init_products_and_events.sql`](../supabase/migrations/001_init_products_and_events.sql) — bảng `products` (`text_embedding vector(768)`, `image_embedding vector(512)`, `image_embedding_model`), `product_groups`, `events`, RPC `hybrid_search_products`.
2. [`supabase/migrations/002_outfit.sql`](../supabase/migrations/002_outfit.sql) — bảng `mannequins`, `outfits`, `wardrobe_items`, và 2 Storage bucket: `outfit-public` (public) & `user-uploads` (private).

### Bước 2 — Upstash Redis (bắt buộc cho `--workers 2`)
- Tạo 1 database Upstash Redis (chọn region Singapore `ap-southeast-1`).
- Lấy `UPSTASH_REDIS_REST_URL` và `UPSTASH_REDIS_REST_TOKEN`.
- B dùng prefix `momo:search:*`; C dùng prefix `outfit:*` (`combo:*`, `render:*`, `render_cache:*`) — **không đụng key nhau**.

### Bước 3 — Deploy Unified Service trên Railway
- Tạo Project Railway → trỏ vào repo `Momo_AI_Agent` (**giữ Root Directory ở `/` gốc repo** để Dockerfile copy đủ `services/agent/`, `eval/`, `contracts/`), chỉ định Config File Path `services/agent/railway.toml` (dùng [`services/agent/Dockerfile`](../services/agent/Dockerfile) đã cài sẵn `fonts-dejavu-core` cho flat-lay tiếng Việt, **không** cài `ml`/`crawler` nặng).
- Điền biến môi trường theo [`services/agent/.env.example`](../services/agent/.env.example), tối thiểu:
  ```dotenv
  APP_ENV=cloud
  AGENT_API_KEY=<random-32-byte-secret>
  GEMINI_API_KEY=<shared-gemini-key>
  GEMINI_MODEL=gemini-2.5-flash
  GEMINI_EMBEDDING_MODEL=gemini-embedding-001
  GEMINI_IMAGE_MODEL=<nano-banana-model-id>
  FASHN_API_KEY=<optional-fashn-key>
  SUPABASE_URL=https://<project>.supabase.co
  SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
  UPSTASH_REDIS_REST_URL=https://<upstash>.upstash.io
  UPSTASH_REDIS_REST_TOKEN=<token>
  VISION_PROVIDER=gemini
  RENDER_PROVIDERS=nano_banana,fashn
  PRODUCT_SEARCH=b_pipeline
  STORAGE_PROVIDER=supabase
  JOB_STORE=upstash
  ENABLE_LIVE_TIKI=true
  ENABLE_AFFILIATE_CONNECTORS=false
  ```

### Bước 4 — Chạy CLI Bootstrap & Kiểm chứng Cloud (1 lệnh)
Từ `services/agent/` (với `.env` cloud hoặc Railway shell):
```bash
# 1. Kiểm tra DB, 5 bảng, 2 bucket Storage, Upstash Redis, Gemini + seed demo + tạo 24 hình nhân nền
uv run --extra cloud python -m app.jobs.bootstrap_cloud --seed --init-mannequins --probe-llm

# 2. Nạp dữ liệu thật không cần Affiliate (16+ Local Brands + WooCommerce + Yody + Tiki)
uv run --extra cloud python -m app.jobs.sync_catalog --include-demo --sync-all-public
```

### Bước 5 — GitHub Actions Secrets & Variables (cho C chạy job nặng trên Cloud)
Đặt trong `Settings → Secrets and variables → Actions` của repo:
- **Secrets:** `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`, `GEMINI_API_KEY`, `FASHN_API_KEY`, *(tùy chọn)* `SERPER_API_KEY`, `APIFY_API_TOKEN`.
- **Variables:** `GEMINI_MODEL=gemini-2.5-flash`, `GEMINI_VISION_MODEL=gemini-2.5-flash`, `GEMINI_IMAGE_MODEL=<nano-banana-id>`.
- Workflow [`sync-catalog.yml`](../.github/workflows/sync-catalog.yml) (`name: Cloud Catalog Sync`) chạy mỗi 6 giờ → tự động kích hoạt [`outfit-jobs.yml`](../.github/workflows/outfit-jobs.yml) chạy `app.jobs.outfit.embed_images` (OpenCLIP 512d) + dọn `user-uploads` quá 24 giờ mỗi tiếng!

### Thông tin B cần gửi lại cho C ngay sau khi bấm deploy Railway
1. **Public Railway URL:** `https://<service>.up.railway.app` (kiểm tra `GET /health` trả `200` với mục `outfit`).
2. **`AGENT_API_KEY`** (gửi kênh riêng cho A và C — dùng `Authorization: Bearer <AGENT_API_KEY>` cho mọi `/v1/*`).
3. **Supabase Dev/Prod `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY`** (C dùng để chạy `generate_mannequins --ai`, `embed_images --source supabase`, `prerender_demo`).
4. **Upstash Redis REST URL + Token** (C dùng chung cache render với Railway).

---

## 3. Trả lời Checklist §7 và Rà soát §5 của `03 - Phân tích vai trò B.md`

### Trả lời 7 câu hỏi ở `03` §7

- [x] **Link repo & deploy:** Repo chung `https://github.com/minhkhoa1243/Momo_AI_Agent` đã thống nhất code B + C trong `services/agent/` (không còn xung đột `.gitignore`/`README.md`/route `/v1/outfit/compose`); sẵn sàng push & nối Railway (`services/agent/railway.toml`).
- [x] **Schema `Product` / `ProductCard`:** Nằm trong `services/agent/app/schemas/product.py`. `BPipelineProductSearch` đã được cài đặt hoàn chỉnh trong `services/agent/app/outfit/adapters/product_search.py` (`_to_b_request`, `_from_b_card`, `search`) và đã có test tích hợp chạy xanh.
- [x] **`attributes.color` và `attributes.style`:** Đã chuẩn hóa qua `app/connectors/normalizers.py` (đúng 16 khóa màu của `colors.COLORS` và 5 mức style của `rules.FORMALITY`) trên mọi connector và `seed_demo.py`.
- [x] **Hàm tìm kiếm có cấu trúc (không qua SSE):** `ParallelSearchEngine.search(ParsedIntent)` → `RankingEngine.rank(products, intent)` — `BPipelineProductSearch` gọi trực tiếp, chia sẻ cùng `CatalogRepository` và `CacheProvider` với server chính.
- [x] **Cột `image_embedding`:** Đã có trong `001_init_products_and_events.sql` với `extensions.vector(512)` + `image_embedding_model text` + index HNSW `idx_products_image_embedding_hnsw`, khớp 1-1 với `002_outfit.sql` (không tạo index trùng).
- [x] **Phạm vi `outfit_tools.py` & `app/api/outfit.py` (B11):** Đồng ý 100% cách chia ở `03` §5 dòng 7: C sở hữu `/v1/outfit/decompose`, `/v1/outfit/compose`, `/v1/outfit/render*`, `/v1/mannequins*`; `app/api/outfit.py` của B chỉ giữ `/v1/outfit/alternatives` (`find_alternatives`).
- [x] **Model ID Gemini dùng chung:** `GEMINI_MODEL=gemini-2.5-flash` (vision của C tự fallback sang `GEMINI_MODEL` nếu `GEMINI_VISION_MODEL` để trống); embedding đã nâng lên `gemini-embedding-001` với `output_dimensionality=768` (MRL).

### Tóm tắt xử lý các mục Rà soát ở `03` §5

| # | Vấn đề trong `03` §5 | Trạng thái đã xử lý |
| --- | --- | --- |
| 1 | Repo chỉ nằm local | Đã đồng bộ lên `origin/main` (commit `9a76c3c`), không xung đột; sẵn sàng push/PR & nối Railway |
| 2 | SSRF ở `POST /v1/extract/url` & ảnh outfit | Đã thêm `validate_public_http_url` (chặn IP private/loopback/link-local/metadata/IPv4-mapped IPv6 + kiểm tra từng redirect + giới hạn 5 MB) cho cả `AgenticWebExtractor` lẫn `HttpImageLoader`, chặn đọc file local khi `STORAGE_PROVIDER=supabase`, + bắt buộc `Bearer AGENT_API_KEY` (không chặn CORS preflight `OPTIONS`) |
| 3 | Lộ `/v1/metrics/unit-economics` | Đã bảo vệ toàn bộ `/v1/*` bằng middleware `Bearer AGENT_API_KEY` khi đặt key trên cloud |
| 4 | Test SQLite chưa chứng minh được Postgres + pgvector | Đã thêm job `test-postgres-migrations` chạy `pgvector/pgvector:pg16` trong `.github/workflows/ci.yml` để kiểm thử thực tế `001` + `002` + RPC `hybrid_search_products` (có `set search_path = public, extensions`, `unaccent`, trả `image_embedding` và fallback theo danh mục) |
| 5 | `text-embedding-004` ngừng hỗ trợ | Đã chuyển sang `gemini-embedding-001` với `EmbedContentConfig(output_dimensionality=768)` |
| 6 | Thiếu SSE event `error` | Đã bổ sung `event: error {code, message, retryable, trace_id}` trong `orchestrator.py` và `contracts/openapi.yaml` |
| 7 | Trùng route `/v1/outfit/compose` & logic B11 | Đã gỡ route trùng ở `app/api/outfit.py`, gắn `app.outfit.router` của C làm chuẩn, và cho `app/pipeline/outfit_tools.py` gọi trực tiếp `app.outfit.rules.score_combo` |
| 10 | Bayesian `m = 4.5` cố định | Đã nâng cấp `RankingEngine` tính `m` trung bình theo danh mục (fallback `4.5` khi ít mẫu) |
| 11 | Thừa `render.yaml` song song `railway.toml` | Đã chốt Railway (`railway.toml`), xóa `render.yaml` |
| 12 | Image Docker nặng nếu cài `crawler`/`ml` | `Dockerfile` chỉ cài `.[cloud]` + `fonts-dejavu-core`, healthcheck đọc `$PORT` động, tự dùng `--workers 2` khi `JOB_STORE=upstash` (1 worker khi in-memory); `crawler` & `ml` tách riêng cho GitHub Actions |
| B10+C5 | Nối `cosine()` ảnh vào so sánh giá | Đã tích hợp `app.outfit.providers.embedding.cosine` vào `app/pipeline/price_compare.py` và đọc/parse `image_embedding` từ `SupabaseCatalogRepo` + `hybrid_search_products` |
| B13+C8 | Nối `emit_event` render vào `events` | Đã nối `RenderService.emit_event` vào `ObservabilityService.log_event("render", ...)` trong `app/outfit/deps.py` |
| NĐ 356 | Dọn `user-uploads` quá 24 giờ | `app/jobs/outfit/cleanup_uploads.py` duyệt đệ quy mọi thư mục con `<user_id>/*` + phân trang, chạy cron mỗi giờ qua `.github/workflows/outfit-jobs.yml` |
