# PROGRESS — Nhật ký tiến trình chung

> File này là **nguồn sự thật duy nhất** về việc ai đang làm gì và đã làm tới đâu.
> Mọi người và mọi AI agent: **đọc trước khi bắt đầu, cập nhật trước khi kết thúc phiên.**
> Quy tắc ghi: xem [AGENTS.md](AGENTS.md#quy-tắc-cập-nhật-progressmd).

## Đang làm

<!-- Mỗi việc đang dở một dòng. Nhận việc: thêm dòng. Xong: xoá dòng và ghi vào Nhật ký. -->

| Việc (spec/task) | Người / agent | Nhánh | Bắt đầu | Ghi chú |
|---|---|---|---|---|
| Studio 3D local | Codex | main | 2026-12-02 | Đã thử local. Chờ key Google có quyền tạo ảnh và `MESHY_API_KEY` |
| Nâng cấp tìm sản phẩm bằng ảnh | Codex | local | 2026-12-03 | Hoàn tất code và kiểm thử tự động. Chờ Gemini xác thực để kiểm tra nhận diện ảnh thật. |
| Styling Assistant theo phong cách tự do | Codex | local | 2026-12-03 | Code và kiểm thử với dữ liệu kiểm soát đã đạt. Preview nguồn thật thiếu áo/quần đủ điều kiện. |

## Việc tiếp theo

<!-- Hàng đợi việc chưa ai nhận, theo thứ tự ưu tiên. -->

1. Spec 01, task S1: chặn query ngoài thời trang. Xem [specs/01-search-scope.md](specs/01-search-scope.md).
2. Spec 01, task S4: giữ scope qua nhiều lượt chat.
3. Spec 02, task P1 dùng số migration tiếp theo sau `006_personalize_and_cart.sql`. Xem [specs/02-price-watch.md](specs/02-price-watch.md).

## Vấn đề đã biết / blocker

- Studio local ngày 2026-12-02 nhận HTTP 401 với khóa Gemini, HTTP 403 trên Vertex và HTTP 402 qua AI Studio khi dùng khóa ở ô Vertex. Chưa cấu hình `MESHY_API_KEY` để dựng GLB thật.
- 2026-12-02: Gemini Google Search Grounding trả HTTP 429 trên local. `serper_shopping` đã bật trên local với hai key. Đã xác nhận Shopee/Lazada có dữ liệu, nhưng một số lượt vẫn nhận ít ứng viên khi nguồn phản hồi chậm.
- Bản cloud cần áp dụng `006_personalize_and_cart.sql` để lưu hồ sơ mới và giỏ đồ tài khoản qua Supabase.
- 2026-12-01: key OpenAI trong `services/agent/.env` local trả `401 Unauthorized`. Bước parse đang tự rơi về parser luật (`LocalHeuristicProvider`).
- 2026-12-03: đã gỡ `MannequinStage.tsx` và gói `three`, lỗi typecheck do thiếu `three` không còn. Nếu `next dev` báo thiếu `@tailwindcss/postcss`, xoá cache `role-a-web/.next/dev` rồi chạy lại.
- 2026-12-03: chạy `services/agent` trong shell local, settings không có key Serper nào (`serper_api_key*` rỗng) dù `.env` có dòng SERPER. `serper_shopping` và `tiki_live` trả 0 kết quả, nên Styling Assistant chỉ còn catalog placeholder (bị chặn đúng thiết kế) và trả 0 outfit. Cần kiểm tra lại `.env` trước khi thử E2E.
- 2026-12-03: `uv run pytest` của agent có 26 fail và 2 error trên máy local (thiếu module `supabase`, cấu hình khóa Gemini). Bản HEAD sạch cũng fail tương tự (28 fail), không do thay đổi UI.

## Nhật ký

<!-- MỚI NHẤT Ở TRÊN CÙNG. Dùng đúng mẫu ở AGENTS.md. Không sửa entry của người khác. -->

### 2026-12-03 · Khôi + Claude Code · Sửa chất lượng chat (từ khoá, id, hỏi tiếp theo số thứ tự, thẻ lạc đề)
- **Đã làm:** (1) Stopword tiếng Anh không còn nuốt chữ có dấu ("ồn"→"on"). (2) Serper: đọc rating "4,7"/"1,2K" — Serper vốn không có rating/đã bán cho phần lớn Shopee/Lazada. (3) Prompt cấm lộ id + lọc `lazada:serper-…` khỏi câu trả lời. (4) Web gắn `[Sản phẩm đã hiện: #1 …]` vào lịch sử, agent giữ đoạn này khi cắt lịch sử. (5) Lượt cuối hết giờ dùng `mode=NONE` (Gemini vẫn gọi tool khi chỉ bỏ tools). (6) Thẻ do model `present_products` lên đầu; `cover_product_sources` không đẩy sàn mới khi độ liên quan < 60% top.
- **File:** `services/agent/app/pipeline/{agent_runtime,intent_parser,ranking}.py`, `services/agent/app/connectors/serper_shopping.py`, `role-a-web/src/lib/{history,chat-pipeline}.ts`, `role-a-web/src/hooks/use-agent-chat.ts`, test mới `tests/test_chat_followup_fixes.py`
- **Test:** agent `pytest -q`: 9 failed (đều có từ trước), 344 passed; web `vitest`: 120 passed, `tsc`/`eslint` sạch. Chạy agent local + 5 lượt chat: lượt hỏi ANC/pin, so sánh #1–#3, bảo hành đều trả lời đúng, 2–16s, không lộ id.
- **Còn dở / tiếp theo:** Chưa commit/deploy. Thẻ phụ vẫn có thể lẫn món lạc đề trùng 1 từ ("găng tay chống nắng" cho "tai nghe chống ồn").

### 2026-12-03 · Khôi + Claude Code · Test chat production + sửa hết giờ agent
- **Đã làm:** Test 5 lượt chat guest trên momo-web (tai nghe chống ồn → hỏi ANC/pin → so sánh → bảo hành → keo 502). LLM chạy lại. Lượt hỏi chi tiết/so sánh mất ~24.6s > `agent_timeout` 22s → vòng native FC `break` trước bước trả lời → bot chỉ nói "Mình đã tìm được N lựa chọn" kèm sản phẩm lạc đề (đồ bơi, giày, vớ). Sửa: hết giờ thì cho model 1 lượt cuối không tool để trả lời.
- **File:** `services/agent/app/pipeline/agent_runtime.py`, `services/agent/tests/test_agent_runtime.py`
- **Test:** `pytest -q`: 9 failed (đều có từ trước), 338 passed; test mới fail khi bỏ bản sửa.
- **Còn dở / tiếp theo:** Chưa deploy, chưa test lại trên production. Còn: kết quả lượt 1 kém liên quan (keyword bị cắt mất "ồn"), card serper thiếu rating/sold, câu trả lời lộ id nội bộ `lazada:serper-…`.

### 2026-12-03 · Khôi + Claude Code · Gemini key / LLM down
- **Đã làm:** Chẩn đoán LLM rơi về `deterministic_fallback`: cả 2 key Gemini (key cũ + key mới) cùng project MOMO AI AGENT đều trả 402 "prepayment credits are depleted" (AI Studio) và 403 trên Vertex; OpenRouter free tier đã dùng hết 50/50 request/ngày. Sửa `classify_error` để 402 được xếp `billing_or_gone` (600s) thay vì `rate_limit` (90s). Thêm key mới vào `.env` local.
- **File:** `services/agent/app/providers/api_keys.py`
- **Test:** `uv run pytest -q`: 9 failed, 337 passed — 9 fail này giống hệt khi chưa sửa (đã kiểm bằng git stash).
- **Còn dở / tiếp theo:** Đã cấp role Agent Platform User cho service account của key → key mới gọi Vertex OK (`gemini-3.5-flash-lite`, `gemini-embedding-001`), dùng $300 GCP credits. Cần cập nhật `GEMINI_API_KEYS` trên Render + redeploy.
- **Ghi chú:** `GEMINI_FALLBACK_MODELS` (`gemini-2.5-*`) trả 404 trên Vertex region asia-southeast1 → fallback model hiện không dùng được.

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Merge `origin/main` vào `main` local
- **Đã làm:** Giải quyết xung đột merge 4 commit của `origin/main` (f409552…7f432aa) bằng cách nhận phía incoming cho mọi đoạn xung đột, giữ phần git tự ghép. PROGRESS.md giữ entry của cả hai phía.
- **File:** `app/outfit/{adapters/product_search,compose,styling_scope}.py`, `app/pipeline/{agent_runtime,intent_parser}.py`, `tests/test_api_key_rotation_and_reviews.py` (agent).
- **Test:** `ruff check` đạt; `ruff format --check`: 11 file code incoming chưa format (CI sẽ lại fail bước này). `uv run pytest -q`: 315 passed, 28 failed, 2 errors, lỗi còn lại do local thiếu `google`/`supabase` và cấu hình Gemini. `test_styling_assistant.py`: 33 passed.
- **Còn dở / tiếp theo:** commit merge, chạy `uv run ruff format app tests`, push và xem CI.

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Agent CI: sửa bước `ruff format --check`
- **Đã làm:** CI dừng ở `uv run ruff format --check app tests` (30 file chưa format). Đã chạy `uv run ruff format app tests` (ruff 0.17.6). Chỉ đổi cách xuống dòng, không đổi logic.
- **File:** 30 file trong `services/agent/app` và `services/agent/tests` (vd. `app/pipeline/orchestrator.py`, `app/outfit/*.py`).
- **Test:** `ruff format --check`: 146 files already formatted; `ruff check`: All checks passed; `uv run pytest -q`: 283 passed, 26 failed, 2 errors, giống trước khi format (local thiếu `google`/`supabase`, lỗi cấu hình Gemini/Google Search).
- **Còn dở / tiếp theo:** commit + push rồi xem bước `pytest -v` trên CI. Bước này chưa từng chạy trên CI vì bị chặn ở bước format, nên chưa biết có pass không.

### 2026-12-03 · Codex · Ghép tìm bằng ảnh và Styling Assistant lên main
- **Đã làm:** Giải quyết xung đột trên nền `7f432aa`. Dùng chung `style_blueprints.py` của main, giữ nhãn phong cách và nút lưu outfit. Ghép lại tìm bằng ảnh, truy vấn đa nguồn khi thiếu vị trí và giới hạn tổng tiền theo ngân sách.
- **Test:** 331 pytest, 118 Vitest, Next.js production build (gồm TypeScript), Ruff cho các file đã kiểm tra và `git diff --check` đều đạt.
- **Còn dở / tiếp theo:** Các lượt kiểm chứng với Vision và nguồn hàng thật được ghi ở hai mục bên dưới.

### 2026-12-03 · Codex · Phối đồ từ từ khóa tự do trong Styling Assistant
- **Đã làm:** Tạo bộ truy vấn tiếng Việt theo phong cách và theo từng món, có planner JSON và dự phòng theo ngữ cảnh. Giữ món unisex, chặn sai đối tượng, đồ bảo hộ và áo mưa. Tìm tuần tự theo từng vị trí, chạy đa nguồn khi thiếu món và loại toàn bộ bộ vượt tổng ngân sách.
- **File:** `app/outfit/styling_blueprints.py`, `styling_scope.py`, `compose.py`, `schemas.py`, `adapters/product_search.py` trong agent. Web cập nhật `style-studio-view.tsx`, `layers.ts`, contract và bản dịch. Hai bộ kiểm thử ở `tests/outfit/test_styling_assistant.py` và `role-a-web/tests/studio.test.ts`.
- **Test:** 312 pytest, gồm 14 kiểm thử Styling Assistant. 113 Vitest, Ruff và Next.js production build đạt. Năm kịch bản HTTP với dữ liệu kiểm soát trả đủ ba món. Trình duyệt xác nhận Streetwear cập nhật ảnh và Shopping list đủ ba món, tổng 970.000 ₫.
- **Còn dở / tiếp theo:** Preview thật 3016 trả HTTP 200 cho Streetwear. Lượt đa sàn thu về 63 ứng viên giày, còn 53 sau lọc và không có áo/quần hợp lệ. Danh mục SQLite local chủ yếu dùng ảnh placeholder. Một số nguồn live timeout.

### 2026-12-03 · Codex · Tìm sản phẩm theo ảnh và thuộc tính trang phục
- **Đã làm:** Nhận JPEG, PNG và WebP, chuẩn hóa đầu vào Vision và kiểm tra JSON theo schema. Tách loại, cổ, tay, độ dài, họa tiết, màu và phom. Lọc sai loại trước khi xếp hạng, ưu tiên thương hiệu thấy rõ và mở rộng truy vấn tiếng Việt khi ít ứng viên phù hợp.
- **File:** `services/agent/app/pipeline/image_search.py`, `services/agent/app/pipeline/orchestrator.py`, `services/agent/app/providers/llm.py`, `services/agent/tests/test_chat_image_search.py`, `role-a-web/src/app/api/chat/route.ts`, `role-a-web/src/lib/contracts/chat-image.ts`, `role-a-web/src/lib/agent/http.ts`, `contracts/openapi.yaml`.
- **Test:** pytest 306 ca, gồm 22 ca tìm bằng ảnh. Vitest 112 ca, typecheck, Next.js production build và Ruff đều đạt. Preview local 3015 nhận ảnh và trả 8 sản phẩm local brand khi bổ sung mô tả “giày sneaker trắng”.
- **Còn dở / tiếp theo:** Lượt thử bằng ảnh đôi giày chưa xác minh được bước nhận diện thật. Gemini trả 401 và OpenRouter hết thời gian chờ trong lượt thử. Với mô tả chung, UI yêu cầu thêm loại và màu thay vì trả kết quả suy đoán.
### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Style Studio: nút "Lưu outfit" ở thanh dưới
- **Đã làm:** Thêm nút "Lưu outfit" vào thanh dưới Studio (giữa nút xoay và "Styling assistant"), gọi lại `save()` có sẵn: đăng nhập → `POST /api/outfits`, khách → `guestOutfits` (localStorage); set hiện ở Cart → Saved outfit sets. Lưu xong nút thành "Đã lưu ✓", là link tới `/saved#saved-sets-heading`; đổi món bất kỳ thì nút trở lại "Lưu outfit" (qua `changed()` sẵn có). Thêm chuỗi `styleStudio.viewSavedSets`.
- **File:** `role-a-web/src/components/style-studio/outfit-ui/{StudioDock,OutfitStage}.tsx`, `role-a-web/src/components/style-studio/outfit-ui/types.ts`, `role-a-web/src/components/style-studio/style-studio-view.tsx`, `role-a-web/src/messages/{vi,en}.json`.
- **Test:** `tsc --noEmit` sạch; ESLint file sửa 0 lỗi; Vitest 117 passed. Thử trên `next dev` cổng 3100 ở chế độ khách: bấm "Save outfit" → localStorage có 1 set (3 món, 4.730.000đ), số Cart 1 → 2, nút thành "Saved ✓"; bấm nó → mở `/saved`, mục Saved outfit sets hiện "Weekend in the city". Đã xoá set thử sau đó.
- **Còn dở / tiếp theo:** Chưa commit. Chưa thử lưu khi đã đăng nhập (đường `/api/outfits` dùng chung với nút lưu của trợ lý phối đồ, không đổi).

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Style Studio: kéo xoay trên toàn bộ bộ đồ
- **Đã làm:** Vùng kéo xoay giờ là khung bao toàn bộ món đồ (`.garment-snap-tile`, rail phụ kiện) + hình elip vòng sàn, nới 40 px mỗi phía (thay vùng quanh vòng ở entry trước). Trên món đồ/nút: nhấn-thả tại chỗ vẫn là bấm; kéo ngang quá 8 px mới xoay và cú click sau đó bị nuốt; kéo dọc để trang cuộn. Ô nhập, ô tìm, danh sách gợi ý, nút xáo đồ không bao giờ xoay. Ảnh món đồ tắt kéo-thả ảnh của trình duyệt.
- **File:** `role-a-web/src/components/style-studio/outfit-ui/PodiumTurnRing.tsx`, `role-a-web/src/components/style-studio/style-studio.css`.
- **Test:** `tsc --noEmit` sạch; ESLint 0 lỗi; Vitest 117 passed. Thử trên `next dev` cổng 3100: kéo ngang trên áo → xoay, không mở ô tìm; bấm áo → mở ô tìm; kéo dọc trên quần → không xoay; kéo ở lề trên áo và lề trái áo → xoay; kéo ở chỗ xa bộ đồ → không xoay; kéo trong ô nhập/dòng gợi ý → không xoay, ô tìm vẫn mở.
- **Còn dở / tiếp theo:** Chưa commit. Chưa thử trên màn hình cảm ứng thật (chỉ thử chuột).

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Style Studio: vùng kéo xoay bộ đồ rộng hơn
- **Đã làm:** Bỏ dải kéo mỏng (~16 px) trên nửa trước của vòng sàn. Kéo giờ bắt ở `.look-stage` trong vùng rộng quanh vòng (khung vòng + 48 px hai bên, 36 px trên, 16 px dưới), chỉ khi điểm nhấn không nằm trên phần tử tương tác (nút, link, ô nhập, `.garment-center`, ô tìm, đường chèn món, rail phụ kiện, nút xáo đồ). Rê chuột vào vùng: con trỏ bàn tay và vòng đậm lên.
- **File:** `role-a-web/src/components/style-studio/outfit-ui/PodiumTurnRing.tsx`, `role-a-web/src/components/style-studio/style-studio.css`.
- **Test:** `tsc --noEmit` sạch; ESLint file sửa 0 lỗi; Vitest 117 passed. Thử trên `next dev` cổng 3100: kéo ở khoảng trống trái đôi giày → xoay tới 50°; bấm giày → mở ô tìm, không xoay; bấm mũi tên đổi giày và chọn gợi ý trong ô tìm (cả hai nằm trong vùng kéo) → đổi giày, không xoay.
- **Còn dở / tiếp theo:** Chưa commit. Thấy sẵn (không do thay đổi này): mũi tên trái của giày bị nút `garment-toggle` che gần hết, chỉ bấm được ở mép.

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Styling Assistant: style tự do không còn ra 0 món
- **Đã làm:** Nguyên nhân "streetwear" rơi về 0: bộ lọc giới tính trong `StylingScope.accepts` bắt nhầm "nam **nữ**" (unisex) và "xanh **đậm**", query gộp kiểu "quần cargo quần jeans baggy" làm ranking chặn "Quần túi hộp", "Nike Dunk", còn regex style quá hẹp. Thêm `style_blueprints.py` (preset streetwear, old money, minimalist, y2k, vintage, korean, smart casual, denim, all black, đi cà phê; prompt lạ đi LLM planner, lỗi thì heuristic thời tiết/biển). Mỗi slot fallback 3 tầng riêng. Giới tính chuyển sang blocklist và giữ đồ unisex. Style chấm điểm mềm. Hoodie/bomber (outerwear) được nhận vào slot áo. Response có `assistant_style_label` làm tiêu đề Studio.
- **File:** `services/agent/app/outfit/{style_blueprints,styling_scope,compose,schemas}.py`, `services/agent/app/outfit/adapters/product_search.py`, `services/agent/tests/outfit/test_styling_assistant.py`, `contracts/openapi.yaml`, `role-a-web/src/{components/style-studio/style-studio-view.tsx,lib/style-studio/layers.ts,lib/contracts/outfit.ts,messages/*.json}`, `role-a-web/tests/studio.test.ts`.
- **Test:** `pytest tests/outfit/test_styling_assistant.py`: 31 đạt (8 cũ + 23 mới). Toàn bộ pytest: 283 đạt, 26 fail, 2 error, cùng lỗi môi trường như blocker cũ (thiếu `google`, `supabase`). Ruff check đạt. `tsc --noEmit` sạch. Vitest 117 đạt. ESLint sạch trên file đã sửa.
- **Còn dở / tiếp theo:** Chưa chạy E2E với chợ thật: trong shell này settings không nạp được key Serper, catalog SQLite local toàn hàng placeholder. Cần thử 5 case trên app có key: Men streetwear, Men old money, Women y2k/minimalist, Men "đi Đà Lạt", Men Sport dưới 1 triệu. Chưa commit.
- **Ghi chú:** Không thêm "áo khoác bomber" vào query slot áo vì bộ phân loại xếp nó vào outerwear. Nay outerwear dạng hoodie/bomber/len được nhận vào slot áo. Sport, công sở, hẹn hò, tiệc và old money vẫn giữ điều kiện cứng về loại đồ. Ngân sách vẫn tính trên tổng outfit.

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Style Studio: phóng to món đang chọn, khôi phục xoay bộ đồ
- **Đã làm:** Món đang mở không còn viền khung (bỏ `box-shadow` của `.garment-toggle`), thay bằng phóng to món đồ 1.15 lần. Khôi phục xoay bộ đồ ±50° (ảnh 2D chỉ có mặt trước): vòng sàn quanh chân bộ đồ (`PodiumTurnRing` lấy lại từ HEAD; chỉ nửa trước của vòng nhận kéo nên không chặn bấm món đồ, thả ra tự quay về) và 3 nút icon ở thanh dưới (xoay trái, đặt lại, xoay phải), bỏ nhãn "360° OUTFIT". Thêm chuỗi `cart.turnRing` và `styleStudio.openSearch` (chuỗi sau vốn thiếu, gây lỗi IntlError trên console).
- **File:** `role-a-web/src/components/style-studio/outfit-ui/{OutfitStage,StudioDock,PodiumTurnRing}.tsx`, `role-a-web/src/components/style-studio/{style-studio,studio-workspace}.css`, `role-a-web/src/messages/{vi,en}.json`.
- **Test:** `tsc --noEmit` sạch; ESLint 3 file sửa 0 lỗi 0 cảnh báo; Vitest 116 passed. Thử trên `next dev` cổng 3100: bấm quần → phóng to 1.15, không viền, ô tìm mở; nút xoay phải 2 lần → 50° rồi nút bị khoá; kéo vòng → xoay, thả ra tự quay về (khung xem trước chạy rAF chậm nên chỉ thấy 49° → 31° rồi dừng đo).
- **Còn dở / tiếp theo:** Chưa commit. Khi kéo quá ±50° bộ đồ đứng yên ở 50° một lúc rồi mới quay về.

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Theme màu logo cho web + hướng dẫn sử dụng
- **Đã làm:** Đổi màu xanh dương cũ của web sang màu logo: `--primary` rêu `#2f5245` (tối `#a8d0bf`), `--accent` nhạt theo rêu, số đếm dùng san hô `--brand-accent`. Theme chat "Mặc định" sang rêu, theme `momo` hiện tên ViseShoper với gradient rêu → san hô, màu tuỳ chỉnh mặc định sang rêu. Theme "Đại dương" giữ nguyên. Hướng dẫn sử dụng: logo móc treo đan, chữ "viseshoper" Space Grotesk (nhúng base64), bảng màu rêu/san hô/kem, in lại PDF bằng Chromium headless.
- **File:** `role-a-web/src/app/globals.css`, `role-a-web/src/lib/theme.ts`, `role-a-web/src/components/chat/theme-picker.tsx`, `document/03-Hướng dẫn sử dụng ViseShoper.{html,pdf}`.
- **Test:** `tsc --noEmit` sạch; ESLint file sửa 0 lỗi; Vitest 116 passed (gồm kiểm tương phản PRESETS). Xem trên `next dev` cổng 3100: nút gửi, bong bóng chat, tab đang chọn sang rêu, số đếm Cart san hô ở nền sáng và đào ở nền tối. PDF mở lại kiểm: 1 trang A4, logo và font đúng.
- **Còn dở / tiếp theo:** Chưa commit. Màu nền/chữ xám ánh xanh (`--background`, `--foreground`…) giữ nguyên theo yêu cầu "chỉ đổi phần xanh dương".

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Logo web theo bản thiết kế "Móc treo đan"
- **Đã làm:** Thay logo túi chữ V bằng logo đã thiết kế (móc treo đan, chữ v và s ẩn trong nét) ở thanh trên cùng, avatar trợ lý chat và Studio. Chữ logo đổi sang "viseshoper" font Space Grotesk SemiBold (next/font, có subset tiếng Việt), "vise" rêu + "shoper" san hô; nền tối đổi kem + đào qua `--brand-ink` / `--brand-accent`. `icon.svg` đổi sang app icon nền rêu.
- **File:** `role-a-web/src/components/shell/brand-mark.tsx`, `role-a-web/src/app/{layout.tsx,globals.css,icon.svg}`.
- **Test:** `tsc --noEmit` sạch; ESLint 2 file sửa 0 lỗi; Vitest 116 passed. Xem trên `next dev` cổng 3100: font Space Grotesk đã tải, màu đúng ở sáng/tối, bản 375 px không vỡ.
- **Còn dở / tiếp theo:** Chưa commit. Server ở cổng 3000 là bản build standalone cũ, cần build lại mới thấy logo mới.

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Sửa UI/UX: ViseShoper, Studio gọn, Cart
- **Đã làm:** Đổi brand hiển thị thành ViseShoper, có logo và favicon mới, đổi cả lời chào và prompt của agent. Nút sáng/tối hiện trên mọi màn hình. ChatApp sống ở layout (`ChatHost`) nên chuyển tab không mất hội thoại. Studio bỏ Mannequin, 360°/3D và ảnh tham chiếu. Bấm vào món để bật/tắt ô tìm, không mở bằng hover nữa. Mỗi món có nút giỏ hàng dạng icon. Trợ lý phối đồ thành cửa sổ nổi kéo thả, avatar nằm cạnh phần trả lời. Tab Saved đổi thành Cart, bấm được cả thẻ sản phẩm.
- **File:** `role-a-web/src/{app,components,lib,messages}/`, `role-a-web/tests/studio-cart.test.ts`, `services/agent/app/{pipeline/intent_parser.py,pipeline/agent_runtime.py,harness/store.py}`, `README.md`, `docs-word/08 - Script slide chung kết.md`, `document/03-Hướng dẫn sử dụng ViseShoper.{html,pdf}`.
- **Test:** `tsc --noEmit` sạch. ESLint báo 0 lỗi và 2 cảnh báo `<img>` có từ trước. Vitest 116 đạt. `next build --webpack` đạt. Playwright với agent mock trên build kiểm được: theme ở 375 px, hover không mở, click bật/tắt ô tìm, kéo cửa sổ bị kẹp trong viewport, quay lại Chat còn đúng `/c/<id>`, bấm vùng trống thẻ Cart mở link còn nút xoá thì không. Ruff đạt. Pytest có lỗi môi trường, xem blocker.
- **Còn dở / tiếp theo:** Chưa commit. Backend vẫn còn endpoint tạo ảnh/3D (`studio_generation.py`), UI không gọi nữa. Việc "Studio 3D local" của Codex coi như không còn UI dùng.
- **Ghi chú:** Giữ URL `/saved` và khoá localStorage `momo*` để không mất dữ liệu. README, slide và hướng dẫn viết bằng tiếng Anh. Slide chỉ có nội dung trên slide, không có lời thoại. Bản hướng dẫn MOMO cũ đã gỡ.

### 2026-12-03 · Codex · Sửa vòng lặp tách nền và preview Studio
- **Đã làm** Giữ nguyên mã sản phẩm và ảnh nguồn khi tách nền thất bại. Áp dụng kết quả theo ảnh nguồn và bỏ qua các lần không làm đổi ảnh hoặc cách hiển thị.
- **File** role-a-web/src/components/style-studio/style-studio-view.tsx, role-a-web/src/lib/style-studio/layers.ts và role-a-web/tests/studio.test.ts.
- **Test** 112 Vitest và TypeScript đạt. Đặt áo FNOS từ giỏ lên Studio, mở Chat, quay lại Studio rồi mở Saved thành công bằng thanh điều hướng trên preview 3012. Không ghi nhận lỗi update depth mới trong lượt thử bản cuối.
- **Ghi chú** Preview 3012 chạy từ checkout hiện tại, dựa trên b08c3b9. Đã đối chiếu với main và chạy lại 112 Vitest cùng TypeScript trước khi phát hành.

### 2026-12-03 · Codex · Sửa chuyển món, bảng màu Chat và thử đồ
- **Đã làm** Thay đúng vị trí áo, quần hoặc giày khi chuyển từ Chat. Lưu bảng màu trong trình duyệt. Đổi thanh công cụ Studio và thêm ảnh thử đồ Gemini từ các ảnh trang phục của bộ hiện tại.
- **File** `role-a-web/src/components/{chat,style-studio}/`, `role-a-web/src/lib/{theme,style-studio}/`, `services/agent/app/outfit/studio_generation.py`, `contracts/openapi.yaml`.
- **Test** 110 Vitest, 23 pytest, Ruff, TypeScript và production build đạt. Browser với catalog mẫu kiểm chứng đủ áo khoác, quần, giày. Preview thực tế lưu màu Ocean sau khi reload và không chồng thanh công cụ ở 375 px.
- **Còn dở / tiếp theo** Preview ở cổng 3013. Lượt gọi Gemini thật đến Google nhưng không nhận ảnh do xác thực và tín dụng của các khóa hiện tại.
- **Ghi chú** Đối chiếu bản phát hành với main 980fd66, không có xung đột. Kiểm thử lại đạt 110 Vitest và 23 pytest.

### 2026-12-03 · Codex · Khôi phục UI MOMO và tích hợp Styling Assistant
- **Đã làm** Khôi phục giao diện MOMO trên Chat, Style Studio và Saved, cùng luồng giỏ đồ trên thẻ sản phẩm và trang Saved. Tích hợp bộ lọc theo phong cách, độ tuổi, giới tính và tổng ngân sách của Styling Assistant.
- **File** Backend và giao diện Styling Assistant, OpenAPI, giao diện và nhận diện MOMO.
- **Test** 94 pytest, 104 Vitest, TypeScript và Ruff đạt. ESLint có 0 lỗi và 4 cảnh báo. Preview Chat, Studio và Saved đều trả HTTP 200. Next đã biên dịch, kiểm tra TypeScript và tạo 25 trang tĩnh. Bước đóng gói standalone trên Windows báo EPERM khi tạo thư mục.

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Sửa lỗi sau khi resolve conflict merge `2691d80`
- **Đã làm:** Gỡ marker còn sót ở `globals.css`, `layout.tsx`, `theme.ts`, `style-studio-view.tsx`. Hai bên được gộp lại: bảng màu và font editorial ViseShoper, cùng bố cục và class của Codex (`chat-dock`, `segmented`, `product-tile`, `wardrobe`). Sửa các import và prop bị rơi khi trộn, wordmark "momo" thành ViseShoper, JSX thừa `</div>` ở Search. Gắn lại avatar `BrandMark`. Nút lịch sử ở chat-subbar giờ thu hoặc mở ngăn trên desktop.
- **File:** `role-a-web/src/app/{globals.css,layout.tsx}`, `src/lib/theme.ts`, `src/components/{chat/chat-app,chat/composer,chat/message-list,history/sidebar,saved/saved-view,search/search-view,shell/glass-topbar,style-studio/style-studio-view}.tsx`.
- **Test:** `tsc --noEmit` sạch. `eslint src` báo 0 lỗi và 11 cảnh báo. `vitest` có 99 test đạt. `next build --webpack` đạt. Chưa xem giao diện trên trình duyệt.
- **Còn dở / tiếp theo:** Chưa `git add` và chưa commit merge. Xem mục giỏ đồ ở phần blocker.
- **Ghi chú:** Bỏ CSS không còn dùng: nền `momo-ambient` và thanh tab trượt `momo-nav__*`. Các token `--radius-sm/md/lg/xl` của Codex ghi đè thang `rounded-*` của Tailwind.

### 2026-12-03 · Codex · Sửa Styling Assistant
- **Đã làm** Chuẩn hóa truy vấn theo món, tuổi, giới tính và dịp mặc. Tối ưu tổng tiền cả bộ, hiển thị bộ đúng phạm vi rẻ nhất khi vượt ngân sách và giữ sản phẩm trên canvas nếu tách nền thất bại.
- **File** `services/agent/app/outfit/`, `services/agent/app/pipeline/parallel_search.py`, `role-a-web/src/components/style-studio/`, `role-a-web/src/lib/style-studio/`, `contracts/openapi.yaml`.
- **Test** 287 pytest, 104 Vitest, TypeScript và Ruff đạt. Preview local trả 5 bộ Men Sport dưới 1 triệu. Shopping list đổi đúng từ 595.030đ sang 704.000đ khi chọn bộ khác.
- **Ghi chú** Bản preview chạy ở cổng 3012, trên nền commit `2691d80`.

### 2026-12-03 · Codex · Tích hợp bản sửa MOMO lên main
- **Đã làm** Tích hợp tìm kiếm, Chat/Studio/Saved, giỏ đồ, cá nhân hóa và Studio 3D trên nền main `c153293`. Giữ key pool và trace của Studio, ghép cơ chế Try Again với trường hợp đã có ảnh mặt trước.
- **File** `role-a-web/`, `services/agent/`, `contracts/openapi.yaml`, `supabase/migrations/006_personalize_and_cart.sql`.
- **Test** 278 pytest, 99 Vitest, TypeScript và Ruff đạt trên worktree tích hợp. ESLint có 0 lỗi và 5 cảnh báo.
- **Còn dở / tiếp theo** Cần áp dụng migration `006_personalize_and_cart.sql` trên Supabase để có giỏ đồ và tùy chọn hồ sơ mới. Studio 3D thật cần kiểm tra với quyền API đầy đủ.

### 2026-12-03 · Codex · Nguồn chính hãng Coolmate trong Search
- **Đã làm** Đọc giá VND, ảnh và tồn kho ngay từ dữ liệu công khai của bộ sưu tập Coolmate. Nguồn này chạy song song với Serper và dùng lại dữ liệu đã xác minh trong 90 giây.
- **File** `services/agent/app/connectors/agentic_extractor.py`, `services/agent/app/connectors/serper_shopping.py`, `services/agent/tests/test_search_constraints_end_to_end.py`.
- **Test** 277 pytest đạt sau khi thêm nguồn chính hãng. Sau bước cache, 65 pytest liên quan và Ruff đạt. Hai cách nhập ngân sách 400k và 400.000đ trả 16 kết quả Coolmate chính hãng qua API web local, giá thấp nhất 129.000đ. Fixture xác nhận kết quả chính hãng đi cùng Lazada.
- **Còn dở / tiếp theo** Các lượt Coolmate đa nguồn sau cùng vẫn thiếu offer sàn hợp lệ. Nguồn Môi Điên trả HTTP 429 lúc kiểm tra. Bản sửa đang chạy local.

### 2026-12-02 · Codex · Tìm thương hiệu, loại sản phẩm và giá
- **Đã làm** Chuẩn hóa giá VND và thương hiệu theo Unicode. Lọc cứng loại trang phục, ngân sách và thương hiệu trước khi trả kết quả. Giữ ngữ cảnh khi lọc lại ở Chat/Search và gộp offer trùng. Serper truy vấn song song, đọc URL đích của Google và kiểm tra sản phẩm từ bộ sưu tập công khai qua JSON-LD hoặc ProductGroup.
- **File** `services/agent/app/search_constraints.py`, `app/pipeline/`, `app/providers/database.py`, các connector Serper/Gemini/marketplace/AgenticWebExtractor/Tiki/Haravan, `role-a-web/src/lib/agent/http.ts`, schema sản phẩm và UI Chat/Search.
- **Test** 276 pytest, 99 Vitest, TypeScript và Ruff đạt. Qua BFF local, quần đùi ≤500k có 28 kết quả và 12 thẻ hiển thị hợp lệ. Coolmate ≤400k có 6 món đúng hãng và phạm vi. DirtyCoins có 64 kết quả. LIBÉ và SIXDO, ngoài danh sách brand định sẵn, lần lượt có 31 và 47 kết quả. Các thẻ được kiểm tra đều có giá, ảnh và URL.
- **Còn dở / tiếp theo** Bản sửa đang chạy local. Mỗi nguồn có thể hết thời gian hoặc thiếu trang sản phẩm xác minh được. Lượt thử Môi Điên chưa có sản phẩm hợp lệ.

### 2026-12-02 · Codex · Số kết quả Chat và tìm kiếm Serper
- **Đã làm** Cho Serper thời gian chờ riêng, dùng chung HTTP client và hai key cho Shopping/organic, giữ kết quả hoàn thành nếu một sàn chậm. Tăng số thẻ Chat lên 12, đưa nút xem tất cả ra dưới lưới và dùng tập xếp hạng cho truy vấn mua sắm thông thường.
- **File** `services/agent/app/connectors/serper_shopping.py`, `app/pipeline/agent_runtime.py`, cấu hình agent, client và lưới kết quả Chat.
- **Test** 33 pytest liên quan ở bản cuối, 97 Vitest, TypeScript và Ruff đạt. Một lượt qua BFF tìm 35 món bomber dưới 500k, hiện 12 thẻ Shopee/Lazada. Lượt trình duyệt sau đó nhận 3 ứng viên Serper, lọc còn 1 món khi nhiều nguồn hết thời gian chờ.
- **Còn dở / tiếp theo** Chưa xác nhận kết quả TikTok Shop đủ điều kiện với truy vấn bomber. Số lượng thực tế phụ thuộc nguồn và bộ lọc. Thay đổi ở local.

### 2026-12-02 · Codex · Hệ thiết kế chung cho Chat, Studio và Saved
- **Đã làm** Gom màu sáng/tối, typography, bán kính, badge, các nút và bề mặt trong suốt vào hệ dùng chung. Chat hiển thị lưới ảnh 4/3/2 cột và giữ thao tác lưu, mở cửa hàng và phối đồ. Studio có dock tự xuống hàng, vòng xoay dùng được với bàn phím và hỗ trợ giảm chuyển động. Saved có giỏ và lưới bộ đồ.
- **File** `role-a-web/src/app/globals.css`, `components/ui/`, `components/shell/`, `components/chat/`, `components/style-studio/`, `components/saved/` và bản dịch.
- **Test** Build production Webpack và 97 Vitest đạt. ESLint có 0 lỗi, 5 cảnh báo. Kiểm tra local từ 320 đến 1280 px, chế độ tối, tìm kiếm thật, lưu/bỏ lưu, mở bộ đã lưu, dock Studio và chuyển 3D/2D.
- **Còn dở / tiếp theo** Thay đổi ở local. Kiểm tra dựng GLB thật thuộc việc Studio 3D riêng.

### 2026-12-02 · Codex · Kiểm tra key Google và Studio 3D trên local
- **Đã làm** Đọc cấu hình agent và khởi động lại local. Studio phân biệt lỗi quyền API, thanh toán và hạn mức khi tạo mặt trước hoặc mặt sau.
- **File** `services/agent/app/outfit/studio_generation.py`, hợp đồng OpenAPI và bản dịch Studio.
- **Test** 221 pytest, 97 Vitest, TypeScript và Ruff đạt. Bấm nút 3D trong Studio thật và thấy thông báo lỗi quyền Google. Agent và web local đều healthy.
- **Còn dở / tiếp theo** Google chưa tạo ảnh mặt trước. Cần khóa Google có quyền tạo ảnh và `MESHY_API_KEY` để thử hoàn chỉnh ảnh trước/sau và mô hình GLB xoay. Chưa push.

### 2026-12-02 · Codex · Studio mannequin trước/sau và Meshy đa góc
- **Đã làm** Đồng bộ 13 commit vào local main `d5fec29`, xử lý conflict và giữ stash dự phòng. Studio tạo ảnh trước và ảnh sau có tham chiếu cùng mannequin rồi gửi cả hai cho Meshy để dựng GLB xoay được.
- **File** `services/agent/app/outfit/studio_generation.py`, proxy tài nguyên outfit, `AiOutfitPreview.tsx`, hợp đồng OpenAPI và cấu hình mẫu.
- **Test** 218 pytest, 97 Vitest, TypeScript và Ruff đạt. FastAPI và Next.js local healthy. BFF tạo job HTTP 202, Gemini Image thật trả HTTP 429. Kiểm thử giả lập xác nhận Meshy nhận cả hai ảnh và UI giữ ảnh khi chưa có mô hình.
- **Còn dở / tiếp theo** Kiểm tra ảnh và GLB thật sau khi có key Gemini/Vertex đủ hạn mức và key Meshy. Chưa đẩy thay đổi local.

### 2026-12-03 · PhamMinhKhoa2550104 + Claude Code · Đổi thương hiệu web sang ViseShoper + logo
- **Đã làm:** Mọi chữ MOMO/MoMo/momo style hiện trên web đổi thành ViseShoper (tiêu đề tab, wordmark topbar, `app.name`, Studio, trang đăng nhập, thông báo hết lượt, tên theme `momo`; id theme giữ nguyên). Logo hướng A "Móc treo đan": favicon (`favicon.ico` 16/32/48, `icon.svg`, `apple-icon.png`) và avatar trợ lý trong chat (`BrandMark`, tự đổi rêu+san hô / kem+đào theo sáng-tối qua `--brand-mark-*`). Câu chào và tên tự xưng của agent đổi sang ViseShoper.
- **File:** `role-a-web/src/app/{favicon.ico,icon.svg,apple-icon.png,layout.tsx,globals.css}`, `role-a-web/src/components/brand/brand-mark.tsx` (mới), `role-a-web/src/components/{chat/message-list,shell/glass-topbar}.tsx`, `role-a-web/src/lib/theme.ts`, `role-a-web/src/messages/{vi,en}.json`, `services/agent/app/pipeline/{intent_parser,agent_runtime}.py`.
- **Test:** `tsc --noEmit` sạch; `eslint` file sửa 0 lỗi; `vitest` 96 passed; `ruff check` 2 file Python sạch; `pytest` 191 passed, 21 failed + 2 error, đều do venv local thiếu `google` (google-genai) và `supabase`, không test nào dính chuỗi tên. Đã xem trên trình duyệt (dev server :3000): tiêu đề, wordmark, 3 thẻ icon, avatar sáng/tối đúng.
- **Còn dở / tiếp theo:** Tên nội bộ (class CSS `momo-*`, key localStorage, User-Agent, tên service backend, harness prompt) cố ý giữ nguyên để không mất dữ liệu người dùng.
- **Ghi chú:** File logo gốc (SVG/PNG) chưa nằm trong repo. Thấy lỗi console "Transition was aborted because of timeout" lúc HMR tải lại trang, đến từ `<ViewTransition>` sẵn có, không do thay đổi này.

### 2026-12-03 · Claude Code · Redesign UI editorial (Chat · Style studio · Saved)
- **Đã làm:** Token màu mới (`--bg-canvas/surface/subtle`, `--border-hairline`, `--text-*`, `--accent-primary`, `--badge-accent`) cho sáng (mặc định) và tối, font Newsreader + Plus Jakarta Sans (có subset tiếng Việt). Thanh trên cùng mới (nút lịch sử, wordmark serif), ngăn lịch sử thu gọn được, composer dạng viên nang, thẻ sản phẩm lookbook 3:4 (nút lưu vào tủ đồ = POST `/api/outfits` 1 món), tab Đã lưu có lọc Tất cả/Món đồ/Outfit + sắp xếp, Studio phủ lớp `style-studio-editorial.css` (lưới chấm, thẻ flat-lay, khung 3D, ánh sáng `RoomEnvironment`).
- **File:** `role-a-web/src/app/{globals.css,layout.tsx}`, `role-a-web/src/components/{shell/glass-topbar,history/sidebar,chat/*,saved/saved-view,ui/*,providers}.tsx`, `role-a-web/src/components/style-studio/{style-studio-editorial.css,style-studio-view.tsx,outfit-ui/MannequinStage.tsx}`, `role-a-web/src/lib/theme.ts`, `role-a-web/src/messages/{vi,en}.json`.
- **Test:** `tsc --noEmit` sạch; `eslint` 0 lỗi (11 cảnh báo cũ ở file không sửa); `vitest` 96 passed; `next build` thành công; chụp màn hình sáng/tối/mobile bằng Chromium headless với agent mock, không lỗi console.
- **Còn dở / tiếp theo:** Chưa kiểm thử tab Đã lưu khi đã đăng nhập (chỉ chụp trạng thái khách). Nút lưu món trong chat chưa có test tự động.
- **Ghi chú:** Không đổi API, schema, SSE hay `services/agent/`. Chọn Newsreader thay Instrument Serif vì Instrument Serif không có dấu tiếng Việt. Thanh điều khiển Studio vẫn còn chữ tiếng Việt viết cứng ("Trước/Sau", "3D CẢ OUTFIT") từ trước, chưa đưa vào i18n.

### 2026-12-02 · Antigravity · Cập nhật model tạo ảnh Vertex AI thực tế (`gemini-3.1-flash-image`) & ưu tiên slot #1 cho khóa Vertex $300
- **Đã làm:** Qua kiểm thử thực tế trên Vertex AI Express (`asia-southeast1`), cập nhật model tạo ảnh mặc định sang `gemini-3.1-flash-image` (kèm fallback `gemini-2.5-flash-image`, timeout 18s cho cutout isolation) trên `OutfitSettings`, `NanoBananaRender`, và `ProductCutoutService`; đưa `VERTEX_API_KEY` lên vị trí đầu tiên trong `all_gemini_api_keys` và bổ sung `gemini-3.5-flash` vào chuỗi fallback của `GeminiVision`.
- **File:** `services/agent/app/{config.py,outfit/config.py,outfit/providers/render.py,outfit/providers/vision.py,outfit/product_cutout.py}`, `services/agent/.env.example`, `services/agent/tests/test_api_key_rotation_and_reviews.py`.
- **Test:** 212 test backend (`pytest`) và `ruff check` đạt.

### 2026-12-02 · Antigravity · Ưu tiên khóa Google trước & đấu nối tín dụng Vertex AI ($300) vào Vision, Virtual Try-On, Boutique Mannequin & Cutout Isolation
- **Đã làm:** Đặt chế độ ưu tiên Google trước (`LLM_AUTO_ROTATE_PROVIDERS=false`, tự đặt `gemini` #1 khi cấu hình `VERTEX_API_KEY` hoặc `PREFER_GOOGLE_FIRST=true`) — mọi khóa Google vẫn tự động xoay vòng round-robin bên trong pool, còn OpenRouter/OpenAI/free backup tự động bật khi pool Google vào cooldown. Nâng cấp `OutfitSettings`, `GeminiVision`, `NanoBananaRender`, `ProductCutoutService` và `deps.py` đọc đầy đủ `VERTEX_API_KEY`/`GEMINI_API_KEYS`/`SERPER_API_KEYS` (ưu tiên khóa Vertex $300 trước kèm xoay vòng và tự fallback `AQ.` sang AI Studio), tự bật `gemini-2.5-flash-image` + chuỗi render `["nano_banana", "local"]` + ưu tiên `GeminiVision` khi có `VERTEX_API_KEY`, và hiển thị `image_model` + `vertex_credits_wired` trên `/health`.
- **File:** `services/agent/app/{config.py,providers/llm.py,outfit/config.py,outfit/deps.py,outfit/providers/vision.py,outfit/providers/render.py,outfit/product_cutout.py}`, `services/agent/.env.example`, `services/agent/tests/test_api_key_rotation_and_reviews.py`.
- **Test:** 212 test backend (`pytest`) và `ruff check` đạt.

### 2026-12-02 · Antigravity · Tự động dò chế độ AI Studio/Vertex cho khóa `AQ.`, cooldown 402/410, cập nhật model free & mở khóa Serper Shopee
- **Đã làm:** Tự động fallback khóa Google `AQ.` từ `vertexai=True` sang AI Studio (`vertexai=False`) khi gặp `403 aiplatform disabled` (và cache chế độ chạy thành công trên `GeminiProvider`, `GeminiWebSearchConnector`, `MarketplacePublicSearchConnector`). Bổ sung `402 Payment Required`/`410 Gone` vào `ApiKeyPool.classify_error` để bỏ qua ngay khóa hết credit, lọc placeholder copy-paste trong `parse_api_keys`. Cập nhật model mặc định đang hoạt động: `openrouter/free`, `gemma-4-31B-it` (SambaNova), `gemini-3.5-flash,gemini-2.5-flash-lite,gemini-2.5-flash`. Nâng cấp `SerperShoppingConnector` và `MarketplacePublicSearchConnector` đọc trực tiếp endpoint `/shopping` (giá, rating, ảnh thật) và ánh xạ an toàn các offer Google Shopping có `source="Shopee"`/`"TikTok Shop"` về đúng nguồn sàn.
- **File:** `services/agent/app/{providers/api_keys.py,providers/llm.py,config.py,connectors/gemini_web_search.py,connectors/marketplace_search.py,connectors/serper_shopping.py}`, `services/agent/.env.example`, `services/agent/tests/test_api_key_rotation_and_reviews.py`.
- **Test:** 211 test backend (`pytest`) và `ruff check` đạt.

### 2026-12-02 · Antigravity · Tự xoay vòng chủ động API keys/providers + tăng tốc Style Studio Shuffle & nâng cấp chất lượng cutout/outfit/chat suggestions
- **Đã làm:** Nâng `ApiKeyPool` và `MultiProviderLLMRouter` (`LLM_AUTO_ROTATE_PROVIDERS=true`) xoay vòng round-robin chủ động trên từng lượt gọi kết hợp cooldown tự động khi gặp `429`/timeout (kèm xoay vòng backup providers trên `MomoAgentRuntime` và stream Gemini). Khắc phục độ trễ Shuffle trên Style Studio: sửa lỗi `useEffect` xóa `comboDeckRef` mỗi khi Shuffle đổi `occasion`, chuyển cutout tương tác sang `fast_only: true`, tự prewarm deck + ảnh trên nền, bỏ gọi remote embedding ở `gemini_db`/`catalog` khi `require_studio_ready=true` và thêm cache RAM 120s cho `BPipelineProductSearch` (trộn `newest` + `sold_desc` để không bị bỏ sót local brand). Chặn triệt để thắt lưng/ví/tất rơi vào slot nón (`layers.ts`, `compose.py`, `style_inspiration.py`), thêm bộ phát hiện áo gấp hộp/nghiêng (`_detect_folded_or_packaged_top`) và ảnh quần mẫu người kèm tay áo/giày (`_detect_bottoms_model_artifacts`) trong `product_cutout.py`, cải thiện chấm điểm outfit + xếp hạng hòa hợp khi xoay mũi tên `< >` (`rankPoolForOutfit`). Viết lại hoàn toàn `chat-suggestions.ts` loại bỏ câu ghép máy móc, lọc lịch sử rác/tục tĩu và tự ẩn các gợi ý vừa bấm gần đây.
- **File:** `services/agent/app/{providers/api_keys.py,providers/llm.py,config.py,api/health.py,pipeline/agent_runtime.py,connectors/gemini_db.py,connectors/catalog.py,outfit/deps.py,outfit/adapters/product_search.py,outfit/product_cutout.py,outfit/style_inspiration.py,outfit/rules.py,outfit/compose.py}`, `services/agent/tests/{test_api_key_rotation_and_reviews.py,test_marketplace_and_cutout_v4.py}`, `role-a-web/src/{lib/style-studio/layers.ts,components/style-studio/style-studio-view.tsx,lib/chat-suggestions.ts}`, `role-a-web/tests/{studio.test.ts,chat-suggestions.test.ts}`.
- **Test:** 210 test backend (`pytest`) và `ruff check` đạt; 96 test web (`vitest`) và `eslint` (0 lỗi) đạt; `tsc --noEmit` sạch mọi file sửa.

### 2026-12-02 · Antigravity · Xoay vòng multi-key Google AI Studio / Vertex Express & free AI APIs + sửa follow-up "reviews?"
- **Đã làm:** Xây `ApiKeyPool` (`providers/api_keys.py`) xoay vòng khóa tự động theo từng nhà cung cấp khi gặp `429`/hết hạn mức/timeout/`401`/`5xx`, hỗ trợ gộp chung khóa Google AI Studio (`AIza...`) và Google Vertex AI Express Mode (`AQ....`, tự bật `vertexai=True`), đa model dự phòng (`GEMINI_FALLBACK_MODELS`), Google CSE, Serper và bộ định tuyến đa nhà cung cấp `MultiProviderLLMRouter` cho OpenAI + các free AI APIs tương thích OpenAI (Groq, Cerebras, OpenRouter, Mistral, SambaNova, GitHub Models, Hugging Face); hiển thị trạng thái `key_pools` an toàn (không lộ khóa) trên `/health`. Sửa lỗi failover OpenAI (`AgentDecision`/`ToolCallRequest` tự chuẩn hóa JSON `arguments` lồng nhau & trường `null`, báo lỗi chi tiết `last_error`) và sửa lỗi hỏi `"reviews?"` bị hỏi ngược bằng nhánh đánh giá `previous_products` (kèm truyền đủ `rating`/`rating_count`/`sold_count` từ BFF sang agent).
- **File:** `services/agent/app/{providers/api_keys.py,providers/api_budget.py,providers/llm.py,providers/__init__.py,config.py,container.py,main.py,api/health.py,schemas/chat.py,pipeline/agent_runtime.py,pipeline/orchestrator.py,connectors/gemini_web_search.py,connectors/marketplace_search.py,connectors/serper_shopping.py,outfit/providers/vision.py,outfit/providers/render.py,outfit/product_cutout.py}`, `services/agent/.env.example`, `services/agent/tests/test_api_key_rotation_and_reviews.py`, `role-a-web/src/lib/agent/http.ts`.
- **Test:** 208 test backend (`pytest`) và `ruff check` đạt; 95 test web (`vitest`) và `eslint` (0 lỗi) đạt; `tsc --noEmit` sạch mọi file sửa.
- **Còn dở / tiếp theo:** Đã commit & push lên `main`; cấu hình các khóa xoay vòng (`GEMINI_API_KEYS`, `VERTEX_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, ...) trên Render Environment Variables (không commit khóa thật vào git).

### 2026-12-02 · Antigravity · Live-first đa sàn, kiểm soát hạn mức API, đánh giá review & phân tách query/interact
- **Đã làm:** Thêm bộ điều phối hạn mức API phiên & toàn cục (`ApiBudgetGovernor`): ưu tiên tìm live đa sàn có tăng cường Gemini (Shopee, TikTok Shop, Lazada, Tiki, hãng chính hãng) kèm đánh giá giá/rating/số lượng bán/review highlights (`cross_platform_eval.py`, `search_live_platforms`), gom 1 lượt Gemini Grounding thay vì nổ 3x RPM, và tự động chuyển sang DB + zero-LLM connectors khi vượt ngưỡng hoặc dính 429 (kèm cooldown 403 cho `tiki_live` và failover sang OpenAI). Bỏ nhánh `direct_search` bỏ qua agent; phân tách chặt `conversational` / `query_only` / `query_and_interact` (chặn tool tương tác/ghi ở mức schema & thực thi); thêm `list_connector_status` + `trigger_web_action` (SSE `event: action`) kết nối Studio, Search, Saved, Profile và Chips trên web; bổ sung bộ lọc va chạm âm tiết 2 ký tự tổng quát (không hardcode) và sửa telemetry `final_score`.
- **File:** `services/agent/app/{providers/api_budget.py,pipeline/cross_platform_eval.py,pipeline/parallel_search.py,pipeline/agent_runtime.py,pipeline/orchestrator.py,pipeline/ranking.py,connectors/gemini_web_search.py,connectors/gemini_db.py,connectors/tiki.py,container.py,config.py,api/health.py}`, `services/agent/tests/test_api_budget_and_agent_actions.py`, `role-a-web/src/{lib/contracts/events.ts,lib/store/types.ts,lib/chat-pipeline.ts,hooks/use-agent-chat.ts,components/chat/chat-app.tsx,components/chat/message-list.tsx}`, `role-a-web/tests/{sse-events,chat-pipeline}.test.ts`.
- **Test:** 200 test backend (`pytest`) và `ruff check` đạt; 95 test web (`vitest`) và `eslint` (0 lỗi) đạt; `tsc --noEmit` sạch mọi file sửa (chỉ còn lỗi thiếu `three` ở `MannequinStage.tsx` đã biết).
- **Còn dở / tiếp theo:** Đã commit & push lên `main`; Render và Vercel sẽ tự deploy bản mới.

### 2026-12-02 · Antigravity · Sửa tìm kiếm chat, ảnh sản phẩm, phối đồ từ chat & Studio v4
- **Đã làm:** Thêm tìm kiếm Shopee & TikTok Shop không cần affiliate (`marketplace_search.py`), sửa lỗi HTTP 400 của Gemini Google Search Grounding và Tiki HTML gate, nâng cấp cắt nền v4 + tăng tốc Shuffle Style Studio. Khắc phục chất lượng tìm kiếm chat & ảnh sai (siết khớp màu, bỏ từ nhiễu EN/VI, lọc đồ trẻ em/nội y/placehold.co, nâng ảnh Tiki lên 750x750, xác thực `image_url` web/OG, fallback `onError` trên card). Truyền `previous_products` qua chat để phối outfit quanh món vừa tìm (cả `MomoAgentRuntime` và fallback `AgentOrchestrator`) và tự khóa + phối đồ ngay khi bấm nút Phối đồ sang `/studio?seed=1`.
- **File:** `services/agent/app/connectors/{marketplace_search,gemini_web_search,normalizers,tiki,gemini_db}.py`, `services/agent/app/pipeline/{intent_parser,ranking,outfit_tools,agent_runtime,orchestrator}.py`, `services/agent/app/outfit/{product_cutout,compose,style_inspiration,router}.py`, `services/agent/app/providers/database.py`, `role-a-web/src/{hooks/use-agent-chat.ts,app/api/chat/route.ts,lib/chat-pipeline.ts,lib/agent/http.ts,components/chat/product-card.tsx,components/style-studio/style-studio-view.tsx}`.
- **Test:** 190 test backend (`pytest`) và `ruff check` đạt; 94 test web (`vitest`) và `eslint` (0 lỗi) đạt; `tsc --noEmit` sạch mọi file sửa (chỉ còn lỗi thiếu `three` ở `MannequinStage.tsx` đã biết); đã kiểm thử thực tế với kho Supabase.
- **Còn dở / tiếp theo:** Đã commit & push lên `main`; nên chạy `prebake_cutouts.py` để tạo sẵn ảnh cắt nền v4 trên Supabase và chạy `npm install` trong `role-a-web/` nếu cần build cục bộ.
### 2026-12-02 · Codex · Chat phẳng, giỏ đồ, cá nhân hóa và tìm đa sàn
- **Đã làm** Chat nền kem, sidebar đóng/mở, cuộn độc lập, dán ảnh trong Chat và Studio. Giỏ đồ hỗ trợ chọn và kéo thả, thay món cùng slot và lưu mở lại cả bộ.
- **Đã làm** Cá nhân hóa qua BFF xuống Gemini, phối theo dịp với luật màu và độ trang trọng, tìm từng sàn qua Serper/Gemini và lọc theo trang sản phẩm, giá và danh mục.
- **File** `role-a-web/`, `services/agent/`, `contracts/openapi.yaml`, `supabase/migrations/006_personalize_and_cart.sql`.
- **Test** 94 Vitest, 178 pytest, TypeScript, Ruff trên các file Python sửa và build Webpack đạt. ESLint còn 6 cảnh báo. Kiểm tra trình duyệt desktop và viewport hẹp, dán ảnh, tick giỏ, thay món, lưu rồi mở lại bộ. Mũi tên hẹn hò trả 3 gợi ý. Kiểm tra thêm lưu/đọc hồ sơ và giỏ bằng đăng nhập dev.
- **Còn dở / tiếp theo** Source thật local trả Tiki và local brand. Coverage 5 nguồn qua kiểm thử giả lập. Chưa áp migration hoặc triển khai cloud.

### 2026-12-02 · Codex · Hợp nhất các bản sửa tìm kiếm
- **Đã làm** Đưa bốn commit của `fix/restore-official-brand-search` vào bản hợp nhất. Chuyển phần còn thiếu từ `7ff774a` về thông báo ngân sách, lọc màu và đồng bộ Supabase sang pipeline hiện tại.
- **Test** 174 kiểm thử backend, 93 kiểm thử web và TypeScript đạt. Test Harness dùng cấu hình Ollama ngoại tuyến. ESLint có 12 cảnh báo hiện có. Workflow đồng bộ qua kiểm tra YAML.
- **Còn dở / tiếp theo** Thẻ Shopee cần nguồn dữ liệu được cấu hình trên môi trường chạy. Cloud Catalog Sync cần thông tin kết nối Supabase trong GitHub Actions.

### 2026-12-02 · Codex · FNOS trên Shopee
- **Đã làm** Thêm nút đi thẳng tới gian hàng FNOS trên Shopee khi chat thiếu thẻ Shopee. Connector Affiliate đối chiếu mã gian hàng và mã sản phẩm trước khi gắn thương hiệu FNOS.
- **File** `role-a-web/src/components/chat/message-list.tsx`, `services/agent/app/connectors/affiliate.py`, `services/agent/tests/test_brand_search.py`.
- **Test** 40 kiểm thử backend liên quan và 93 kiểm thử web đạt. Build web thành công. Đã thử chat local và xác minh nút mở `https://shopee.vn/fnos.vn`.
- **Còn dở / tiếp theo** Bản local chưa có thông tin truy cập Shopee Affiliate hoặc Serper. Google Search qua Gemini trả HTTP 429. Thẻ Shopee hiện được kiểm tra bằng dữ liệu giả lập.

### 2026-12-02 · Codex · Phân loại váy và đầm
- **Đã làm** Phân biệt “đầm” với “đậm” và “đám” trước khi bỏ dấu, giữ “váy” trong từ khóa và loại giày đã gắn nhãn sai khi xếp hạng.
- **File** `services/agent/app/connectors/normalizers.py`, `services/agent/app/pipeline/{intent_parser,ranking}.py`, `services/agent/tests/test_ranking_and_compare.py`.
- **Test** 31 kiểm thử liên quan đạt. Chat local trả váy cho câu trong ảnh. Trang tìm kiếm trả 21 mẫu, giá cao nhất 499.000đ.
- **Còn dở / tiếp theo** Bản sửa ở `fix/restore-official-brand-search`.

### 2026-12-02 · Codex · Gemini local và tìm đúng mẫu giày
- **Đã làm** Khởi động lại MoMo local với key Gemini đã lưu, thêm Hí Store và lọc đúng Samba, Samba OG, Samba Golf. Áp dụng giới hạn ngân sách ngay khi đọc kết quả Google Search.
- **File** `services/agent/app/connectors/{hi_store,woocommerce,gemini_web_search}.py`, `services/agent/app/{container.py,pipeline/ranking.py}`.
- **Test** Build web bằng Webpack và kiểm tra tài nguyên CSS. Chat local trả lời bằng Gemini. Kiểm thử với FNOS, RVB, Adidas Samba, Samba OG, Samba Golf, giày Nike và quần đùi dưới 500.000đ.
- **Còn dở / tiếp theo** Google Search qua Gemini trả HTTP 429 trong lượt thử. Bản sửa ở `fix/restore-official-brand-search`.

### 2026-12-02 · Codex · Tìm theo thương hiệu trên cloud
- **Đã làm:** Giữ kho Supabase cho truy vấn chung và khôi phục gọi cửa hàng trực tiếp khi truy vấn có tên hãng. Truy vấn WooCommerce diện rộng trên cloud dùng Supabase vẫn theo cờ cấu hình.
- **File:** `services/agent/app/{container.py,connectors/woocommerce.py}`, `services/agent/tests/test_brand_search.py`.
- **Test:** 164 test backend đạt, Ruff sạch. 93 test web và typecheck đạt. Kiểm tra nguồn thật thấy FNOS và RVB từ website hãng, Adidas từ Tiki và Supersports.
- **Còn dở / tiếp theo:** Bản sửa ở `fix/restore-official-brand-search`. Render đang chạy `d1cc142`, nơi FNOS và RVB trả 0 kết quả. Tiki live và Google Search của Gemini báo lỗi trên Render trong lượt thử.

### 2026-12-02 · PhamMinhKhoa2550104 + Claude Code · Hướng dẫn sử dụng 1 trang A4
- **Đã làm:** viết hướng dẫn sử dụng 1 trang A4 cho Ban giám khảo: link truy cập, khung tài khoản dùng thử (để trống), ghi chú đăng nhập, 7 tính năng theo từng bước. Tên nút lấy đúng từ `role-a-web/src/messages/vi.json`.
- **File:** `document/03 - Hướng dẫn sử dụng MOMO.html` (bản nguồn), `document/03 - Hướng dẫn sử dụng MOMO.pdf`
- **Test:** xuất PDF bằng Chromium headless: 1 trang; đã xem ảnh render của PDF, không bị tràn.
- **Còn dở / tiếp theo:** điền tài khoản dùng thử vào khung (sửa file HTML rồi xuất lại PDF, hoặc ghi tay). Bỏ phần kinh doanh và chi phí khỏi slide theo quyết định của đội.

### 2026-12-02 · PhamMinhKhoa2550104 + Claude Code · README nộp thi + script slide
- **Đã làm:** viết lại `README.md` ngắn gọn (link chạy trực tuyến đặt đầu, công nghệ, thư viện, assets, công cụ AI), đối chiếu với `package.json`, `pyproject.toml` và code. Viết script 10 slide chung kết kèm phần chuẩn bị hỏi đáp.
- **File:** `README.md`, `docs-word/08 - Script slide chung kết.md`
- **Test:** không đổi code. Đã kiểm `https://momo-web.onrender.com` trả HTTP 200.
- **Còn dở / tiếp theo:** phần mô hình kinh doanh và chi phí chưa có trong slide (đội đang thảo luận).
- **Ghi chú:** README cũ (mục lục tài liệu cho đội) đã được thay; các link tài liệu chi tiết vẫn giữ ở cuối README. `render.yaml` đang đặt `QUOTA_DISABLED=true`, nên giới hạn 10 lượt ghi trong README có thể đang tắt trên bản deploy.

### 2026-12-02 · PhamMinhKhoa2550104 + Claude Code · Web UI tối giản (chat, card, font)
- **Đã làm:** empty state chỉ còn tiêu đề, mô tả và gợi ý dạng dòng đơn; bỏ thanh outfit mẫu bên phải và dải tên sàn. Toàn app dùng một font Arial (bỏ Manrope/Playfair/DM Mono, bỏ chữ nghiêng, line-height 1.5 cho dấu tiếng Việt, ép cả Style Studio). Product card (chat và `/search`) chỉ còn ảnh nhỏ, tên, giá, tên sàn; cả thẻ mở trang sàn ở tab mới, giữ nút Phối đồ dạng icon.
- **File:** `role-a-web/src/app/{layout.tsx,globals.css}`, `src/components/chat/{chat-app,message-list,product-card}.tsx`, `src/components/search/search-view.tsx`, `src/components/{saved,profile}/*`, `style-studio-view.tsx`, `src/messages/{vi,en}.json`; xoá `sample-outfits.tsx`, `price-compare.tsx`.
- **Test:** `npm run test`: 93 passed. `npm run lint`: 0 lỗi (12 warning cũ ở `style-studio/outfit-ui`). `npm run typecheck`: sạch sau khi cài `three`. Đã chụp `/` và `/search` ở dark mode bằng `next dev`, hiển thị đúng.
- **Còn dở / tiếp theo:** chưa commit. Chưa xem tận mắt danh sách kết quả trong khung chat (cùng component card với `/search`).
- **Ghi chú:** card không còn hiện dòng so sánh giá đa sàn; dữ liệu `price_compare` vẫn được tải. Spec 02 đổi migration sang `006_price_watch.sql` vì đã có `005_scalable_context_and_studio_cutout.sql`.

### 2026-12-01 · PhamMinhKhoa2550104 + Claude Code · Lên spec
- **Đã làm:** khảo sát pipeline search và tính năng lưu outfit, viết spec cho 2 tính năng; tạo `PROGRESS.md`, `AGENTS.md`, `CLAUDE.md`.
- **File:** `specs/README.md`, `specs/01-search-scope.md`, `specs/02-price-watch.md`, `PROGRESS.md`, `AGENTS.md`, `CLAUDE.md`
- **Test:** không có thay đổi code.
- **Tiếp theo:** bắt đầu từ mục "Việc tiếp theo" ở trên.
