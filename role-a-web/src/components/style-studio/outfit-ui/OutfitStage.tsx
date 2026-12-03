"use client";

import { Fragment, useCallback, useState } from "react";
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
  mannequinGender,
  sharpLocalUrl,
  ports
}: OutfitStageProps) {
  const t = useTranslations("cart");
  const [pasteError, setPasteError] = useState(false);
  const [outfitYaw, setOutfitYaw] = useState(0);
  const [isTurningPodium, setIsTurningPodium] = useState(false);
  const [referenceImage, setReferenceImage] = useState<string>();
  const [stageMode, setStageMode] = useState<"2d" | "3d">("2d");
  const [tryOn, setTryOn] = useState<{ slots: OutfitSlot[]; referenceImage?: string; gender?: OutfitStageProps["mannequinGender"] } | null>(null);
  const [tryOnPending, setTryOnPending] = useState(false);
  const [inspectedProduct, setInspectedProduct] = useState<{ item: OutfitItemData; slot?: OutfitSlot } | null>(null);
  const [isComposingOutfit, setIsComposingOutfit] = useState(false);

  const [nativeSplat, setNativeSplat] = useState<{
    frontPlyUrl: string | null;
    backPlyUrl: string | null;
    label: string;
  }>({ frontPlyUrl: null, backPlyUrl: null, label: "" });

  const handleYawChange = useCallback((deg: number) => {
    setOutfitYaw(stageMode === "2d" ? Math.max(-50, Math.min(50, deg)) : deg);
  }, [stageMode]);

  function handleSpringReturn() {
    setIsTurningPodium(false);
    setOutfitYaw(0);
  }

  function appendReference(file: File) {
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 12 * 1024 * 1024) {
      setPasteError(true);
      return;
    }
    const reader = new FileReader();
    reader.onerror = () => setPasteError(true);
    reader.onload = () => {
      if (typeof reader.result !== "string") return;
      setPasteError(false);
      setReferenceImage(reader.result);
      setOutfitYaw(0);
      setStageMode("2d");
    };
    reader.readAsDataURL(file);
  }

  const handleTriggerItem3D = useCallback(
    async (item: OutfitItemData) => {
      if (isComposingOutfit) return;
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
        setOutfitYaw(0);
        setStageMode("3d");
      } finally {
        setIsComposingOutfit(false);
      }
    },
    [isComposingOutfit, sharpLocalUrl]
  );

  function openTryOn() {
    if ((!slots.length && !referenceImage) || tryOn || isComposingOutfit) return;
    setTryOnPending(true);
    setTryOn({ slots, referenceImage, gender: mannequinGender });
  }

  const centerSlots = slots.filter((s) => s.placement !== "side-left");
  const sideLeftSlots = slots
    .filter((s) => s.placement === "side-left")
    .sort((a, b) => a.layer - b.layer);

  const rows = groupSlotsByLayer(centerSlots);
  const firstLayer = rows[0]?.layer ?? 30;
  return (
    <section className="look-card" tabIndex={0} aria-label={t("outfitBoard")}
      onPaste={(event) => {
        const file = clipboardImage(event.clipboardData);
        if (!file) return;
        event.preventDefault();
        appendReference(file);
      }}>
      {pasteError && <p className="studio-paste-error" role="alert">{t("pasteError")}</p>}
      <div className="studio-canvas-scroll scroll-thin">
        <div className="look-stage">
          <SectionHeading eyebrow={eyebrow} title={title} className="canvas-heading" />

          <EdgeShuffleControls
            onScramble={(dir) => {
              setIsTurningPodium(false);
              setOutfitYaw(0);
              setStageMode("2d");
              onScrambleOutfit(dir);
            }}
          />

          <div className="stage-frame">
            <NativeSplatStage
              frontImageUrl={nativeSplat.frontPlyUrl}
              backImageUrl={nativeSplat.backPlyUrl}
              visible={stageMode === "3d" && Boolean(nativeSplat.frontPlyUrl)}
              label={nativeSplat.label}
              yawDeg={outfitYaw}
              onYawChange={handleYawChange}
              onClose={() => { handleSpringReturn(); setStageMode("2d"); }}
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
                transform: `rotateY(${outfitYaw}deg)`
              }}
            >
              {referenceImage ? (
                <div className="appended-outfit-view">
                  <img
                    src={referenceImage}
                    alt={t("addFrontPhoto")}
                    className="appended-outfit-img"
                  />
                  <div className="appended-outfit-tag">
                    <span>{t("addFrontPhoto")}</span>
                    <button
                      type="button"
                      aria-label={t("clearReference")}
                      onClick={() => setReferenceImage(undefined)}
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
        hasReference={Boolean(referenceImage)}
        canTryOn={Boolean(slots.length || referenceImage) && !isComposingOutfit}
        tryOnPending={tryOnPending}
        onClearReference={() => setReferenceImage(undefined)}
        onChange={handleYawChange}
        onSelectReference={appendReference}
        onTryOn={openTryOn}
      >
        {ports?.chatBot?.renderTab?.({
          eyebrow, title, slots, stageMode,
          activeProduct: inspectedProduct?.item ?? null,
          selectSlotItem: onSelectSlotItem,
          rotateSlot: onRotateSlot,
          removeSlot: onRemoveSlot,
          scrambleOutfit: onScrambleOutfit,
          tryOnMannequin: openTryOn,
        })}
      </BaseTurntable>
      {tryOn && <AiOutfitPreview slots={tryOn.slots} referenceImage={tryOn.referenceImage} gender={tryOn.gender}
        onClose={() => setTryOn(null)} onBusyChange={setTryOnPending} />}

      {/* Extension Port Mount: Product Info & Pricing Detail Panel (unbuilt by default) */}
      {ports?.productInfo?.renderDetailPanel && inspectedProduct ? (
        <div className="stage-port-product-detail" data-port="product-detail">
          {ports.productInfo.renderDetailPanel({
            item: inspectedProduct.item,
            slot: inspectedProduct.slot,
            isHovered: false,
            viewSide: "front",
            onClose: () => setInspectedProduct(null)
          })}
        </div>
      ) : null}
    </section>
  );
}
