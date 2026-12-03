"use client";

import { ImageMinus, ImagePlus, RotateCcw, RotateCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { GlassToolbar, SegmentedControl, segmentClass } from "@/components/ui/design";

export type BaseTurntableProps = {
  angle: number;
  viewSide: "front" | "back";
  hasAppendedFront?: boolean;
  hasAppendedBack?: boolean;
  stageMode: "2d" | "3d";
  isGenerating3D?: boolean;
  canOpenOutfit3D?: boolean;
  sharpModelReady?: boolean;
  showRotation?: boolean;
  showReferenceUpload?: boolean;
  sharpStatusNote?: string;
  onChange: (angle: number) => void;
  onToggleSide: (side: "front" | "back") => void;
  onClearReference?: () => void;
  onAppendViewImage: (side: "front" | "back", dataUrl: string) => void;
  onOpenFullOutfit3D?: () => void;
  onToggleStageMode?: (mode: "2d" | "3d") => void;
  children?: ReactNode;
};

function normalize(degrees: number) {
  const angle = ((degrees + 180) % 360 + 360) % 360 - 180;
  return Math.abs(angle) < 2 ? 0 : Math.round(angle);
}

export function BaseTurntable({
  angle, viewSide, hasAppendedFront, hasAppendedBack, stageMode, isGenerating3D, sharpModelReady,
  showRotation = true, showReferenceUpload = true, canOpenOutfit3D = true, sharpStatusNote, onChange, onToggleSide,
  onAppendViewImage, onClearReference, onOpenFullOutfit3D, onToggleStageMode, children,
}: BaseTurntableProps) {
  const t = useTranslations("cart");
  const drag = useRef<{ id: number; x: number; angle: number } | null>(null);
  const frontInput = useRef<HTMLInputElement>(null);
  const backInput = useRef<HTMLInputElement>(null);
  const displayAngle = Math.round(angle % 360);

  function pickImage(side: "front" | "back", input: HTMLInputElement) {
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") onAppendViewImage(side, reader.result);
    };
    reader.readAsDataURL(file);
  }

  return (
    <GlassToolbar className="studio-dock" role="group" aria-label={t("outfitTools")}>
      <input hidden ref={frontInput} type="file" accept="image/*" onChange={(event) => pickImage("front", event.currentTarget)} />
      <input hidden ref={backInput} type="file" accept="image/*" onChange={(event) => pickImage("back", event.currentTarget)} />
      {sharpStatusNote && (
        <div className="studio-dock__status" role="status">
          <span className="studio-dock__dot" data-ready={sharpModelReady} aria-hidden />{sharpStatusNote}
        </div>
      )}
      {showRotation && (
        <div className="studio-dock__group">
          <div className="studio-dock__rotation"
            onPointerDown={(event) => {
              if (drag.current || event.button !== 0 || (event.target as Element).closest("button")) return;
              event.currentTarget.setPointerCapture(event.pointerId);
              drag.current = { id: event.pointerId, x: event.clientX, angle };
            }}
            onPointerMove={(event) => {
              const current = drag.current;
              if (!current || event.pointerId !== current.id || Math.abs(event.clientX - current.x) < 8) return;
              onChange(normalize(current.angle + (event.clientX - current.x) * .65));
            }}
            onLostPointerCapture={() => { drag.current = null; }}>
            <Button size="icon" variant="ghost" onClick={() => onChange(normalize(angle - 30))} aria-label={t("rotateLeft")}><RotateCcw /></Button>
            <Button size="sm" variant="ghost" onClick={() => onChange(0)} aria-label={t("resetRotation")}>
              {displayAngle === 0 ? "360° OUTFIT" : (displayAngle > 0 ? "+" : "") + displayAngle + "°"}
            </Button>
            <Button size="icon" variant="ghost" onClick={() => onChange(normalize(angle + 30))} aria-label={t("rotateRight")}><RotateCw /></Button>
          </div>
          <SegmentedControl role="group" aria-label={t("outfitSides")}>
            <button type="button" className={segmentClass} aria-pressed={viewSide === "front"} onClick={() => onToggleSide("front")}>{t("frontView")}</button>
            <button type="button" className={segmentClass} aria-pressed={viewSide === "back"} onClick={() => onToggleSide("back")}>{t("backView")}</button>
          </SegmentedControl>
        </div>
      )}
      <div className="studio-dock__group">
        {(viewSide === "front" ? hasAppendedFront : hasAppendedBack) && (
          <Button size="icon" variant="ghost" onClick={onClearReference} aria-label={t("clearReference")} title={t("clearReference")}><ImageMinus /></Button>
        )}
        {showReferenceUpload && (
          <Button variant="ghost" onClick={() => (viewSide === "front" ? frontInput.current : backInput.current)?.click()}>
            <ImagePlus />{t(viewSide === "front" ? "addFrontPhoto" : "addBackPhoto")}
          </Button>
        )}
        {stageMode === "3d" && onToggleStageMode ? (
          <Button onClick={() => onToggleStageMode("2d")}>{t("outfit2d")}</Button>
        ) : onOpenFullOutfit3D && (
          <Button disabled={isGenerating3D || !canOpenOutfit3D} onClick={onOpenFullOutfit3D}>{t(isGenerating3D ? "building3d" : "outfit3d")}</Button>
        )}
      </div>
      {children}
    </GlassToolbar>
  );
}
