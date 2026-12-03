"use client";
/**
 * Thẻ sản phẩm kiểu lookbook (3:4): ảnh lớn, nhãn sàn in hoa (Shopee, Lazada, Tiki, TikTok Shop…), thương hiệu,
 * tên (tối đa 2 dòng), giá, huy hiệu so sánh giá (khi có nơi bán khác), link ra sàn, lưu vào tủ đồ, phối đồ.
 * Cả thẻ là vùng bấm nhờ link "kéo giãn" (after:inset-0); các nút nằm trên link (z-10) nên vẫn bấm riêng được.
 * MỌI con số lấy từ dữ liệu nguồn (ProductCard) — UI không tự tính/bịa.
 *
 * "Lưu vào tủ đồ" dùng lại POST /api/outfits (outfit 1 món) — không thêm API/schema mới; tab Đã lưu lọc
 * outfit 1 món thành "Món đồ".
 */
import { ArrowUpRight, Bookmark, BookmarkCheck, Shirt } from "lucide-react";
import { useTranslations } from "next-intl";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { SAVED_CHANGED_EVENT } from "@/components/shell/glass-topbar";
import { useViewer } from "@/hooks/use-viewer";
import { ApiCallError, api } from "@/lib/api-client";
import { CATEGORIES, buyUrl, compareFromCard, type Category, type ProductCard as Card } from "@/lib/contracts/product";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import { cn, formatVnd } from "@/lib/utils";

/** Báo B 1 lượt bấm ra sàn (unit economics). sendBeacon không chặn việc mở tab mới. */
export function trackClickOut(p: Card) {
  const body = JSON.stringify({ type: "click_out", payload: { product_id: p.id, source: p.source, price: p.price } });
  navigator.sendBeacon?.("/api/events", new Blob([body], { type: "application/json" }));
}

const isHttp = (u: string) => /^https?:\/\//i.test(u);

const floatBtn =
  "relative z-10 grid size-8 place-items-center rounded-full border border-hairline bg-surface/95 text-foreground transition-colors hover:border-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:opacity-50 [&_svg]:size-3.5";

