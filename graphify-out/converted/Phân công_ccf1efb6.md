<!-- converted from Phân công.docx -->

# Phân công công việc
Mỗi người sở hữu trọn một lớp của kiến trúc: A giữ web và tài khoản, B giữ agent và dữ liệu, C giữ toàn bộ phần ảnh và outfit. Mọi việc đều làm thẳng trên cloud từ ngày đầu để đáp ứng yêu cầu không phụ thuộc máy local. Đổi A/B/C thành tên thật; cột Trạng thái chọn từ danh sách.
## Vai trò và điểm bàn giao
| Thành viên | Thế mạnh | Sở hữu | Nhận từ người khác | Bàn giao cho người khác |
| --- | --- | --- | --- | --- |
| A | Backend Node.js | Next.js, Supabase Auth, chat UI, lịch sử, hồ sơ, theme, i18n, deploy Vercel | B: API stream tìm kiếm · C: API outfit | Cả đội: URL công khai, project Supabase |
| B | Backend Python (FastAPI) | Agent, connector, kho sản phẩm, xếp hạng, so sánh giá, job cloud, deploy agent | A: project Supabase · C: embedding ảnh, luật phối đồ | A: API contract + endpoint stream |
| C | AI/ML, xử lý ảnh | Tách món, thư viện hình nhân, shuffle combo, render, embedding ảnh | B: ứng viên sản phẩm từ pipeline tìm kiếm | A: API outfit · B: embedding ảnh |
B có nhiều việc nhất (15), nên C làm cùng B phần so sánh giá và tool outfit (B10, B11). Vì chưa ai chuyên frontend, A dựng UI bằng shadcn/ui; từ 05/12 cả B và C cùng kiểm thử giao diện trên điện thoại.
## Việc chung cả đội
| Mã | Việc | Hạn | Xong khi | Phụ thuộc | Trạng thái |
| --- | --- | --- | --- | --- | --- |
| G1 | Chốt API contract Node ↔ Python (OpenAPI) + dữ liệu giả | 24/11 | File OpenAPI trong repo; hai phía chạy được bằng mock | — | Chưa bắt đầu |
| G2 | Đọc thể lệ, trả lời câu hỏi mục 14.4 | 24/11 | Rõ về dữ liệu thu thập, credit, thời lượng pitch | — | Chưa bắt đầu |
| G3 | Viết 30 câu kiểm thử + 5 ảnh outfit mẫu | 25/11 | File kiểm thử trong repo, có kết quả mong đợi | — | Chưa bắt đầu |
| G4 | Kiểm tra "tắt máy vẫn chạy" | 04/12 | Tắt cả 3 laptop, chạy trọn kịch bản demo trên URL công khai | A2, B2, B4 | Chưa bắt đầu |
| G5 | Slide pitch: sản phẩm, kinh doanh, dữ liệu cá nhân | 06/12 | Mỗi người có phần trình bày của mình | B15, C12 | Chưa bắt đầu |
| G6 | Tập pitch 2 lần + quay video dự phòng | 07/12 | Video 3 phút quay trên URL công khai | G5 | Chưa bắt đầu |
## A — Node.js: web, tài khoản, giao diện
| Mã | Việc | Hạn | Xong khi | Phụ thuộc | Trạng thái |
| --- | --- | --- | --- | --- | --- |
| A1 | Khung Next.js + Tailwind + shadcn/ui, design token sáng/tối | 25/11 | Có URL Vercel công khai; push main tự deploy | — | Chưa bắt đầu |
| A2 | Supabase: Auth Google + email, bảng users/profiles/conversations/messages, phân quyền theo dòng | 26/11 | Đăng nhập được trên URL công khai | A1 | Chưa bắt đầu |
| A3 | Chế độ khách + quota bằng Upstash Redis | 26/11 | Hết lượt thì nhắc đăng nhập | A2 | Chưa bắt đầu |
| A4 | Khung chat stream qua BFF | 28/11 | Stream chữ + thẻ từ mock, sau đó từ agent thật | G1 | Chưa bắt đầu |
| A5 | Thẻ sản phẩm, carousel, chip tiêu chí | 29/11 | Tick chip thì thứ tự kết quả đổi | A4 | Chưa bắt đầu |
| A6 | Lịch sử hội thoại: nhóm, đổi tên, ghim, xóa, gộp khi đăng nhập | 30/11 | Mở lại hội thoại không phải tìm lại | A2 | Chưa bắt đầu |
| A7 | Trang "Xem tất cả" | 30/11 | Lọc, sắp xếp, cuộn vô hạn | B9 | Chưa bắt đầu |
| A8 | Hồ sơ + onboarding 3 câu (số đo, size, phong cách) | 02/12 | Agent đọc được hồ sơ từ Supabase | A2 | Chưa bắt đầu |
| A9 | Studio outfit: upload, chip khóa/mở món, combo, ảnh render, danh sách mua | 03/12 | Chạy trọn luồng mục 4.1 trên URL công khai | C9 | Chưa bắt đầu |
| A10 | Tiếng Việt / tiếng Anh | 03/12 | Toàn bộ chữ UI qua next-intl | A1 | Chưa bắt đầu |
| A11 | Health check + cảnh báo uptime cho web | 04/12 | Có cảnh báo khi web sập | A1 | Chưa bắt đầu |
| A12 | Trạng thái tải / rỗng / lỗi, kiểm thử 390 px | 05/12 | Không vỡ bố cục cả sáng và tối | A9 | Chưa bắt đầu |
| A13 | Theme kiểu Messenger (P1) | 05/12 | 8–10 theme + chọn màu, lưu theo hội thoại | A6 | Chưa bắt đầu |
## B — Python: agent, dữ liệu, hạ tầng backend
| Mã | Việc | Hạn | Xong khi | Phụ thuộc | Trạng thái |
| --- | --- | --- | --- | --- | --- |
| B1 | Đăng ký Shopee, Lazada affiliate và ACCESSTRADE | 24/11 | Đã nộp hồ sơ; theo dõi mỗi ngày | — | Chưa bắt đầu |
| B2 | Deploy FastAPI lên Railway/Render chế độ luôn bật, secrets trên cloud | 25/11 | /health trả 200 từ URL công khai | — | Chưa bắt đầu |
| B3 | Schema products + pgvector trên Supabase, interface connector | 26/11 | Có bảng products, product_groups, events | A2 | Chưa bắt đầu |
| B4 | Job thu thập/đồng bộ kho 3–5k sản phẩm chạy bằng cron trên cloud | 27/11 | Kho có 20–30 danh mục, không cần máy nào bật | B3 | Chưa bắt đầu |
| B5 | Connector local brand Haravan/Shopify | 28/11 | 5–10 brand đồng bộ định kỳ | B3 | Chưa bắt đầu |
| B6 | Hiểu ý định → JSON + câu hỏi làm rõ | 28/11 | Parse đúng ít nhất 27/30 câu kiểm thử | G3 | Chưa bắt đầu |
| B7 | Tìm song song, timeout 5 giây mỗi nguồn, cache Redis | 29/11 | Một nguồn lỗi không chặn kết quả | B4 | Chưa bắt đầu |
| B8 | Lọc liên quan, rerank, xếp hạng theo chip | 30/11 | ≥ 8/10 kết quả đầu đúng loại — cổng G1 | B7 | Chưa bắt đầu |
| B9 | Endpoint stream cho BFF đúng contract | 30/11 | A gọi được từ URL công khai | G1 | Chưa bắt đầu |
| B10 | Gom so sánh giá giữa các sàn (cùng C) | 02/12 | Thẻ so sánh giá hiện cho hàng có thương hiệu | C5 | Chưa bắt đầu |
| B11 | Tool find_alternatives + compose_outfits (cùng C) | 03/12 | Trả 3–4 combo trong ngân sách | C6 | Chưa bắt đầu |
| B12 | Nối API affiliate nào được duyệt | 04/12 | Link mua mang mã affiliate | B1 | Chưa bắt đầu |
| B13 | Langfuse + đo chi phí mỗi lượt, ghi bảng events | 03/12 | Có số chi phí/lượt thật cho slide | B9 | Chưa bắt đầu |
| B14 | Chạy 30 câu kiểm thử, sửa độ liên quan | 05/12 | Đạt tiêu chí mục 14.2 | B8 | Chưa bắt đầu |
| B15 | Job seed dữ liệu demo trên cloud + số liệu cho pitch | 06/12 | Bảng số cho mục 13.2 từ dữ liệu thật | B13 | Chưa bắt đầu |
## C — AI/ML: ảnh, hình nhân, outfit
| Mã | Việc | Hạn | Xong khi | Phụ thuộc | Trạng thái |
| --- | --- | --- | --- | --- | --- |
| C1 | Thử Nano Banana 2.1, FASHN và 1 model mã nguồn mở trên Hugging Face — chỉ qua API cloud | 25/11 | Chọn hướng try-on, có ảnh so sánh | — | Chưa bắt đầu |
| C2 | Sinh thư viện 16–24 hình nhân, lưu Supabase Storage + bảng mannequins | 26/11 | Ảnh mở được qua URL công khai | C1, A2 | Chưa bắt đầu |
| C3 | Ánh xạ chiều cao/cân nặng/size → hình nhân | 27/11 | Hàm chọn hình nhân gần nhất | C2 | Chưa bắt đầu |
| C4 | Tách món từ ảnh mẫu bằng vision LLM | 28/11 | JSON món + thuộc tính đúng trên 5 ảnh mẫu | G3 | Chưa bắt đầu |
| C9 | API contract outfit + dữ liệu giả cho A | 29/11 | A dựng được Studio outfit bằng mock | G1 | Chưa bắt đầu |
| C5 | Tách nền + embedding ảnh sản phẩm, chạy như job cloud | 30/11 | Embedding ảnh có trong bảng products | B4 | Chưa bắt đầu |
| C6 | Luật phối đồ + shuffle combo kèm lý do | 02/12 | 3–4 combo hợp màu, hợp dịp, trong ngân sách | C4, B8 | Chưa bắt đầu |
| C7 | Ảnh ghép flat-lay xem trước | 02/12 | Combo hiện ảnh ghép dưới 3 giây | C6 | Chưa bắt đầu |
| C8 | render_outfit + cache + timeout, lỗi thì trả flat-lay | 03/12 | Ảnh trên hình nhân lưu trên Storage | C1, C3 | Chưa bắt đầu |
| C10 | Đo thời gian render, gắn nhãn "ảnh minh họa AI" | 04/12 | ≤ 40 giây từ lúc chọn combo | C8 | Chưa bắt đầu |
| C11 | Render sẵn các combo của kịch bản demo | 05/12 | Ảnh nằm sẵn trong cache trên cloud | C8 | Chưa bắt đầu |
| C12 | Phần AI trong slide | 06/12 | 2–3 slide có ảnh trước/sau | C11 | Chưa bắt đầu |
