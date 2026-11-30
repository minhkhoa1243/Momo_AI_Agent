"use client";
/**
 * Thẻ sản phẩm (A5, Overview §3.5): ảnh, tên, giá hiện tại + giá gốc, sàn, sao + số đánh giá, đã bán,
 * shop + nhãn Mall/chính hãng, 1 dòng "vì sao gợi ý", "cập nhật X phút trước", nút Mua + Phối đồ.
 * MỌI con số lấy từ dữ liệu nguồn (ProductCard) — UI không tự tính/bịa.
 */
import { ExternalLink, Shirt, Star } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { Badge } from "@/components/ui/misc";
import { buttonVariants } from "@/components/ui/button";
import { buyUrl, compareFromCard, type PriceCompare, type ProductCard as Card } from "@/lib/contracts/product";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import { cn, formatVnd, minutesAgo } from "@/lib/utils";
import { PriceCompareLine } from "./price-compare";

const SOURCE_STYLE: Record<string, string> = {
  shopee: "bg-orange-500 text-white",
  lazada: "bg-indigo-600 text-white",
  tiki: "bg-sky-500 text-white",
  tiktok_shop: "bg-neutral-900 text-white dark:bg-neutral-100 dark:text-neutral-900",
  local_brand: "bg-emerald-600 text-white",
};


/** Báo B 1 lượt bấm ra sàn (unit economics). sendBeacon không chặn việc mở tab mới. */
export function trackClickOut(p: Card) {
  const body = JSON.stringify({ type: "click_out", payload: { product_id: p.id, source: p.source, price: p.price } });
  navigator.sendBeacon?.("/api/events", new Blob([body], { type: "application/json" }));
}

export function SourceBadge({ source }: { source: string }) {
  const t = useTranslations("sources");
  return <Badge className={cn("border-transparent", SOURCE_STYLE[source] ?? "bg-muted")}>{t.has(source) ? t(source) : source}</Badge>;
}

export function ProductCard({ p, compare, className }: { p: Card; compare?: PriceCompare; className?: string }) {
  const t = useTranslations("card");
  const ts = useTranslations("sources");
  const router = useRouter();
  const mins = p.updated_minutes_ago ?? minutesAgo(p.fetched_at);
  const group = compareFromCard(p) ?? compare;
  const discount = p.original_price && p.original_price > p.price ? Math.round((1 - p.price / p.original_price) * 100) : 0;

  function styleWith() {
    sessionStorage.setItem(STUDIO_SEED_KEY, JSON.stringify(p));
    router.push("/studio?seed=1");
  }

  return (
    <article className={cn("glass-lite group flex w-56 shrink-0 flex-col overflow-hidden rounded-[22px] p-1.5 text-card-foreground transition-transform duration-300 hover:-translate-y-1", className)}>
      <div className="relative overflow-hidden rounded-2xl">
        {/* Ảnh từ CDN của nhiều sàn khác nhau (+ data URL ở mock) → dùng <img> thay vì next/image để khỏi khai báo từng domain */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={p.images[0]} alt={p.title} loading="lazy" className="aspect-square w-full bg-white/60 object-cover transition-transform duration-500 group-hover:scale-[1.04]" />
        <div className="absolute left-2 top-2 flex gap-1">
          <SourceBadge source={p.source} />
          {discount > 0 && <Badge className="border-transparent bg-destructive text-white">-{discount}%</Badge>}
        </div>
      </div>
      <div className="flex flex-1 flex-col gap-1.5 px-2 pb-1.5 pt-2.5">
        <h3 className="line-clamp-2 text-sm font-medium leading-snug" title={p.title}>
          {p.title}
        </h3>
        <div className="flex items-baseline gap-2">
          <span className="font-mono text-[15px] font-medium tracking-tight text-foreground">{formatVnd(p.price)}</span>
          {p.original_price && p.original_price > p.price && <span className="text-xs text-muted-foreground line-through">{formatVnd(p.original_price)}</span>}
        </div>
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
          {p.rating != null && (
            <span className="inline-flex items-center gap-0.5">
              <Star className="size-3 fill-amber-400 text-amber-400" />
              {p.rating.toFixed(1)}
              {!!p.rating_count && <span>({t("reviews", { count: p.rating_count.toLocaleString("vi-VN") })})</span>}
            </span>
          )}
          {!!p.sold_count && <span>{t("sold", { count: p.sold_count.toLocaleString("vi-VN") })}</span>}
        </div>
        {p.shop_name && (
          <div className="flex items-center gap-1 text-xs text-muted-foreground">
            <span className="truncate">{p.shop_name}</span>
            {/* B gửi chữ hiển thị sẵn ("Shopee Mall"); khóa ngắn (mall/official) thì dịch */}
            {p.shop_badge && <Badge className="border-room-accent/40 text-room-accent">{t.has(p.shop_badge) ? t(p.shop_badge) : p.shop_badge}</Badge>}
          </div>
        )}
        {p.why_recommended && <p className="line-clamp-2 text-xs text-muted-foreground">✓ {p.why_recommended}</p>}
        {group ? <PriceCompareLine group={group} /> : p.price_comparison_summary && <p className="rounded-xl bg-secondary px-2 py-1 text-xs text-secondary-foreground">{p.price_comparison_summary}</p>}
        <p className="text-[11px] text-muted-foreground" title={t("finalPrice")}>
          {mins == null ? "" : mins < 1 ? t("updatedNow") : t("updated", { minutes: mins })}
        </p>
        <div className="mt-auto flex flex-col gap-1.5 pt-1">
          <a href={buyUrl(p)} target="_blank" rel="noopener noreferrer sponsored" className={buttonVariants({ size: "sm" })} onClick={() => trackClickOut(p)}>
            <ExternalLink />
            {t("buyOn", { source: ts.has(p.source) ? ts(p.source) : p.source })}
          </a>
          <button type="button" onClick={styleWith} className={buttonVariants({ size: "sm", variant: "outline" })}>
            <Shirt />
            {t("outfit")}
          </button>
        </div>
      </div>
    </article>
  );
}
