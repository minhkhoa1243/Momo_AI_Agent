# MOMO AI Agent

Trợ lý mua sắm thời trang dạng chat: tìm đồ bằng chữ hoặc ảnh, trả về sản phẩm kèm giá và link mua, phối đồ trong Style Studio, xem outfit ở dạng 3D và lưu lại thành tủ đồ.

## 1. Cách chạy

### Dùng trực tuyến (khuyến nghị)

**👉 [https://momo-web.onrender.com](https://momo-web.onrender.com)**

- Mở link là dùng được ngay, không cần cài đặt.
- **Đăng nhập** (Google hoặc email) để **lưu lịch sử trò chuyện** và dùng **nhiều hơn 10 lượt hỏi mỗi ngày** (khách chưa đăng nhập bị giới hạn 10 lượt).
- Máy chủ dùng gói miễn phí nên tự ngủ sau 15 phút không có người dùng. Lần mở đầu tiên có thể chờ khoảng 1 phút.

### Chạy từ mã nguồn

Cần Node.js ≥ 22 và [uv](https://docs.astral.sh/uv/).

```bash
./run-local.sh          # agent (:8000) + web (:3000) → mở http://localhost:3000
./run-local.sh --mock   # chỉ chạy web với agent giả, không cần Python
docker compose up --build
```

Không có API key thì hệ thống vẫn chạy: dùng dữ liệu mẫu và bộ phân tích câu hỏi dạng luật. Thêm key vào `services/agent/.env` (xem `.env.example`) để bật AI và tìm kiếm trực tuyến.

## 2. Công nghệ sử dụng

| Công nghệ | Dùng để |
|---|---|
| **Next.js 16 + React 19 + TypeScript** (`role-a-web/`) | Giao diện web và BFF (API trung gian giữa trình duyệt và agent) |
| **Tailwind CSS 4** | Giao diện, chế độ sáng/tối, màu nền tuỳ chỉnh |
| **Three.js** | Hiển thị outfit dạng 3D (file `.glb`) trong Style Studio |
| **Python 3.12 + FastAPI** (`services/agent/`) | Agent: hiểu câu hỏi, tìm kiếm, xếp hạng, so giá, phối đồ, tạo ảnh/3D |
| **Server-Sent Events (SSE)** | Trả lời chat dạng stream theo thời gian thực |
| **Supabase** (Postgres + pgvector, Auth, Storage) | Đăng nhập, lưu lịch sử chat và outfit, kho sản phẩm, tìm kiếm theo vector |
| **SQLite** | Kho sản phẩm khi chạy local không có Supabase |
| **Upstash Redis** | Giới hạn lượt hỏi của khách, cache kết quả tìm kiếm |
| **Langfuse** | Theo dõi chi phí và độ trễ của các lần gọi AI |
| **Docker, Render, GitHub Actions** | Đóng gói, triển khai, CI và job định kỳ (đồng bộ catalog, xử lý ảnh) |

## 3. Thư viện mã nguồn mở

**Web** (`role-a-web/package.json`)

| Thư viện | Dùng để |
|---|---|
| `next`, `react`, `react-dom` | Framework web |
| `tailwindcss`, `class-variance-authority`, `clsx`, `tailwind-merge` | Style và biến thể component |
| `next-intl` | Song ngữ Việt/Anh |
| `next-themes` | Chuyển chế độ sáng/tối |
| `@supabase/supabase-js`, `@supabase/ssr` | Đăng nhập và đọc/ghi dữ liệu Supabase |
| `@upstash/ratelimit`, `@upstash/redis` | Giới hạn lượt dùng |
| `zod` | Kiểm tra dữ liệu API |
| `three` | Dựng cảnh 3D |
| `lucide-react` | Bộ icon |
| `vitest`, `eslint`, `typescript` | Test, lint, kiểm tra kiểu |

**Agent** (`services/agent/pyproject.toml`)

| Thư viện | Dùng để |
|---|---|
| `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings` | API server, schema, cấu hình |
| `httpx` | Gọi API các sàn và dịch vụ AI |
| `beautifulsoup4`, `html2text` | Đọc trang sản phẩm, trích giá/ảnh/tên |
| `pillow` | Xử lý ảnh, ghép ảnh outfit |
| `google-genai` | Gọi Gemini |
| `supabase`, `upstash-redis`, `langfuse` | Kết nối dịch vụ cloud |
| `rembg`, `open_clip_torch`, `torch` | Job offline: tách nền ảnh sản phẩm, tạo embedding ảnh |
| `crawl4ai` | Job offline: thu thập catalog |
| `playwright` | Chế độ agent duyệt web cục bộ (tuỳ chọn) |
| `pytest`, `ruff` | Test và lint |

## 4. Tài sản có sẵn (Assets)

| Đường dẫn | Nội dung |
|---|---|
| `role-a-web/public/blender-icons/` | Icon và nền 3D kiểu "Liquid Glass" dựng bằng Blender (script: `tools/blender_boutique_backdrops.py`), có bản sáng/tối |
| `role-a-web/public/garment-backs/` | Ảnh mặt sau của trang phục và phụ kiện dùng trong Style Studio |
| `role-a-web/public/studio/mannequin.glb` | Mô hình hình nhân 3D |
| `services/agent/app/outfit/fixtures/` | Sản phẩm mẫu và kịch bản outfit demo (JSON) |
| `services/agent/app/jobs/seed_demo.py` | Dữ liệu sản phẩm demo nạp sẵn khi chạy local |
| `eval/` | 30 câu hỏi kiểm thử (Việt/Anh) và ảnh outfit mẫu để đánh giá |
| `contracts/` | Hợp đồng API (`openapi.yaml`) và dữ liệu mock cho web |

## 5. Công cụ AI đã dùng

**Tích hợp trong sản phẩm** (bật/tắt bằng biến môi trường)

| Công cụ | Dùng để |
|---|---|
| **Google Gemini** (`gemini-3.5-flash-lite`) | Hiểu câu hỏi, nhận diện đồ trong ảnh, viết câu trả lời tóm tắt |
| **Gemini + Google Search Grounding** | Tìm sản phẩm trực tuyến trên các website thời trang |
| **Gemini Embedding** (`gemini-embedding-001`) | Tìm kiếm theo ngữ nghĩa (vector) |
| **Gemini Image (Nano Banana)** | Tạo ảnh outfit trong Style Studio |
| **Meshy** (image-to-3D) | Chuyển ảnh outfit thành mô hình 3D |
| **OpenCLIP**, **rembg** | Embedding ảnh để tìm món tương tự; tách nền ảnh sản phẩm |
| **Serper** (Google Shopping API) | Nguồn kết quả mua sắm bổ sung |
| OpenAI (`gpt-4o-mini`), Ollama (`gemma3:4b`), FASHN | Nhà cung cấp thay thế, tuỳ chọn |

**Hỗ trợ phát triển:** Claude Code (viết code, rà soát, tài liệu), graphify (sơ đồ tri thức của codebase, thư mục `graphify-out/`).

---

Tài liệu chi tiết cho đội phát triển: [ARCHITECTURE.md](ARCHITECTURE.md), [docs-word/](docs-word/), [services/agent/README.md](services/agent/README.md), [role-a-web/README.md](role-a-web/README.md). Quy tắc cho AI agent: [AGENTS.md](AGENTS.md), tiến độ: [PROGRESS.md](PROGRESS.md).
