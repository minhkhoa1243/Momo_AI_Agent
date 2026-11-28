"use client";
/**
 * So sánh giá (Overview §3.4): "Từ 189.000đ ở Tiki · 205.000đ ở Shopee · 2 nơi khác".
 * Nhóm "similar_style" (hàng không thương hiệu) chỉ ghi "Mẫu tương tự" — không khẳng định cùng sản phẩm.
 */
import { useTranslations } from "next-intl";
import type { PriceCompare } from "@/lib/contracts/product";
import { formatVnd } from "@/lib/utils";

export function comparePieces(group: PriceCompare) {
  const offers = [...group.offers].sort((a, b) => a.price - b.price);
  return { first: offers[0], second: offers[1], rest: Math.max(0, offers.length - 2) };
}

export function PriceCompareLine({ group }: { group: PriceCompare }) {
  const t = useTranslations("compare");
  const ts = useTranslations("sources");
  if (group.kind === "similar_style") return <p className="text-xs italic text-muted-foreground">{t("similar")}</p>;
  if (group.offers.length < 2) return null;
  const { first, second, rest } = comparePieces(group);
  const src = (s: string) => (ts.has(s) ? ts(s) : s);
  return (
    <p className="rounded-md bg-secondary px-2 py-1 text-xs text-secondary-foreground" aria-label={t("title")}>
      <a href={first.url} target="_blank" rel="noopener noreferrer sponsored" className="font-semibold hover:underline">
        {t("from", { price: formatVnd(first.price), source: src(first.source) })}
      </a>
      {second && (
        <>
          {" · "}
          <a href={second.url} target="_blank" rel="noopener noreferrer sponsored" className="hover:underline">
            {t("at", { price: formatVnd(second.price), source: src(second.source) })}
          </a>
        </>
      )}
      {rest > 0 && ` · ${t("more", { count: rest })}`}
    </p>
  );
}
