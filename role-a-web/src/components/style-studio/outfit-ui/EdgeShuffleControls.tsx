"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useTranslations } from "next-intl";

export function EdgeShuffleControls({ onScramble }: { onScramble: (direction: -1 | 1) => void }) {
  const t = useTranslations("cart");
  return (
    <>
      <button type="button" className="edge-shuffle edge-shuffle--left icon-control surface-pill frost-control pressable" aria-label={t("previousStyle")} onClick={() => onScramble(-1)}>
        <ChevronLeft aria-hidden />
      </button>
      <button type="button" className="edge-shuffle edge-shuffle--right icon-control surface-pill frost-control pressable" aria-label={t("nextStyle")} onClick={() => onScramble(1)}>
        <ChevronRight aria-hidden />
      </button>
    </>
  );
}
