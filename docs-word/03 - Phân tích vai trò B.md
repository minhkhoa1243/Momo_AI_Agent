# 03 — Phân tích vai trò B (Agent Python, dữ liệu, hạ tầng backend)

Nguồn đã đọc: `00 - MOMO AI Agent Overview & Docs Hub.pdf`, `01 - Pipeline & Ranking Deep Dive.pdf`, `02 - Hybrid Ingestion & Agentic Web Extractor.pdf` (tài liệu B viết), đối chiếu với `Overview.docx` và `Phân công.docx`.

> **Giới hạn của bản phân tích này.** Repo của B nằm trên máy B (`/Users/nguyenhoangkhoi/Downloads/momo/Momo_AI_Agent`), không có trong thư mục này. Mọi nhận xét dưới đây dựa trên **tài liệu** B viết, chưa đọc code. Các mục đánh dấu **[cần xem code]** phải kiểm tra lại khi repo được đẩy lên GitHub.

---

## 1. B đã xây gì: tóm tắt một đoạn

B dựng agent theo **kiến trúc lai 2 tầng**:

- **Tầng real-time (mục tiêu dưới 3 giây):** không chạy browser agent khi người dùng đang chờ. Agent tìm trên kho đã lập chỉ mục sẵn: Supabase pgvector, cache Upstash Redis (TTL 300 giây), và API affiliate khi được duyệt.
- **Tầng offline (GitHub Actions cron mỗi 6 giờ):** nạp dữ liệu vào kho từ nhiều nguồn:
  - Shopify/Haravan `/products.json` của local brand.
  - `AgenticWebExtractor`: Crawl4AI hoặc BS4 → JSON-LD → Markdown → Gemini Structured Output, để lấy giá và bảng size mà không cần CSS selector.
  - Tiki public API, Apify (cho Shopee, Lazada, TikTok), và các connector affiliate đã ký sẵn chữ ký, chờ key.

Tất cả nguồn đều chuẩn hóa về một schema `Product` chung thông qua `BaseConnector`.

## 2. Bản đồ việc B → file (theo tài liệu của B)

| Mã | Việc trong Phân công | File B đã build | Trạng thái theo tài liệu |
| --- | --- | --- | --- |
| G1 | OpenAPI contract + mock | `contracts/openapi.yaml`, `contracts/mock_responses.json` | Có |
| G3 | 30 câu kiểm thử | `eval/eval_queries.json`, `tests/test_intent_eval_30.py` | Có |
| B2 | FastAPI + `/health` + deploy | `app/main.py`, `Dockerfile`, `railway.toml`, `render.yaml` | Có, chưa rõ đã deploy công khai **[cần xem]** |
| B3 | Schema products + pgvector, `product_groups`, `events`, `BaseConnector` | `supabase/migrations/001_init_products_and_events.sql`, `app/connectors/base.py`, `app/providers/database.py` | Có |
| B4 | Job đồng bộ kho | `app/jobs/sync_catalog.py`, `.github/workflows/sync-catalog.yml` | Có |
| B5 | Connector local brand + web extractor | `app/connectors/shopify_haravan.py`, `agentic_extractor.py`, `app/api/extract.py` | Có |
| B6 | Hiểu ý định → JSON, hỏi lại 1 câu, tinh chỉnh nhiều lượt | `app/pipeline/intent_parser.py` | Có (2 chế độ: Gemini / local không cần key) |
| B7 | Tìm song song, timeout 5 giây, cache | `app/pipeline/parallel_search.py`, `app/providers/cache.py` | Có |
| B8 | Cổng liên quan + xếp hạng + tự nới tiêu chí | `app/pipeline/ranking.py` | Có |
| B9 | SSE cho BFF + `/v1/search` | `app/pipeline/orchestrator.py`, `app/api/chat.py` | Có |
| B10 | So sánh giá đa sàn | `app/pipeline/price_compare.py`, `app/api/products.py` | Có, **chờ C5** (embedding ảnh) |
| B11 | `find_alternatives` + `compose_outfits` (cùng C) | `app/pipeline/outfit_tools.py`, `app/api/outfit.py` | Có, **trùng phạm vi với module của C** (mục 5) |
| B12 | Connector affiliate | `app/connectors/affiliate.py` | Code sẵn chữ ký, chờ B1 được duyệt |
| B13 | Langfuse + chi phí mỗi lượt | `app/providers/observability.py`, `GET /v1/metrics/unit-economics` | Có |
| B14–B15 | Benchmark 30 câu + seed demo | `app/jobs/seed_demo.py`, `tests/` | Có |
| B1 | Đăng ký affiliate | Thủ tục, không có code | Chưa rõ |

