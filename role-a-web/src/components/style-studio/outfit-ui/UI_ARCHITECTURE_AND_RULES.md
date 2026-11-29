# MoMo Style Studio — UI/UX Architecture, Design Rules & Extension Ports

## 1. Design Intention & Product Philosophy

MoMo Style Studio is a **full-viewport (`100dvh`), frameless interactive styling stage** where the user perceives an outfit at human-body scale rather than scrolling through e-commerce product cards. **Everything runs 100% self-contained inside `apps/web` with zero external downloads required.**

Core intentions:
1. **Zero-chrome visual focus**: No persistent top/bottom toolbars, no white rectangular product boxes, no vertical page scrollbar. Garments float seamlessly over a soft-focus Blender 3D boutique backdrop (`public/blender-icons/store-backdrop-3d.png`) with radial floor/backdrop shadows and Apple Liquid Glass frosted controls.
2. **Data-driven UI library decoupled from AI classification**: Everything inside `src/components/outfit-ui/` is a reusable presentation & interaction library. Product categorization, AI outfit generation, dynamic themes, pricing, and chatbot logic live outside the UI primitives and connect via props and Extension Ports.
3. **Style-driven Typography & Ambient Theme (`OutfitStageTheme`)**: Each outfit style (supplied by the built-in rule set in `outfit-catalog.ts` or dynamically by an AI agent) defines its own `backdropTint`, `accent`, `ink`, and editorial typography (`titleFont`, `titleSize`, `titleWeight`, `titleStyle`, `titleLetterSpacing`, `titleTransform`, `eyebrowFont`, `eyebrowSize`, `eyebrowLetterSpacing`). The eyebrow label strictly displays only the style name.
4. **Human-proportion invisible snap-tiles**: Garments snap into viewport-scaled (`vh`) invisible bounding tiles so hats, eyewear, tops, bottoms, handheld bags, and shoes always maintain balanced anatomical proportions regardless of source PNG dimensions.
5. **Two-tier spatial navigation**:
   - **Per-item controls** (hover-only): Left/right Blender 3D arrows swap only that slot; a compact Liquid Glass rotator bar directly below the item spins it or triggers 3D inspection; a frameless Gemini-style search line + 3 single-line recommendations float cleanly to the right of the right arrow (`left: calc(100% + 22px)`).
   - **Whole-outfit controls**:
     - Outer viewport edge shuffle capsules (`EdgeShuffleControls`, Apple Liquid Glass tabs pinned flush to left/right viewport edges with clear contrast at rest and `420ms` dwell delay).
     - Single outer circular podium ring (`PodiumTurnRing`) with a soft rounded arrow that moves and points 1:1 in the exact direction of mouse drag, allows continuous dragging past `±180°` (back view) without locking, and runs a damped spring-return animation on pointer release so both arrow and outfit smoothly bounce back to `0°`.
     - Single-line `BaseTurntable` bar underneath the podium for `360° OUTFIT` drag/step rotation, `Trước / Sau` flip, `+ Ảnh trước/sau` upload, and inline `3D Cả Outfit` toggle.
6. **Embedded 60fps WebGL2 3D Volumetric Stage (Zero External Downloads)**: Clicking 3D composites the active front + back cutouts via the built-in Next.js `/api/img-proxy` route and renders a lightweight `128×170` textured WebGL2 volumetric front+back shell directly inline on the main stage (`< 50ms`, 100% sharp original garment photography, no heavy ONNX/model downloads).

---

## 2. Architecture & Component Map

Location: `apps/web/src/components/outfit-ui/`

