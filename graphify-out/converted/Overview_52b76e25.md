<!-- converted from Overview.docx -->

# MOMO AI Agent — Bản đặc tả sản phẩm (Hackathon MVP)
Nov 23, 2026 ·
## 1. Tổng quan
MOMO AI Agent là trợ lý mua sắm dạng chat trên web: người dùng mô tả món đồ bằng ngôn ngữ tự nhiên, agent tìm cùng lúc trên Shopee, Lazada, Tiki, TikTok Shop và website của local brand, rồi trả về những món đúng nhất kèm so sánh giá giữa các sàn. Tính năng thứ hai là phối outfit mới từ một ảnh outfit mẫu và cho xem thử trên hình nhân có số đo tương đương người dùng.
| Hạng mục | Thông tin đã chốt |
| --- | --- |
| Bối cảnh | Hackathon — cần một bản demo chạy thật, mượt, thuyết phục |
| Thời gian | 2 tuần (dự kiến nộp quanh 07/12/2026) |
| Đội | 3 người: AI/ML + xử lý ảnh, Backend Node.js, Backend Python (FastAPI). Chưa ai chuyên frontend |
| Nền tảng | Web app responsive (dùng tốt trên điện thoại qua trình duyệt) |
| Ràng buộc đề bài | Web app không được phụ thuộc máy local của nhóm: mọi thành phần chạy trên cloud (mục 7.1) |
| Tiêu chí chấm nặng nhất | Demo & trải nghiệm UX; tính khả thi kinh doanh |
| Ngân sách AI | Chưa chốt — sẵn sàng chi nếu xứng đáng (xem mục 8) |
Một câu chốt cho cả dự án: vì giám khảo chấm UX và kinh doanh, ưu tiên số 1 là luồng tìm–so sánh–mua chạy mượt và đúng; tính năng phối đồ là điểm "wow" thứ hai, làm sau khi luồng chính đã ổn.
## 2. Phạm vi
Trong 2 tuần, MVP tập trung vào một luồng tìm–so sánh–bấm mua hoàn chỉnh cho ngành thời trang, cộng một luồng phối outfit chạy được trên hình nhân. Các ý tưởng còn lại được xếp vào "nên có" để làm nếu còn thời gian.
Phải có (P0) — thiếu là không demo được
- Chat tiếng Việt tự nhiên để tìm sản phẩm; agent hỏi lại tối đa 1 câu khi thiếu thông tin quan trọng (size, giới tính, ngân sách)
- Tìm đồng thời trên ít nhất 3 sàn + 5–10 website local brand, kết quả luôn là sản phẩm thật có link mua
- Chip tiêu chí: Rẻ nhất / Cao cấp, Đánh giá cao, Bán chạy — tick trên UI hoặc nói trong chat
- Top 5–10 gợi ý trong chat + nút "Xem tất cả" mở trang lưới có lọc/sắp xếp
- So sánh giá khi cùng một sản phẩm có ở nhiều sàn
- Phối outfit từ ảnh mẫu → 1 ảnh outfit mới trên hình nhân theo chiều cao + cân nặng hoặc size S–XL, kèm link mua từng món
- Lịch sử hội thoại, sáng/tối, Việt/Anh, đăng nhập Google + email/mật khẩu + chế độ khách
- Chạy hoàn toàn trên cloud qua một URL công khai: tắt cả máy của nhóm thì app vẫn tìm, phối đồ và đăng nhập được (yêu cầu đề bài)
Nên có (P1) — làm sau khi P0 ổn
- Theme tùy chỉnh theo từng cuộc trò chuyện kiểu Messenger
- Tủ đồ cá nhân (upload đồ đã có) để phối cùng sản phẩm trên sàn
- Số đo 3 vòng và mặc thử lên ảnh toàn thân của chính người dùng (cần quy trình đồng ý riêng, xem mục 12)
- Tìm bằng ảnh (chụp một món đồ → tìm món tương tự)
Ngoài phạm vi hackathon
- Giỏ hàng chung, thanh toán hay đặt hàng hộ trong app — người dùng luôn mua trên sàn/website gốc
- App mobile native, shop trên Facebook/Instagram, cửa hàng offline gần tôi
- Tích hợp ví MoMo ("MOMO" được hiểu là tên dự án)
## 3. Tính năng 1 — Agent tìm sản phẩm đa sàn
Nguyên tắc cốt lõi: độ liên quan là cổng bắt buộc, các tiêu chí người dùng chọn chỉ sắp xếp lại bên trong tập đã liên quan. Tick "Rẻ nhất" không bao giờ được đẩy một món sai loại lên đầu chỉ vì nó rẻ.
### 3.1 Đầu vào và hiểu ý định
- Người dùng gõ tự do, ví dụ "áo khoác bomber nam màu rêu, dưới 500k, đánh giá cao".
- LLM trích ra một JSON có cấu trúc: danh mục, từ khóa tiếng Việt + tiếng Anh, thuộc tính (màu, chất liệu, kiểu dáng, giới tính, size), khoảng giá, tiêu chí ưu tiên, sàn muốn loại trừ.
- Thiếu thông tin làm đổi hẳn kết quả (nam/nữ, size) → hỏi lại 1 câu kèm chip trả lời nhanh; thiếu thông tin phụ → cứ tìm và nói rõ giả định.
- Tin nhắn tiếp theo tinh chỉnh truy vấn cũ ("rẻ hơn chút", "màu đen thôi") chứ không tìm lại từ đầu.
### 3.2 Tiêu chí người dùng chọn
| Chip trên UI | Câu nói tương đương | Ảnh hưởng lên xếp hạng |
| --- | --- | --- |
| Rẻ nhất | "rẻ thôi", "tiết kiệm" | Ưu tiên giá thực trả thấp (đã trừ giảm giá) |
| Cao cấp | "xịn", "hàng hiệu" | Ưu tiên giá cao, shop Mall/chính hãng, local brand |
| Đánh giá cao | "review tốt", "uy tín" | Điểm sao đã hiệu chỉnh theo số lượt đánh giá |
| Bán chạy | "nhiều người mua", "hot" | Số lượt bán (thang log) |
| Khoảng giá (thanh trượt) | "dưới 500k" | Lọc cứng, không phải xếp hạng |
| Chọn sàn | "chỉ Shopee" | Lọc cứng |
Rẻ nhất và Cao cấp loại trừ nhau; các chip còn lại có thể bật cùng lúc. Không tick gì → mặc định cân bằng cả ba yếu tố.
### 3.3 Xếp hạng
Bước 1 lọc theo độ liên quan R (embedding + LLM chấm lại top 50); món có R dưới ngưỡng bị loại. Bước 2 xếp các món còn lại theo:
\text{score} = R \cdot \left( w_p \, S_{gi\acute{a}} + w_r \, \frac{C \cdot m + \sum \text{sao}}{C + n} + w_s \, \frac{\log(1+\text{đã bán})}{\log(1+\text{max đã bán})} \right)
Trong đó n là số lượt đánh giá, m là điểm trung bình cả danh mục, C khoảng 20 — để một món 5 sao với 2 đánh giá không vượt món 4,8 sao với 3.000 đánh giá. Trọng số w thay đổi theo chip đang bật (ví dụ bật "Bán chạy" → w_s = 0,6).
### 3.4 So sánh giá giữa các sàn
- Gom các tin đăng là cùng một sản phẩm: cùng thương hiệu/model + tên gần giống (embedding) + ảnh gần giống (perceptual hash hoặc CLIP).
- Hiển thị 1 thẻ: "Từ 189.000đ ở Tiki · 205.000đ ở Shopee · 2 nơi khác".
- Chỉ gom khi độ trùng rất cao. Đồ thời trang không thương hiệu rất khó gom đúng, nên thay bằng nhãn "mẫu tương tự" thay vì khẳng định là cùng một sản phẩm.
### 3.5 Hiển thị kết quả
- Trong chat: một câu tóm tắt + 5–10 thẻ sản phẩm. Mỗi thẻ: ảnh, tên, giá hiện tại + giá gốc, logo sàn, sao + số đánh giá, đã bán, tên shop + nhãn Mall/chính hãng, 1 dòng "vì sao gợi ý", nút "Mua trên …" và nút "Phối đồ với món này".
- "Xem tất cả N kết quả": trang lưới đầy đủ với bộ lọc bên trái, sắp xếp, cuộn vô hạn, tùy chọn gom theo sàn.
- Giá luôn kèm "cập nhật X phút trước"; giá cuối cùng là giá trên sàn.
- Không có kết quả → agent nới tiêu chí (bỏ màu, nâng trần giá 10–20%) và nói rõ đã nới gì.
- LLM không bao giờ tự viết giá, link hay số sao: mọi con số trên thẻ đến từ dữ liệu nguồn.
## 4. Tính năng 2 — Phối outfit từ ảnh mẫu và mặc thử trên hình nhân
Người dùng đưa một ảnh outfit họ thích, agent tách từng món, giữ những món họ muốn giữ, "xáo" các món còn lại từ tủ đồ của họ và từ sản phẩm trên sàn, rồi trả về 1 ảnh bộ outfit mới trên hình nhân có vóc dáng tương đương người dùng kèm link mua từng món và tổng giá.
### 4.1 Luồng sử dụng
- Upload ảnh outfit mẫu (kéo thả, dán, hoặc chọn từ thẻ sản phẩm "Phối đồ với món này").
- Vision LLM tách các món: áo, áo khoác, quần/váy, giày, túi, phụ kiện; mỗi món có loại, màu, chất liệu, phom, phong cách. UI hiển thị các món dạng chip để người dùng sửa nếu nhận sai.
- Người dùng bấm khóa món muốn giữ và đặt ràng buộc: ngân sách cho phần còn lại, dịp mặc (đi làm, đi chơi, hẹn hò), ưu tiên đồ trong tủ hay đồ mới.
- Agent tìm ứng viên cho từng món chưa khóa: trước hết trong tủ đồ của người dùng, sau đó trên sàn (dùng lại pipeline mục 3).
- "Shuffle" sinh 3–4 combo theo luật phối đồ: hài hòa màu (tương phản/tương đồng), cùng mức trang trọng, phù hợp dịp, tổng giá trong ngân sách. LLM chấm và viết 1 dòng lý do cho mỗi combo. Combo hiển thị dạng ảnh ghép phẳng (flat-lay) — rẻ và nhanh.
- Người dùng chọn 1 combo → render ảnh trên hình nhân (mục 4.3). Chỉ bước này tốn tiền model ảnh.
- Kết quả: ảnh outfit, danh sách món (đồ trong tủ gắn nhãn "Đã có", đồ mới có nút mua), tổng giá phải mua thêm, nút "Đổi món này", "Shuffle lại", "Lưu outfit", "Chia sẻ".
### 4.2 Thông tin cơ thể người dùng
| Cách nhập | Mức | Dùng để làm gì |
| --- | --- | --- |
| Chọn size S/M/L/XL | P0 | Nhanh nhất; ánh xạ sang vóc dáng trung bình của size đó |
| Chiều cao + cân nặng | P0 | Chọn hình nhân gần nhất; gợi ý size theo bảng size của shop |
| Số đo 3 vòng | P1 | Chọn dáng người chính xác hơn (quả lê, đồng hồ cát…) |
| Ảnh toàn thân | P1 | Mặc thử lên chính người dùng; cần đồng ý riêng, tự xóa sau 24 giờ |
Thông tin này lưu trong hồ sơ, nhập một lần. UI không hiển thị BMI hay nhãn kiểu "thừa cân" — chỉ hiển thị hình nhân.
### 4.3 Cách tạo ảnh trên hình nhân
- Thư viện hình nhân dựng sẵn: sinh trước khoảng 16–24 ảnh hình nhân không mặt, dáng đứng thẳng, nền trung tính (2 giới × 3 chiều cao × 3–4 vóc dáng). Người dùng được ghép với hình nhân gần nhất. Cách này nhất quán, nhanh và không tốn tiền mỗi lượt.
- Mặc đồ lên hình nhân — hướng chính: model chỉnh sửa ảnh nhận nhiều ảnh đầu vào (hình nhân + 3–5 ảnh sản phẩm) trong 1 lần gọi, mặc cả bộ kể cả giày và phụ kiện.
- Hướng dự phòng: model virtual try-on chuyên dụng cho áo và quần (giữ họa tiết tốt hơn), thường mỗi lần gọi chỉ mặc 1 món nên cần gọi nối tiếp. Chi tiết nhà cung cấp và giá ở mục 8.
- Tiền xử lý ảnh sản phẩm: tách nền, chọn ảnh chính diện không có người mẫu nếu có.
- Mục tiêu thời gian: dưới 40 giây từ lúc chọn combo; UI hiển thị từng bước đang chạy.
- Ảnh luôn gắn nhãn "Ảnh minh họa do AI tạo — độ vừa thực tế hãy xem bảng size của shop".
## 5. Giao diện
Giao diện là một ứng dụng chat ba vùng: thanh lịch sử bên trái, khung chat ở giữa, panel kết quả/outfit bên phải (trên điện thoại panel phải thành một sheet trượt lên). Giám khảo chấm UX nên mọi màn hình phải chạy tốt ở bề rộng 390 px.
| Thành phần | Đặc tả | Mức |
| --- | --- | --- |
| Khung chat | Trả lời dạng stream từng chữ; thẻ sản phẩm dạng carousel; chip gợi ý câu tiếp theo; đính kèm ảnh (kéo thả, dán, chụp); nút dừng, tạo lại, sao chép; hàng chip tiêu chí ngay trên ô nhập | P0 |
| Lịch sử tin nhắn | Nhóm theo Hôm nay / 7 ngày / Cũ hơn; tự đặt tên hội thoại bằng LLM; đổi tên, ghim, xóa, tìm kiếm. Khách: lưu tạm trên trình duyệt, gộp vào tài khoản khi đăng nhập | P0 |
| Sáng / tối | Mặc định theo hệ thống, có nút chuyển; nhớ lựa chọn | P0 |
| Ngôn ngữ | Tiếng Việt (mặc định) và tiếng Anh cho toàn bộ UI; agent trả lời theo ngôn ngữ người dùng đang gõ; giá luôn hiển thị VNĐ | P0 |
| Đăng nhập | Google; email + mật khẩu (xác minh email, quên mật khẩu); chế độ khách giới hạn khoảng 10 lượt tìm và 1 lượt outfit mỗi ngày, nhắc đăng nhập để lưu | P0 |
| Hồ sơ | Số đo/size, phong cách ưa thích, ngân sách mặc định, sàn ưu tiên; nhập qua 3 câu hỏi onboarding có thể bỏ qua | P0 |
| Theme kiểu Messenger | Mỗi cuộc trò chuyện có theme riêng: màu/gradient bong bóng chat, hình nền, emoji phản hồi nhanh, biệt danh cho agent. 8–10 theme có sẵn + chọn màu tùy ý; tự kiểm tra độ tương phản chữ; đồng bộ theo tài khoản | P1 |
| Trang "Xem tất cả" | Lưới sản phẩm, bộ lọc (giá, sàn, sao, đã bán), sắp xếp, cuộn vô hạn | P0 |
| Studio outfit | Ảnh mẫu + chip từng món (khóa/mở), 3–4 combo flat-lay, ảnh hình nhân, danh sách mua | P0 |
Các trạng thái phải thiết kế: đang tải (skeleton cho thẻ, tiến độ từng bước cho outfit), rỗng (gợi ý 4 câu mẫu), lỗi (một sàn không phản hồi vẫn hiện kết quả các sàn khác), hết lượt khách.
Theme kiểu Messenger làm bằng design token (biến CSS) ngay từ đầu: sáng/tối và theme cuộc trò chuyện chỉ là các bộ giá trị khác nhau của cùng bộ biến, nên thêm theme sau này gần như không tốn công.
## 6. Nguồn dữ liệu sản phẩm
Con đường chính thức và bền vững là API tiếp thị liên kết (affiliate) của từng sàn: vừa được phép lấy dữ liệu, vừa trả về link có hoa hồng — đây cũng chính là mô hình doanh thu (mục 13). Vấn đề là các chương trình này duyệt thủ công và có thể không kịp trong 2 tuần, nên cần đăng ký ngay hôm nay và song song chuẩn bị dữ liệu dự phòng cho demo.
| Nguồn | Cách lấy chính thức | Lưu ý | Phương án cho demo |
| --- | --- | --- | --- |
| Shopee | Shopee Affiliate Open API (GraphQL, ký HMAC-SHA256); đăng ký tại affiliate.shopee.vn, lấy App ID trong mục Open API | Duyệt thủ công; ở Brazil mất khoảng 5–15 ngày (nguồn) | Kho dữ liệu thu thập sẵn |
| Lazada | Lazada Affiliate API (Lazada Open Platform): tìm/feed sản phẩm + link affiliate | Cần tài khoản affiliate riêng, khác API nhà bán | Kho dữ liệu thu thập sẵn |
| TikTok Shop | API của ACCESSTRADE: tìm theo từ khóa tiêu đề, sắp theo số lượng bán, giá, hoa hồng | Cần tài khoản publisher ACCESSTRADE | Gọi trực tiếp nếu được duyệt |
| Tiki | Chưa tìm thấy API tìm sản phẩm công khai cho publisher; nền tảng developer của Tiki dành cho nhà bán | Hỏi qua mạng affiliate (ACCESSTRADE, Ecomobi) | Kho dữ liệu thu thập sẵn |
| Local brand trên Haravan | API products.json (cần token do chính shop cấp) | Tốt nhất xin phép brand — có đối tác thật là điểm cộng kinh doanh | Đồng bộ 5–10 brand |
| Local brand trên Shopify | Storefront có endpoint JSON công khai cho sản phẩm | Vẫn nên báo và xin phép brand | Đồng bộ định kỳ |
Chiến lược 2 tuần:
- Mỗi nguồn là một connector độc lập, cùng chuẩn hóa về một schema sản phẩm chung (mục 10). Agent chỉ biết schema chung, không biết sàn nào.
- Xây một kho sản phẩm thời trang đã lập chỉ mục khoảng 3.000–5.000 món trải đều 20–30 danh mục, để demo không phụ thuộc mạng hay API chưa duyệt. API nào duyệt kịp thì bật gọi trực tiếp và dùng kho làm cache.
- Nếu phải thu thập từ trang công khai cho demo: giới hạn số lượng, giãn tốc độ gọi, ghi rõ nguồn, không phân phối lại dữ liệu, và nói thẳng trong pitch rằng bản chạy thật sẽ dùng API affiliate chính thức. Kiểm tra thể lệ cuộc thi có cho phép dữ liệu thu thập hay không.
- Chọn trước 10–15 truy vấn demo và đảm bảo kho có kết quả đẹp cho từng câu.
## 7. Kiến trúc và công cụ
Kiến trúc chia đúng theo thế mạnh của đội: Node.js giữ phần web và tài khoản, Python giữ toàn bộ phần AI, và Supabase thay cho việc tự dựng database + auth + lưu ảnh.

