# 07 — Chạy service trước, kiểm nghiệm sớm, phát triển tính năng sau

**Mục tiêu:** hôm nay cả hệ thống chạy được và cả đội bấm thử được. Sau đó bật dần từng phần thật, mỗi bước đều có cách kiểm nghiệm và cách quay lui. Không chờ "làm xong hết mới ghép".

Liên quan:
- Kiến trúc A: [06](06%20-%20Phân%20tích%20&%20Kiến%20trúc%20vai%20trò%20A.md).
- Deploy agent: [`services/agent/README.md`](../services/agent/README.md) mục 4 (B viết).
- Tổng quan: [`ARCHITECTURE.md`](../ARCHITECTURE.md).

---

## 1. Nguyên tắc

1. **Luôn có một bản chạy được.** Nhánh `main` lúc nào cũng phải chạy được bằng `./run-local.sh` và qua được `./run-local.sh --smoke`. CI (`web-ci.yml` + `ci.yml`) chặn merge nếu hỏng.
2. **Mỗi phần thật là một "công tắc" bằng biến môi trường.** Thiếu biến thì phần đó tự dùng bản giả hoặc local. Nhờ vậy:
   - phát triển tính năng mới không làm sập bản demo;
   - **quay lui chỉ cần xóa 1 biến** rồi redeploy.

   | Công tắc | Tắt (mặc định) | Bật |
   | --- | --- | --- |
   | Agent | `AGENT_MODE=mock` | `AGENT_MODE=http` |
   | Outfit | `OUTFIT_MODE=mock` | `OUTFIT_MODE=http` |
   | Supabase | Không điền | Điền URL + key |
   | Upstash | Không điền | Điền URL + token |
   | AI | Không có key | Có key Gemini / FASHN |

3. **Kiểm nghiệm bằng máy trước, bằng người sau.** Smoke test (28 bước) chạy vào bất kỳ URL nào trong khoảng 10 giây. Người chỉ cần thử những gì máy không đo được: cảm giác UX, ảnh đẹp hay xấu.
4. **Mỗi giai đoạn kết thúc bằng một URL hoặc lệnh mà cả đội mở được**, không phải "chạy trên máy tôi".

---

## 2. Giai đoạn 0 — Chạy cả hệ thống trên máy (hôm nay, khoảng 5 phút, 0 key)

```bash
git clone <repo> && cd <repo>
./run-local.sh            # agent B+C ở :8000 + web A ở :3000
```

Cần cài sẵn: **Node.js ≥ 22** và **uv**. Script tự cài thư viện ở lần chạy đầu, rồi in ra các URL:

| URL | Dùng để |
| --- | --- |
| http://localhost:3000 | App. Điện thoại cùng wifi mở `http://<IP-máy>:3000` |
| http://localhost:3000/?debug=1 | Xem từng event và thời gian |
| http://localhost:8000/docs | Swagger của agent B+C, bấm thử từng API |

Các chế độ khác:

| Lệnh | Khi nào |
| --- | --- |
| `./run-local.sh --smoke` | **Trước mỗi demo nội bộ / mỗi lần merge lớn**: khởi động → 28 bước kiểm tra → tắt; thoát 0 là đạt |
| `./run-local.sh --prod` | Thử bản build production (giống Vercel/Railway) |
| `./run-local.sh --mock` | Chỉ có web, không cần Python (A làm UI khi agent đang hỏng) |
| `docker compose up --build` | Máy không cài Node/uv. ⚠ Chưa được build thử ở máy viết tài liệu này (thiếu quyền Docker) |

**Đã chạy thật (28/11):** `./run-local.sh --smoke` thoát mã 0. Mọi bước bắt buộc đạt khi gọi **agent thật của B+C**, kèm 1 cảnh báo lệch đặc tả (agent chưa hỏi lại khi chỉ thiếu giới tính).