export function ProductCard({ p, className }: { p: Card; className?: string }) {
  const t = useTranslations("card");
  const ts = useTranslations("sources");
  const tc = useTranslations("compare");
  const router = useRouter();
  const pathname = usePathname();
  const { info } = useViewer();
  const [imgIdx, setImgIdx] = useState(0);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const source = ts.has(p.source) ? ts(p.source) : p.source;
  const images = (p.images ?? []).filter((u) => Boolean(u && !u.includes("placehold.co")));
  const image = images[imgIdx];
  const brand = p.brand || p.shop_name || null;
  const compare = compareFromCard(p);
  const others = compare ? compare.offers.length - 1 : 0;
  const category = (CATEGORIES as readonly string[]).includes(p.category ?? "") ? (p.category as Category) : null;
  const href = buyUrl(p);

  function styleWith() {
    sessionStorage.setItem(STUDIO_SEED_KEY, JSON.stringify(p));
    router.push("/studio?seed=1");
  }

  async function save() {
    if (!category || saveState === "saving" || saveState === "saved") return;
    if (info?.viewer.kind !== "user") {
      router.push(`/login?next=${encodeURIComponent(pathname ?? "/")}`);
      return;
    }
    setSaveState("saving");
    setSaveError(null);
    try {
      await api("/api/outfits", {
        method: "POST",
        json: {
          comboId: `item:${p.id}`.slice(0, 80),
          items: [
            {
              slot: category,
              locked: false,
              product: {
                id: p.id.slice(0, 200),
                source: p.source.slice(0, 60),
                title: p.title.slice(0, 300),
                category,
                price: Math.max(0, p.price),
                url: isHttp(p.url) ? p.url : null,
                affiliate_url: p.affiliate_url && isHttp(p.affiliate_url) ? p.affiliate_url : null,
                images: images.filter(isHttp).slice(0, 4),
              },
            },
          ],
          totalPrice: Math.max(0, Math.round(p.price)),
          reason: p.title.slice(0, 500),
          occasion: null,
          sourceImageUrl: null,
          flatlayUrl: null,
          renderUrl: null,
        },
      });
      setSaveState("saved");
      window.dispatchEvent(new Event(SAVED_CHANGED_EVENT));
    } catch (e) {
      setSaveState("error");
      setSaveError(e instanceof ApiCallError ? e.message : t("saveFailed"));
    }
  }

  const saveLabel = saveState === "saved" ? t("savedDone") : saveState === "error" && saveError ? saveError : t("save");

  return (
    <article className={cn("group relative flex min-w-0 flex-col text-card-foreground", className)}>
      <div className="relative aspect-[3/4] overflow-hidden rounded-xl border border-hairline bg-subtle">
        {image ? (
          // Ảnh từ CDN của nhiều sàn khác nhau (+ data URL ở mock) → dùng <img> thay vì next/image để khỏi khai báo từng domain
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={image}
            alt=""
            loading="lazy"
            referrerPolicy="no-referrer"
            onError={() => setImgIdx((i) => i + 1)}
            className="size-full bg-white object-cover object-top transition-transform duration-700 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.03]"
          />
        ) : (
          <div className="grid size-full place-items-center text-muted-foreground/50" aria-hidden>
            <Shirt className="size-8" strokeWidth={1.2} />
          </div>
        )}
        <span className="pointer-events-none absolute left-2 top-2 rounded-full bg-surface/95 px-2 py-1 text-[9.5px] font-semibold uppercase leading-none tracking-[0.12em] text-foreground">
          {source}
        </span>
        {category && (
          <button
            type="button"
            onClick={() => void save()}
            disabled={saveState === "saving"}
            aria-label={saveLabel}
            title={saveLabel}
            aria-pressed={saveState === "saved"}
            className={cn(floatBtn, "absolute right-2 top-2", saveState === "saved" && "border-foreground bg-foreground text-background hover:border-foreground")}
          >
            {saveState === "saved" ? <BookmarkCheck /> : <Bookmark />}
          </button>
        )}
        <div className="absolute bottom-2 right-2 flex gap-1.5 transition-opacity duration-200 sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
          <button type="button" onClick={styleWith} aria-label={t("outfit")} title={t("outfit")} className={floatBtn}>
            <Shirt />
          </button>
          <span className={cn(floatBtn, "pointer-events-none")} aria-hidden>
            <ArrowUpRight />
          </span>
        </div>
      </div>
      <div className="flex min-w-0 flex-col gap-1 pt-2.5">
        {brand && <p className="truncate text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">{brand}</p>}
        <h3 className="line-clamp-2 text-[13px] leading-snug text-foreground" title={p.title}>
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer sponsored"
            onClick={() => trackClickOut(p)}
            aria-label={`${p.title} — ${t("buyOn", { source })}`}
            className="outline-none after:absolute after:inset-0 after:rounded-xl after:content-[''] focus-visible:underline"
          >
            {p.title}
          </a>
        </h3>
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-[13.5px] font-semibold tabular-nums">{formatVnd(p.price)}</span>
          {p.original_price && p.original_price > p.price && (
            <span className="text-[11.5px] tabular-nums text-muted-foreground line-through">{formatVnd(p.original_price)}</span>
          )}
          {others > 0 && compare && (
            <span
              className="rounded-full border border-hairline px-1.5 py-0.5 text-[10px] font-medium leading-none text-muted-foreground"
              title={compare.offers.map((o) => tc("at", { price: formatVnd(o.price), source: ts.has(o.source) ? ts(o.source) : o.source })).join(" · ")}
            >
              {compare.kind === "similar_style" ? tc("similar") : tc("more", { count: others })}
            </span>
          )}
        </div>
      </div>
    </article>
  );
}
