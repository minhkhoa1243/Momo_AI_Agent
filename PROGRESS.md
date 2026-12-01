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
3. Spec 02, task P1: migration `005_price_watch.sql`. Xem [specs/02-price-watch.md](specs/02-price-watch.md).

## Vấn đề đã biết / blocker

- 2026-12-01: key OpenAI trong `services/agent/.env` local trả `401 Unauthorized`. Bước parse đang tự rơi về parser luật (`LocalHeuristicProvider`).

## Nhật ký

<!-- MỚI NHẤT Ở TRÊN CÙNG. Dùng đúng mẫu ở AGENTS.md. Không sửa entry của người khác. -->

### 2026-12-01 · PhamMinhKhoa2550104 + Claude Code · Lên spec
- **Đã làm:** khảo sát pipeline search và tính năng lưu outfit, viết spec cho 2 tính năng; tạo `PROGRESS.md`, `AGENTS.md`, `CLAUDE.md`.
- **File:** `specs/README.md`, `specs/01-search-scope.md`, `specs/02-price-watch.md`, `PROGRESS.md`, `AGENTS.md`, `CLAUDE.md`
- **Test:** không có thay đổi code.
- **Tiếp theo:** bắt đầu từ mục "Việc tiếp theo" ở trên.