**Nhận xét:** B đã làm gần đủ 15 việc ở mức có code, sớm hơn nhiều so với kế hoạch (hạn cuối của B là 06/12). Rủi ro không còn nằm ở việc "chưa làm", mà ở việc **chạy thật trên cloud** và **khớp với A và C**.

## 3. Kiến trúc của B

```mermaid
flowchart TB
  subgraph RT["Tầng real-time — FastAPI trên Railway/Render (< 3s)"]
    CHAT["POST /v1/chat/stream (SSE)"] --> ORCH[orchestrator]
    ORCH --> IP["IntentParser (B6)<br/>Gemini Structured Output | local"]
    IP -->|thiếu thông tin| CL[event clarify]
    IP --> PS["ParallelSearch (B7)<br/>timeout 5s/nguồn"]
    PS <--> RC[(Upstash Redis<br/>TTL 300s)]
    PS --> DB[(Supabase pgvector<br/>/ SQLite khi chạy local)]
    PS --> RK["Ranking (B8)<br/>cổng R ≥ 0.35 → Bayesian + chip"]
    RK --> PC["PriceCompare (B10)<br/>brand + Jaccard ≥ 0.55"]
    PC --> EV1["event products → token → done"]
    SEARCH["POST /v1/search (Xem tất cả)"] --> PS
    EXT["POST /v1/extract/url"] --> AWE
  end
  subgraph OFF["Tầng offline — GitHub Actions cron 6h"]
    SYNC["sync_catalog (B4)"] --> SH["Shopify/Haravan (B5)"]
    SYNC --> AWE["AgenticWebExtractor (B5)<br/>Crawl4AI/BS4 → JSON-LD → Gemini"]
    SYNC --> TK["Tiki public API"]
    SYNC --> AP["Apify: Shopee/Lazada/TikTok"]
    SYNC --> AFF["Affiliate (B12, chờ key)"]
  end
  SH & AWE & TK & AP & AFF -->|upsert Product| DB
  ORCH -.-> LF["Langfuse + events (B13)"]
```

### 3.1 Pipeline một câu chat (tài liệu 01)

| Bước | Thành phần | Event SSE phát ra |
| --- | --- | --- |
| 1 | IntentParser | `status(parsing_intent)` → `intent` (ParsedIntent JSON) |
| 2 | Cổng hỏi lại: thiếu cả giới tính lẫn ngân sách | `clarify` (1 câu + `quick_replies`) → `done` |
| 3 | Tra cache (TTL 300 giây) | `status(searching_sources)` |
| 4 | Gọi các connector song song (chỉ khi cache miss) | — |
| 5 | Cổng liên quan → xếp hạng Bayesian + chip | — |
| 6 | So sánh giá | `products` (top 8 thẻ + so sánh giá) |
| 7 | LLM viết 1–2 câu tóm tắt, không chứa số | `token` (stream) |
| 8 | Kết thúc | `done` (`latency_ms`, `cost_vnd`, `trace_id`) |

### 3.2 Công thức xếp hạng (B8)

```
score = R · (w_p · S_price + w_r · S_rating + w_s · S_sold)
S_rating = (1/5) · (C·m + rating·n) / (C + n),   C = 20, m = 4.5
S_sold   = log(1 + sold) / log(1 + max_sold)
Không chip: (0.34, 0.33, 0.33); bật best_selling thì w_s trội nhất
R = 0 nếu sai danh mục, sai giới tính hoặc sai brand; chỉ giữ món có R ≥ 0.35
0 kết quả → bỏ màu → nâng trần giá +20% → trả relaxed_constraints[]
```

### 3.3 So sánh giá (B10)

- Có brand + cùng brand + Jaccard tên ≥ 0.55 trên 2 sàn khác nhau → gom thành `exact_product`.
- Không có brand → chỉ gắn nhãn `similar_style` ("Mẫu tương tự").
- B ghi rõ: khi C5 xong, chỉ cần **cộng thêm cosine của embedding ảnh** vào điều kiện gom. Đây là điểm ghép chính giữa B và C.

