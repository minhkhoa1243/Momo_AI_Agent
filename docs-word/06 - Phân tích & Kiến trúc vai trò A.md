# 06 — Phân tích & Kiến trúc vai trò A (web, tài khoản, giao diện)

Tài liệu nền cho phần việc của A, theo cùng khuôn với tài liệu 04 (vai trò C). Gồm:
- phân tích vai trò,
- kiến trúc, từng pipeline, hợp đồng với B và C,
- cách debug và cách mở rộng,
- kết quả rà soát đã chạy thật.

Code nằm ở [`role-a-web/`](../role-a-web/). Cách chạy xem [`role-a-web/README.md`](../role-a-web/README.md). Đưa lên cloud và kiểm nghiệm sớm xem [07 - Chạy service & kiểm nghiệm sớm.md](07%20-%20Chạy%20service%20&%20kiểm%20nghiệm%20sớm.md).

---

## 1. Phân tích vai trò A

### 1.1 A làm gì, trong một đoạn

A sở hữu **mọi thứ người dùng và giám khảo nhìn thấy**, cùng **cửa ngõ duy nhất** vào hệ thống:
- **Giao diện chat** (Next.js trên Vercel).
- **BFF**: các route handler đứng giữa trình duyệt và agent Python. BFF lo xác thực, quota khách, lưu lịch sử, và chuyển tiếp stream.
- **Tài khoản và dữ liệu người dùng**: Supabase Auth và các bảng profiles, conversations, messages.

Đề bài chấm nặng nhất ở **Demo & UX** (Overview §1). Vì vậy A là người "giữ cửa" của điểm số: B tìm đúng, C ảnh đẹp vẫn mất điểm nếu giao diện vỡ ở 390 px hoặc stream đứng hình.

### 1.2 Bản đồ việc A1–A13 → file

| Mã | Việc | File chính | Trạng thái (28/11) |
| --- | --- | --- | --- |
| A1 | Next.js + Tailwind + shadcn/ui, token sáng/tối, URL Vercel | `app/layout.tsx`, `app/globals.css`, `components/ui/`, `next.config.ts` | ✅ Build production đạt. Chưa deploy Vercel (chưa có tài khoản) |
| A2 | Supabase Auth (Google + email), bảng, RLS | `lib/auth/*`, `lib/store/supabase.ts`, `app/auth/callback`, `components/profile/login-view.tsx`, `supabase/migrations/003_web_accounts.sql` | ✅ Code + migration (đúng cú pháp Postgres). ⏳ Chưa thử với project Supabase thật |
| A3 | Chế độ khách + quota (Upstash) | `lib/quota.ts`, `lib/auth/viewer.ts` | ✅ Có test; smoke xác nhận lượt thứ 11 bị chặn. ⏳ Upstash thật chưa thử |
| A4 | Khung chat stream qua BFF | `app/api/chat`, `lib/chat-pipeline.ts`, `lib/sse.ts`, `lib/contracts/events.ts`, `hooks/use-agent-chat.ts` | ✅ **Đã chạy với agent thật của B** |
| A5 | Thẻ sản phẩm, carousel, chip tiêu chí | `components/chat/product-card.tsx`, `price-compare.tsx`, `composer.tsx` | ✅ Bấm chip → gọi `/v1/search` → thứ tự đổi (smoke xác nhận) |
| A6 | Lịch sử: nhóm, đổi tên, ghim, xóa, gộp khi đăng nhập | `components/history/sidebar.tsx`, `lib/history.ts`, `lib/guest-store.ts`, `app/api/conversations/*` | ✅ |
| A7 | Trang "Xem tất cả" | `components/search/search-view.tsx`, `app/api/search` | ✅ Lọc giá/sàn/sao/đã bán, sắp xếp, cuộn vô hạn |
| A8 | Hồ sơ + onboarding 3 câu | `components/profile/profile-view.tsx`, `app/api/profile` | ✅ Hồ sơ được gửi cho agent (`profile` trong body chat) |
| A9 | Studio outfit | `components/studio/studio-view.tsx`, `app/api/outfit/[...slug]`, `app/api/upload` | ✅ **Đã chạy với module thật của C** (tách món → combo → hình nhân → render → ảnh) |
| A10 | Tiếng Việt / tiếng Anh | `lib/i18n.ts`, `messages/vi.json`, `messages/en.json` | ✅ Có test kiểm 2 file cùng bộ khóa |
| A11 | Health check + cảnh báo uptime | `app/api/health`, `scripts/smoke.mjs`, `.github/workflows/smoke-deployed.yml` | ✅ (gắn UptimeRobot khi có URL) |
| A12 | Trạng thái tải/rỗng/lỗi, 390 px | `message-list.tsx`, `chat-app.tsx` | ✅ Đã chụp màn hình 390 px sáng/tối: không tràn ngang, 0 lỗi console |
| A13 | Theme kiểu Messenger (P1) | `lib/theme.ts`, `components/chat/theme-picker.tsx` | ✅ 9 bộ có sẵn + màu tùy chọn + biệt danh trợ lý; mọi bộ có sẵn đạt tương phản WCAG ≥ 4.5:1 (có test) |

