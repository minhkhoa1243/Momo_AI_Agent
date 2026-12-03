"use client";

import { ImageMinus, ImagePlus, LoaderCircle, RotateCcw, RotateCw, Shirt } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { GlassToolbar } from "@/components/ui/design";

export type BaseTurntableProps = {
  angle: number;
  hasReference: boolean;
  canTryOn: boolean;
  tryOnPending: boolean;
  onChange: (angle: number) => void;
  onClearReference: () => void;
  onSelectReference: (file: File) => void;
  onTryOn: () => void;
  children?: ReactNode;
};

function normalize(degrees: number) {
  const angle = ((degrees + 180) % 360 + 360) % 360 - 180;
  return Math.abs(angle) < 2 ? 0 : Math.round(angle);
}

export function BaseTurntable({
  angle, hasReference, canTryOn, tryOnPending, onChange, onClearReference, onSelectReference, onTryOn, children,
}: BaseTurntableProps) {
  const t = useTranslations("cart");
  const drag = useRef<{ id: number; x: number; angle: number } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const displayAngle = Math.round(angle % 360);

  return (
    <GlassToolbar className="studio-dock" role="group" aria-label={t("outfitTools")}>
      <input hidden ref={input} type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => {
        const file = event.currentTarget.files?.[0];
        event.currentTarget.value = "";
        if (file) onSelectReference(file);
      }} />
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
      </div>
      <div className="studio-dock__group">
        {hasReference && <Button size="icon" variant="ghost" onClick={onClearReference} aria-label={t("clearReference")} title={t("clearReference")}><ImageMinus /></Button>}
        <Button variant="ghost" onClick={() => input.current?.click()}><ImagePlus />{t("addFrontPhoto")}</Button>
        <Button disabled={!canTryOn || tryOnPending} aria-busy={tryOnPending} onClick={onTryOn}>
          {tryOnPending ? <LoaderCircle className="studio-try-on__spinner" aria-hidden /> : <Shirt aria-hidden />}
          {t("tryOnMannequin")}
        </Button>
      </div>
      {children}
    </GlassToolbar>
  );
}