## 4. Điểm mạnh

1. **Đúng ưu tiên của đề:**
   - Tầng real-time không phụ thuộc browser hay CAPTCHA, nên KPI ≤ 3 giây khả thi.
   - Chi phí mỗi lượt khoảng 150–350đ, khớp phần kinh doanh (Overview §13.2).
2. **Chạy được khi chưa có key:**
   - IntentParser có chế độ local.
   - AgenticWebExtractor lấy được dữ liệu cơ bản từ JSON-LD/HTML mà không tốn token.
   - Server local tự seed 40 sản phẩm.

   Nhờ vậy A và C có thể dev ngay mà không chờ key.
3. **Chống bịa số và chống chèn prompt** được thiết kế ngay từ đầu:
   - Giá, sao, link nằm trong struct lấy thẳng từ DB.
   - Nội dung trang web được coi là dữ liệu.
4. **Connector chung một interface:** thêm sàn mới hay bật affiliate chỉ cần điền env.
5. **Tài liệu có link docs gốc** cho từng thư viện. C đã theo đúng phong cách này.

## 5. Rà soát: vấn đề và rủi ro cần xử lý

Mức: 🔴 chặn demo / bảo mật · 🟠 nên sửa trước cổng 30/11 · 🟡 cải tiến.

| # | Mức | Vấn đề | Đề xuất |
| --- | --- | --- | --- |
| 1 | 🔴 | **Repo đang nằm trong `Downloads` trên máy B.** Đề yêu cầu "tắt cả 3 laptop vẫn chạy" (G4), và A, C chưa thể tích hợp | Đẩy lên GitHub ngay; bật CI; deploy Railway từ `main` |
| 2 | 🔴 | **`POST /v1/extract/url` tải một URL bất kỳ** (Crawl4AI/httpx). Nếu endpoint này mở ra ngoài, kẻ xấu có thể bắt server gọi vào địa chỉ nội bộ hoặc metadata của cloud (SSRF), hoặc dùng server để crawl hộ | Bắt buộc `AGENT_API_KEY`. Chỉ cho `http(s)`, chặn IP private/loopback/link-local (kể cả sau khi phân giải DNS và redirect). Giới hạn kích thước, timeout và số lần gọi. Hoặc chỉ cho chạy trong job, không mở HTTP |
| 3 | 🔴 | **`GET /v1/metrics/unit-economics`** lộ số liệu chi phí | Bắt buộc key nội bộ; không cho BFF chuyển tiếp ra trình duyệt |
| 4 | 🟠 | Chế độ local dùng **SQLite**, cloud dùng **Postgres + pgvector**. Truy vấn vector, HNSW và full-text không chạy trên SQLite, nên test xanh trên máy chưa chắc chạy được trên cloud **[cần xem code]** | CI chạy thêm 1 bộ test với Postgres thật (`supabase start` hoặc service container `pgvector/pgvector`) |
| 5 | 🟠 | **`text-embedding-004`**: theo trí nhớ, Google đã thông báo ngừng model này và chuyển sang `gemini-embedding-001`. Chưa kiểm tra lại, cần xác minh với docs hiện hành | Kiểm tra trang Embeddings của Gemini API. Nếu đổi model thì số chiều vector có thể đổi theo, cần sửa cả migration lẫn job re-embed |
| 6 | 🟠 | Tên event SSE của B (`intent`, `token`, `products`, `clarify`, `status`, `done`) **khác** bản đề xuất trong `ARCHITECTURE.md` (`text`, `price_compare`…). Chưa thấy event `error` | **Lấy tên của B làm chuẩn** vì code đã có. Thêm `error {code, message, retryable}` và ghi tất cả vào `contracts/openapi.yaml`. A viết adapter theo danh sách đó |
| 7 | 🟠 | B11: B đã có `app/pipeline/outfit_tools.py` + `app/api/outfit.py`, C cũng có module outfit riêng. **Hai người sửa chung một phạm vi** | Chia: C sở hữu `app/outfit/` (logic phối, render, endpoint `/v1/outfit/*`). `outfit_tools.py` của B chỉ còn là lớp mỏng bọc tool cho LLM, gọi `ComposeService` của C. Bỏ `app/api/outfit.py` của B, hoặc cho nó gọi router của C. Xem tài liệu 04, mục 9 |
| 8 | 🟠 | Cổng hỏi lại chỉ kích hoạt khi thiếu **cả** giới tính lẫn ngân sách. Overview §3.1 yêu cầu hỏi khi thiếu thông tin làm đổi hẳn kết quả, ví dụ **nam/nữ hoặc size** | Hỏi khi thiếu giới tính với danh mục có phân giới (áo, quần, giày). Ngân sách thiếu thì cứ tìm và nói rõ giả định |
| 9 | 🟠 | Lấy dữ liệu Shopee/Lazada/TikTok qua Apify là **thu thập từ trang công khai**. Rủi ro điều khoản sàn, được xếp mức **Cao** trong Overview §12 | Chờ kết quả G2 (thể lệ). Giới hạn số lượng, ghi nguồn, không phân phối lại. Nói rõ trong pitch rằng bản thật dùng API affiliate |
| 10 | 🟡 | `m = 4.5` cố định cho cả kho. Overview định nghĩa m là **điểm trung bình của từng danh mục** | Tính m theo danh mục trong job sync, lưu vào bảng phụ hoặc cache |
| 11 | 🟡 | Có cả `railway.toml` lẫn `render.yaml` | Chốt 1 nền tảng (khuyến nghị Railway gói Hobby, luôn bật), xóa file còn lại để khỏi nhầm |
| 12 | 🟡 | Crawl4AI cần Playwright + Chromium (vài trăm MB) | Chỉ cài extra `crawler` trong GitHub Actions; image Railway không cài, để khởi động nhanh và tốn ít RAM |
| 13 | 🟡 | Cache tìm kiếm TTL 300 giây, nhưng thẻ hiển thị "cập nhật X phút trước" | Lấy `fetched_at` từ dữ liệu sản phẩm, không lấy thời điểm cache |

