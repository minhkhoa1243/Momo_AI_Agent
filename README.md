# MOMO AI Agent — Mục lục tài liệu

Trợ lý mua sắm dạng chat. Hai tính năng chính:
1. Tìm sản phẩm trên nhiều sàn và so sánh giá.
2. Phối outfit từ ảnh mẫu, rồi xem thử trên hình nhân.

Đội 3 người: A làm web, B làm agent và dữ liệu, C làm ảnh và outfit.

## Đọc theo thứ tự

| # | Tài liệu | Nội dung | Dành cho |
| --- | --- | --- | --- |
| — | `Overview.docx` | Đặc tả sản phẩm (P0/P1, kiến trúc 4 lớp, ngân sách AI, rủi ro, kinh doanh) | Cả đội |
| — | `Phân công.docx` | Việc của A, B, C, kèm hạn và phụ thuộc | Cả đội |
| — | [ARCHITECTURE.md](ARCHITECTURE.md) | Kiến trúc chung, công cụ, CI/CD, hợp đồng giữa các phần, lịch ghép | Cả đội |
| 00–02 | `00 - … Docs Hub.pdf`, `01 - Pipeline & Ranking…pdf`, `02 - Hybrid Ingestion…pdf` | Tài liệu B viết về agent đã build | Cả đội |
| 03 | [03 - Phân tích vai trò B.md](03%20-%20Phân%20tích%20vai%20trò%20B.md) | Phân tích, rà soát và câu hỏi cho phần của B; hợp đồng B ↔ C | B, C |
| 04 | [04 - Kiến trúc & Framework vai trò C.md](04%20-%20Kiến%20trúc%20&%20Framework%20vai%20trò%20C.md) | Kiến trúc, từng pipeline, API, debug, ghép repo, cải tiến, kết quả rà soát | C (và A cho API) |
| — | [role-c-outfit/README.md](role-c-outfit/README.md) | **Hướng dẫn cài và chạy** code của C | C |

Bản Word của các file `.md` nằm trong [`docs-word/`](docs-word/). Sửa `.md` xong thì xuất lại bằng lệnh:

```bash
uv run --no-project --with python-docx python tools/md2docx.py docs-word ARCHITECTURE.md "03 - Phân tích vai trò B.md" "04 - Kiến trúc & Framework vai trò C.md"
```

## Chạy nhanh phần của C

```bash
cd role-c-outfit
uv sync --extra dev
uv run pytest -q                                   # 15 test
uv run uvicorn app.main:app --reload --port 8001   # http://localhost:8001/docs
```

Chi tiết: [role-c-outfit/README.md](role-c-outfit/README.md).
