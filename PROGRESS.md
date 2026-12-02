# PROGRESS — Nhật ký tiến trình chung

> File này là **nguồn sự thật duy nhất** về việc ai đang làm gì và đã làm tới đâu.
> Mọi người và mọi AI agent: **đọc trước khi bắt đầu, cập nhật trước khi kết thúc phiên.**
> Quy tắc ghi: xem [AGENTS.md](AGENTS.md#quy-tắc-cập-nhật-progressmd).

## Đang làm

<!-- Mỗi việc đang dở một dòng. Nhận việc: thêm dòng. Xong: xoá dòng và ghi vào Nhật ký. -->

| Việc (spec/task) | Người / agent | Nhánh | Bắt đầu | Ghi chú |
|---|---|---|---|---|
| _(trống)_ | | | | |

## Việc tiếp theo

<!-- Hàng đợi việc chưa ai nhận, theo thứ tự ưu tiên. -->

1. Spec 01, task S1: chặn query ngoài thời trang. Xem [specs/01-search-scope.md](specs/01-search-scope.md).
2. Spec 01, task S4: giữ scope qua nhiều lượt chat.
3. Spec 02, task P1: migration `006_price_watch.sql`. Xem [specs/02-price-watch.md](specs/02-price-watch.md).

## Vấn đề đã biết / blocker

- 2026-12-01: key OpenAI trong `services/agent/.env` local trả `401 Unauthorized`. Bước parse đang tự rơi về parser luật (`LocalHeuristicProvider`).
- 2026-12-02: `role-a-web` typecheck báo lỗi ở `MannequinStage.tsx` nếu chưa cài `three`. Chạy `npm install` trong `role-a-web/` là hết (package đã có trong `package.json`). Nếu `next dev` vẫn báo thiếu `@tailwindcss/postcss` sau khi cài, xoá cache `role-a-web/.next/dev` rồi chạy lại.

## Nhật ký

<!-- MỚI NHẤT Ở TRÊN CÙNG. Dùng đúng mẫu ở AGENTS.md. Không sửa entry của người khác. -->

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
