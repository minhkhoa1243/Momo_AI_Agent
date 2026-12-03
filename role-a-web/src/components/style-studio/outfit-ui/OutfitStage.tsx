"use client";

import { Fragment, useState } from "react";
import { useTranslations } from "next-intl";
import { SectionHeading } from "@/components/ui/design";
import { EdgeShuffleControls } from "./EdgeShuffleControls";
import { GarmentBackdropSlot } from "./GarmentBackdropSlot";
import { InsertGapLine } from "./InsertGapLine";
import { PodiumTurnRing } from "./PodiumTurnRing";
import { StudioDock } from "./StudioDock";

/** Ảnh 2D chỉ có mặt trước → giới hạn góc xoay để không lộ mặt sau trống. */
const MAX_YAW = 50;
import type { OutfitSlot, OutfitStageProps } from "./types";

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

/**
 * Khung phối đồ 2D, xoay được bộ đồ (vòng quanh bục + nút ở thanh dưới, tối đa ±50°).
 * Đã bỏ xem 3D và thử đồ trên mannequin; mỗi món bật bộ tìm kiếm bằng một cú bấm.
 */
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
  ports,
  saveOutfit
}: OutfitStageProps) {
  const t = useTranslations("cart");
  const [yaw, setYaw] = useState(0);
  const [isTurning, setIsTurning] = useState(false);
  const clampYaw = (deg: number) => Math.max(-MAX_YAW, Math.min(MAX_YAW, deg));

  const centerSlots = slots.filter((s) => s.placement !== "side-left");
  const sideLeftSlots = slots
    .filter((s) => s.placement === "side-left")
    .sort((a, b) => a.layer - b.layer);

  const rows = groupSlotsByLayer(centerSlots);
  const firstLayer = rows[0]?.layer ?? 30;

  const slotProps = (slot: OutfitSlot) => ({
    slot,
    productInfoPort: ports?.productInfo,
    getRecommendations: getSlotRecommendations,
    onRemoteSearch,
    onSelect: (picked: Parameters<OutfitStageProps["onSelectSlotItem"]>[1]) => onSelectSlotItem(slot.slotId, picked),
    onRotate: (dir: -1 | 1) => onRotateSlot(slot.slotId, dir),
    onRemove: () => onRemoveSlot(slot.slotId),
  });

  return (
    <section className="look-card" aria-label={t("outfitBoard")}>
      <div className="studio-canvas-scroll scroll-thin">
        <div className="look-stage">
          <SectionHeading eyebrow={eyebrow} title={title} className="canvas-heading" />

          <EdgeShuffleControls onScramble={onScrambleOutfit} />

          <div className="stage-frame">
            <div className={`stage-3d-rig ${isTurning ? "stage-3d-rig--dragging" : ""}`} style={{ transform: `rotateY(${yaw}deg)` }}>
              {sideLeftSlots.length > 0 && (
                <aside className="side-left-rail" aria-label="Phụ kiện cầm tay và túi xách">
                  {sideLeftSlots.map((slot) => (
                    <GarmentBackdropSlot key={slot.slotId} sideLeft {...slotProps(slot)} />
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
                            <GarmentBackdropSlot key={slot.slotId} compact {...slotProps(slot)} />
                          ))}
                        </div>
                      ) : (
                        <GarmentBackdropSlot {...slotProps(row.slots[0])} />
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
            </div>

            <PodiumTurnRing
              angle={yaw}
              label={t("turnRing")}
              maxAngle={MAX_YAW}
              onLiveYaw={(deg) => { setIsTurning(true); setYaw(clampYaw(deg)); }}
              onSpringReturn={() => { setIsTurning(false); setYaw(0); }}
            />
          </div>
        </div>
      </div>

      <StudioDock
        rotation={{ angle: yaw, max: MAX_YAW, onChange: (deg) => { setIsTurning(false); setYaw(clampYaw(deg)); } }}
        save={saveOutfit}
      >
        {ports?.chatBot?.renderTab?.({
          eyebrow, title, slots,
          selectSlotItem: onSelectSlotItem,
          rotateSlot: onRotateSlot,
          removeSlot: onRemoveSlot,
          scrambleOutfit: onScrambleOutfit,
        })}
      </StudioDock>
    </section>
  );
}
