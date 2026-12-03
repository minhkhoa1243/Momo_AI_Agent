"use client";

import { Fragment, useCallback, useRef, useState } from "react";
import { useTranslations } from "next-intl";
import { SectionHeading } from "@/components/ui/design";
import { clipboardImage } from "@/lib/clipboard-image";
import AiOutfitPreview from "./AiOutfitPreview";
import { BaseTurntable } from "./BaseTurntable";
import { EdgeShuffleControls } from "./EdgeShuffleControls";
import { GarmentBackdropSlot } from "./GarmentBackdropSlot";
import { InsertGapLine } from "./InsertGapLine";
import { NativeSplatStage } from "./NativeSplatStage";
import { composeFullOutfitDataUrl } from "./outfitCompositor";
import { PodiumTurnRing } from "./PodiumTurnRing";
import { SharpFullViewModal, type SharpEngineStatus } from "./SharpFullViewModal";
import type { OutfitItemData, OutfitSlot, OutfitStageProps } from "./types";

type LayerGroup = {
  layer: number;
  slots: OutfitSlot[];
  weight: number;
};

function groupSlotsByLayer(slots: OutfitSlot[]): LayerGroup[] {
  const map = new Map<number, OutfitSlot[]>();
  for (const slot of slots) {
    const bucket = map.get(slot.layer);
    if (bucket) bucket.push(slot);
    else map.set(slot.layer, [slot]);
  }
  return Array.from(map.entries())
    .sort(([a], [b]) => a - b)
    .map(([layer, groupSlots]) => ({
      layer,
      slots: groupSlots,
      weight: Math.max(...groupSlots.map((s) => s.weight ?? 1))
    }));
}

