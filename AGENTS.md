# Hướng dẫn cho AI agent (và cộng sự) làm việc trong repo này

## Bắt buộc ở mỗi phiên làm việc

1. **Trước khi làm gì:** đọc [PROGRESS.md](PROGRESS.md). Xem ai đang làm gì, việc nào còn dở, có blocker nào.
   Không nhận việc đang có người khác ở mục "Đang làm".
2. **Khi nhận việc:** thêm một dòng vào bảng "Đang làm" của `PROGRESS.md`.
3. **Khi làm theo spec:** đọc [specs/README.md](specs/README.md) rồi tới spec tương ứng, làm đúng thứ tự task.
4. **Trước khi kết thúc phiên** (xong việc, dừng giữa chừng, hay bị chặn): cập nhật `PROGRESS.md` theo quy tắc dưới đây.
   Phiên nào có sửa code hoặc tài liệu mà không cập nhật `PROGRESS.md` thì coi như chưa xong.

## Quy tắc cập nhật PROGRESS.md

- Thêm entry mới vào **đầu** mục "Nhật ký". Mỗi entry tối đa khoảng 8 dòng. Viết cho người đọc lướt, không dán log dài.
- Xoá dòng của mình khỏi "Đang làm" khi xong. Nếu còn dở thì giữ lại và ghi rõ đang dừng ở đâu.
- Cập nhật "Việc tiếp theo" và "Vấn đề đã biết / blocker" nếu có thay đổi.
- **Không sửa hay xoá entry của người khác.** Nếu thấy entry cũ sai, thêm entry mới để đính chính.
- Chỉ ghi **sự thật đã kiểm**: test fail thì ghi fail, bước nào bỏ qua thì ghi bỏ qua. Không ghi "đã xong" khi chưa chạy test.
- Không ghi key, token, mật khẩu, email hay dữ liệu cá nhân của người dùng.
- File dài quá 400 dòng: chuyển các entry cũ hơn 30 ngày sang `docs-word/progress-archive.md`, giữ một dòng liên kết.

Mẫu entry:

```markdown
### YYYY-MM-DD · <người> + <agent> · <spec/task, ví dụ "Spec 01 · S1">
- **Đã làm:** <1–3 câu>
- **File:** `đường/dẫn/1`, `đường/dẫn/2`
- **Test:** <lệnh đã chạy + kết quả, ví dụ "uv run pytest -q: 142 passed">
- **Còn dở / tiếp theo:** <việc người sau cần làm, hoặc "không">
- **Ghi chú:** <quyết định đã chốt, điểm lệch so với spec, blocker; bỏ dòng nếu không có>
```

## Tham khảo nhanh

- Kiến trúc: [ARCHITECTURE.md](ARCHITECTURE.md). Tài liệu theo vai trò: [docs-word/](docs-word/).
- Lệnh kiểm tra và luật bất biến của dự án: [specs/README.md](specs/README.md).
- Riêng `role-a-web/`: đọc thêm [role-a-web/AGENTS.md](role-a-web/AGENTS.md) trước khi viết code Next.js.