**Ở giai đoạn này kiểm nghiệm được:**
- Luồng chat → thẻ → so sánh giá → chip → "Xem tất cả".
- Lịch sử, hồ sơ, đăng nhập dev, gộp lịch sử khách.
- Studio outfit trọn luồng: ảnh là heuristic/local của C, đủ để thấy luồng chạy.
- Giao diện 390 px sáng/tối, tiếng Việt/Anh.

---

## 3. Giai đoạn 1 — URL công khai, vẫn 0 key AI (mục tiêu: trong 1 ngày)

Đề yêu cầu "tắt cả 3 laptop vẫn chạy" (G4). Có URL công khai sớm nghĩa là giám khảo thử được bất kỳ lúc nào, và mọi lỗi chỉ có trên cloud lộ ra sớm.

**Bước 1 — Agent B+C lên Railway.** Làm theo `services/agent/README.md` mục 4, bước 4:
- Root Directory `/`; Config File `services/agent/railway.toml`.
- Biến môi trường:
  - `AGENT_API_KEY=<chuỗi ngẫu nhiên dài>`
  - `PUBLIC_BASE_URL=https://<agent>.up.railway.app` (để link ảnh flat-lay/render mở được từ trình duyệt)
  - Không cần sửa `CORS_ORIGINS`: web gọi agent từ server (BFF), còn ảnh mở bằng thẻ `<img>` nên không bị CORS chặn
- Chưa cần Supabase: agent tự dùng SQLite + dữ liệu demo.
- Kiểm tra: `curl https://<agent>.up.railway.app/health` trả `"status":"ok"`.

**Bước 2 — Web A lên Vercel:**
1. New Project → chọn repo → **Root Directory `role-a-web`** (framework tự nhận Next.js).
2. Environment Variables:
   ```
   AGENT_MODE=http
   AGENT_URL=https://<agent>.up.railway.app
   AGENT_API_KEY=<cùng chuỗi ở Railway>
   OUTFIT_MODE=http
   ```
3. Deploy. Từ đây mỗi lần push lên `main` sẽ tự deploy, mỗi PR có một URL preview riêng để cả đội thử.

**Bước 3 — Kiểm nghiệm:**
```bash
cd role-a-web && BASE_URL=https://<web>.vercel.app node scripts/smoke.mjs
```
Hoặc chạy GitHub Actions → **"Smoke test URL đã deploy"** → nhập URL. Kết quả hiện ngay trong trang tóm tắt của lần chạy.

> Ở giai đoạn này **chưa có đăng nhập thật**: đăng nhập dev bị tắt ở production. Khách dùng được đầy đủ trong giới hạn 10 lượt tìm/ngày. Quota đếm trong bộ nhớ nên **chưa chính xác** khi Vercel chạy nhiều instance; giai đoạn 3 sẽ sửa.

**Quay lui:** đặt lại `AGENT_MODE=mock` trên Vercel → web vẫn chạy với agent giả, kể cả khi Railway sập.

---

## 4. Giai đoạn 2 — Tài khoản thật (Supabase)

1. Tạo project `momo-prod` (và `momo-dev` nếu muốn tách) → SQL Editor → chạy lần lượt `supabase/migrations/001…`, `002…`, `003_web_accounts.sql`.
2. **Authentication**:
   - Providers → bật **Email** (giữ "Confirm email") và **Google** (tạo OAuth Client trên Google Cloud Console).
   - URL Configuration → Site URL `https://<web>.vercel.app`; Redirect URLs thêm `https://<web>.vercel.app/auth/callback` và `http://localhost:3000/auth/callback`.
3. Vercel → thêm biến, rồi **Redeploy** (biến `NEXT_PUBLIC_*` được nhúng lúc build):
   ```
   NEXT_PUBLIC_SUPABASE_URL=…
   NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=…
   SUPABASE_SERVICE_ROLE_KEY=…   # chỉ server — upload ảnh outfit
   ```
4. Agent (Railway): điền Supabase theo README của B để kho sản phẩm chuyển từ SQLite sang Postgres.