kiến trúc · 4 lớp
Mọi việc AI nằm trong agent Python sau một lớp interface, nên đổi nhà cung cấp model hay thêm sàn mới không đụng tới giao diện.
| Lớp | Công cụ đề xuất | Vì sao | Phụ trách |
| --- | --- | --- | --- |
| Giao diện | Next.js (App Router) + TypeScript, Tailwind + shadcn/ui, Vercel AI SDK UI, next-intl, next-themes | Nhiều thành phần chat dựng sẵn, bù cho việc đội không có người chuyên frontend | Node.js |
| Backend (BFF) | Next.js Route Handlers (hoặc NestJS), Supabase Auth cho Google + email, rate limit bằng Redis | Ít code nhất cho đăng nhập, lịch sử, quota khách | Node.js |
| Agent | FastAPI, Pydantic cho output có cấu trúc, httpx async gọi các nguồn song song, SDK Gemini bọc sau interface | Python mạnh nhất về AI và xử lý ảnh | Python |
| Dữ liệu | Supabase Postgres + pgvector, Redis (Upstash) cache, Supabase Storage hoặc Cloudflare R2 cho ảnh | Một nhà cung cấp, có gói miễn phí | Python + Node.js |
| Xử lý ảnh | rembg/SAM tách nền, CLIP/SigLIP embedding ảnh (gom sản phẩm, tìm bằng ảnh), Pillow ghép flat-lay | Chạy được trên CPU, không tốn API | AI/ML |
| Triển khai | Vercel (web), Railway/Render/Fly.io (FastAPI), Supabase | Deploy trong ngày, có URL công khai cho giám khảo | Node.js |
| Quan sát | Langfuse (log prompt, độ trễ, chi phí mỗi lượt), Sentry | Biết ngay khi demo sắp hỏng và có số liệu chi phí cho phần kinh doanh | Python |
| Làm việc nhóm | GitHub + Projects, Figma/Excalidraw cho wireframe, Bruno/Postman cho API | Thống nhất hợp đồng API ngay ngày đầu | Cả đội |
### 7.1 Chạy hoàn toàn trên cloud (yêu cầu đề bài)
Bài kiểm tra cuối cùng: tắt cả 3 laptop, giám khảo vẫn mở URL, đăng nhập, tìm sản phẩm và phối outfit được. Mọi thành phần dưới đây phải chạy trên dịch vụ cloud ngay từ ngày đầu, không để đến cuối mới "đưa lên mạng".
| Thành phần | Chạy ở đâu | Không được làm |
| --- | --- | --- |
| Web + BFF | Vercel, tự deploy khi push nhánh main | Demo bằng npm run dev trên laptop |
| Agent FastAPI | Railway / Render / Fly.io, chế độ luôn bật | Mở tunnel (ngrok) từ máy cá nhân |
| CSDL, đăng nhập, ảnh | Supabase (Postgres + pgvector, Auth, Storage) | SQLite hay file JSON trong máy |
| Kho sản phẩm và đồng bộ giá | Job định kỳ trên GitHub Actions cron hoặc cron của Railway, ghi thẳng vào Supabase | Chạy script trên máy rồi copy dữ liệu lên |
| Model AI | API cloud (Gemini, FASHN, Vertex AI) hoặc Hugging Face Inference/Space | Chạy model bằng GPU trên máy cá nhân |
| Embedding ảnh, tách nền | Chạy trong agent service hoặc job cloud (CPU đủ dùng) | Xử lý trước trên laptop rồi upload |
| Thư viện hình nhân, ảnh render | Supabase Storage hoặc Cloudflare R2 | Thư mục ảnh local |
| Cache, rate limit | Upstash Redis | Redis cài trên máy |
| API key, bí mật | Biến môi trường trên Vercel/Railway; .env.example trong repo | Key chỉ nằm trong máy một người |
- CI/CD: push nhánh main → tự deploy; mỗi pull request có bản preview riêng để cả đội thử.
- Giám sát: endpoint /health cho web và agent, cộng dịch vụ uptime (UptimeRobot, Better Stack) báo khi sập.
- Khởi động nguội: gói miễn phí của một số nền tảng tự ngủ khi không có truy cập, lần gọi đầu rất chậm. Chọn gói luôn bật (thường vài USD mỗi tháng) hoặc đặt ping định kỳ, và kiểm tra lại điều khoản gói đã chọn.
- Tái tạo được: README ghi cách deploy từ repo; bất kỳ thành viên nào cũng deploy lại được mà không cần máy của người khác. Dữ liệu demo được nạp bằng một job seed chạy trên cloud.
## 8. Lựa chọn AI và ngân sách
Khuyến nghị hướng Cân bằng, khoảng 0,7–1 triệu đồng cho cả 2 tuần: dùng gói miễn phí khi phát triển với dữ liệu giả, chỉ trả tiền cho model ảnh và cho LLM trong tuần cuối/ngày demo. Đây là mức đáng chi vì ảnh outfit là khoảnh khắc "wow" của bài thi, và model miễn phí tự host thường chậm, xếp hàng, dễ hỏng đúng lúc trình diễn.
| Hướng | LLM cho agent | Model ảnh outfit | Ước tính 2 tuần | Đánh đổi |
| --- | --- | --- | --- | --- |
| Tiết kiệm | Gemini Flash gói miễn phí | Model try-on mã nguồn mở (IDM-VTON, CatVTON) trên Hugging Face Space | 0–100 nghìn đồng | Giới hạn lượt gọi, chờ hàng đợi GPU, chỉ mặc áo/quần; dữ liệu gói miễn phí có thể được Google dùng để cải thiện sản phẩm |
| Cân bằng (khuyến nghị) | Gemini 3.6 Flash trả phí (1,50 USD / 7,50 USD mỗi 1 triệu token vào/ra) | Nano Banana 2.1 ghép cả bộ (3,36 cent/ảnh 1K) + FASHN v1.6 dự phòng cho áo/quần (0,075 USD/ảnh) | 0,7–1 triệu đồng | Ổn định, nhanh, mặc được giày và phụ kiện; cần thẻ thanh toán quốc tế |
| Chất lượng cao | Như trên | Thêm Vertex AI Virtual Try-On (0,06 USD/ảnh) hoặc Nano Banana Pro cho ảnh trình diễn | 1,5–3 triệu đồng | Đẹp nhất; Vertex cần tài khoản Google Cloud có billing, model virtual-try-on-001 đã có lịch ngừng vào 15/03/2027 |
Cách ước tính hướng Cân bằng (tỷ giá giả định khoảng 26.000đ/USD): khoảng 300 ảnh outfit × 3,36 cent ≈ 10 USD; 100 lượt FASHN × 0,075 USD ≈ 7,5 USD; LLM trả phí cho khoảng 1.000 lượt tìm ≈ 10–20 USD. Cộng lại 28–38 USD.
Chi phí trên mỗi lượt (dùng cho phần kinh doanh): một lượt tìm khoảng 300–500đ (1–2 lần gọi LLM, chấm lại 50 sản phẩm); một lượt render outfit khoảng 900–2.000đ kể cả lần thử lại.
Lưu ý:
- Giá model thay đổi rất nhanh: bảng giá Gemini API ghi một số model tăng giá từ 01/12/2026 — đúng giữa kỳ hackathon. Kiểm tra lại giá ngày bắt đầu và đặt giới hạn chi tiêu.
- Bọc mọi model sau một interface (LLMProvider, ImageProvider) để đổi nhà cung cấp bằng 1 dòng cấu hình.
- Không gửi ảnh người dùng thật lên gói miễn phí.
- Cache kết quả render theo (hình nhân, tập sản phẩm): cùng combo không render hai lần. Render sẵn các combo trong kịch bản demo.
## 9. Workflow của agent
Mỗi câu tìm kiếm đi qua một đường ống cố định; LLM chỉ làm hai việc nó giỏi nhất là hiểu câu hỏi và chấm độ liên quan, còn gọi nguồn, gom và xếp hạng là code thường — nhanh, rẻ, không bịa.

