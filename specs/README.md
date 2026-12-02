# specs/ — Đặc tả triển khai cho AI coding agent

Thư mục này chứa các spec để một AI coding agent (Claude Code, Codex, Cursor…) đọc và **triển khai đúng thứ tự, không đoán**.
Mỗi spec là một tính năng độc lập.

| File | Tính năng | Trạng thái |
|---|---|---|
| [01-search-scope.md](01-search-scope.md) | Agent search đúng phạm vi: chặn query ngoài thời trang, trích đủ ràng buộc, giữ scope qua nhiều lượt chat | Chưa làm |
| [02-price-watch.md](02-price-watch.md) | Theo dõi giá món trong outfit đã lưu, báo khi giảm giá / có hàng lại | Chưa làm |

---

## Cách AI agent dùng các spec này

1. Đọc **hết file này** trước, rồi đọc **một** spec cần làm. Không làm hai spec trong cùng một nhánh.
2. Làm các task **đúng thứ tự** đánh số (S1, S2… hoặc P1, P2…). Mỗi task đều có:
   - **Đọc trước**: các file phải mở ra đọc trước khi sửa. Không sửa file chưa đọc.
   - **Làm**: thay đổi cần thực hiện.
   - **Không được**: những lỗi đã biết trước, tuyệt đối tránh.
   - **Xong khi**: tiêu chí nghiệm thu. Phải chạy test và **pass** rồi mới sang task kế tiếp.
3. Nếu code thực tế khác với mô tả trong spec (tên hàm đổi, file đã dời…) thì **dừng lại, ghi chú sự khác biệt, chọn cách gần với ý đồ của spec nhất**. Không được bịa API hay field không tồn tại.
4. Mục **"Câu hỏi còn mở"** trong mỗi spec là quyết định của người dùng. Dùng giá trị mặc định đã ghi, đánh dấu `TODO(confirm)` trong code. Không tự mở rộng phạm vi.
5. Khi xong một spec: cập nhật cột "Trạng thái" ở bảng trên.
6. Sau **mỗi task**: ghi một entry vào [PROGRESS.md](../PROGRESS.md) theo mẫu trong [AGENTS.md](../AGENTS.md).

---

## Bản đồ repo (chỉ phần liên quan)

```
services/agent/                 FastAPI agent (Python ≥3.12, uv). Vai trò B + C.
  app/schemas/intent.py         ParsedIntent: "scope" của một lần search
  app/pipeline/intent_parser.py Parser: LLM structured output + parser luật (parse_deterministic)
  app/pipeline/orchestrator.py  Luồng 8 bước: parse → clarify → search → rank → relax → so giá → tóm tắt → telemetry
  app/pipeline/parallel_search.py  Gọi song song các connector, cache theo intent
  app/pipeline/ranking.py       compute_relevance (cổng cứng) + RankingEngine
  app/connectors/normalizers.py classify_fashion_title, infer_gender, NON_FASHION_TITLE…
  app/connectors/*.py           tiki, serper_shopping, shopify_haravan, woocommerce, yody, agentic_extractor
  app/providers/database.py     CatalogRepository: SQLite (local) / Supabase (cloud)
  app/jobs/*.py                 Job chạy bằng `python -m app.jobs.<name>` (GitHub Actions cron)
  tests/                        pytest
role-a-web/                     Next.js web + BFF (vai trò A). ĐỌC role-a-web/AGENTS.md TRƯỚC KHI VIẾT CODE NEXT.JS
  src/lib/agent/                Client gọi agent (http.ts) + mock (mock/*)
  src/hooks/use-agent-chat.ts   Đọc stream SSE từ agent
  src/lib/store/                Store interface (types.ts) + memory.ts + supabase.ts
  src/app/api/                  Route BFF
supabase/migrations/            SQL đánh số 001, 002…. Chạy theo thứ tự.
contracts/openapi.yaml          Hợp đồng API giữa web và agent (gồm danh sách event SSE)
.github/workflows/              CI + cron (sync-catalog.yml, sync-supabase-catalog.yml, outfit-jobs.yml)
```

## Lệnh kiểm tra (chạy sau MỖI task)

```bash
# Agent (Python)
cd services/agent
uv run pytest -q                 # hoặc: PYTHONPATH=. .venv/bin/python -m pytest -q
uv run ruff check . && uv run ruff format --check .

# Web (chỉ khi task có sửa role-a-web)
cd role-a-web
npm run test && npm run typecheck && npm run lint
```

Test cũ đang pass thì phải tiếp tục pass. Nếu một test cũ fail vì **hành vi được spec yêu cầu đổi**, sửa test đó và ghi lý do trong commit message. Không được xoá test để cho "xanh".

## Luật bất biến của dự án (áp dụng cho mọi spec)

1. **Không bao giờ bịa giá, link, tồn kho, size.** Mọi con số hiển thị cho người dùng phải đến từ dữ liệu connector/DB đã xác minh. Không chắc thì không nói.
2. **Không nới guardrail SSRF/CAPTCHA** trong `agentic_extractor.py`, `browser_agent/`, `harness/`. Gặp CAPTCHA/anti-bot thì dừng, đánh dấu nguồn lỗi, không vượt.
3. **Migration SQL**: chỉ tạo file mới (số kế tiếp sau file lớn nhất hiện có; kiểm tra `ls supabase/migrations` vì người khác có thể vừa thêm), **không sửa file cũ**. Mọi lệnh phải idempotent (`if not exists`, `drop policy if exists` rồi `create policy`…). Bảng có dữ liệu người dùng phải `enable row level security` + policy "chỉ chủ sở hữu".
4. **Tiếng Việt không dấu dễ va chạm.** `normalize_vi()` bỏ dấu nên các cặp sau trùng nhau: `váy/vậy`, `đỏ/đồ/do`, `đen/đến`, `đầm/đám`, `kem (màu)/kem (mỹ phẩm)`, `bà/ba`, `nữ/nư`. Khi thêm từ khoá, ưu tiên cụm nhiều từ, hoặc so khớp trên chuỗi **có dấu** (`message.lower()`) khi từ đơn bị nhập nhằng. Mỗi từ khoá mới phải có test cho trường hợp va chạm.
5. **Không commit `.env`**, key, token. Biến cấu hình mới phải được thêm vào `services/agent/.env.example` (và `config.py`) với giá trị mặc định an toàn.
6. Code chạy được ở **chế độ local không key** (SQLite, `LocalHeuristicProvider`). Tính năng mới không được bắt buộc phải có LLM hay Supabase mới chạy được test.
7. Mọi field mới thêm vào `ParsedIntent` mà **ảnh hưởng tới truy vấn connector** phải được thêm vào `ParallelSearchEngine._cache_key`, nếu không cache sẽ trả kết quả của scope khác.
8. Event SSE mới hay field response mới phải được cập nhật **đồng thời** ở: `contracts/openapi.yaml`, client web (`role-a-web/src/lib/agent/`), và mock client (`role-a-web/src/lib/agent/mock/`).