### 1.3 A nhận gì, giao gì

| Chiều | Thứ được trao | Ở đâu |
| --- | --- | --- |
| B → A | Stream chat SSE, `/v1/search`, `/v1/events` | `contracts/openapi.yaml`; A chuẩn hóa ở `lib/contracts/events.ts` |
| C → A | `/v1/outfit/*`, `/v1/mannequins/match` | `lib/contracts/outfit.ts` (khớp 1-1 `schemas.py` của C) |
| A → cả đội | URL công khai (Vercel); project Supabase; bảng profiles/conversations/messages | `supabase/migrations/003_web_accounts.sql` |
| A → B | Hồ sơ người dùng trong body chat; sự kiện `click_out` (unit economics B13) | `lib/agent/http.ts`, `app/api/events` |

### 1.4 Rủi ro riêng của A

| # | Rủi ro | Cách đã xử lý trong framework |
| --- | --- | --- |
| 1 | Đội không có người chuyên frontend | Thành phần theo mẫu shadcn/ui (cva + token), tách component nhỏ; mọi chữ nằm trong `messages/*.json` |
| 2 | **Next.js 16 khác bản cũ**: `proxy.ts`, Cache Components, async request API | Đã đọc tài liệu đi kèm và áp dụng: vỏ trang tĩnh, dữ liệu theo phiên nạp ở client, `connection()` cho health, không dùng `runtime`. Chi tiết ở mục 7 |
| 3 | Stream bị ngắt hoặc đứng giữa chừng | BFF luôn phát đúng 1 event kết thúc. Agent im lặng thì BFF tự phát `error`. Người dùng bấm Dừng thì request sang agent bị hủy ngay |
| 4 | Hợp đồng với B thay đổi | Lớp chuẩn hóa duy nhất (`events.ts`) chịu được biến thể tên field. **Test hợp đồng chạy trên `contracts/mock_responses.json` của B** |
| 5 | Quota khách sai trên Vercel (nhiều instance) | Interface `QuotaStore`; Upstash bắt buộc khi lên cloud; lỗi Redis thì cho qua (không làm sập demo) |
| 6 | Vercel giới hạn body khoảng 4.5 MB (ảnh outfit) | Upload thẳng lên Supabase Storage bằng signed URL; data URL chỉ dùng khi chạy local |
| 7 | Dữ liệu cá nhân (số đo, ảnh) | RLS chỉ chủ sở hữu; bucket `user-uploads` private; không hiện BMI; nội dung đồng ý trong trang Hồ sơ |
| 8 | Dùng BFF để gọi tới chỗ khác (SSRF) | Proxy outfit dùng danh sách endpoint cố định + `redirect: "error"`; có test chặn `../` |

---

## 2. Kiến trúc

Mọi logic khó nằm ở **server (BFF)** và trong **module thuần** (test được không cần Next.js). Trình duyệt chỉ hiển thị và giữ trạng thái giao diện. Phía BFF dùng kiểu **ports & adapters** giống C: route handler chỉ biết interface, còn `lib/config.ts` quyết định cắm bản giả hay bản thật.