luồng xử lý một câu tìm kiếm · 8 bước, 1 rẽ nhánh
Một nguồn quá thời gian không chặn cả luồng: kết quả của các nguồn còn lại vẫn được trả về, kèm ghi chú nguồn nào bị thiếu. Luồng phối outfit đi theo 7 bước ở mục 4.1 và dùng lại nguyên đường ống tìm kiếm này để tìm ứng viên cho từng món.
Các tool agent được gọi (function calling):
| Tool | Đầu vào → Đầu ra |
| --- | --- |
| search_products | truy vấn có cấu trúc + bộ lọc → danh sách sản phẩm đã xếp hạng |
| get_product | id → chi tiết, bảng size, ảnh |
| compare_prices | id nhóm → giá của cùng sản phẩm ở các sàn |
| get_user_profile | → size, số đo, phong cách, ngân sách mặc định |
| decompose_outfit | ảnh → danh sách món + thuộc tính |
| find_alternatives | món + ràng buộc → ứng viên từ tủ đồ và từ sàn |
| compose_outfits | món đã khóa + ứng viên → 3–4 combo có lý do |
| render_outfit | hình nhân + danh sách sản phẩm → URL ảnh |
Tool trả về dữ liệu có cấu trúc để UI tự vẽ thẻ sản phẩm; LLM chỉ viết câu dẫn và lý do gợi ý. Mô tả sản phẩm từ sàn được coi là dữ liệu, không phải lệnh, để chống chèn prompt qua tiêu đề sản phẩm.
## 10. Mô hình dữ liệu
Bảng products là trung tâm: mọi connector đều ghi về cùng một schema, nên thêm sàn mới chỉ là viết thêm một connector.
| Bảng | Trường chính | Ghi chú |
| --- | --- | --- |
| users | id, email, provider (google / email / guest), created_at | Supabase Auth quản lý |
| profiles | user_id, gender, height_cm, weight_kg, size, bust/waist/hip (tùy chọn), styles[], default_budget, preferred_sources[], locale, color_mode | Số đo là dữ liệu cá nhân, chỉ chủ tài khoản đọc được (row-level security) |
| conversations | id, user_id, title, pinned, theme (JSON: màu, nền, emoji, biệt danh agent), updated_at | Theme kiểu Messenger lưu theo từng cuộc trò chuyện |
| messages | id, conversation_id, role, content, parts (JSON: thẻ sản phẩm, outfit, chip), created_at | Lưu kết quả tool để mở lại lịch sử không phải tìm lại |
| products | id, source, external_id, title, brand, category, attributes (JSON), price, original_price, currency, rating, rating_count, sold_count, shop_name, shop_badge, url, affiliate_url, images[], text_embedding, image_embedding, fetched_at | Khóa duy nhất (source, external_id); fetched_at để hiển thị "cập nhật X phút trước" |
| product_groups | id, product_ids[], match_confidence | Kết quả gom cùng sản phẩm giữa các sàn |
| wardrobe_items | id, user_id, image_url, category, attributes, image_embedding | Tủ đồ cá nhân (P1) |
| mannequins | id, gender, height_band, body_shape, image_url | Thư viện hình nhân dựng sẵn |
| outfits | id, user_id, source_image_url, items (JSON: product_id hoặc wardrobe_id, locked), mannequin_id, render_url, total_price | Render được cache theo (mannequin_id, tập sản phẩm) |
| events | id, user_id, type (search / click_out / render / share), payload, created_at | Số liệu cho phần kinh doanh: tỉ lệ bấm ra sàn, chi phí mỗi lượt |
## 11. Kế hoạch 2 tuần và chia việc
Kế hoạch có hai cổng cứng: đến 30/11 luồng tìm kiếm phải chạy trọn từ chat đến thẻ sản phẩm, và từ 04/12 ngừng thêm tính năng để còn 3 ngày đánh bóng và tập pitch.