export function OutfitStage({
  eyebrow,
  title,
  slots,
  getSlotRecommendations,
  getGapRecommendations,
  onSelectSlotItem,
  onRotateSlot,
  onRemoveSlot,
  onInsertFromGap,
  onScrambleOutfit,
  onRemoteSearch,
  shufflePulse = false,
  sharpLocalUrl,
  ports
}: OutfitStageProps) {
  const t = useTranslations("cart");
  const [pasteError, setPasteError] = useState(false);
  const [outfitYaw, setOutfitYaw] = useState(0);
  const [isTurningPodium, setIsTurningPodium] = useState(false);
  const [viewSide, setViewSide] = useState<"front" | "back">("front");
  const [appendedViews, setAppendedViews] = useState<{ front?: string; back?: string }>({});
  const [stageMode, setStageMode] = useState<"2d" | "3d">("2d");
  const [active3D, setActive3D] = useState<"item" | "studio-ai">("item");
  const [aiOutfit, setAiOutfit] = useState<{ key: string; slots: OutfitSlot[]; referenceImage?: string } | null>(null);
  const [aiModelVisible, setAiModelVisible] = useState(false);
  const [inspectedProduct, setInspectedProduct] = useState<{ item: OutfitItemData; slot?: OutfitSlot } | null>(null);

  // Native WebGL2 3D volumetric stage state
  const [nativeSplat, setNativeSplat] = useState<{
    frontPlyUrl: string | null;
    backPlyUrl: string | null;
    label: string;
  }>({ frontPlyUrl: null, backPlyUrl: null, label: "" });

  // Browser ml-sharp-web fallback state
  const [fullViewItem] = useState<OutfitItemData | null>(null);
  const [isComposingOutfit, setIsComposingOutfit] = useState(false);
  const [sharpStatus, setSharpStatus] = useState<SharpEngineStatus>({
    modelLoadState: "idle",
    modelLoaded: false,
    isBusy: false,
    statusText: "",
    errorText: null,
    hasResult: false,
    generationKey: 0
  });
  const awaitingRevealRef = useRef(false);
  // Bản state của awaitingRevealRef để đọc lúc render (React 19: không đọc ref.current trong render).
  // Lưu ý: hiện chưa có chỗ nào đặt cờ này thành true → 2 dòng trạng thái SHARP bên dưới chưa bao giờ hiện.
  const [awaitingReveal, setAwaitingReveal] = useState(false);

  const handleSharpStatus = useCallback((next: SharpEngineStatus) => {
    setSharpStatus(next);
    if (awaitingRevealRef.current && next.hasResult && !next.isBusy && !next.errorText) {
      awaitingRevealRef.current = false;
      setAwaitingReveal(false);
      setStageMode("3d");
    }
  }, []);

  const handleYawChange = useCallback((deg: number) => {
    setOutfitYaw(deg);
    const normalized = ((deg % 360) + 360) % 360;
    if (normalized > 90 && normalized < 270) {
      setViewSide("back");
    } else {
      setViewSide("front");
    }
  }, []);

  const handleSpringReturn = useCallback(() => {
    setIsTurningPodium(false);
    setViewSide("front");
    setOutfitYaw(0);
    setStageMode("2d");
  }, []);

  const handleToggleSide = useCallback((side: "front" | "back") => {
    setIsTurningPodium(false);
    setViewSide(side);
    setOutfitYaw(side === "back" ? 180 : 0);
    if (active3D !== "studio-ai") setStageMode("2d");
  }, [active3D]);

  const handleAppendViewImage = useCallback((side: "front" | "back", dataUrl: string) => {
    setAppendedViews((prev) => ({ ...prev, [side]: dataUrl }));
    setViewSide(side);
    setOutfitYaw(0);
    setStageMode("2d");
  }, []);

  const handleTriggerItem3D = useCallback(
    async (item: OutfitItemData) => {
      setIsComposingOutfit(true);
      try {
        const frontImg = await composeFullOutfitDataUrl(
          [{ slotId: "single", layer: 30, label: item.name, item }],
          sharpLocalUrl ?? "http://localhost:5173",
          "front"
        );
        const backImg = item.backImage
          ? await composeFullOutfitDataUrl(
              [{ slotId: "single", layer: 30, label: item.name, item }],
              sharpLocalUrl ?? "http://localhost:5173",
              "back"
            )
          : null;
        setNativeSplat({
          frontPlyUrl: frontImg,
          backPlyUrl: backImg,
          label: item.name
        });
        setActive3D("item");
        setStageMode("3d");
      } finally {
        setIsComposingOutfit(false);
      }
    },
    [sharpLocalUrl]
  );

  const handleOpenFullOutfit3D = useCallback(() => {
    const referenceImage = appendedViews.front || appendedViews.back;
    if (isComposingOutfit || (!slots.length && !referenceImage)) return;
    setIsTurningPodium(false);
    setOutfitYaw(0);
    setViewSide("front");
    const key = JSON.stringify([referenceImage, slots.map(({ slotId, item }) => [slotId, item.id, item.originalImage || item.image, item.imageFilter])]);
    setAiOutfit((previous) => previous?.key === key ? previous : { key, slots, referenceImage });
    setActive3D("studio-ai");
    setStageMode("3d");
  }, [appendedViews, isComposingOutfit, slots]);

  const centerSlots = slots.filter((s) => s.placement !== "side-left");
  const sideLeftSlots = slots
    .filter((s) => s.placement === "side-left")
    .sort((a, b) => a.layer - b.layer);

  const rows = groupSlotsByLayer(centerSlots);
  const firstLayer = rows[0]?.layer ?? 30;
  const activeCustomPhoto = appendedViews[viewSide];
  const hasNativePly = Boolean(nativeSplat.frontPlyUrl);
  const aiVisible = stageMode === "3d" && active3D === "studio-ai";

  const isGenerating3D =
    isComposingOutfit ||
    (awaitingReveal && (sharpStatus.isBusy || sharpStatus.modelLoadState === "loading"));
  const sharpStatusNote = sharpStatus.errorText
    ? `SHARP lỗi: ${sharpStatus.errorText.slice(0, 68)}`
    : awaitingReveal && sharpStatus.modelLoadState === "loading"
      ? "Đang nạp model SHARP vào SSD (lần đầu)…"
      : awaitingReveal && sharpStatus.isBusy
        ? "Đang dựng 3D Gaussian Splat ngay trên sân khấu…"
        : undefined;

  return (
    <section className="look-card" tabIndex={0} aria-label={t("outfitBoard")}
      onPaste={(event) => {
        const file = clipboardImage(event.clipboardData);
        if (!file) return;
        event.preventDefault();
        const side = viewSide;
        if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 12 * 1024 * 1024) {
          setPasteError(true);
          return;
        }
        const reader = new FileReader();
        reader.onerror = () => setPasteError(true);
        reader.onload = () => {
          if (typeof reader.result !== "string") return;
          setPasteError(false);
          handleAppendViewImage(side, reader.result);
        };
        reader.readAsDataURL(file);
      }}>
      {pasteError && <p className="studio-paste-error" role="alert">{t("pasteError")}</p>}
      <div className="studio-canvas-scroll scroll-thin">
        <div className="look-stage">
          <SectionHeading eyebrow={eyebrow} title={title} className="canvas-heading" />

          <EdgeShuffleControls
            onScramble={(dir) => {
              setIsTurningPodium(false);
              setOutfitYaw(0);
              setViewSide("front");
              setStageMode("2d");
              onScrambleOutfit(dir);
            }}
          />

          <div className="stage-frame">
            {aiOutfit && (
              <div hidden={!aiVisible}>
                <AiOutfitPreview
                  key={aiOutfit.key}
                  slots={aiOutfit.slots}
                  referenceImage={aiOutfit.referenceImage}
                  yaw={outfitYaw}
                  onYawChange={handleYawChange}
                  onModelView={setAiModelVisible}
                />
              </div>
            )}
            {/* Photorealistic WebGL2 3D Volumetric Outfit Stage (100% exact garment textures, 60fps 360° Front+Back) */}
            <NativeSplatStage
              frontImageUrl={nativeSplat.frontPlyUrl}
              backImageUrl={nativeSplat.backPlyUrl}
              visible={stageMode === "3d" && active3D === "item" && hasNativePly}
              label={nativeSplat.label}
              yawDeg={outfitYaw}
              onYawChange={handleYawChange}
              onClose={() => setStageMode("2d")}
            />

            {/* Persistent inline ml-sharp-web fallback (only shown if no native .ply is active) */}
            <SharpFullViewModal
              item={fullViewItem}
              visible={stageMode === "3d" && active3D === "item" && !hasNativePly && sharpStatus.hasResult}
              localSharpUrl={sharpLocalUrl}
              onStatusChange={handleSharpStatus}
              onClose={() => {
                awaitingRevealRef.current = false;
                setAwaitingReveal(false);
                setStageMode("2d");
              }}
            />

            <div
              className={[
                "stage-3d-rig",
                stageMode === "3d" ? "stage-3d-rig--hidden" : "",
                isTurningPodium ? "stage-3d-rig--dragging" : ""
              ]
                .filter(Boolean)
                .join(" ")}
              style={{
                transform: activeCustomPhoto
                  ? `rotateY(${Math.max(-45, Math.min(45, outfitYaw))}deg)`
                  : `rotateY(${outfitYaw}deg)`
              }}
            >
              {activeCustomPhoto ? (
                <div className="appended-outfit-view">
                  <img
                    src={activeCustomPhoto}
                    alt={`Outfit ${viewSide === "front" ? "mặt trước" : "mặt sau"}`}
                    className="appended-outfit-img"
                  />
                  <div className="appended-outfit-tag">
                    <span>Ảnh {viewSide === "front" ? "mặt trước" : "mặt sau"} đã gắn</span>
                    <button
                      type="button"
                      aria-label="Gỡ ảnh đã gắn"
                      onClick={() =>
                        setAppendedViews((prev) => ({
                          ...prev,
                          [viewSide]: undefined
                        }))
                      }
                    >
                      ×
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  {sideLeftSlots.length > 0 && (
                    <aside className="side-left-rail" aria-label="Phụ kiện cầm tay và túi xách">
                      {sideLeftSlots.map((slot) => (
                        <GarmentBackdropSlot
                          key={slot.slotId}
                          slot={slot}
                          sideLeft
                          viewSide={viewSide}
                          productInfoPort={ports?.productInfo}
                          getRecommendations={getSlotRecommendations}
                          onRemoteSearch={onRemoteSearch}
                          onSelect={(picked) => onSelectSlotItem(slot.slotId, picked)}
                          onRotate={(dir) => onRotateSlot(slot.slotId, dir)}
                          onOpenFullView={handleTriggerItem3D}
                          onInspectProduct={(item, s) => setInspectedProduct({ item, slot: s })}
                          onRemove={() => onRemoveSlot(slot.slotId)}
                        />
                      ))}
                    </aside>
                  )}

                  <div className={`garment-canvas ${shufflePulse ? "garment-canvas--pulse" : ""}`}>
                    <InsertGapLine
                      id="gap-top"
                      placeholder="Thêm phụ kiện hoặc gõ tên brand…"
                      align="top"
                      getRecommendations={(q) => getGapRecommendations(0, firstLayer, q)}
                      onRemoteSearch={onRemoteSearch}
                      onPick={(item) => onInsertFromGap(0, firstLayer, item)}
                    />

                    {rows.map((row, rowIdx) => {
                      const nextLayer = rows[rowIdx + 1]?.layer ?? row.layer + 10;
                      const isSplit = row.slots.length > 1;
                      const gapAlign =
                        rowIdx === 0 ? "top" : rowIdx >= rows.length - 2 ? "bottom" : "center";

                      return (
                        <Fragment key={row.layer}>
                          {isSplit ? (
                            <div
                              className="garment-split-row"
                              style={{ flexGrow: row.weight }}
                              aria-label={`Tầng ${row.layer}`}
                            >
                              {row.slots.map((slot) => (
                                <GarmentBackdropSlot
                                  key={slot.slotId}
                                  slot={slot}
                                  compact
                                  viewSide={viewSide}
                                  productInfoPort={ports?.productInfo}
                                  getRecommendations={getSlotRecommendations}
                                  onRemoteSearch={onRemoteSearch}
                                  onSelect={(picked) => onSelectSlotItem(slot.slotId, picked)}
                                  onRotate={(dir) => onRotateSlot(slot.slotId, dir)}
                                  onOpenFullView={handleTriggerItem3D}
                                  onInspectProduct={(item, s) => setInspectedProduct({ item, slot: s })}
                                  onRemove={() => onRemoveSlot(slot.slotId)}
                                />
                              ))}
                            </div>
                          ) : (
                            <GarmentBackdropSlot
                              slot={row.slots[0]}
                              viewSide={viewSide}
                              productInfoPort={ports?.productInfo}
                              getRecommendations={getSlotRecommendations}
                              onRemoteSearch={onRemoteSearch}
                              onSelect={(picked) => onSelectSlotItem(row.slots[0].slotId, picked)}
                              onRotate={(dir) => onRotateSlot(row.slots[0].slotId, dir)}
                              onOpenFullView={handleTriggerItem3D}
                              onInspectProduct={(item, s) => setInspectedProduct({ item, slot: s })}
                              onRemove={() => onRemoveSlot(row.slots[0].slotId)}
                            />
                          )}

                          {rowIdx < rows.length - 1 && (
                            <InsertGapLine
                              id={`gap-${row.layer}-${nextLayer}`}
                              placeholder="Thêm phụ kiện hoặc gõ tên brand…"
                              align={gapAlign}
                              getRecommendations={(q) => getGapRecommendations(row.layer, nextLayer, q)}
                              onRemoteSearch={onRemoteSearch}
                              onPick={(item) => onInsertFromGap(row.layer, nextLayer, item)}
                            />
                          )}
                        </Fragment>
                      );
                    })}
                  </div>
                </>
              )}
            </div>
          </div>

          {stageMode === "2d" ? (
            <PodiumTurnRing
              angle={outfitYaw}
              onLiveYaw={(deg) => {
                setIsTurningPodium(true);
                handleYawChange(deg);
              }}
              onSpringReturn={handleSpringReturn}
            />
          ) : null}
        </div>
      </div>

      <BaseTurntable
        angle={outfitYaw}
        viewSide={viewSide}
        hasAppendedFront={Boolean(appendedViews.front)}
        hasAppendedBack={Boolean(appendedViews.back)}
        onClearReference={() => setAppendedViews((prev) => ({ ...prev, [viewSide]: undefined }))}
        stageMode={stageMode}
        isGenerating3D={isGenerating3D}
        canOpenOutfit3D={Boolean(slots.length || appendedViews.front || appendedViews.back)}
        sharpModelReady={aiVisible ? aiModelVisible : hasNativePly || sharpStatus.modelLoaded}
        showRotation={!aiVisible || aiModelVisible}
        showReferenceUpload={!aiVisible}
        sharpStatusNote={sharpStatusNote}
        onChange={handleYawChange}
        onToggleSide={handleToggleSide}
        onAppendViewImage={handleAppendViewImage}
        onOpenFullOutfit3D={handleOpenFullOutfit3D}
        onToggleStageMode={(mode) => {
          if (mode === "2d" && active3D === "studio-ai") handleSpringReturn();
          else setStageMode(mode);
        }}
      >
        {ports?.chatBot?.renderTab?.({
          eyebrow, title, slots, viewSide, stageMode,
          activeProduct: inspectedProduct?.item ?? null,
          selectSlotItem: onSelectSlotItem,
          rotateSlot: onRotateSlot,
          removeSlot: onRemoveSlot,
          scrambleOutfit: onScrambleOutfit,
          setViewSide: handleToggleSide,
          triggerFullOutfit3D: async () => handleOpenFullOutfit3D(),
        })}
      </BaseTurntable>

      {/* Extension Port Mount: Product Info & Pricing Detail Panel (unbuilt by default) */}
      {ports?.productInfo?.renderDetailPanel && inspectedProduct ? (
        <div className="stage-port-product-detail" data-port="product-detail">
          {ports.productInfo.renderDetailPanel({
            item: inspectedProduct.item,
            slot: inspectedProduct.slot,
            isHovered: false,
            viewSide,
            onClose: () => setInspectedProduct(null)
          })}
        </div>
      ) : null}
    </section>
  );
}
