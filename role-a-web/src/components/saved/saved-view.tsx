"use client";
/**
 * Tab "Đã lưu" — tủ đồ kiểu lookbook (GET/DELETE /api/outfits, Supabase).
 *   - Lọc: Tất cả · Món đồ (outfit 1 món, lưu từ thẻ sản phẩm trong chat) · Outfit (≥ 2 món, lưu từ Style studio).
 *   - Sắp xếp: mới nhất · cũ nhất · giá tăng · giá giảm (chỉ sắp xếp ở client, không đổi API).
 *   - Rê chuột lên thẻ: So sánh giá (/search?q=…) · Mở trong Style studio · Xóa.
 * Khách: mời đăng nhập rồi quay lại đây.
 */
import { ArrowUpRight, Plus, Scale, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { SAVED_CHANGED_EVENT } from "@/components/shell/glass-topbar";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CountBadge, SectionHeading } from "@/components/ui/design";
import { Skeleton } from "@/components/ui/misc";
import { useCart } from "@/hooks/use-cart";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { guestOutfits } from "@/lib/guest-outfits";
import { productSlot } from "@/lib/contracts/product";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import type { SavedOutfit } from "@/lib/store/types";
import { resolveItemImage } from "@/lib/style-studio/outfit-catalog";
import { cn, formatVnd } from "@/lib/utils";

const FILTERS = ["all", "items", "outfits"] as const;
type Filter = (typeof FILTERS)[number];
const SORTS = ["newest", "oldest", "price_asc", "price_desc"] as const;
type SortKey = (typeof SORTS)[number];

const isItem = (o: SavedOutfit) => o.items.length === 1;

