# MOMO AI Agent — Monorepo & Mục lục tài liệu

Trợ lý mua sắm thời trang dạng chat (Non-Affiliate-First). Hai tính năng chính:
1. Tìm sản phẩm đa nguồn (Tiki + 18+ Local Brand VN + Google Shopping/Web Extractor) và so sánh giá.
2. Phối outfit từ ảnh mẫu, shuffle combo trong ngân sách, rồi mặc thử trên hình nhân theo số đo.

Đội 3 người: **A** làm web/tài khoản (Next.js + Supabase Auth), **B** làm agent/dữ liệu/cloud (FastAPI), **C** làm ảnh/hình nhân/outfit (tích hợp trực tiếp trong cùng service `services/agent/`).

---

## ▶ Chạy cả hệ thống (1 lệnh, 0 API key)

```bash
./run-local.sh            # agent B+C (:8000) + web A (:3000) → mở http://localhost:3000
./run-local.sh --smoke    # khởi động → smoke test end-to-end 28 bước → tắt (chạy trước mỗi demo / merge lớn)
./run-local.sh --mock     # chỉ web A với agent giả (không cần Python)
docker compose up --build # cùng hệ thống, không cần cài Node/uv (chưa build thử trên máy viết tài liệu)
```

Cần Node.js ≥ 22 và [uv](https://docs.astral.sh/uv/). **Đưa lên cloud:** dashboard.render.com → New → Blueprint → chọn repo (đọc `render.yaml`). Lộ trình đưa lên cloud — mỗi bước bật một phần thật, có cách kiểm nghiệm và quay lui — xem **[07 - Chạy service & kiểm nghiệm sớm](docs-word/07%20-%20Chạy%20service%20&%20kiểm%20nghiệm%20sớm.md)**.

---

## Đọc theo thứ tự

| # | Tài liệu | Nội dung | Dành cho |
| --- | --- | --- | --- |
| — | `docs-word/Overview.docx` | Đặc tả sản phẩm (P0/P1, kiến trúc 4 lớp, ngân sách AI, rủi ro, kinh doanh) | Cả đội |
| — | `docs-word/Phân công.docx` | Việc của A, B, C, kèm hạn và phụ thuộc | Cả đội |
| — | [ARCHITECTURE.md](ARCHITECTURE.md) | Kiến trúc chung, công cụ, CI/CD, hợp đồng giữa các phần, lịch ghép | Cả đội |
| 00–02 | `document/00…02*.pdf` | Tài liệu B viết về pipeline tìm kiếm, xếp hạng và kiến trúc lai | Cả đội |
| 03 | [docs-word/03 - Phân tích vai trò B.md](docs-word/03%20-%20Phân%20tích%20vai%20trò%20B.md) | Phân tích, rà soát và câu hỏi cho phần của B; hợp đồng B ↔ C | B, C |
| 04 | [docs-word/04 - Kiến trúc & Framework vai trò C.md](docs-word/04%20-%20Kiến%20trúc%20&%20Framework%20vai%20trò%20C.md) | Kiến trúc, từng pipeline, API, debug, ghép repo của C | C, A, B |
| 05 | [docs-word/05 - Cloud Handoff & Non-Affiliate Connectors.md](docs-word/05%20-%20Cloud%20Handoff%20&%20Non-Affiliate%20Connectors.md) | **Trả lời checklist 03 §7, danh sách 20+ connector không cần affiliate đã kiểm chứng, và hướng dẫn bàn giao Cloud cho C** | **B ↔ C** |
| 06 | [docs-word/06 - Phân tích & Kiến trúc vai trò A.md](docs-word/06%20-%20Phân%20tích%20&%20Kiến%20trúc%20vai%20trò%20A.md) | Phân tích vai trò A, kiến trúc web + BFF, pipeline chat/tìm kiếm/outfit/lịch sử, hợp đồng A ↔ B ↔ C, debug, kết quả rà soát | A (B, C cho phần hợp đồng) |
| 07 | [docs-word/07 - Chạy service & kiểm nghiệm sớm.md](docs-word/07%20-%20Chạy%20service%20&%20kiểm%20nghiệm%20sớm.md) | **Chạy được trước, đúng sau:** 1 lệnh chạy cả hệ thống, lộ trình 6 giai đoạn lên cloud, công tắc bật/tắt từng phần, cách kiểm nghiệm theo tiêu chí §14.2 | **Cả đội** |
| — | [role-a-web/README.md](role-a-web/README.md) | Hướng dẫn cài, chạy, test, deploy web + BFF (vai trò A) | A |
| — | [apps/web/README.md](apps/web/README.md) | **MoMo Style Studio UI (Next.js 15 + Apple Liquid Glass 3D + WebGL2 3D tích hợp sẵn, không cần tải thêm)** | **A, B, C** |
| — | [apps/web/src/components/outfit-ui/UI_ARCHITECTURE_AND_RULES.md](apps/web/src/components/outfit-ui/UI_ARCHITECTURE_AND_RULES.md) | Kiến trúc thư viện `outfit-ui`, theme font/size theo style và Extension Ports | A, B, C |
| — | [services/agent/README.md](services/agent/README.md) | **Hướng dẫn đầy đủ cài đặt, chạy local, Non-Affiliate Connectors, deploy Railway/Supabase/Upstash và bàn giao cho A & C** | **B, C, A** |
| — | [contracts/openapi.yaml](contracts/openapi.yaml) | Hợp đồng API thống nhất A ↔ (B + C) | Cả đội |
| — | [role-c-outfit/README.md](role-c-outfit/README.md) | Bản standalone gốc của C (giữ nguyên tham chiếu; code đã ghép vào `services/agent/`) | C |

Bản Word của các file `.md` nằm trong [`docs-word/`](docs-word/). Xuất lại bằng lệnh:

```bash
uv run --no-project --with python-docx python tools/md2docx.py docs-word ARCHITECTURE.md "docs-word/03 - Phân tích vai trò B.md" "docs-word/04 - Kiến trúc & Framework vai trò C.md" "docs-word/05 - Cloud Handoff & Non-Affiliate Connectors.md" "docs-word/06 - Phân tích & Kiến trúc vai trò A.md" "docs-word/07 - Chạy service & kiểm nghiệm sớm.md"
```

---

## Cấu trúc Repo Thống Nhất (web A + B + C trong 1 FastAPI service)

```text
Momo_AI_Agent/
├── contracts/
│   ├── openapi.yaml                   # Hợp đồng API thống nhất B (search/chat) + C (outfit/mannequins)
│   └── mock_responses.json            # Mock SSE cho A dev song song
├── eval/
│   ├── eval_queries.json              # G3: 30 câu truy vấn kiểm thử (VN + EN)
│   └── outfits/                       # G3: 5 ảnh outfit mẫu + expected.json
├── supabase/migrations/
│   ├── 001_init_products_and_events.sql  # B3: products (768d text + 512d image), product_groups, events, hybrid_search RPC
│   ├── 002_outfit.sql                    # C2/C5: mannequins, outfits, wardrobe_items, buckets outfit-public & user-uploads
│   └── 003_web_accounts.sql              # A2: profiles, conversations, messages + RLS
├── .github/workflows/
│   ├── ci.yml                         # Ruff + Pytest cho cả B và C trên mỗi push/PR
│   ├── sync-catalog.yml               # "Cloud Catalog Sync" (6h/lần) — nạp kho không cần affiliate
│   ├── outfit-jobs.yml                # Tự chạy C5 embed_images sau khi sync xong + dọn user-uploads mỗi giờ
│   ├── web-ci.yml                     # A: typecheck + lint + test (gồm test hợp đồng) + build + e2e ./run-local.sh --smoke
│   └── smoke-deployed.yml             # Smoke test vào URL đã deploy (chạy tay hoặc định kỳ)
├── role-a-web/                        # Web + BFF (Next.js 16) — vai trò A, deploy Vercel (hoặc Dockerfile)
├── services/agent/                    # Service FastAPI duy nhất deploy lên Railway (B + C)
│   ├── app/
│   │   ├── api/                       # /health, /v1/chat/stream (SSE), /v1/search, /v1/products/*, /v1/extract/url, /v1/outfit/alternatives
│   │   ├── connectors/                # Non-affiliate: IndexedCatalog, Tiki, Haravan/Sapo/Shopify (16+ brands), WooCommerce, Yody, Serper, AgenticWebExtractor
│   │   ├── pipeline/                  # IntentParser, ParallelSearch, Ranking (per-cat Bayesian), PriceCompare (+ C5 cosine), Orchestrator (+ SSE error)
│   │   ├── outfit/                    # Module Role C đã tích hợp + BPipelineProductSearch nối thẳng vào B
│   │   ├── providers/                 # Gemini (gemini-embedding-001 768d), Supabase/SQLite, Upstash/Memory, Langfuse
│   │   └── jobs/                      # sync_catalog, seed_demo, bootstrap_cloud, outfit/* (embed_images, generate_mannequins, prerender_demo, cleanup_uploads)
│   ├── tests/                         # Bộ test thống nhất (B + C)
│   ├── Dockerfile                     # Python 3.12 + fonts-dejavu-core (không cài ml/crawler)
│   └── railway.toml                   # Deploy always-on trên Railway
├── apps/web/                          # MoMo Style Studio (Next.js 15, Blender Liquid Glass assets & WebGL2 3D nhúng sẵn)
├── role-c-outfit/                     # Bản standalone gốc của C (giữ nguyên để không xung đột nhánh của C)
├── run-local.sh                       # Chạy cả hệ thống bằng 1 lệnh (dev | --prod | --mock | --smoke)
├── render.yaml                        # Render Blueprint: deploy agent + web lên cloud bằng 1 lần bấm (07 §3)
├── netlify.toml                       # Tùy chọn: web A trên Netlify (agent vẫn ở Render)
└── docker-compose.yml                 # Agent + web bằng Docker
```

---

## Chạy nhanh Web Studio (`apps/web`, nhúng sẵn 100%, không cần tải thêm)

```bash
cd apps/web
npm install
npm run dev   # http://localhost:3000
```

- Toàn bộ asset Apple Liquid Glass (`public/blender-icons/`), ảnh mặt sau quần áo (`public/garment-backs/`), API proxy ảnh (`/api/img-proxy`) và bộ dựng 3D WebGL2 (`NativeSplatStage`) đã nhúng sẵn trong repo.

---

## Chạy nhanh Service Thống Nhất (B + C, 0 API key)

```bash
cd services/agent
uv sync --extra dev
uv run pytest -v                                   # Chạy toàn bộ test B + C + tích hợp BPipelineProductSearch
uv run ruff check app tests                        # Lint
uv run uvicorn app.main:app --reload --port 8000   # http://localhost:8000/docs
```

- **Health (cả B + C):** `http://localhost:8000/health`
- **Outfit provider config:** `http://localhost:8000/v1/outfit/config`
- **Kiểm tra & bootstrap Cloud (Supabase + Upstash + Gemini):**
  ```bash
  uv run --extra cloud python -m app.jobs.bootstrap_cloud --seed --init-mannequins
  ```
- **Đồng bộ kho thật không cần Affiliate:**
  ```bash
  uv run python -m app.jobs.sync_catalog --include-demo --sync-all-public
  ```

Chi tiết kiến trúc Non-Affiliate Connectors và hướng dẫn bàn giao Cloud cho vai trò C xem tại [05 - Cloud Handoff & Non-Affiliate Connectors.md](docs-word/05%20-%20Cloud%20Handoff%20&%20Non-Affiliate%20Connectors.md).