kế hoạch 2 tuần · 3 người × 4 giai đoạn, 2 cổng
Nếu trượt G1, cắt theo thứ tự: theme Messenger → so sánh giá giữa sàn → tủ đồ cá nhân; không cắt luồng outfit vì đó là điểm khác biệt khi demo.
Nhịp làm việc: standup 15 phút mỗi sáng; cuối mỗi giai đoạn demo nội bộ trên bản đã deploy (không demo trên máy cá nhân); hợp đồng API giữa Node và Python chốt ngay ngày đầu để hai phía làm song song bằng dữ liệu giả.
Việc cần làm ngay ngày đầu tiên:
- ☐ Đăng ký Shopee Affiliate (affiliate.shopee.vn) và yêu cầu quyền Open API
- ☐ Đăng ký Lazada Affiliate và tài khoản publisher ACCESSTRADE
- ☐ Tạo API key Gemini, tài khoản FASHN, đặt giới hạn chi tiêu
- ☐ Chọn 5–10 local brand thời trang dùng Haravan/Shopify và nhắn xin phép dùng dữ liệu
- ☐ Đọc thể lệ: có cho dùng dữ liệu thu thập, có bắt buộc deploy công khai, thời lượng pitch
- ☐ Viết 30 câu truy vấn kiểm thử + 5 ảnh outfit mẫu dùng xuyên suốt
Danh sách việc chi tiết của từng thành viên, kèm hạn và trạng thái: Phân công
## 12. Rủi ro và điều cần lưu ý
Hai rủi ro lớn nhất là API sàn không duyệt kịp và ảnh outfit hỏng ngay lúc demo; cả hai đều giảm được bằng kho dữ liệu riêng và render sẵn kịch bản demo.
| Rủi ro | Mức | Cách giảm |
| --- | --- | --- |
| API affiliate chưa duyệt trong 2 tuần | Cao | Đăng ký ngày đầu; kho sản phẩm riêng 3–5k món; kiến trúc connector cho phép bật API sau |
| Thu thập dữ liệu từ trang công khai vi phạm điều khoản sàn hoặc bị chặn | Cao | Chỉ dùng cho demo, số lượng nhỏ, không phân phối lại; bản thật dùng API chính thức; hỏi BTC trước |
| Agent trả về món không liên quan hoặc bịa giá/link | Cao | Cổng liên quan bắt buộc; mọi con số lấy từ dữ liệu nguồn; bộ 30 câu kiểm thử chạy lại sau mỗi thay đổi prompt |
| Ảnh outfit chậm, méo, sai màu | Trung bình | Hiển thị từng bước; timeout rồi trả ảnh flat-lay; render sẵn các combo trong kịch bản demo |
| Giá trên app lệch giá trên sàn | Trung bình | Hiển thị thời điểm cập nhật; ghi rõ giá cuối cùng theo sàn |
| Dữ liệu cá nhân: số đo, ảnh toàn thân | Trung bình | Xem đoạn ngay dưới bảng |
| Chi phí API tăng vọt do spam hoặc lặp vô hạn | Trung bình | Quota khách, rate limit theo IP, giới hạn chi tiêu trên tài khoản nhà cung cấp, cache |
| Đội không có người chuyên frontend | Trung bình | shadcn/ui + thành phần chat dựng sẵn; wireframe trước khi code; không tự vẽ component từ đầu |
| Chèn prompt qua tiêu đề/mô tả sản phẩm | Thấp | Coi nội dung sàn là dữ liệu; LLM không được gọi tool theo chỉ dẫn nằm trong dữ liệu |
| Mạng yếu hoặc dịch vụ sập ngày demo | Thấp | Video demo dự phòng; dữ liệu và ảnh render của kịch bản chính đã nằm sẵn trên cloud (Supabase + cache) |
Dữ liệu cá nhân. Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 có hiệu lực từ 01/01/2026, và Nghị định 356/2025/NĐ-CP xếp hình ảnh cá nhân vào dữ liệu cơ bản, xếp tình trạng sức khỏe và dữ liệu sinh trắc học vào dữ liệu nhạy cảm. Vì vậy: xin đồng ý rõ ràng, ghi mục đích trước khi lấy số đo hay ảnh toàn thân; cho người dùng xem và xóa dữ liệu của mình; tự xóa ảnh toàn thân sau 24 giờ; không gửi ảnh người dùng lên dịch vụ có thể dùng dữ liệu để huấn luyện. Đây không phải tư vấn pháp lý; nếu đi tiếp thành sản phẩm thật thì nên hỏi luật sư. Trong pitch, nêu điểm này chủ động sẽ ghi điểm phần khả thi.
## 13. Đề xuất bổ sung và mô hình kinh doanh
Vì giám khảo chấm nặng tính khả thi kinh doanh, bản đặc tả cần trả lời được câu "tiền đến từ đâu" bằng con số, kể cả khi con số chưa đẹp.
### 13.1 Mô hình doanh thu
- Hoa hồng affiliate (nguồn chính): mỗi lần người dùng bấm "Mua trên …" và đặt hàng, app nhận hoa hồng từ sàn. Một nguồn bên thứ ba ghi Shopee Việt Nam trả khoảng 1–2% mỗi đơn; tỷ lệ thực tế phụ thuộc ngành hàng và chiến dịch, cần xác nhận khi được duyệt.
- Đối tác local brand: phí hiển thị ưu tiên có gắn nhãn "Tài trợ", hoặc hoa hồng cao hơn sàn vì brand nhận đơn trực tiếp. Không bao giờ để tài trợ vượt qua cổng liên quan.
- Gói Premium: nhiều lượt render outfit hơn, mặc thử lên ảnh chính mình, báo giảm giá không giới hạn.
- Bối cảnh thị trường: theo báo cáo ACCESSTRADE 2025, thị trường affiliate Việt Nam tăng 30 lần giai đoạn 2022–2024, đạt 700 triệu – 1 tỷ USD.
### 13.2 Phép tính đơn vị (đưa vào slide)
| Chỉ số | Giả định | Kết quả |
| --- | --- | --- |
| Hoa hồng mỗi đơn | Đơn trung bình 300.000đ × 1,5% | 4.500đ |
| Doanh thu mỗi lượt tìm | Cứ 20 lượt tìm có 1 đơn | 225đ |
| Chi phí AI mỗi lượt tìm | Mục 8 | 300–500đ |
Với giả định này, mỗi lượt tìm đang lỗ. Đây là điểm nên nói thẳng với giám khảo kèm lộ trình đưa chi phí xuống dưới 100đ: model rẻ hơn cho bước hiểu ý định, cache truy vấn phổ biến, chỉ chấm lại bằng LLM khi embedding không chắc chắn, cộng doanh thu từ local brand và Premium. Thay các giả định bằng số đo thật từ bảng events trước ngày pitch.
### 13.3 Tính năng nên bổ sung
| Đề xuất | Vì sao đáng làm | Khi nào |
| --- | --- | --- |
| Gợi ý size theo bảng size của từng shop | Dùng lại số đo đã có; giảm đổi trả — một lý do mua thật | Hackathon nếu còn thời gian |
| Chia sẻ outfit thành ảnh/link | Kênh lan truyền miễn phí; link chia sẻ mang mã affiliate | Hackathon nếu còn thời gian |
| Nhãn uy tín shop (Mall, chính hãng, tỉ lệ phản hồi) | Người Việt lo hàng giả; tăng niềm tin vào gợi ý | Hackathon (dữ liệu đã có) |
| Wishlist + báo khi giảm giá | Kéo người dùng quay lại; cần theo dõi giá định kỳ | Sau hackathon |
| Tìm bằng ảnh | Embedding ảnh đã làm cho việc gom sản phẩm | Sau hackathon |
| Gắn voucher/mã giảm giá hiện có | So sánh "giá sau voucher" mới là so sánh thật | Sau hackathon |
| Ghi nhớ phong cách theo lịch sử | Gợi ý cá nhân hóa hơn sau mỗi lần dùng | Sau hackathon |
## 14. Kịch bản demo, tiêu chí nghiệm thu và câu hỏi còn mở
### 14.1 Kịch bản demo 3 phút
- Mở app trên điện thoại ở chế độ khách, không cần đăng nhập.
- Gõ "áo khoác bomber nam dưới 500k, đánh giá cao" → thẻ sản phẩm từ nhiều sàn, một thẻ có so sánh giá.
- Tick "Bán chạy" → danh sách đổi thứ tự ngay; mở "Xem tất cả".
- Bấm "Phối đồ với món này" hoặc tải ảnh outfit mẫu → khóa chiếc áo, shuffle → 3 combo.
- Chọn 1 combo → ảnh trên hình nhân 1m70 / 62kg + danh sách mua và tổng giá.
- Đăng nhập Google → lịch sử vẫn còn; đổi theme, chế độ tối, tiếng Anh.
- Chuyển sang slide kinh doanh: affiliate, local brand, phép tính đơn vị, dữ liệu cá nhân.
### 14.2 Tiêu chí nghiệm thu
| Tiêu chí | Ngưỡng |
| --- | --- |
| Độ liên quan | ≥ 8/10 kết quả đầu đúng loại trên bộ 30 câu kiểm thử |
| Thời gian ra thẻ sản phẩm đầu tiên | ≤ 3 giây; trả lời đầy đủ ≤ 8 giây |
| Thời gian render outfit | ≤ 40 giây từ lúc chọn combo |
| Link mua | 0 link chết trong kịch bản demo |
| Hiển thị | Không vỡ bố cục ở bề rộng 390 px, cả sáng và tối |
| Giá, sao, số đã bán | 100% lấy từ dữ liệu nguồn, không do LLM viết |
### 14.3 Giả định đã dùng trong bản đặc tả
- Hạn nộp quanh 07/12/2026 (2 tuần từ 24/11).
- Ngôn ngữ: tiếng Việt và tiếng Anh.
- "MOMO" là tên dự án, không tích hợp ví MoMo.
- Tìm kiếm hỗ trợ mọi ngành hàng, nhưng dữ liệu demo và xếp hạng được tối ưu cho thời trang.
- Tỷ giá khoảng 26.000đ/USD khi ước tính chi phí.
### 14.4 Câu hỏi còn mở
- ☐ Thể lệ có cho dùng dữ liệu thu thập từ trang công khai, và có bắt buộc sản phẩm chạy công khai cho giám khảo tự thử không?
- ☐ Ban tổ chức có cấp credit cloud/AI không? Nếu có, hướng "Chất lượng cao" ở mục 8 trở nên hợp lý.
- ☐ Phạm vi ngành hàng: chỉ thời trang, hay demo thêm một ngành khác (mỹ phẩm, điện tử) để chứng minh tính tổng quát?
- ☐ Ai phụ trách slide và thuyết trình, thời lượng pitch bao nhiêu phút?
- ☐ Nhóm có thẻ thanh toán quốc tế để nạp tiền API không?
## Nguồn
- Shopee Affiliate Open API — cách lấy App ID (KeywordRush docs)
- Shopee Affiliate Open API — GraphQL, HMAC, thời gian duyệt (Apify)
- Lazada Affiliate API (API2Cart)
- ACCESSTRADE — TikTok product search API
- Tiki Developer Platform
- Haravan Products API
- Shopify Ajax Product API
- FASHN API pricing
- Nano Banana 2.1 — giá mỗi ảnh (FourWeekMBA)
- Vertex AI virtual-try-on-001 — giá và lịch ngừng (Maxim)
- Gemini 3.6 Flash — giá (Hashnode)
- Gemini API pricing (Google)
- Luật Bảo vệ dữ liệu cá nhân 91/2025/QH15
- Nghị định 356/2025/NĐ-CP
- Thị trường affiliate Việt Nam (VietNamNet)
- Shopee Vietnam affiliate payout (Shopper.com)