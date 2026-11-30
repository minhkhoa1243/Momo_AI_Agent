"use client";
/**
 * Cột phải của chat (≥ 1280px): các bộ outfit mẫu của Style Studio.
 * Kết quả tìm kiếm đã hiện ngay trong khung chat nên cột này không lặp lại chúng nữa;
 * bấm 1 bộ → mở /studio?style=<id> với đúng bộ đó để phối tiếp.
 */
import { ArrowUpRight } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { buildDemoSlots, formatVnd, outfitTotal } from "@/lib/style-studio/layers";
import { OUTFIT_STYLES } from "@/lib/style-studio/outfit-catalog";

const OUTFITS = OUTFIT_STYLES.map((style, i) => {
  const slots = [...buildDemoSlots(i)].sort((a, b) => a.layer - b.layer);
  return { style, slots, total: outfitTotal(slots) };
});

export function SampleOutfits() {
  const t = useTranslations("chat");
  return (
    <>
      <div className="mb-3 flex items-baseline justify-between gap-2 px-1">
        <h2 className="font-display text-xl italic">{t("outfitsTitle")}</h2>
        <span className="eyebrow-label">{t("outfitsEyebrow")}</span>
      </div>
      <ul className="flex flex-col gap-3">
        {OUTFITS.map(({ style, slots, total }, i) => (
          <li key={style.id} className="animate-glass-rise" style={{ animationDelay: `${80 + i * 60}ms` }}>
            <Link
              href={`/studio?style=${style.id}`}
              className="group block overflow-hidden rounded-3xl border border-[var(--glass-border)] shadow-[var(--glass-shadow-sm)] transition-transform duration-200 hover:-translate-y-0.5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              aria-label={t("outfitsOpen", { title: style.title })}
            >
              {/* Nền + chữ theo theme của từng style, trên nền sáng đặc (giống sân khấu Studio) → chế độ tối vẫn đọc rõ */}
              <div className="px-4 pb-3 pt-3.5" style={{ background: `${style.theme.backdropTint}, #f3f4ef`, color: style.theme.ink }}>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-mono text-[9px] uppercase tracking-[0.24em] opacity-70">{style.eyebrow}</p>
                    <p className="mt-0.5 truncate text-[19px] leading-tight" style={{ fontFamily: style.theme.titleFont, fontWeight: style.theme.titleWeight, fontStyle: style.theme.titleStyle }}>
                      {style.title}
                    </p>
                  </div>
                  <ArrowUpRight className="size-4 shrink-0 opacity-60 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" style={{ color: style.theme.accent }} />
                </div>
                <div className="mt-3 grid grid-cols-6 gap-1.5">
                  {slots.map((s) => (
                    <div key={s.slotId} className="aspect-square rounded-xl bg-white/55 p-1.5" title={`${s.label}: ${s.item.name}`}>
                      {/* eslint-disable-next-line @next/next/no-img-element -- ảnh PNG tách nền ngoài, giống Studio */}
                      <img src={s.item.image} alt={s.item.name} loading="lazy" className="size-full object-contain" style={s.item.imageFilter ? { filter: s.item.imageFilter } : undefined} />
                    </div>
                  ))}
                </div>
                <div className="mt-2.5 flex items-center justify-between font-mono text-[10.5px] tracking-wide">
                  <span className="opacity-70">{t("outfitsItems", { count: slots.length })}</span>
                  {total > 0 && <span className="font-semibold" style={{ color: style.theme.accent }}>{formatVnd(total)}</span>}
                </div>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