export function SavedView() {
  const t = useTranslations("saved");
  const tc = useTranslations("cart");
  const cart = useCart();
  const { info } = useViewer();
  const isUser = info?.viewer.kind === "user";
  const [items, setItems] = useState<SavedOutfit[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [sort, setSort] = useState<SortKey>("newest");

  useEffect(() => {
    if (!info) return;
    let alive = true;
    const source = isUser ? api<{ items: SavedOutfit[] }>("/api/outfits", { cache: "no-store" }) : Promise.resolve({ items: guestOutfits.list() });
    source
      .then((d) => alive && setItems(d.items))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, [info, isUser]);

  const visible = useMemo(() => {
    if (!items) return null;
    const list = items.filter((o) => filter === "all" || (filter === "items" ? isItem(o) : !isItem(o)));
    const time = (o: SavedOutfit) => Date.parse(o.createdAt) || 0;
    const sorters: Record<SortKey, (a: SavedOutfit, b: SavedOutfit) => number> = {
      newest: (a, b) => time(b) - time(a),
      oldest: (a, b) => time(a) - time(b),
      price_asc: (a, b) => a.totalPrice - b.totalPrice,
      price_desc: (a, b) => b.totalPrice - a.totalPrice,
    };
    return [...list].sort(sorters[sort]);
  }, [items, filter, sort]);

  const counts = useMemo(
    () => ({ all: items?.length ?? 0, items: items?.filter(isItem).length ?? 0, outfits: items?.filter((o) => !isItem(o)).length ?? 0 }),
    [items],
  );

  async function remove(o: SavedOutfit) {
    if (!window.confirm(t("deleteConfirm"))) return;
    try {
      if (isUser) await api(`/api/outfits/${o.id}`, { method: "DELETE" });
      else guestOutfits.remove(o.id);
      setItems((l) => (l ?? []).filter((x) => x.id !== o.id));
      window.dispatchEvent(new Event(SAVED_CHANGED_EVENT));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-7xl flex-col gap-8 px-4 pb-16 pt-10 sm:px-8 md:pt-14">
      <header className="flex flex-col gap-3">
        <p className="eyebrow-label">{t("eyebrow")}</p>
        <h1 className="font-serif text-4xl leading-[1.05] tracking-tight md:text-6xl">{t("title")}</h1>
        <p className="max-w-lg text-[15px] leading-relaxed text-muted-foreground">{t("subtitle")}</p>
      </header>

      {!info ? (
        <Grid>
          {[0, 1, 2, 3].map((i) => (
            <CardSkeleton key={i} />
          ))}
        </Grid>
      ) : !isUser ? (
        <div className="animate-glass-rise flex flex-col items-start gap-4 border-t border-hairline pt-10">
          <p className="font-serif text-3xl leading-tight">{t("guestTitle")}</p>
          <p className="max-w-md text-[15px] text-muted-foreground">{t("guestBody")}</p>
          <Link href="/login?next=/saved" className={cn(buttonVariants({ size: "lg" }), "mt-2")}>
            {t("login")}
          </Link>
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 border-y border-hairline py-3">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("filterLabel")}>
              {FILTERS.map((f) => (
                <button
                  key={f}
                  type="button"
                  aria-pressed={filter === f}
                  onClick={() => setFilter(f)}
                  className="editorial-pill h-8 px-3.5 text-[12.5px] font-medium focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background"
                >
                  {t(`filters.${f}`)}
                  {items && <span className="tabular-nums opacity-60">{counts[f]}</span>}
                </button>
              ))}
            </div>
            <label className="flex items-center gap-2 text-[12.5px] text-muted-foreground">
              {t("sortLabel")}
              <select
                value={sort}
                onChange={(e) => setSort(e.target.value as SortKey)}
                className="h-8 cursor-pointer rounded-full border border-hairline bg-surface px-3 text-[12.5px] font-medium text-foreground outline-none transition-colors hover:border-foreground focus-visible:border-foreground"
              >
                {SORTS.map((s) => (
                  <option key={s} value={s}>
                    {t(`sorts.${s}`)}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {error && (
            <p className="rounded-xl border border-hairline bg-surface px-4 py-3 text-sm text-destructive" role="alert">
              {error}
            </p>
          )}

          <Grid>
            {filter !== "items" && (
              <Link
                href="/studio"
                className="group animate-glass-rise flex aspect-[3/4] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-hairline p-6 text-center transition-colors hover:border-foreground"
              >
                <span className="grid size-11 place-items-center rounded-full bg-[var(--accent-primary)] text-[var(--bg-surface)] transition-transform duration-300 group-hover:rotate-90">
                  <Plus className="size-5" />
                </span>
                <span className="font-serif text-2xl leading-tight">{t("newOutfit")}</span>
                <span className="text-xs text-muted-foreground">{t("newOutfitHint")}</span>
              </Link>
            )}
            {visible === null
              ? [0, 1, 2].map((i) => <CardSkeleton key={i} />)
              : visible.map((o, i) => <WardrobeCard key={o.id} o={o} index={i} onDelete={() => void remove(o)} />)}
          </Grid>
          {visible?.length === 0 && <p className="text-center text-sm text-muted-foreground">{t("empty")}</p>}
        </>
      )}
    </main>
  );
}

function Grid({ children }: { children: ReactNode }) {
  return <div className="grid grid-cols-2 gap-x-4 gap-y-8 sm:gap-x-6 md:grid-cols-3 xl:grid-cols-4">{children}</div>;
}

function CardSkeleton() {
  return (
    <div className="flex flex-col gap-2.5">
      <Skeleton className="aspect-[3/4] rounded-xl" />
      <Skeleton className="h-3 w-1/3 rounded-full" />
      <Skeleton className="h-4 w-3/4 rounded-full" />
    </div>
  );
}

const overlayBtn =
  "inline-flex h-8 w-full items-center justify-center gap-1.5 rounded-full border border-hairline bg-surface/95 px-3 text-[12px] font-medium text-foreground transition-colors hover:border-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring [&_svg]:size-3.5";

function WardrobeCard({ o, index, onDelete }: { o: SavedOutfit; index: number; onDelete: () => void }) {
  const t = useTranslations("saved");
  const to = useTranslations("studio.occasions");
  const ts = useTranslations("sources");
  const router = useRouter();
  const item = isItem(o);
  const first = o.items[0]?.product ?? null;
  const images = o.items
    .map((i) => i.product?.images?.[0] ?? i.source_item?.image_url ?? null)
    .filter((x): x is string => Boolean(x))
    .slice(0, 4)
    .map(resolveItemImage);
  const date = new Date(o.createdAt).toLocaleDateString("vi-VN");
  const sources = [...new Set(o.items.map((i) => i.product?.source).filter((s): s is string => Boolean(s)))];
  const sourceLabel = sources.map((s) => (ts.has(s) ? ts(s) : s)).join(" · ");
  const compareQuery = (item ? first?.title : (first?.title ?? o.reason)) ?? "";
  const title = item ? (first?.title ?? o.reason ?? t("item")) : (o.reason ?? t("outfit"));

  function openInStudio() {
    if (item && first) {
      sessionStorage.setItem(STUDIO_SEED_KEY, JSON.stringify({ ...first, images: first.images ?? [] }));
      router.push("/studio?seed=1");
    } else {
      router.push(`/studio?outfit=${encodeURIComponent(o.id)}`);
    }
  }

  return (
    <article className="group animate-glass-rise flex min-w-0 flex-col" style={{ animationDelay: `${60 + Math.min(index, 12) * 40}ms` }}>
      <div className="relative aspect-[3/4] overflow-hidden rounded-xl border border-hairline bg-surface">
        {images.length === 0 ? (
          <div className="grid size-full place-items-center text-xs text-muted-foreground">{t("noImage")}</div>
        ) : images.length === 1 ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={images[0]}
            alt=""
            loading="lazy"
            referrerPolicy="no-referrer"
            className={cn(
              "size-full transition-transform duration-700 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.03]",
              item ? "object-cover object-top" : "object-contain p-6",
            )}
          />
        ) : (
          <div className="grid size-full grid-cols-2 gap-px bg-hairline">
            {images.map((src, i) => (
              <div key={i} className={cn("grid place-items-center overflow-hidden bg-surface", images.length === 3 && i === 0 && "row-span-2", images.length === 2 && "row-span-2")}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" className="max-h-full max-w-full object-contain p-3 transition-transform duration-700 group-hover:scale-[1.04]" />
              </div>
            ))}
          </div>
        )}
        <span className="pointer-events-none absolute left-2 top-2 rounded-full bg-surface/95 px-2 py-1 text-[9.5px] font-semibold uppercase leading-none tracking-[0.12em]">
          {item ? t("item") : t("pieces", { count: o.items.length })}
        </span>
        {/* Thao tác khi rê chuột (luôn hiện trên màn hình cảm ứng nhỏ) */}
        <div className="absolute inset-x-2 bottom-2 flex flex-col gap-1.5 transition-[opacity,transform] duration-200 sm:translate-y-1 sm:opacity-0 sm:group-hover:translate-y-0 sm:group-hover:opacity-100 sm:group-focus-within:translate-y-0 sm:group-focus-within:opacity-100">
          {compareQuery && (
            <Link href={`/search?q=${encodeURIComponent(compareQuery)}`} className={overlayBtn}>
              <Scale /> {t("compare")}
            </Link>
          )}
          <div className="flex gap-1.5">
            <button type="button" onClick={openInStudio} className={cn(overlayBtn, "flex-1 border-[var(--accent-primary)] bg-[var(--accent-primary)] text-[var(--bg-surface)] hover:opacity-90")}>
              {t("open")} <ArrowUpRight />
            </button>
            <button type="button" onClick={onDelete} className={cn(overlayBtn, "w-8 shrink-0 px-0")} aria-label={t("delete")} title={t("delete")}>
              <Trash2 />
            </button>
          </div>
        </div>
      </div>
      <div className="flex min-w-0 flex-col gap-1 pt-3">
        <p className="truncate text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
          {item ? sourceLabel || t("item") : `${o.occasion ? to(o.occasion) : t("outfit")}${sourceLabel ? ` · ${sourceLabel}` : ""}`}
        </p>
        <h2 className={cn("line-clamp-2 leading-snug", item ? "text-[13.5px]" : "font-serif text-xl leading-tight")}>{title}</h2>
        <p className="text-[13px] tabular-nums">
          <span className="font-semibold">{o.totalPrice > 0 ? formatVnd(o.totalPrice) : "—"}</span>
          <span className="text-muted-foreground"> · {date}</span>
        </p>
      </div>
    </article>
  );
}