## 6. Hợp đồng giữa B và C (đã chốt trong module của C)

| Chiều | Thứ được trao | Dạng | Ở đâu trong code C |
| --- | --- | --- | --- |
| B → C | Ứng viên sản phẩm cho mỗi slot chưa khóa | `ProductSearch.search(CandidateQuery) -> list[CandidateProduct]` | `app/outfit/ports.py`, `adapters/product_search.py` (`BPipelineProductSearch`, 3 hàm TODO) |
| B → C | Danh mục chuẩn | 7 giá trị `tops, bottoms, outerwear, dresses, shoes, bags, accessories` | `schemas.Category`: đã dùng đúng tên của B |
| B → C | `attributes.color` và `attributes.style` trên `Product` | Khóa màu tiếng Anh (`black`, `olive`…) + 5 mức style | `colors.COLORS`, `rules.FORMALITY`. **B cần chuẩn hóa về đúng bộ khóa này khi sync** |
| C → B | Embedding ảnh sản phẩm | Cột `products.image_embedding vector(512)` + `image_embedding_model` | Migration `002_outfit.sql`, job `embed_images` |
| C → B | Hàm so ảnh | `cosine(a, b)` | `app/outfit/providers/embedding.py` |
| C → B | Luật phối đồ cho tool `compose_outfits` | `ComposeService.run(ComposeRequest)` | `app/outfit/compose.py` |
| Chung | Bucket Storage, Upstash | `outfit-public`, `user-uploads`; khóa có tiền tố `outfit:` | `002_outfit.sql`, `providers/jobstore.py` |

## 7. Câu hỏi cần B trả lời (checklist)

- [ ] Link repo GitHub, đã deploy Railway chưa, URL `/health`?
- [ ] `Product` / `ProductCard` trong `app/schemas/*.py` có các field nào? Cần để viết `BPipelineProductSearch._from_b_card`.
- [ ] `attributes` của sản phẩm sau khi sync có `color` và `style` chưa? Giá trị có chuẩn hóa không?
- [ ] Hàm nào trong `app/pipeline/` nhận một truy vấn có cấu trúc và trả danh sách đã xếp hạng (để C gọi mà không qua SSE)?
- [ ] Cột `image_embedding` đã có trong `001_init…sql` chưa, và bao nhiêu chiều?
- [ ] `outfit_tools.py` hiện làm gì? Đồng ý cách chia ở mục 5, dòng 7 không?
- [ ] Model id Gemini đang dùng (vision/LLM) để C dùng chung cấu hình?