```mermaid
flowchart LR
  subgraph Browser["Trình duyệt (390px → desktop)"]
    UI["ChatApp · Search · Studio · Profile · Login<br/>use-agent-chat (đọc SSE)"]
    LS[("localStorage<br/>lịch sử + hồ sơ khách")]
  end
  subgraph BFF["Next.js BFF (Vercel) — vai trò A"]
    PX["proxy.ts<br/>X-Request-Id · làm mới phiên"]
    CH["/api/chat → chat-pipeline"]
    SE["/api/search"]
    OU["/api/outfit/[...slug]<br/>danh sách endpoint cố định"]
    CV["/api/conversations · /api/profile · /api/me"]
    EV["/api/events · /api/upload · /api/health"]
    subgraph PORTS["interface"]
      AG[AgentClient]
      OC[OutfitClient]
      ST[Store]
      QS[QuotaStore]
    end
  end
  UI -->|fetch / SSE| PX --> CH & SE & OU & CV & EV
  UI <--> LS
  CH & SE & EV --> AG
  OU --> OC
  CH & CV --> ST
  CH & SE & OU --> QS
  AG -.->|AGENT_MODE| A1["HttpAgentClient → B /v1/chat/stream, /v1/search, /v1/events<br/>MockAgentClient (xếp hạng như B)"]
  OC -.->|OUTFIT_MODE| O1["HttpOutfitClient → C /v1/outfit/*<br/>MockOutfitClient"]
  ST -.->|Supabase?| S1["SupabaseStore (RLS) · MemoryStore"]
  QS -.->|Upstash?| Q1["UpstashQuota · MemoryQuota"]
  A1 --> AGT["FastAPI agent B+C (Railway)"]
  O1 --> AGT
  S1 --> SB[("Supabase<br/>Auth · profiles · conversations · messages")]
```

**Ai giữ trạng thái nào:**
- **Server**: lịch sử của user, hồ sơ, quota, ý định lượt trước (`conversations.last_intent`, dùng cho tinh chỉnh nhiều lượt).
- **Trình duyệt**: lịch sử và hồ sơ của khách, chip đang bật, theme.
- Khi khách đăng nhập, `GuestHistoryMerge` đẩy lịch sử khách lên `/api/conversations/import` một lần rồi xóa bản local.

---

## 3. Các pipeline chi tiết

Tên bước trong trace là tên in ra log (`bff.chat step=… ms=… ok=… rid=…`). Khi debug, cứ tìm theo tên bước.

### 3.1 Chat (A4) · `POST /api/chat` → `text/event-stream`

```
validate (Zod) → auth (getViewer) → quota (search) → load_context → agent_stream
  → [first_event] → collect → [stream_end] → persist (chỉ user) → đóng stream
```

| Bước | Làm gì | Khi lỗi |
| --- | --- | --- |
| validate | Kiểm body: `message` 1–2000 ký tự, chip, bộ lọc. Body tối đa 64 KB | 400 `BAD_REQUEST`, kèm danh sách lỗi |
| auth | Supabase user → user dev → khách (cookie `momo_guest`) | — |
| quota | Khách 10 lượt/ngày (đếm theo cookie và theo IP ×3); user 60 lượt/giờ | 429 `GUEST_QUOTA` / `RATE_LIMIT` → UI hiện hộp "Đăng nhập" |
| load_context | **User**: nạp 10 lượt gần nhất, `last_intent`, hồ sơ từ DB; tạo hội thoại nếu chưa có. **Khách**: dùng `history`, `previousIntent`, `profile` do trình duyệt gửi | id lạ hoặc của người khác → 404 |
| agent_stream | Gọi agent; **mọi event của B đều qua `normalizeAgentEvent`** trước khi gửi xuống | Agent không với tới / timeout → event `error` |
| collect | Gom chữ, thẻ sản phẩm, câu hỏi làm rõ, lỗi thành nội dung tin nhắn | — |
| persist | Lưu cặp tin nhắn (user, trợ lý) kèm `parts`, cập nhật `last_intent` | Lỗi DB chỉ ghi log; câu trả lời vẫn tới người dùng |

**Bất biến (có test):**
- Event đầu tiên luôn là `meta`.
- Luôn có **đúng 1** event kết thúc (`done` hoặc `error`); mọi thứ agent gửi sau `done` bị bỏ.
- Agent kết thúc mà không gửi `done` → `AGENT_STREAM_INCOMPLETE`.
- Agent ném lỗi giữa chừng → `BFF_STREAM_ERROR`.

**Event gửi xuống trình duyệt (`UiEvent`):** `meta`, `status`, `intent`, `clarify`, `products`, `text`, `done`, `error`. Event `token` của B được đổi thành `text`.

### 3.2 Tìm kiếm và chip (A5, A7) · `POST /api/search`

