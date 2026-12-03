"use client";

import { RotateCcw, RotateCw, Undo2 } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { GlassToolbar } from "@/components/ui/design";

type Rotation = {
  angle: number;
  /** Góc tối đa mỗi bên (độ). */
  max: number;
  onChange: (angle: number) => void;
};

/**
 * Thanh dưới khung phối: nút xoay bộ đồ trái/phải + đặt lại góc (chỉ icon, không còn nhãn "360°")
 * và chỗ cho trợ lý phối đồ.
 */
export function StudioDock({ rotation, children }: { rotation?: Rotation; children?: ReactNode }) {
  const t = useTranslations("cart");
  if (!children && !rotation) return null;
  const clamp = (deg: number) => (rotation ? Math.max(-rotation.max, Math.min(rotation.max, deg)) : deg);
  return (
    <GlassToolbar className="studio-dock" role="group" aria-label={t("outfitTools")}>
      {rotation && (
        <div className="studio-dock__group studio-dock__rotation">
          <Button size="icon" variant="ghost" onClick={() => rotation.onChange(clamp(rotation.angle - 25))}
            disabled={rotation.angle <= -rotation.max} aria-label={t("rotateLeft")} title={t("rotateLeft")}>
            <RotateCcw />
          </Button>
          <Button size="icon" variant="ghost" onClick={() => rotation.onChange(0)} disabled={rotation.angle === 0}
            aria-label={t("resetRotation")} title={t("resetRotation")}>
            <Undo2 />
          </Button>
          <Button size="icon" variant="ghost" onClick={() => rotation.onChange(clamp(rotation.angle + 25))}
            disabled={rotation.angle >= rotation.max} aria-label={t("rotateRight")} title={t("rotateRight")}>
            <RotateCw />
          </Button>
        </div>
      )}
      {children}
    </GlassToolbar>
  );
}
