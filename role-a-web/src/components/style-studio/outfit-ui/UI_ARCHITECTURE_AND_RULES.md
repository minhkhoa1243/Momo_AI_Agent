# MoMo Style Studio — UI/UX Architecture, Design Rules & Extension Ports

## 1. Design Intention & Product Philosophy

MoMo Style Studio is a **full-viewport (`100dvh`), frameless interactive styling stage** where the user perceives an outfit at human-body scale rather than scrolling through e-commerce product cards. It is **fully integrated into `role-a-web` (`/studio`)** and **100% self-contained with zero external downloads required**.

Core intentions:
1. **Flat styling workspace**: The outfit board uses an opaque background and scrolls inside the fixed-height app. The personal cart and assistant collapse independently. Controls use Lucide icons, solid surfaces and thin borders.
2. **Data-driven UI library decoupled from AI classification**: Everything inside `outfit-ui/` is a reusable presentation & interaction library. Product categorization, AI outfit generation, dynamic themes, pricing, and chatbot logic live in `style-studio-view.tsx` + `src/lib/style-studio/layers.ts` and connect via props and Extension Ports.
3. **Shared design tokens**: Studio uses the app canvas and section heading from Chat and Saved. Occasion presets control outfit data and labels.
4. **Human-proportion invisible snap-tiles**: Garments snap into viewport-scaled (`vh`) invisible bounding tiles so hats, eyewear, tops, bottoms, handheld bags, and shoes always maintain balanced anatomical proportions regardless of source PNG dimensions.
5. **Two-tier spatial navigation connected to live Backend (BFF → Role B + Role C)**:
   - **Per-item controls** (hover-only):
     - Left/right Lucide arrows (`onRotateSlot`) fetch and cycle through **real products** from `POST /api/search` (cached per `subkind` via `rotatePoolItem`, with seamless fallback to `FALLBACK_CATALOG`).
     - A compact rotator bar directly below the item spins it, shows the live `ProductInfoPort` `<BuyBadge />` (real price + `Mua ↗` shop link), or triggers 3D inspection.
     - A frameless Gemini-style search line + 3 single-line recommendations float cleanly to the right of the right arrow (`left: calc(100% + 22px)`), querying `POST /api/search` live.
   - **Whole-outfit controls**:
     - Click the side arrows (`EdgeShuffleControls`) to cycle `OUTFIT_STYLES` and call `POST /api/outfit/compose` with the corresponding `STYLE_OCCASION`, budget and slot locks.
     - Single outer circular podium ring (`PodiumTurnRing`) with a soft rounded arrow that moves and points 1:1 in the exact direction of mouse drag, allows continuous dragging past `±180°` (back view) without locking, and runs a damped `requestAnimationFrame` spring-return animation on release so both arrow and outfit smoothly bounce back to `0°`.
     - Single-line `BaseTurntable` bar underneath the podium for `360° OUTFIT` drag/step rotation, `Trước / Sau` flip, `+ Ảnh trước/sau` upload, and inline `3D Cả Outfit` toggle.
6. **Embedded 60fps WebGL2 3D Volumetric Stage (Zero External Downloads)**: Clicking 3D composites the active front + back cutouts via the built-in SSRF-guarded Next.js `/api/img-proxy` route (`net-guard.ts`) and renders a lightweight `128×170` textured WebGL2 volumetric front+back shell directly inline on the main stage (`< 50ms`, 100% sharp original garment photography).

---

## 2. Architecture & Component Map

Integrated location in unified web app: `role-a-web/src/components/style-studio/` (standalone reference mirror in `apps/web/src/components/outfit-ui/`).

