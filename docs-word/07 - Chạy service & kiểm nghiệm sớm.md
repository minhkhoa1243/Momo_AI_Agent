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
| `./run-local.sh --prod` | Thử bản build production (giống Render/Vercel) |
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

Hệ thống gồm 2 phần: **agent B+C** (Python/FastAPI) và **web A** (Next.js). Netlify không chạy được Python, nên **agent luôn nằm trên Render**. Web chọn một trong hai cách:

| | Cách A — cả 2 trên Render (**khuyến nghị**) | Cách B — agent Render, web Netlify |
| --- | --- | --- |
| Cấu hình | `render.yaml` ở gốc repo (Blueprint) | `render.yaml` cho agent + `netlify.toml` cho web |
| Đã kiểm nghiệm | Mô phỏng đúng biến môi trường Render, smoke đạt (29/11) | Chưa build thử trên Netlify |
| Gói free | Web và agent đều ngủ sau 15 phút không dùng; mở lại chờ khoảng 1 phút | Web không ngủ; agent vẫn ngủ như cách A |

### Cách A — Render Blueprint (1 lần bấm cho cả 2 service)

1. Push code lên GitHub (cần có `render.yaml` trên nhánh `main`).
2. Vào **dashboard.render.com** → đăng nhập bằng GitHub → **New → Blueprint** → chọn repo → Render đọc `render.yaml` và hiện 2 service: `momo-agent`, `momo-web`.
3. Render hỏi giá trị cho `AGENT_URL` (biến duy nhất phải điền tay). URL thật của agent thường có hậu tố, ví dụ `https://momo-agent-x1y2.onrender.com`, vì tên `momo-agent.onrender.com` **đã thuộc về người khác**. Điền tạm, sau khi Apply **copy URL thật ở góc trên trang service `momo-agent`**, rồi sửa ở `momo-web` → **Environment** → **Save, rebuild, and deploy**.
   > ⚠ Điền nhầm URL của người khác thì web vẫn gửi `AGENT_API_KEY` tới server đó. Nếu lỡ điền nhầm: sửa `AGENT_URL`, rồi vào `momo-agent` → Environment → **Generate** giá trị mới cho `AGENT_API_KEY` → deploy lại **cả 2 service**.
4. Bấm **Apply**. Build lần đầu mất khoảng 5–10 phút.
5. Kiểm tra:
   - `https://<agent>.onrender.com/health` → `"status":"ok"`, `"auth_enabled":true`, `"catalog_count"` > 0.
   - `https://<web>.onrender.com/api/health` → `"status":"ok"`, `checks.agent.ok: true`.

Những gì `render.yaml` đã lo sẵn, không cần làm tay:
- `AGENT_API_KEY` do Render tự sinh ở agent và tự chép sang web (`fromService`), nên không phải gửi key qua chat.
- Link ảnh outfit: agent tự lấy `RENDER_EXTERNAL_URL` do Render cấp làm `PUBLIC_BASE_URL`.
- Region Singapore (gần VN nhất). Mỗi lần push lên `main` tự deploy lại, và chỉ deploy service có file thay đổi (`buildFilter`).
- Health check của web là `/`, **không** phải `/api/health`. Lý do: `/api/health` trả 503 khi agent đang ngủ, Render sẽ tưởng web hỏng rồi khởi động lại liên tục.

### Cách B — web trên Netlify

1. Làm bước 1–4 ở cách A nhưng chỉ cần service `momo-agent` (xóa `momo-web` khỏi Blueprint lúc Apply, hoặc tạo tay: **New → Web Service** → repo → Language **Docker** → Dockerfile Path `services/agent/Dockerfile`, Docker Build Context `.`, Health Check Path `/health`, biến `AGENT_API_KEY` = chuỗi ngẫu nhiên dài).
2. **app.netlify.com** → **Add new site → Import an existing project** → chọn repo. Netlify đọc `netlify.toml` (base `role-a-web`, Node 22) và tự cài adapter Next.js.
3. **Site configuration → Environment variables**:
   ```
   AGENT_MODE=http
   OUTFIT_MODE=http
   AGENT_URL=https://<agent>.onrender.com
   AGENT_API_KEY=<copy từ Render → momo-agent → Environment>
   AGENT_TIMEOUT_MS=60000
   ```
4. **Deploys → Trigger deploy**. Biến `NEXT_PUBLIC_*` được nhúng lúc build, nên mỗi lần đổi biến phải build lại.