- **Bấm chip** trong chat: lấy `query` và `intent` của lượt có thẻ sản phẩm gần nhất, gọi `/api/search` với bộ chip mới, rồi thay danh sách thẻ tại chỗ. Thẻ mờ đi kèm chữ "Đang sắp xếp lại…".
- "Rẻ nhất" và "Cao cấp" loại trừ nhau (`toggleChip`, có test).
- **"Xem tất cả"**: chuyển sang `/search?q=…`, ngữ cảnh (intent, chip) đi qua `sessionStorage`. BFF đổi `cursor` ↔ `page`/`page_size` của B. Bộ lọc sao/đã bán tối thiểu được **BFF lọc trên trang trả về**, vì B chưa hỗ trợ (mục 9).
- Quota loại `browse` (×10 lượt tìm), vì chip và lướt trang gần như không tốn tiền phía B.

### 3.3 Studio outfit (A9) · `/api/outfit/*` → C

```
chọn ảnh → /api/upload (Supabase signed URL | 501 → data URL khi local) → decompose
→ chip món (bấm để khóa) → compose (seed; "Shuffle lại" = seed+1) → chọn combo
→ mannequins/match (theo hồ sơ) → render (202; quota outfit) → hỏi lại mỗi 2s (tối đa 45 lần)
→ done: ảnh + nhãn AI | failed: flat-lay dự phòng + nút thử lại → danh sách mua + tổng tiền
```

- **Bắt đầu từ thẻ sản phẩm** ("Phối đồ với món này"): sản phẩm được khóa sẵn (`item.product`), kèm các slot đi cùng hợp lý (áo khoác → áo, quần, giày).
- Gửi kèm **cả combo** khi render, nên không phụ thuộc combo còn trong store của C (TTL 2 giờ, nhiều worker).

### 3.4 Lịch sử, khách và đăng nhập (A2, A6)

| Tình huống | Luồng |
| --- | --- |
| Khách chat | Trình duyệt gửi `history` + `previousIntent`; sau `done`, lưu vào `localStorage` (tối đa 50 hội thoại × 200 tin) |
| Đăng nhập Google | `signInWithOAuth` → `/auth/callback?next=` (chỉ nhận đường dẫn nội bộ) → `exchangeCodeForSession` → về trang cũ |
| Email/mật khẩu | Đăng nhập; tạo tài khoản (xác minh email, phát hiện email đã có tài khoản, gửi lại thư xác nhận); quên mật khẩu → `/auth/callback` → `/login?mode=reset` (form đặt mật khẩu mới, `updateUser`) |
| Link email | `/auth/callback` nhận cả `?code=` (PKCE) và `?token_hash=&type=` (`verifyOtp` — mở được ở máy khác nếu sửa Email Templates của Supabase) |
| Lỗi | Mã lỗi Supabase → câu chữ dễ hiểu (`lib/auth/errors.ts`, `login.errors.*`); lỗi trên URL callback → `/login?error=<khóa>` |
| Đang đăng nhập mà mở `/login` | Thẻ "Bạn đã đăng nhập" (Tiếp tục / Đăng xuất) |
| Chưa có Supabase | `/api/dev-login` đặt cookie email (**tắt mặc định ở production**) |
| Vừa đăng nhập | `GuestHistoryMerge` → `/api/conversations/import` → xóa bản local |
| Hội thoại mới giữa lúc stream | URL đổi bằng `history.replaceState` (không điều hướng) để stream không bị cắt |

---

## 4. Hợp đồng A ↔ B ↔ C (đối chiếu với code thật, 28/11)

| Chỗ nối | Theo `contracts/openapi.yaml` | A xử lý ở |
| --- | --- | --- |
| Body chat | `message`, `history`, `previous_intent`, `chips`, `price_min`/`price_max`, `sources`, `locale`, `profile`, `limit`, `user_id`, `conversation_id` | `HttpAgentClient.chat` |
| Event chat | `status`, `intent`, `clarify` (`quick_replies`), `products` (`items`, `total`, `relaxed_constraints`, `failed_sources`), `token` (`text`), `error`, `done` (`estimated_cost_vnd`, `total_found`, `needs_clarification`) | `normalizeAgentEvent` |
| Thẻ sản phẩm | `why_recommended`, `updated_minutes_ago`, `shop_badge` (chữ hiển thị sẵn), `match_type`, `other_offers`, `price_comparison_summary` | `ProductCardSchema`, `compareFromCard` |
| Nguồn | `shopee`, `lazada`, `tiki`, **`tiktok_shop`**, `local_brand` | `SOURCES` |
| Search | `page`/`page_size`, `sort_by`, `category`, `gender` | `HttpAgentClient.search` |
| Sự kiện | `POST /v1/events {type, user_id, payload}` | `/api/events` (gọi bằng `sendBeacon` khi bấm "Mua trên…") |
| Outfit (C) | `/v1/outfit/decompose\|compose\|render`, `/v1/outfit/render/{id}`, `/v1/mannequins/match` | `resolveOutfitEndpoint` (danh sách cố định) |
| Xác thực | `Authorization: Bearer AGENT_API_KEY` khi agent đặt key | Header của `HttpAgentClient`, `HttpOutfitClient` |