| Module | Responsibility |
| :--- | :--- |
| `style-studio-view.tsx` | Unified `/studio` page orchestrator connecting `OutfitStage` to real BFF endpoints (`POST /api/search`, `POST /api/outfit/compose`, `GET/POST/DELETE /api/outfits`), `ProductInfoPort` (`<BuyBadge />`), `ChatBotTabPort` (`<Assistant />`), `SavedPanel`, and `sessionStorage` chat-to-studio seeding (`/studio?seed=1`). |
| `style-studio-ports.css` | Opaque surfaces for Extension Port overlays (`<BuyBadge />`, `<Assistant />`, `<SavedPanel />`, collapsed pill) using the shared surface and foreground tokens. |
| `src/lib/style-studio/layers.ts` | Pure data-mapping layer (`productToUi`, `candidateToUi`, `toSlot`, `slotToComboItem`, `comboItemToSlot`, `rotatePoolItem`, `SUBKIND_ROTATE_QUERY`) covered by Vitest in `tests/studio.test.ts`. |
| `outfit-ui/OutfitStage.tsx` | Core stage orchestrator: anatomical layer grouping, left-side accessory rail, inline 3D stage switching, Front/Back state, and Extension Port mount points. |
| `outfit-ui/GarmentBackdropSlot.tsx` | Invisible snap-tile slot with double-sided CSS 3D front/back faces (`backface-visibility: hidden`), left/right Lucide arrows, rotator bar, `ProductInfoPort` badge mount, and right-anchored `SearchLine`. |
| `outfit-ui/SearchLine.tsx` | Frameless animated hairline (`scaleX(0 -> 1)`) + up to 3 monochrome-glyph recommendation lines (`Name · Brand`) with live hover preview and debounced `onRemoteSearch`. |
| `outfit-ui/InsertGapLine.tsx` | Hoverable inter-layer insertion zones (`34px` tall at `#gap-top` for Hat/Eyewear, `20px` between layers). |
| `outfit-ui/EdgeShuffleControls.tsx` | Keyboard-accessible Lucide arrows that request another occasion from the agent. |
| `outfit-ui/PodiumTurnRing.tsx` | Single outer elliptical podium ring with mouse-direction 1:1 arrow, continuous drag past `±180°`, and damped spring-back to `0°` on release. |
| `outfit-ui/BaseTurntable.tsx` | Single-line bottom bar: `360° OUTFIT` drag/step rotation, `Trước / Sau` segmented switch, `+ Ảnh trước/sau` uploader, and `3D Cả Outfit` toggle. |
| `outfit-ui/NativeSplatStage.tsx` | Zero-dependency embedded WebGL2 textured volumetric front+back 3D mesh renderer preserving 100% sharp garment photography at 60fps. |
| `outfit-ui/outfitCompositor.ts` | Offscreen `960×1280` transparent RGBA compositor using built-in `/api/img-proxy` to combine all active slots (front or back) for 3D rendering. |
| `outfit-ui/ports.ts` & `types.ts` | Strongly typed Extension Port (`ChatBotTabPort`, `ProductInfoPort`, `Splat3DProviderPort`) and data (`OutfitSlot`, `OutfitItemData`) contracts. |

---

## 3. Hard UI/UX Rules (Non-Negotiable)

1. **Strict Anatomical Layer Hierarchy**:
   - `layer: 10` — Hat (`tileTier: "hat"`, weight `0.36`)
   - `layer: 20` — Eyewear / Necklace (`tileTier: "eyewear"`, weight `0.20`) — **MUST always sit below Hat**
   - `layer: 30` — Top / Outerwear (`tileTier: "top"`, weight `1.18`)
   - `layer: 40` — Bag / Handheld (`placement: "side-left"`, `tileTier: "bag"`) — **MUST sit on the left rail**
   - `layer: 50` — Bottom / Pants (`tileTier: "bottom"`, weight `1.30`)
   - `layer: 60` — Shoes (`tileTier: "shoes"`, weight `0.50`, `renderAsPair: true` for single-shoe assets)
2. **Real Cutout & Back-View Integrity**:
   - All garment images MUST be transparent PNG cutouts of real clothing — zero white rectangular boxes, zero human model bodies.
   - Back views use dedicated un-flipped back cutouts (`public/garment-backs/*.png`) rendered on the `180°` back face (`backface-visibility: hidden`).
   - Shoes MUST always display as a matched pair.
3. **Non-Overlapping Search & Navigation**:
   - `.garment-drawer` MUST remain anchored inside `.garment-center` at `left: calc(100% + 22px)` with a `26px` invisible hover bridge so search/recommendations never overlap the right `>` arrow.
   - `.base-turntable__controls` MUST remain single-line (`flex-wrap: nowrap; white-space: nowrap;`).
   - `<span className="eyebrow">` MUST display only the outfit style name.
4. **Flat surfaces and independent scrolling**:
   - Extension panels and controls use opaque surfaces, 1px borders and Lucide icons. Keep the app header fixed and scroll the outfit board and drawers independently.
   - A saved cart item can be selected or dropped on the board. Its typed slot replaces the previous item in the same position. Full-body garments replace the top and bottom.

---

## 4. Extension Ports (Live in `role-a-web/src/components/style-studio/style-studio-view.tsx`)

1. **`ports.chatBot` (`ChatBotTabPort`)**: Mounted at `bottom-right` with `<Assistant />` — occasion chips, budget input/prompt parser, per-slot lock toggles, itemized buy list + total VND, live `POST /api/outfit/compose`, and `POST /api/outfits` save.
2. **`ports.productInfo` (`ProductInfoPort`)**: Mounted inside `.item-rotator` with `<BuyBadge />` — displays real VND price and `Mua ↗` external link (or `demo` tag for fallback cutouts).
3. **`ports.splat3D` (`Splat3DProviderPort`)**: Connected to `momoSplat3DProvider` + inline `NativeSplatStage` WebGL2 renderer (zero external downloads).