**Kiểm nghiệm bằng tay (5 phút):**
- [ ] Đăng nhập Google trên điện thoại → chat 1 câu → mở laptop, đăng nhập cùng tài khoản → lịch sử vẫn còn.
- [ ] Dùng khách 2 câu → đăng nhập → 2 hội thoại khách xuất hiện trong lịch sử (đã gộp).
- [ ] Tạo tài khoản email → nhận mail xác minh → bấm link → vào thẳng Hồ sơ.
- [ ] Tài khoản B không mở được `/c/<id>` của tài khoản A (RLS).

**Quay lui:** xóa 3 biến Supabase trên Vercel → app quay về chế độ khách (lịch sử trên trình duyệt).

---

## 5. Giai đoạn 3 — Quota và job dùng chung (Upstash)

- Tạo Upstash Redis. Điền `UPSTASH_REDIS_REST_URL` và `UPSTASH_REDIS_REST_TOKEN` cho **cả Vercel lẫn Railway**. Trên Railway đặt thêm `JOB_STORE=upstash`: agent tự chạy 2 worker, và hỏi lại trạng thái render không bị 404.
- **Kiểm nghiệm:** chạy smoke test 2 lần liên tiếp bằng cùng một cookie khách → ở lượt tìm thứ 11 phải nhận 429 `GUEST_QUOTA`, dù request rơi vào instance nào.
- **Quay lui:** xóa 2 biến → quota đếm trong bộ nhớ. Lỗi Redis thì hệ thống tự cho qua (fail-open), demo không sập.

---

## 6. Giai đoạn 4 — Bật AI thật (có giới hạn chi tiêu)

| Bật | Ở đâu | Kiểm nghiệm |
| --- | --- | --- |
| Gemini cho hiểu ý định + tóm tắt (B6) | Railway: `GEMINI_API_KEY` (+ model theo README của B) | `eval/eval_queries.json`: 30 câu, tiêu chí ≥ 8/10 kết quả đầu đúng loại (B14) |
| Vision tách món (C4) | `VISION_PROVIDER=gemini`, `GEMINI_VISION_MODEL` | `eval_decompose`: 5/5 ảnh |
| Render hình nhân (C8) | `RENDER_PROVIDERS=nano_banana,fashn`, `GEMINI_IMAGE_MODEL`, `FASHN_API_KEY` | `benchmark_render --runs 1`: ≤ 40 giây |

**Trước khi bật:** đặt **giới hạn chi tiêu** trên Google AI Studio và FASHN (Overview §8).

**Quay lui:** xóa key → B dùng heuristic local, C dùng heuristic + flat-lay. Web không phải đổi gì.

Smoke test **không** chạy luồng render trên production (`SMOKE_OUTFIT` mặc định tắt) để khỏi tốn tiền.

---

## 7. Giai đoạn 5 — Dữ liệu thật và giám sát

- **Kho sản phẩm**: bật workflow `sync-catalog.yml` của B (mỗi 6 giờ) và `outfit-jobs.yml` của C.
- **Giám sát**:
  - UptimeRobot / Better Stack gọi `https://<web>/api/health`. Endpoint này trả **503** khi agent hoặc outfit hỏng, nên chỉ cần 1 monitor cho cả hệ thống.
  - Bỏ comment `schedule` trong `smoke-deployed.yml` để smoke tự chạy 30 phút/lần.
- **Số liệu kinh doanh**: mỗi lần bấm "Mua trên…", web gửi `click_out` → `/v1/events` của B. B tổng hợp ở `/v1/metrics/unit-economics` cho slide 13.2.

---

## 8. Cách kiểm nghiệm sản phẩm theo từng tiêu chí (Overview §14.2)