> ⚠ Cách B chưa được build thử. Hai điểm cần xem nếu lỗi: Next.js 16 với `cacheComponents` trên adapter của Netlify, và chat SSE bị cắt nếu vượt giới hạn thời gian của Netlify Functions.

### Kiểm nghiệm (cả 2 cách)

```bash
cd role-a-web && BASE_URL=https://<web> node scripts/smoke.mjs
```
Hoặc chạy GitHub Actions → **"Smoke test URL đã deploy"** → nhập URL. Kết quả hiện ngay trong trang tóm tắt của lần chạy. Nếu agent đang ngủ, mở `https://<agent>.onrender.com/health` trước một lần để đánh thức rồi mới chạy smoke.

> Ở giai đoạn này **chưa có đăng nhập thật**: đăng nhập dev bị tắt ở production. Khách dùng được đầy đủ trong giới hạn 10 lượt tìm/ngày. Quota đếm trong bộ nhớ, nên **chưa chính xác** khi chạy nhiều instance; giai đoạn 3 sẽ sửa.

**Trước buổi demo:** gói free làm lần mở đầu chậm khoảng 1 phút. Mở web và `/health` của agent khoảng 2 phút trước giờ demo. Hoặc bật monitor UptimeRobot ở giai đoạn 5, gọi 5 phút/lần, để giữ cả 2 service luôn thức.

**Quay lui:** đặt lại `AGENT_MODE=mock` ở web rồi deploy lại → web vẫn chạy với agent giả, kể cả khi agent sập.

**Vẫn dùng được Vercel + Railway:** `services/agent/railway.toml` và hướng dẫn trong `services/agent/README.md` mục 4 vẫn giữ nguyên. Các mục sau gọi chung là "web" và "agent", nên áp dụng cho nền tảng nào cũng được.

---

## 4. Giai đoạn 2 — Tài khoản thật (Supabase)

Bật phần này thì có: đăng nhập Google/email, lịch sử chat theo tài khoản, hồ sơ số đo, **Lưu outfit ở Studio**, và tải ảnh outfit lên Storage (không phải gửi ảnh qua BFF nữa).

**Bước 1 — Tạo project và bảng (khoảng 5 phút).**
1. supabase.com → **New project** `momo-prod`, region **Southeast Asia (Singapore)** (cùng region với Render).
2. **SQL Editor** → chạy lần lượt 4 file, mỗi file một lần **Run**:
   - `supabase/migrations/001_init_products_and_events.sql` (B)
   - `002_outfit.sql` (C: bảng `outfits`, bucket `user-uploads`)
   - `003_web_accounts.sql` (A: hồ sơ, hội thoại, tin nhắn)
   - `004_saved_outfits.sql` (A: thêm cột cho "Lưu outfit")

   Cả 4 file đều chạy lại được nhiều lần mà không lỗi.
3. **Table Editor**: phải thấy `profiles`, `conversations`, `messages`, `outfits`, và các bảng này hiện nhãn RLS **enabled**. **Storage**: phải thấy bucket `user-uploads` (private) và `outfit-public`.

**Bước 2 — Đăng nhập.**
- **Authentication → Sign In / Providers**: bật **Email** (giữ "Confirm email") và **Google**.
  - Google cần OAuth Client: Google Cloud Console → APIs & Services → Credentials → **OAuth client ID** (Web application).
  - Authorized redirect URI là URL mà Supabase hiện trong ô cấu hình Google, dạng `https://<project>.supabase.co/auth/v1/callback`.
  - Dán Client ID và Secret vào Supabase.
- **Authentication → URL Configuration**:
  - Site URL: `https://momo-web.onrender.com`
  - Redirect URLs: `https://momo-web.onrender.com/auth/callback`, `http://localhost:3000/auth/callback`

**Bước 3 — Điền biến cho web.** Render → `momo-web` → **Environment**. Giá trị lấy ở Supabase → **Project Settings → API Keys**:
```
NEXT_PUBLIC_SUPABASE_URL=https://<project>.supabase.co
NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_…   # an toàn để lộ ra trình duyệt (RLS bảo vệ dữ liệu)
SUPABASE_SERVICE_ROLE_KEY=sb_secret_…                   # hoặc khóa service_role cũ — CHỈ server, không bao giờ để ở NEXT_PUBLIC_*
```
Sau đó bấm **Save, rebuild, and deploy**. Phải *build lại*, không chỉ restart, vì `NEXT_PUBLIC_*` được nhúng vào mã trình duyệt lúc build. Render tự truyền biến môi trường vào `docker build` làm build-arg, và Dockerfile của web đã khai báo sẵn.