> **Test hợp đồng** (`tests/contract.test.ts`) chạy lớp chuẩn hóa của A trên đúng file `contracts/mock_responses.json` của B. B đổi tên field hoặc thêm event mà A chưa hiểu → CI của A đỏ.

---

## 5. Cấu hình — 1 file quyết định mọi chế độ (`lib/config.ts`)

| Phần | Biến | Không điền | Điền |
| --- | --- | --- | --- |
| Agent | `AGENT_MODE`, `AGENT_URL`, `AGENT_API_KEY` | Mock trong tiến trình (xếp hạng như B, dữ liệu giả) | Agent thật của B |
| Outfit | `OUTFIT_MODE`, `OUTFIT_URL` (mặc định = `AGENT_URL`) | Mock | Module thật của C |
| Auth + dữ liệu | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | Bộ nhớ + đăng nhập dev | Supabase (RLS) |
| Quota | `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN` | Bộ nhớ | Upstash |
| Giới hạn | `GUEST_DAILY_SEARCHES`, `GUEST_DAILY_OUTFITS`, `USER_HOURLY_REQUESTS` | 10 / 1 / 60 | — |

**Quay lui an toàn:** xóa một biến thì phần đó trở về bản giả hoặc local. Không cần sửa code.

---

## 6. Debug

### 6.1 Bốn công cụ

1. **`?debug=1`** trên trang chat: bảng event kèm thời gian từng event (`+812ms products …`) và `request id`.
2. **Log BFF**, mỗi bước 1 dòng:
   ```
   bff.chat step=auth ms=0.5 ok=true rid=a294…
   bff.chat step=quota ms=0.6 ok=true rid=a294… kind=guest
   bff.chat step=first_event ms=10.5 ok=true rid=a294… type=status
   bff.chat step=stream_end ms=873.7 ok=true rid=a294… ended=done products=true
   ```
   `rid` = `X-Request-Id`, được gửi sang agent. Dùng nó để tìm cùng lượt đó trong log của B và Langfuse.
3. **`GET /api/config`** và **`GET /api/health`**: web đang chạy chế độ nào, agent và outfit có sống không (503 nếu hỏng).
4. **`node scripts/smoke.mjs`** trỏ vào URL bất kỳ: 28 bước, báo ✓/✗/⚠.

### 6.2 Triệu chứng → nguyên nhân → cách sửa

| Triệu chứng | Nguyên nhân thường gặp | Cách sửa |
| --- | --- | --- |
| Chat quay mãi, không ra gì | Agent chậm hoặc chết; `AGENT_URL` sai | `/api/health` → `checks.agent`; `?debug=1` xem có `first_event` không |
| Lỗi `AGENT_HTTP_401` | Thiếu hoặc sai `AGENT_API_KEY` | Đặt cùng giá trị ở Vercel và Railway |
| Lỗi `AGENT_STREAM_INCOMPLETE` | Agent đóng kết nối không gửi `done` (crash, proxy cắt) | Xem log B theo `rid` |
| Chữ hiện từng cục lớn thay vì từng chữ | Có proxy đệm (buffer) stream | Header `X-Accel-Buffering: no` đã đặt; kiểm tra lớp proxy/CDN tự dựng |
| Khách bị chặn sau ít lượt / không bao giờ bị chặn trên Vercel | Quota đếm trong bộ nhớ ở nhiều instance | Bật Upstash |
| `next build` báo đọc dữ liệu "outside of `<Suspense>`" | Gọi `cookies()`/`headers()`/`useSearchParams` ở chỗ prerender | Đọc trong route handler, hoặc bọc component trong `<Suspense>` (xem `app/page.tsx`) |
| `/api/health` luôn "ok" dù agent sập | GET bị prerender lúc build | Giữ `await connection()` ở đầu handler |
| Đăng nhập Google quay về `/login?error=callback` | Redirect URL chưa khai trong Supabase | Thêm `https://<domain>/auth/callback` vào Supabase → Auth → URL Configuration |
| Upload ảnh lỗi trên Vercel | Chưa có `SUPABASE_SERVICE_ROLE_KEY` → rơi về data URL quá 4.5 MB | Điền key; tạo bucket `user-uploads` (migration 002) |
| Theme màu tự chọn khó đọc | Màu giữa dải, cả chữ đen lẫn trắng đều tương phản thấp | Chọn đậm/nhạt hơn; bộ có sẵn đã đạt chuẩn |