| Module | Responsibility |
| :--- | :--- |
| `OutfitStage.tsx` | Top-level stage orchestrator: anatomical layer grouping, left-side accessory rail, dynamic `OutfitStageTheme` CSS variables, inline 3D stage switching, Front/Back state, and Extension Port mount points. |
| `GarmentBackdropSlot.tsx` | Individual invisible snap-tile slot with true double-sided CSS 3D front/back faces (`backface-visibility: hidden`), hover backdrop shadow, left/right Blender arrows, Liquid Glass rotator bar, `ProductInfoPort` badge mount, and right-anchored `SearchLine`. |
| `SearchLine.tsx` | Frameless animated hairline (`scaleX(0 -> 1)`) + up to 3 monochrome-glyph recommendation lines (`Name · Brand`) with live hover preview and optional debounced `onRemoteSearch` AI Agent + DB hook. |
| `InsertGapLine.tsx` | Hoverable inter-layer insertion zones (`34px` tall at `#gap-top` for Hat/Eyewear, `20px` between layers) that reveal frameless accessory search. |
| `EdgeShuffleControls.tsx` | High-contrast Apple Liquid Glass outer-edge shuffle capsules with Blender 3D orb + arrows (`420ms` dwell delay). |
| `PodiumTurnRing.tsx` | Single outer elliptical podium ring with mouse-direction 1:1 arrow, continuous drag past `±180°`, and damped `requestAnimationFrame` spring-back to `0°` on release. |
| `BaseTurntable.tsx` | Single-line Liquid Glass bottom bar: `360° OUTFIT` drag/step rotation, `Trước / Sau` segmented switch, `+ Ảnh trước/sau` uploader, and `3D Cả Outfit` toggle. |
| `NativeSplatStage.tsx` | Zero-dependency embedded WebGL2 textured volumetric front+back 3D mesh renderer (`TEXTURE_2D` + mipmaps + depth relief + subtle fabric normal shading) preserving 100% sharp garment photography at 60fps. |
| `outfitCompositor.ts` | Offscreen `960×1280` transparent RGBA compositor using built-in `/api/img-proxy` to combine all active slots (front or back) cleanly for 3D rendering. |
| `ports.ts` | Strongly typed Extension Port contracts (`ChatBotTabPort`, `ProductInfoPort`, `Splat3DProviderPort`). |
| `types.ts` | Core UI data contracts (`OutfitItemData`, `OutfitSlot`, `OutfitStageTheme`, `OutfitStageProps`, `TileTier`). |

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
4. **Core UI Independence**:
   - Core components must never hardcode AI classification, chatbot logic, or e-commerce pricing layouts — inject them exclusively via `ports` and `theme`.

---

## 4. Extension Ports (Ready in Source Code, Unbuilt by Design)

All ports are defined in `ports.ts` and mounted cleanly in `OutfitStage.tsx` & `GarmentBackdropSlot.tsx`:

1. **`ports.chatBot` (`ChatBotTabPort`)**:
   - Mount point: `<div className="stage-port-chatbot stage-port-chatbot--{dockPosition}" data-port="chatbot-tab">` inside `.look-stage`.
   - Receives `ChatBotTabPortContext` (live `slots`, `viewSide`, `stageMode`, `activeProduct`, plus mutation actions `selectSlotItem`, `rotateSlot`, `removeSlot`, `scrambleOutfit`, `setViewSide`, `triggerFullOutfit3D`).
2. **`ports.productInfo` (`ProductInfoPort`)**:
   - Mount point A (per-item hover badge): inside `.item-rotator` (`data-port="product-badge"`).
   - Mount point B (product detail panel): inside `.look-stage` (`data-port="product-detail"`).
   - Consumes `item.productMeta` (`ProductMetadata`).
3. **`ports.splat3D` (`Splat3DProviderPort`)**:
   - Optional pluggable 3D backend interface (`generateSplat(req) -> { plyUrl, side, source }`) if a downstream team later plugs in a cloud 3D service; by default `NativeSplatStage.tsx` runs 100% locally in WebGL2 with zero downloads.

---

## 5. Notes for Future Enhancements

- **Narrow Mobile Viewports (`< 640px`)**: The single-line `BaseTurntable` bar and left-side bag rail are calibrated for desktop/tablet studio screens; narrow phones may benefit from a compact collapsible drawer in a future mobile pass.
- **Custom Back Views for Unseen Remote Brands**: Built-in catalog items ship with embedded `public/garment-backs/*.png` cutouts; newly searched remote items without a `backImage` URL fall back cleanly until a back photo is attached via `+ Ảnh sau`.
