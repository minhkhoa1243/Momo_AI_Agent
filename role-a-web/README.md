# role-a-web — Web + BFF của MOMO AI Agent (vai trò A)

Gồm 2 phần:
- **Giao diện chat** chia 3 vùng (lịch sử · chat · kết quả), trang "Xem tất cả", Studio outfit, Hồ sơ, Đăng nhập.
- **BFF** (Next.js Route Handlers) nằm giữa trình duyệt và agent Python của B+C. BFF lo xác thực, quota khách, lưu lịch sử, và chuẩn hóa stream của agent.

Next.js 16.4 (App Router, Turbopack, Cache Components) · React 19 · TypeScript · Tailwind 4 · token kiểu shadcn/ui · next-intl · next-themes · Supabase SSR · Upstash Ratelimit · Zod 4 · Vitest.

Kiến trúc, pipeline và cách debug: [docs-word/06 - Phân tích & Kiến trúc vai trò A.md](../docs-word/06%20-%20Phân%20tích%20&%20Kiến%20trúc%20vai%20trò%20A.md).
Lộ trình đưa lên cloud và kiểm nghiệm: [docs-word/07 - Chạy service & kiểm nghiệm sớm.md](../docs-word/07%20-%20Chạy%20service%20&%20kiểm%20nghiệm%20sớm.md).

> **Next.js 16 khác bản cũ.** Trước khi sửa code, đọc `AGENTS.md` và tài liệu trong `node_modules/next/dist/docs/`. Những điểm hay vấp nhất:
> - `proxy.ts` thay cho `middleware.ts`.
> - Đọc `cookies()` ngoài `<Suspense>` làm build lỗi.
> - Một `GET` không đọc request sẽ bị prerender lúc build.
> - Không còn `export const runtime` hay `dynamic`.

---

## 1. Chạy

**Cách nhanh nhất: cả hệ thống bằng 1 lệnh, chạy từ gốc repo.** Lệnh này bật web A cùng agent thật của B+C, không cần key.

```bash
./run-local.sh            # http://localhost:3000  (agent: http://localhost:8000/docs)
./run-local.sh --smoke    # khởi động → smoke test end-to-end → tắt (chạy trước mỗi demo)
```

**Chỉ chạy web**, với agent và outfit giả (không cần Python):

```bash
cd role-a-web
npm ci
npm run dev               # http://localhost:3000 — AGENT_MODE=mock mặc định
```

Không có file `.env` thì mọi thứ chạy giả trong bộ nhớ. Muốn bật phần thật, chép `.env.example` thành `.env.local` rồi điền (xem mục 4).

Mẹo thử giao diện ở chế độ mock:
- Gõ `#loi` để giả lập lỗi.
- Gõ `#cham …` để giả lập agent chậm 6 giây.
- Thêm `?debug=1` vào URL để hiện bảng event kèm thời gian từng bước.

## 2. Lệnh

| Lệnh | Việc |
| --- | --- |
| `npm run dev` | Chạy dev (Turbopack) |
| `npm run build` / `npm start` | Build và chạy production (`output: "standalone"`; xem `run-local.sh --prod`) |
| `npm run typecheck` | Sinh kiểu route (`next typegen`) rồi chạy `tsc` |
| `npm run lint` | ESLint (gồm các luật mới của React cho hook và tính "thuần") |
| `npm test` | Vitest: 63 test (SSE, Studio + outfit đã lưu, chuẩn hóa event, **hợp đồng với `contracts/mock_responses.json` của B**, pipeline BFF, quota, theme WCAG, lịch sử, i18n) |
| `npm run check` | Chạy cả typecheck, lint và test |
| `BASE_URL=… node scripts/smoke.mjs` | Smoke test vào một URL bất kỳ (local hoặc đã deploy) |

## 3. Cấu trúc

