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
