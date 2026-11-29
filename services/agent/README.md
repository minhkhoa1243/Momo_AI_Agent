# `services/agent` — Hướng dẫn đầy đủ Cài đặt, Chạy Local, Connectors & Deploy Cloud (Role B + Role C)

Tài liệu hướng dẫn chi tiết cho service Python hợp nhất của **MOMO AI Agent** (FastAPI):
- **Role B (Khôi):** Agent tìm kiếm thời trang đa nguồn **Non-Affiliate-First**, xếp hạng Bayesian + chip, so sánh giá đa sàn (kèm C5 image cosine), `AgenticWebExtractor` (`POST /v1/extract/url`), job đồng bộ cloud (`sync_catalog`), và hạ tầng cloud chung.
- **Role C (Outfit Studio):** Tách món (`decompose`), phối combo (`compose`), thư viện 24 hình nhân (`mannequins`), flat-lay `< 3s`, try-on render (`Nano Banana` / `FASHN`), gắn chung trong cùng FastAPI app và nối trực tiếp vào pipeline tìm kiếm của B (`BPipelineProductSearch`).

---

## 1. Kiến trúc tổng thể & Quy tắc không xung đột

| Thành phần | Quyền sở hữu | Đường dẫn trong `services/agent/` |
| --- | --- | --- |
| Search, Chat SSE, Intent, Ranking, Price Compare, Web Extractor | **Role B** | `app/api/`, `app/connectors/`, `app/pipeline/`, `app/providers/`, `app/schemas/` |
| Outfit Studio (decompose, compose, render, mannequins, flat-lay) | **Role C** | `app/outfit/`, `app/jobs/outfit/` |
| Điểm nối B ↔ C | **B + C** | `app/outfit/adapters/product_search.py` (`BPipelineProductSearch`), `app/outfit/deps.py`, `app/pipeline/price_compare.py` |
| Cloud Migrations & Jobs | **B + C** | `supabase/migrations/001_*.sql`, `002_outfit.sql`, `.github/workflows/*.yml`, `app/jobs/bootstrap_cloud.py` |