---

## 7. Những điểm Next.js 16 đã áp dụng (đọc từ `node_modules/next/dist/docs`)

| Quy tắc của bản 16 | Áp dụng |
| --- | --- |
| `middleware.ts` → **`proxy.ts`**, hàm `proxy`, chỉ chạy Node | `src/proxy.ts` |
| Cache Components: gọi `cookies()` ngoài `<Suspense>` = **lỗi build** | Layout và page không đọc request; dữ liệu theo phiên nạp ở client hoặc trong route handler |
| GET không đọc request → **prerender lúc build** | `/api/health`, `/api/config` gọi `await connection()` |
| Bỏ `export const runtime`/`dynamic` khi bật Cache Components | Không dùng; chỉ `maxDuration` |
| Request API chỉ còn bất đồng bộ; kiểu `RouteContext`/`LayoutProps` toàn cục | `await ctx.params`; `npm run typecheck` chạy `next typegen` |
| Cache Components giữ trạng thái route cũ (`<Activity>`) | "Cuộc trò chuyện mới" chủ động reset state; ref `knownId` chống nạp trùng |
| Luật React mới: không `setState` đồng bộ trong effect; hàm phải "thuần" khi render | Đã sửa theo lint; cập nhật lịch sử bằng "tăng version", đếm số lần hỏi lại render thay vì `Date.now()` |

---

## 8. Mở rộng sau này: làm ở đâu

| Muốn | Sửa | Không phải sửa |
| --- | --- | --- |
| B đổi tên field / thêm event | `lib/contracts/events.ts` (+ cập nhật `contracts/mock_responses.json`) | UI |
| Thêm trang | `app/<tên>/page.tsx` (vỏ tĩnh) + component client | BFF |
| Thêm endpoint outfit | `resolveOutfitEndpoint` + `OutfitEndpoint` | Route |
| Đổi nhà cung cấp lưu trữ / quota | Thêm class theo `Store` / `QuotaStore`, chọn trong config | Route, UI |
| Thêm ngôn ngữ | `messages/<lang>.json` + `MESSAGES` trong `lib/i18n.ts` | Component |
| Thêm theme Messenger | 1 dòng trong `PRESETS` (test tự kiểm WCAG) | — |
| Tủ đồ cá nhân (P1) | Trang upload + bảng `wardrobe_items` (đã có ở 002); `compose` với `prefer_wardrobe` | — |
| Chia sẻ outfit | `/api/events` loại `share` (đã có) + trang `/o/[id]` | — |

---

## 9. Rà soát: kết quả đã chạy thật (28/11)

| Hạng mục | Kết quả |
| --- | --- |
| `tsc` / ESLint (gồm luật React mới) | Sạch |
| Vitest | **49/49** (SSE, chuẩn hóa event, **hợp đồng với file của B**, pipeline BFF, quota, WCAG, lịch sử, i18n, mock agent) |
| `next build` (Cache Components) | Đạt: 5 trang tĩnh, `/c/[id]` prerender một phần, 14 route chạy động (13 API + `/auth/callback`) |
| Server standalone (giống image Docker) | Health 200, trang chủ 200, CSS 200, chat stream đủ event |
| **Smoke end-to-end với agent thật B+C** (`./run-local.sh --smoke`) | **Mọi bước bắt buộc đạt** (chat, so sánh giá, chip, lịch sử, tinh chỉnh nhiều lượt, hồ sơ, gộp khách, RLS kiểu khách ↔ user, trọn luồng outfit) + **1 cảnh báo lệch đặc tả** (dưới đây) |
| Ảnh chụp 390 px (sáng/tối) | Không tràn ngang; 0 lỗi console |

### Lỗi đã phát hiện và sửa trong lúc rà soát