**Bước 4 — Agent (B, không bắt buộc ngay):** điền Supabase cho `momo-agent` theo README của B, để kho sản phẩm chuyển từ SQLite sang Postgres và ảnh flat-lay/render nằm ở Storage (hiện ảnh nằm trên đĩa tạm của Render, mất khi agent khởi động lại).

**Kiểm tra nhanh bằng máy:** `GET https://momo-web.onrender.com/api/config` phải trả `"auth_and_data": "supabase"`.

**Kiểm nghiệm bằng tay (10 phút):**
- [ ] Đăng nhập Google trên điện thoại → chat 1 câu → mở laptop, đăng nhập cùng tài khoản → lịch sử vẫn còn.
- [ ] Đăng nhập xong được đưa về **đúng trang** đang ở (vd bấm Đăng nhập từ Studio → quay lại Studio), không bị chuyển sang địa chỉ lạ.
- [ ] Dùng khách 2 câu → đăng nhập → 2 hội thoại khách xuất hiện trong lịch sử (đã gộp).
- [ ] Tạo tài khoản email → nhận mail xác minh → bấm link → vào thẳng Hồ sơ.
- [ ] Studio: tải ảnh → shuffle → **Lưu** → tải lại trang → outfit nằm trong "Outfit đã lưu", hover vẫn ra link mua. Supabase → Table Editor → `outfits` có dòng mới.
- [ ] Tài khoản B không mở được `/c/<id>` của tài khoản A, và không thấy outfit của A (RLS).

> **Đã sửa trước khi bật (29/11):** sau proxy của Render, server Next.js thấy địa chỉ của chính nó là `https://0.0.0.0:10000`. Vì vậy `/auth/callback` cũ chuyển người dùng tới địa chỉ đó sau khi đăng nhập Google. Giờ callback đọc `X-Forwarded-Host`. Nếu dùng tên miền riêng, đặt thêm `PUBLIC_SITE_URL=https://<tên-miền>`.

**Quay lui:** xóa 3 biến Supabase ở web rồi deploy lại → app quay về chế độ khách (lịch sử trên trình duyệt; nút Lưu outfit nhắc đăng nhập).

---

## 5. Giai đoạn 3 — Quota và job dùng chung (Upstash)

- Tạo Upstash Redis. Điền `UPSTASH_REDIS_REST_URL` và `UPSTASH_REDIS_REST_TOKEN` cho **cả web lẫn agent**. Ở agent đặt thêm `JOB_STORE=upstash`: agent tự chạy 2 worker, và hỏi lại trạng thái render không bị 404.
- **Kiểm nghiệm:** chạy smoke test 2 lần liên tiếp bằng cùng một cookie khách → ở lượt tìm thứ 11 phải nhận 429 `GUEST_QUOTA`, dù request rơi vào instance nào.
- **Quay lui:** xóa 2 biến → quota đếm trong bộ nhớ. Lỗi Redis thì hệ thống tự cho qua (fail-open), demo không sập.

---

## 6. Giai đoạn 4 — Bật AI thật (có giới hạn chi tiêu)

| Bật | Ở đâu | Kiểm nghiệm |
| --- | --- | --- |
| Gemini cho hiểu ý định + tóm tắt (B6) | Agent: `GEMINI_API_KEY` (+ model theo README của B) | `eval/eval_queries.json`: 30 câu, tiêu chí ≥ 8/10 kết quả đầu đúng loại (B14) |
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

1. **Làm trên nhánh** → mở PR → CI chạy typecheck, lint, test, build và **e2e `./run-local.sh --smoke`** → URL preview nếu nền tảng có (Netlify: Deploy Preview; Render: PR Preview, tùy gói) → cả đội thử trên điện thoại → merge.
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
2. [ ] A hoặc B: deploy cả hệ thống lên Render bằng `render.yaml` (giai đoạn 1, cách A). Key do Render tự sinh, không cần gửi qua chat.
3. [ ] Chạy smoke vào URL web → gửi URL cho cả đội.
4. [ ] A: tạo Supabase, chạy 3 migration, bật Google (giai đoạn 2).
5. [ ] Kiểm tra `.gitignore` gốc đã chặn `.venv/`, `.data/`, `__pycache__/` và `.env*` (trừ `.env.example`). Hiện repo đang có file `__pycache__` của Python bị commit; `role-a-web/.gitignore` đã chặn `node_modules/`, `.next/`, `.env*`.
6. [ ] B quyết các điểm hợp đồng mở (06 §9): hỏi lại khi thiếu giới tính, `min_rating`/`min_sold`, nội dung `why_recommended`.
