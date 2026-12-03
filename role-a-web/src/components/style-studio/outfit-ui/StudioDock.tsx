"use client";

import { Bookmark, LoaderCircle, RotateCcw, RotateCw, Undo2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import type { ReactNode } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { GlassToolbar } from "@/components/ui/design";
import type { OutfitStageProps } from "./types";

type Rotation = {
  angle: number;
  /** Góc tối đa mỗi bên (độ). */
  max: number;
  onChange: (angle: number) => void;
};

/**
 * Thanh dưới khung phối: nút xoay bộ đồ trái/phải + đặt lại góc (chỉ icon, không còn nhãn "360°"),
 * nút "Lưu outfit" (lưu vào Cart → Saved outfit sets; đã lưu thì thành link mở đúng mục đó)
 * và chỗ cho trợ lý phối đồ.
 */
export function StudioDock({ rotation, save, children }: {
  rotation?: Rotation;
  save?: OutfitStageProps["saveOutfit"];
  children?: ReactNode;
}) {
  const t = useTranslations("cart");
  const ts = useTranslations("styleStudio");
  if (!children && !rotation && !save) return null;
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
      {save && (
        <div className="studio-dock__group" aria-live="polite">
          {save.saved ? (
            <Link href="/saved#saved-sets-heading" className={buttonVariants({ variant: "outline" })} title={ts("viewSavedSets")}>
              {ts("savedShort")}
              <span className="sr-only"> — {ts("viewSavedSets")}</span>
            </Link>
          ) : (
            <Button onClick={save.onSave} disabled={save.disabled} aria-busy={save.saving}>
              {save.saving ? <LoaderCircle className="animate-spin" aria-hidden /> : <Bookmark aria-hidden />}
              {ts("save")}
            </Button>
          )}
        </div>
      )}
      {children}
    </GlassToolbar>
  );
}