> **Nguyên tắc route (đã chốt theo `docs-word/03` §5 #7):**
> - **B sở hữu:** `/health`, `/v1/chat/stream`, `/v1/search`, `/v1/products/{id}`, `/v1/products/groups/{group_id}/compare`, `/v1/extract/url`, `/v1/outfit/alternatives`, `/v1/events`, `/v1/metrics/unit-economics`.
> - **C sở hữu:** `/v1/outfit/config`, `/v1/outfit/decompose`, `/v1/outfit/compose`, `/v1/outfit/render`, `/v1/outfit/render/{job_id}`, `/v1/mannequins`, `/v1/mannequins/match`.
> - **Bảo mật cloud:** Khi đặt `AGENT_API_KEY` trong `.env` / Railway, **mọi endpoint `/v1/*`** bắt buộc gửi header `Authorization: Bearer <AGENT_API_KEY>` (trừ `/health`, `/`, `/docs`, và CORS preflight `OPTIONS`).

---

## 2. Cài đặt & Chạy Local (Không cần API key trả phí)

### Yêu cầu
- **Python 3.11+** (khuyến nghị 3.12 hoặc 3.13)
- **[uv](https://docs.astral.sh/uv/)** (`curl -LsSf https://astral.sh/uv/install.sh | sh`)
- *(Tùy chọn)* Docker nếu muốn test container production hoặc Postgres `pgvector` local

### Bước 1: Cài dependencies
```bash
cd services/agent
uv sync --extra dev
```

*(Các nhóm extra tùy chọn: `--extra cloud` để cài `google-genai`, `supabase`, `upstash-redis`, `langfuse`; `--extra crawler` cho Crawl4AI/Playwright ở GitHub Actions; `--extra ml` cho `rembg` + `open_clip_torch` khi chạy job `embed_images`.)*

### Bước 2: Chạy server local
Khi chưa có file `.env` (hoặc chưa điền key cloud), service tự động dùng **SQLite** (`data/local_catalog.db`), **In-Memory TTL Cache**, **Local Storage** (`.data/`), và tự seed **39 sản phẩm thời trang demo** + **24 ảnh hình nhân nền**:

```bash
cd services/agent
uv run uvicorn app.main:app --reload --port 8000
```

Mở Swagger UI để kiểm tra trực quan: **http://localhost:8000/docs**

### Bước 3: Kiểm tra nhanh các endpoint chính bằng `curl`

```bash
# 1. Health check (kiểm tra cả B + C)
curl -s http://localhost:8000/health | python3 -m json.tool

# 2. Tìm kiếm + so sánh giá (kịch bản demo 3 phút)
curl -s -X POST http://localhost:8000/v1/search \
  -H "Content-Type: application/json" \
  -d '{"query":"áo khoác bomber nam dưới 500k, đánh giá cao","chips":["top_rated"]}' | python3 -m json.tool

# 3. Chat SSE stream (B9)
curl -N -X POST http://localhost:8000/v1/chat/stream \
  -H "Content-Type: application/json" \
  -d '{"message":"áo khoác bomber nam dưới 500k, đánh giá cao"}'

# 4. On-demand Agentic Web Extractor — dán link sản phẩm local brand bất kỳ
curl -s -X POST http://localhost:8000/v1/extract/url \
  -H "Content-Type: application/json" \
  -d '{"url":"https://dirtycoins.vn/products/dirtycoins-varsity-jacket","save_to_catalog":false}' | python3 -m json.tool

# 5. Outfit Studio config & match hình nhân (Role C)
curl -s http://localhost:8000/v1/outfit/config | python3 -m json.tool
curl -s "http://localhost:8000/v1/mannequins/match?gender=male&height_cm=170&weight_kg=62" | python3 -m json.tool
```

---

## 3. Hướng Không Dùng Affiliate & Cách chạy các Connectors

Hệ thống mặc định chạy **`ENABLE_AFFILIATE_CONNECTORS=false`** (không phụ thuộc duyệt Shopee/Lazada/ACCESSTRADE).

### 3.1 Đồng bộ kho sản phẩm thật (0 API key)
Chạy CLI `app.jobs.sync_catalog` để kéo sản phẩm thật từ các nguồn công khai đã kiểm chứng (13+ Haravan brand, 3 Sapo brand, 2 WooCommerce brand, Yody, Tiki):

```bash
cd services/agent

# Nạp dữ liệu demo (39 sản phẩm chuẩn hóa)
uv run python -m app.jobs.sync_catalog --include-demo

# Nạp toàn bộ nguồn công khai không cần key (Haravan/Sapo + WooCommerce + Yody + Tiki)
uv run python -m app.jobs.sync_catalog --sync-all-public

# Hoặc chạy riêng từng nguồn
uv run python -m app.jobs.sync_catalog --sync-local-brands --sync-woocommerce --sync-yody
uv run python -m app.jobs.sync_catalog --sync-tiki

# Trích xuất riêng 1 URL web tự code bất kỳ bằng AgenticWebExtractor
uv run python -m app.jobs.sync_catalog --extract-url "https://example-localbrand.vn/products/ao-bomber"
```

Workflow **Cloud Catalog Sync** ghi vào Supabase mỗi 6 giờ. Đặt `SUPABASE_URL` và `SUPABASE_SERVICE_ROLE_KEY` của cùng một project ở GitHub Actions Secrets và service `momo-agent`. Chạy workflow thủ công một lượt, sau đó kiểm tra `/health` của agent trả `db_backend: supabase` và `catalog_count` lớn hơn 0. Kho mẫu chỉ được nạp khi bật `include_demo` trong lượt chạy thủ công.

### 3.2 Mở rộng đa sàn Non-Affiliate (Freemium — tùy chọn)
- **Serper Google Shopping (`SERPER_API_KEY`):** Đăng ký tại [serper.dev](https://serper.dev/) (2.500 query miễn phí) → điền `SERPER_API_KEY` để tìm đa sàn Việt Nam (`gl=vn`, `hl=vi`) trong 1 request mà không cần duyệt Affiliate.
- **Jina Reader (`ENABLE_JINA_READER=true`):** Bật trong `.env` nếu muốn `AgenticWebExtractor` đọc trang SPA/JS nặng trên Railway mà không cần cài Chromium.

### 3.3 Chế độ Local Agent (3-Mode LLM + Google Research Harness² + Full Visual Browser Agent)

> **An toàn cho Cloud mặc định:** Cả **Harness²** (`ENABLE_HARNESS2=false`) và **Visual Browser Agent** (`ENABLE_VISUAL_BROWSER_AGENT=false`) đều **tắt mặc định** để bản deploy Railway cho A & C không bị ảnh hưởng (và image Docker Railway không cài Playwright/Chromium). Bạn bật công tắc dưới đây để test riêng trên máy local.

#### Chuyển đổi 3 chế độ LLM (`LLM_MODE` & `DISABLE_GEMINI_API`)

| Chế độ (`LLM_MODE`) | `DISABLE_GEMINI_API` | Hành vi thực tế |
| --- | --- | --- |
| **`full_local`** | `true` (tự động ép) | Chạy **100% model local trên Ollama** (`gemma3:4b` text+vision + `nomic-embed-text`), **cấm gọi Gemini API** ở cả Role B lẫn Role C (0đ chi phí cloud) |
| **`hybrid`** | `false` | Ưu tiên **Ollama local** cho Visual Browser & Harness², tự fallback sang **Gemini API** khi cần (hoặc đặt `DISABLE_GEMINI_API=true` để khoá hẳn Gemini) |
| **`full_cloud`** *(mặc định)* | `false` | Dùng **Gemini API** như kiến trúc chuẩn trên Railway |

#### Cài đặt 1 lệnh (tự cài `google-research/harness2` + Playwright Chromium + auto-pull model Ollama)

```bash
# Từ thư mục gốc repo Momo_AI_Agent:
./scripts/install-local-app.sh full_local      # hoặc: ./scripts/install-local-app.sh hybrid
```

Lệnh trên sẽ tự động:
1. Cài `uv sync --extra dev --extra local-agent` (kéo thẳng `google-research/harness2` + `playwright`).
2. Cài trình duyệt Chromium (`playwright install chromium`).
3. Kiểm tra Ollama daemon và **tự tải model multimodal `gemma3:4b` + `nomic-embed-text`** (có thể đổi bằng `OLLAMA_MODEL=qwen2.5vl:7b ./scripts/install-local-app.sh full_local`).
4. Khởi tạo 8 thành phần Harness² (`data/harness2/active_harness/`), seed kho demo và sinh file preset `services/agent/.env.local-agent`.

#### Chạy & Test thử Full Visual Browser Agent + Harness²

```bash
cd services/agent
set -a && source .env.local-agent && set +a
uv run uvicorn app.main:app --reload --port 8000
```

Sau đó gọi các endpoint thử nghiệm:

```bash
# 1. Xem trạng thái LLM_MODE, Ollama, Harness² và Playwright
curl -s http://localhost:8000/v1/local-agent/status | python3 -m json.tool

# 2. Chạy Full Visual Browser Agent (chụp screenshot + DOM, chọn màu/size, mở nhiều tab so sánh giá)
curl -s -X POST http://localhost:8000/v1/local-agent/browse \
  -H "Content-Type: application/json" \
  -d '{
    "query": "áo khoác bomber nam màu đen size L",
    "start_urls": [
      "https://www.coolmate.me/product/ao-khoac-bomber-excool",
      "https://tiki.vn/coolmate-bomber-excool-reu.html"
    ],
    "target_color": "black",
    "target_size": "L",
    "compare_multi_tab": true,
    "headless": false,
    "use_harness2": true
  }' | python3 -m json.tool

# 3. Chạy vòng lặp đệ quy Harness² (Propose -> Probe -> Compose + Experience Reflector)
curl -s -X POST http://localhost:8000/v1/local-agent/harness/evolve \
  -H "Content-Type: application/json" \
  -d '{
    "query": "áo khoác bomber nam màu đen size L",
    "target_color": "black",
    "target_size": "L",
    "use_mock_browser": true
  }' | python3 -m json.tool

# 4. Xem 8 thành phần Harness² và các domain skill / bài học đã tự tích luỹ
curl -s http://localhost:8000/v1/local-agent/harness/state | python3 -m json.tool
```

*(Lưu ý an toàn: Visual Browser Agent tự động dừng và báo `status="captcha_or_login_blocked"` nếu gặp CAPTCHA/yêu cầu đăng nhập — không bao giờ tự vượt CAPTCHA; khi chạy `headless=false` bạn có thể xem trực tiếp trình duyệt.)*

---

## 4. Triển khai Cloud từ A → Z (Mở khoá cho Phần C & Phần A)

> Mục tiêu cổng **G4**: Tắt cả 3 laptop của đội, web + agent + outfit studio + cron đồng bộ kho vẫn chạy hoàn toàn trên cloud.

### Bước 1: Tạo & Migrate Supabase (`momo-dev` / `momo-prod`)
1. Tạo project tại [supabase.com](https://supabase.com/) (chọn region **Singapore**).
2. Vào **SQL Editor**, copy & chạy lần lượt 2 file:
   - `supabase/migrations/001_init_products_and_events.sql` (tạo schema `extensions`, `pgvector`, `unaccent`, bảng `products` 768d text + 512d image, `product_groups`, `events`, RPC `hybrid_search_products`).
   - `supabase/migrations/002_outfit.sql` (tạo `mannequins`, `outfits`, `wardrobe_items`, và 2 Storage buckets: `outfit-public` + `user-uploads`).
3. Lấy `Project URL` (`SUPABASE_URL`) và `service_role` secret (`SUPABASE_SERVICE_ROLE_KEY`).

### Bước 2: Tạo Upstash Redis
1. Tạo Redis DB tại [upstash.com](https://upstash.com/) (chọn region **Singapore `ap-southeast-1`**).
2. Lấy `UPSTASH_REDIS_REST_URL` và `UPSTASH_REDIS_REST_TOKEN`.
   - Prefix B: `momo:search:*` · Prefix C: `outfit:*` (không đụng key).
   - Bắt buộc khi chạy `--workers 2` trên Railway để mọi worker dùng chung job store.

### Bước 3: Tạo file `.env` (hoặc nhập lên Railway Variables)
Copy mẫu `cp .env.example .env` và điền:

```dotenv
APP_ENV=cloud
CORS_ORIGINS=http://localhost:3000,https://<your-vercel-app>.vercel.app

# Secret nội bộ chia sẻ giữa BFF (A) <-> Unified Agent (B+C)
AGENT_API_KEY=<chạy: openssl rand -hex 32>

# Gemini (dùng chung cho B + C)
GEMINI_API_KEY=<key-from-aistudio.google.com>
GEMINI_MODEL=gemini-2.5-flash
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
GEMINI_EMBEDDING_DIMENSIONS=768
GEMINI_VISION_MODEL=gemini-2.5-flash
GEMINI_IMAGE_MODEL=<nano-banana-model-id>

# FASHN try-on dự phòng cho C (tùy chọn)
FASHN_API_KEY=

# Supabase (dùng chung B + C)
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>

# Upstash Redis (dùng chung B + C)
UPSTASH_REDIS_REST_URL=https://<db>.upstash.io
UPSTASH_REDIS_REST_TOKEN=<token>

# Chế độ Cloud cho Role C
VISION_PROVIDER=gemini
RENDER_PROVIDERS=nano_banana,fashn
PRODUCT_SEARCH=b_pipeline
STORAGE_PROVIDER=supabase
JOB_STORE=upstash

# Connectors Non-Affiliate
ENABLE_LIVE_TIKI=true
ENABLE_LIVE_WOOCOMMERCE=false
ENABLE_AFFILIATE_CONNECTORS=false
SERPER_API_KEY=
ENABLE_JINA_READER=false

# Langfuse Observability (B13 — tùy chọn)
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
LANGFUSE_HOST=https://cloud.langfuse.com
```

### Bước 4: Deploy Unified Service lên Railway
1. Vào [railway.com](https://railway.com/) → **New Project → Deploy from GitHub Repo** → chọn repo `Momo_AI_Agent`.
2. **Quan trọng:** Giữ **Root Directory** là `/` (gốc repo) để Docker build đọc đủ `services/agent/`, `eval/`, `contracts/`, và đặt **Config File Path** là `services/agent/railway.toml`.
3. Dán toàn bộ biến môi trường ở Bước 3 vào tab **Variables**.
4. Sau khi deploy xong, bấm **Generate Domain** để lấy URL công khai và kiểm tra:
   ```bash
   curl -s https://<your-service>.up.railway.app/health | python3 -m json.tool
   ```

### Bước 5: Chạy Bootstrap & Nạp kho lần đầu lên Cloud
Từ `services/agent/` (đã cấu hình `.env` cloud hoặc trong Railway CLI `railway run ...`):

```bash
# 1. Kiểm tra đủ 5 bảng, 2 bucket Storage, Upstash, Gemini + seed demo + tạo 24 hình nhân nền
uv run --extra cloud python -m app.jobs.bootstrap_cloud --seed --init-mannequins --probe-llm

# 2. Nạp sản phẩm thật từ các nguồn công khai không cần Affiliate
uv run --extra cloud python -m app.jobs.sync_catalog --include-demo --sync-all-public
```

### Bước 6: Bật GitHub Actions Cron & Jobs cho Phần C
Vào GitHub repo → **Settings → Secrets and variables → Actions**:
- **Secrets:** `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`, `GEMINI_API_KEY`, `FASHN_API_KEY`, *(tùy chọn)* `SERPER_API_KEY`, `APIFY_API_TOKEN`.
- **Variables:** `GEMINI_MODEL`, `GEMINI_VISION_MODEL`, `GEMINI_IMAGE_MODEL`.
- Hai workflow tự chạy:
  - `.github/workflows/sync-catalog.yml` — đồng bộ kho mỗi 6 giờ.
  - `.github/workflows/outfit-jobs.yml` — tự kích hoạt chạy `embed_images` (OpenCLIP 512d) ngay sau khi `Cloud Catalog Sync` xong, và chạy `cleanup_uploads` mỗi giờ (xóa ảnh upload quá 24h theo NĐ 356/2025).

---

## 5. Checklist Bàn giao cho Phần C & Phần A

Sau khi hoàn tất Bước 4 & 5, gửi 4 thông tin sau qua kênh riêng cho **C** và **A**:

1. **Public Railway URL:** `https://<service>.up.railway.app`
2. **`AGENT_API_KEY`:** dùng cho header `Authorization: Bearer <AGENT_API_KEY>` ở mọi request `/v1/*` (từ Next.js BFF của A; **không** để lộ ra trình duyệt).
3. **`SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY`:** để C chạy các job AI cloud:
   ```bash
   uv run --extra cloud python -m app.jobs.outfit.generate_mannequins --ai
   uv run --extra cloud --extra ml python -m app.jobs.outfit.embed_images --source supabase
   PRODUCT_SEARCH=b_pipeline STORAGE_PROVIDER=supabase JOB_STORE=upstash \
     uv run --extra cloud python -m app.jobs.outfit.prerender_demo
   ```
4. **`UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN`:** để C chia sẻ render cache với server Railway.

---

## 6. Chạy Test, Lint, Postgres & Docker kiểm chứng

```bash
cd services/agent

# Lint + format check + toàn bộ 51 test (B + C + tích hợp)
uv run ruff check app tests
uv run ruff format --check app tests
uv run pytest -v

# Build và chạy thử Docker giống hệt Railway (từ thư mục gốc repo)
cd ../..
docker build -f services/agent/Dockerfile -t momo-agent-local .
docker run --rm -p 8080:8080 -e PORT=8080 -e AGENT_API_KEY=demo-key -e PRODUCT_SEARCH=b_pipeline momo-agent-local
```

---

## 7. Quy trình Git Branch & Merge vào `main` không xung đột

```bash
# Đứng ở nhánh riêng của B (ví dụ: feat/role-b-khoi-backend)
git fetch origin
git rebase origin/main          # hoặc git merge origin/main
git push -u origin feat/role-b-khoi-backend
```

Sau khi push nhánh riêng, tạo **Pull Request → `main`** để CI (`.github/workflows/ci.yml`) chạy tự động cả `test-agent` (Ruff + 51 pytest) lẫn `test-postgres-migrations` (`pgvector/pgvector:pg16`) trước khi merge.