```
src/
├─ app/
│  ├─ page.tsx, c/[id]/page.tsx     # chat (ChatApp) — vỏ tĩnh, dữ liệu nạp ở client
│  ├─ search/ studio/ profile/ login/
│  ├─ api/chat/route.ts             # POST → SSE (pipeline: lib/chat-pipeline.ts)
│  ├─ api/search/                   # "Xem tất cả" + bấm chip xếp lại
│  ├─ api/outfit/[...slug]/         # proxy CỐ ĐỊNH tới /v1/outfit/* của C
│  ├─ api/conversations/ profile/ me/ events/ upload/ dev-login/ health/ config/
│  └─ auth/callback/route.ts        # Supabase OAuth / xác minh email
├─ proxy.ts                         # X-Request-Id + làm mới phiên Supabase
├─ lib/
│  ├─ config.ts                     # NƠI DUY NHẤT chọn chế độ (mock/http, memory/supabase, memory/upstash)
│  ├─ contracts/                    # product.ts, events.ts (chuẩn hóa SSE của B), outfit.ts (C9)
│  ├─ agent/                        # AgentClient/OutfitClient: http.ts (B+C thật) | mock/ (giả, có xếp hạng như B)
│  ├─ store/                        # Store: memory.ts | supabase.ts (RLS)
│  ├─ auth/                         # viewer.ts (user/khách/dev), supabase-server.ts, supabase-browser.ts
│  ├─ chat-pipeline.ts              # validate → auth → quota → load_context → stream → collect → persist
│  ├─ quota.ts  sse.ts  trace.ts  theme.ts  history.ts  i18n.ts  guest-store.ts
├─ hooks/use-agent-chat.ts          # đọc stream BFF ở trình duyệt
├─ components/ chat/ history/ search/ studio/ profile/ ui/
└─ messages/vi.json, en.json
tests/  scripts/smoke.mjs  Dockerfile  .env.example
```

## 4. Biến môi trường (`.env.example`)

| Nhóm | Biến | Không điền thì |
| --- | --- | --- |
| Agent B+C | `AGENT_MODE=http`, `AGENT_URL`, `AGENT_API_KEY`, `OUTFIT_MODE=http` | Dùng agent/outfit giả |
| Supabase (A2) | `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | Lưu trong bộ nhớ + đăng nhập dev (tắt ở production) |
| Upstash (A3) | `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN` | Quota đếm trong bộ nhớ (không đúng khi nhiều instance) |
| Quota | `GUEST_DAILY_SEARCHES=10`, `GUEST_DAILY_OUTFITS=1`, `USER_HOURLY_REQUESTS=60` | Giá trị mặc định này |

Kiểm tra web đang chạy chế độ nào: `GET /api/config` hoặc `GET /api/health`.

## 5. Deploy

- **Render (khuyến nghị):** `render.yaml` ở gốc repo deploy cả web (dùng `Dockerfile` trong thư mục này) lẫn agent. Vào dashboard.render.com → New → Blueprint → chọn repo, rồi điền `AGENT_URL`.
- **Netlify:** `netlify.toml` ở gốc repo (base `role-a-web`). Chỉ host được web; agent vẫn chạy trên Render. Chưa build thử.
- **Vercel / Railway / Docker:** Vercel đặt Root Directory = `role-a-web`. Railway dùng `Dockerfile`. `docker compose up --build` ở gốc repo chạy cả web lẫn agent.

Từng bước chi tiết nằm trong tài liệu 07.

## 6. Style Studio (`/studio`)

Giao diện từ `apps/web` (MoMo Style Studio: bục xoay 360°, 3D WebGL2, Liquid Glass) ở `src/components/style-studio/`:
- `outfit-ui/` — thư viện UI của apps/web (chỉ sửa cho React 19 + chặn gọi localhost trên cloud).
- `style-studio-view.tsx` — nối UI với BFF qua các Extension Port: hover = giá + link mua, trợ lý (dịp mặc/ngân sách → C compose), Lưu outfit (Supabase).
- `style-studio.css` — **sinh tự động** từ `apps/web/src/app/globals.css` bằng `tools/scope_css.py` (không sửa tay).
- `src/app/api/img-proxy` — proxy ảnh cho bộ dựng 3D, có chặn SSRF (`src/lib/style-studio/net-guard.ts`).

## 7. Lưu ý

- Dữ liệu mock (`src/lib/agent/mock/catalog.ts`) là **GIẢ**: giá và số liệu là bịa, link trỏ về `example.com`. Chỉ dùng để dựng UI, không dùng cho demo hay pitch.
- Ảnh sản phẩm dùng `<img>` thay vì `next/image`, vì ảnh đến từ CDN của nhiều sàn khác nhau.