| Lỗi | Phát hiện bởi | Sửa |
| --- | --- | --- |
| 4/9 theme (ocean, forest, sunset, lavender) có chữ trên bong bóng chỉ đạt 3.65–4.23:1 | Test WCAG | Đổi sang tông đậm hơn, tất cả từ 5.0:1 trở lên |
| Nút Dừng không dừng ngay nếu tín hiệu hủy đã bật từ trước | Test hủy giữa chừng | `sleep` kiểm tra `signal.aborted` trước |
| Bật "Bán chạy" mà món bán 12.400 vẫn trên món 28.500 | Smoke test | Mock không cộng điểm cho từ chỉ giới tính/danh mục |
| Thẻ lặp sao và lượt bán ở dòng "vì sao gợi ý" | Ảnh chụp 390 px | Dòng lý do không lặp số (mock); xem kiến nghị cho B |
| Bộ lọc chiếm hết màn hình đầu trên điện thoại | Ảnh chụp 390 px | Gập sẵn trên mobile, cố định ở cột trái trên desktop |
| A giả định `tiktok`, `messages[]`, `cursor`, `why` | Đối chiếu `openapi.yaml` thật | Đã chuyển sang `tiktok_shop`, `message`+`history`, `page`, `why_recommended`… |

### Cần B quyết hoặc bổ sung (hợp đồng)

1. **Hỏi lại khi thiếu giới tính** (Overview §3.1): agent hiện chỉ hỏi khi thiếu *cả* giới tính lẫn ngân sách. Smoke test để ở mức ⚠.
2. **`/v1/search` chưa có `min_rating`/`min_sold`**: BFF đang lọc trên từng trang, nên số lượng mỗi trang có thể ít hơn `page_size`.
3. **`why_recommended` của B lặp lại sao và lượt bán** đã có trên thẻ. Đề xuất viết lý do ("đúng màu rêu, form bomber") thay vì nhắc lại số.
4. **`price_comparison_summary` chỉ có tiếng Việt**: A tự dựng lại từ `other_offers` để dịch được; nên giữ `other_offers` đầy đủ.
5. Endpoint **đặt tên hội thoại bằng LLM** (Overview §5) chưa có; A đang cắt câu đầu (`deriveTitle`).

### Chưa kiểm chứng được (thiếu tài khoản hoặc quyền)

- **Supabase thật** (Google OAuth, email, RLS trên Postgres thật, signed upload): code và migration sẵn sàng, **chưa chạy với project thật**.
- **Upstash thật**: có cài đặt + test logic bằng bộ nhớ.
- **Deploy Vercel / Railway**: chưa có tài khoản ở môi trường này.
- **`docker compose`**: máy hiện tại không có quyền truy cập Docker (`permission denied … docker.sock`), nên **image chưa được build thử**. Đã kiểm thay bằng server standalone dựng y như image.

### Backlog A (theo thứ tự)

1. Deploy lên Vercel với agent trên Railway (tài liệu 07, giai đoạn 1).
2. Supabase: chạy migration 001→003, bật Google, thử đăng nhập trên điện thoại.
3. Upstash cho quota; gắn UptimeRobot vào `/api/health`.
4. Playwright chụp màn hình 390 px tự động trong CI (script tạm đã có ở bước rà soát).
5. P1: tủ đồ cá nhân, chia sẻ outfit, LLM đặt tên hội thoại.

---

## 10. Tài liệu gốc

| Thư viện | Dùng ở | Đọc |
| --- | --- | --- |
| Next.js 16 (đi kèm cài đặt) | toàn bộ | `role-a-web/node_modules/next/dist/docs/` — Proxy, Route Handlers, Cache Components, Authentication with Cache Components, Backend for Frontend |
| Supabase SSR | `lib/auth/*`, `proxy.ts` | `node_modules/@supabase/ssr/README.md` · https://supabase.com/docs/guides/auth/server-side |
| next-intl | `lib/i18n.ts`, `providers.tsx` | https://next-intl.dev/docs |
| Upstash Ratelimit | `lib/quota.ts` | https://upstash.com/docs/redis/sdks/ratelimit-ts/overview |
| Zod 4 | `lib/contracts/*`, route handlers | https://zod.dev |
| shadcn/ui, Tailwind 4 | `components/ui`, `globals.css` | https://ui.shadcn.com · https://tailwindcss.com/docs |
| WCAG 2.x tương phản | `lib/theme.ts` | https://www.w3.org/WAI/WCAG21/Understanding/contrast-minimum |
