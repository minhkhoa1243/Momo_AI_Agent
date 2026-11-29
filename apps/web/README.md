# MoMo Style Studio (`apps/web`)

Full-viewport (`100dvh`) minimalist interactive outfit studio with Apple Liquid Glass 3D UI assets, per-style editorial themes (font, size, palette), continuous 360° spring-return podium rotation, real front/back garment cutouts, and an embedded 60fps WebGL2 3D volumetric outfit viewer.

**100% self-contained — no extra model weights, external servers, or asset downloads required.**

## Quick Start (Zero Extra Downloads)

```bash
cd apps/web
npm install
npm run dev
```

Open `http://localhost:3000`.

### Optional: Connect Live AI Agent + Hybrid RAG Backend

By default, `apps/web` runs smoothly with its built-in catalog and assets. If you also want live brand/URL search powered by `services/agent`, start the FastAPI service on port `8000` (or set `NEXT_PUBLIC_AGENT_API_URL`):

```bash
cd services/agent
uvicorn app.main:app --reload --port 8000
```

## Bundled Assets (Embedded in Repo)

- `public/blender-icons/` — Pre-rendered Apple Liquid Glass 3D UI kit (`liquid-glass-pill.png`, `liquid-glass-switch.png`, `liquid-glass-box.png`, `liquid-glass-indicator.png`, `arrow-left-3d.png`, `arrow-right-3d.png`, `shuffle-orb-3d.png`, `store-backdrop-3d.png`, `acc-sunglasses-3d.png`, `acc-necklace-3d.png`).
- `public/garment-backs/` — Pre-rendered transparent back-view cutouts (`back-cap.png`, `back-jacket-utility.png`, `back-oxford-shirt.png`, `back-backpack.png`, `back-jeans.png`, `back-converse.png`) for authentic front/back 3D inspection.
- `src/app/api/img-proxy/route.ts` — Built-in Next.js CORS-safe image proxy so 3D compositing works immediately with `npm run dev`.

## Architecture & Extension Ports

See full UI/UX rules, component map, theme typography contract, and unbuilt Extension Ports (`ChatBotTabPort`, `ProductInfoPort`, `Splat3DProviderPort`) in:
- `src/components/outfit-ui/UI_ARCHITECTURE_AND_RULES.md`

## Đã ghép vào web chính (`role-a-web` → trang `/studio`)

Giao diện này chạy trên Render qua `role-a-web/src/components/style-studio/`, nối với dữ liệu thật qua BFF:
- **Tìm món** (SearchLine): `POST /api/search` của role-a-web → agent B. Trình duyệt **không** gọi thẳng agent (trên cloud agent cần `AGENT_API_KEY`, chỉ BFF giữ được).
- **ProductInfoPort**: hover món → giá + nút "Mua ↗". **ChatBotTabPort**: trợ lý (dịp mặc, ngân sách, "Gợi ý hàng thật" = `POST /api/outfit/compose` của C, Lưu outfit → Supabase).
- `/api/img-proxy` bản role-a-web có chặn SSRF (bản ở đây tải mọi URL — đừng deploy công khai).
- Server 3D phụ (`127.0.0.1:8766`, `localhost:5173`) chỉ được gọi khi đặt `NEXT_PUBLIC_OUTFIT_360_API_URL` hoặc khi chạy trên máy dev.

**Sửa giao diện:** sửa ở đây, rồi đồng bộ sang role-a-web:
```bash
cp -r apps/web/src/components/outfit-ui/. role-a-web/src/components/style-studio/outfit-ui/   # xem lại 4 chỗ đã sửa cho React 19/cloud
python3 tools/scope_css.py apps/web/src/app/globals.css role-a-web/src/components/style-studio/style-studio.css
```
`scope_css.py` bọc mọi rule CSS dưới `.momo-style-studio` để không làm vỡ trang chat.