| Tiêu chí | Ngưỡng | Đo bằng gì, ngay hôm nay |
| --- | --- | --- |
| Độ liên quan | ≥ 8/10 đúng loại | Bộ 30 câu của B (`eval/eval_queries.json`, `tests/test_intent_eval_30.py`) |
| Thẻ đầu tiên | ≤ 3 giây | `?debug=1` → thời điểm event `products`; log BFF `step=first_event` |
| Trả lời đầy đủ | ≤ 8 giây | Event `done.latency_ms` (B) và `step=stream_end` (BFF) |
| Render outfit | ≤ 40 giây | `benchmark_render` của C; `duration_ms` trong RenderJob |
| Link mua | 0 link chết | Smoke kiểm mọi thẻ có `url`; trước demo, bấm thử từng link trong kịch bản |
| Hiển thị 390 px | Không vỡ, sáng + tối | Mở trên điện thoại thật; backlog: Playwright chụp tự động trong CI |
| Giá/sao/đã bán từ nguồn | 100% | Smoke kiểm thẻ có giá + link; UI không tính hay bịa số |

### Kịch bản demo 3 phút (§14.1): phần nào đã chạy được

| Bước | Trạng thái |
| --- | --- |
| Mở app bằng điện thoại, chế độ khách | ✅ (sau giai đoạn 1 là có URL thật) |
| "Áo khoác bomber nam dưới 500k, đánh giá cao" → thẻ nhiều sàn + 1 thẻ so sánh giá | ✅ (với dữ liệu demo của B) |
| Tick "Bán chạy" → đổi thứ tự; mở "Xem tất cả" | ✅ |
| "Phối đồ với món này" → khóa áo → shuffle → 3 combo | ✅ |
| Chọn combo → ảnh trên hình nhân 1m70/62kg + danh sách mua | ✅ luồng; ảnh đẹp cần giai đoạn 4 |
| Đăng nhập Google → lịch sử còn; đổi theme, tối, tiếng Anh | ⏳ Google cần giai đoạn 2; theme/tối/Anh ✅ |

---

## 9. Phát triển tính năng mới mà không làm hỏng bản đang chạy

1. **Làm trên nhánh** → mở PR → CI chạy typecheck, lint, test, build và **e2e `./run-local.sh --smoke`** → Vercel cho URL preview → cả đội thử trên điện thoại → merge.
2. **Tính năng chưa xong thì giấu sau công tắc** (biến môi trường hoặc kiểm tra cấu hình), không để dở dang trên `main`.
3. **Đổi hợp đồng API**:
   - B cập nhật `contracts/openapi.yaml` **và** `contracts/mock_responses.json` trong cùng PR.
   - `tests/contract.test.ts` của A sẽ báo ngay nếu web chưa hiểu.
   - Chỉ thêm field, không đổi tên field cũ (ARCHITECTURE §0).
4. **Khi có sự cố trên cloud:**
   1. `GET /api/health` cho biết phần nào hỏng.
   2. `?debug=1` hoặc log BFF lấy `rid`.
   3. Tra log của B theo đúng `rid`.
   4. Nếu cần giữ demo: tắt công tắc phần hỏng (vd `AGENT_MODE=mock`) → redeploy trong khoảng 1 phút.

---

## 10. Việc cần làm ngay (theo thứ tự)

1. [ ] Cả đội chạy `./run-local.sh` trên máy mình. Ai không chạy được thì báo lỗi kèm log (`$TMPDIR/momo-run-logs/`).
2. [ ] B: deploy agent lên Railway (giai đoạn 1, bước 1), gửi URL và `AGENT_API_KEY` cho A qua kênh riêng.
3. [ ] A: deploy web lên Vercel (giai đoạn 1, bước 2) → chạy smoke → gửi URL cho cả đội.
4. [ ] A: tạo Supabase, chạy 3 migration, bật Google (giai đoạn 2).
5. [ ] Kiểm tra `.gitignore` gốc đã chặn `.venv/`, `.data/`, `__pycache__/` và `.env*` (trừ `.env.example`). Hiện repo đang có file `__pycache__` của Python bị commit; `role-a-web/.gitignore` đã chặn `node_modules/`, `.next/`, `.env*`.
6. [ ] B quyết các điểm hợp đồng mở (06 §9): hỏi lại khi thiếu giới tính, `min_rating`/`min_sold`, nội dung `why_recommended`.
