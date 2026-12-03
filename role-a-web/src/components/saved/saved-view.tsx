"use client";
/**
 * Tab "Cart" (trước đây "Saved") — giỏ hàng và các outfit đã lưu từ Style Studio (GET/DELETE /api/outfits, Supabase).
 * Mỗi thẻ sản phẩm trong giỏ bấm được trên toàn bộ ô để mở trang sản phẩm.
 * Mở lại: /studio?outfit=<id> (Studio tự nạp outfit). Khách: mời đăng nhập rồi quay lại đây.
 */
import { ArrowUpRight, Plus, ShoppingBag, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { SAVED_CHANGED_EVENT } from "@/components/shell/glass-topbar";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CountBadge, SectionHeading } from "@/components/ui/design";
import { Skeleton } from "@/components/ui/misc";
import { useCart } from "@/hooks/use-cart";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { guestOutfits } from "@/lib/guest-outfits";
import { productSlot } from "@/lib/contracts/product";
import type { SavedOutfit } from "@/lib/store/types";
import { resolveItemImage } from "@/lib/style-studio/outfit-catalog";
import { cn, formatVnd } from "@/lib/utils";

export function SavedView() {
  const t = useTranslations("saved");
  const tc = useTranslations("cart");
  const cart = useCart();
  const { info } = useViewer();
  const isUser = info?.viewer.kind === "user";
  const [items, setItems] = useState<SavedOutfit[] | null>(null);
  const [error, setError] = useState<string | null>(null);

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
    <main className="wardrobe-page">
      <SectionHeading eyebrow={t("eyebrow")} title={t("title")} subtitle={t("subtitle")} />

      <section className="system-card system-card--grouped wardrobe-cart" aria-labelledby="cart-heading">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="cart-heading" className="flex items-center gap-2 text-lg font-semibold"><ShoppingBag size={20} aria-hidden />{tc("cart")} <CountBadge>{cart.items.length}</CountBadge></h2>
          <Link href="/studio?cart=1" className={buttonVariants({ variant: "outline" })}>{tc("manual")}</Link>
        </div>
        {cart.failed && <p role="alert" className="mt-2 text-sm text-destructive">{tc("failed")}</p>}
        {cart.ready && !cart.items.length && <p className="mt-2 text-sm text-muted-foreground">{tc("empty")}</p>}
        <ul className="wardrobe-grid mt-3">
          {cart.items.map((item) => {
            const slot = productSlot(item);
            // Link tiêu đề được kéo giãn (::after) phủ cả thẻ → bấm bất kỳ đâu trên ô cũng mở trang sản phẩm.
            return <li key={item.id} className="wardrobe-cart__item flex min-w-0 items-center gap-3 bg-card text-sm">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <div className="wardrobe-cart__thumb">{item.images[0] && <img className="size-full object-cover" src={item.images[0]} alt="" />}</div>
              <div className="min-w-0 flex-1">
                <a className="wardrobe-cart__link line-clamp-2 font-semibold" href={item.affiliate_url || item.url} target="_blank"
                  rel="noopener noreferrer sponsored" aria-label={tc("openProduct", { name: item.title })} title={tc("openProduct", { name: item.title })}>{item.title}</a>
                <p className="text-muted-foreground">{[formatVnd(item.price), slot && tc(`slots.${slot}`)].filter(Boolean).join(" · ")}</p>
              </div>
              <Button variant="ghost" size="icon" className="delete-control wardrobe-cart__delete" onClick={() => void cart.toggle(item)}
                disabled={cart.pending.has(item.id)} aria-label={tc("removeItem", { name: item.title })}><Trash2 /></Button>
            </li>;
          })}
        </ul>
      </section>
      <section className="flex flex-col gap-3" aria-labelledby="saved-sets-heading">
        <h2 id="saved-sets-heading" className="text-xl font-semibold">{tc("sets")}</h2>
        {!isUser && info && <p className="text-sm text-muted-foreground">{tc("guestSets")}</p>}
        {!info ? (
          <Grid>
            {[0, 1].map((i) => (
              <Skeleton key={i} className="wardrobe-skeleton" />
            ))}
          </Grid>
        ) : (
          <>
            {error && (
              <p className="surface mx-auto rounded-2xl px-4 py-2.5 text-sm text-destructive" role="alert">
                {error}
              </p>
            )}
            <Grid>
              <Link
                href="/studio"
                className="wardrobe-create system-card pressable flex flex-col items-center justify-center gap-3 p-6 text-center"
              >
                <span className="ink-pill icon-control">
                  <Plus className="size-5" />
                </span>
                <span className="text-xl font-semibold">{t("newOutfit")}</span>
                <span className="text-xs text-muted-foreground">{t("newOutfitHint")}</span>
              </Link>
              {items === null
                ? [0, 1].map((i) => <Skeleton key={i} className="wardrobe-skeleton" />)
                : items.map((outfit) => <OutfitCard key={outfit.id} o={outfit} onDelete={() => void remove(outfit)} />)}
            </Grid>
            {items?.length === 0 && <p className="text-center text-sm text-muted-foreground">{t("empty")}</p>}
          </>
        )}
      </section>
    </main>
  );
}

function Grid({ children }: { children: ReactNode }) {
  return <div className="wardrobe-grid">{children}</div>;
}

function OutfitCard({ o, onDelete }: { o: SavedOutfit; onDelete: () => void }) {
  const t = useTranslations("saved");
  const to = useTranslations("studio.occasions");
  const images = o.items
    .map((i) => i.product?.images?.[0] ?? i.source_item?.image_url ?? null)
    .filter((x): x is string => Boolean(x))
    .slice(0, 4)
    .map(resolveItemImage);
  const date = new Date(o.createdAt).toLocaleDateString("vi-VN");

  return (
    <Card className="system-card--elevated wardrobe-outfit flex flex-col">
      <div className="wardrobe-outfit__frame grid aspect-[4/3] grid-cols-2">
        {images.length ? (
          images.map((src, i) => (
            <div key={i} className={cn("wardrobe-outfit__tile grid min-h-0 min-w-0 place-items-center overflow-hidden bg-card", images.length === 1 && "col-span-2", images.length === 3 && i === 0 && "row-span-2")}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={src} alt="" loading="lazy" className="size-full object-contain p-2" />
            </div>
          ))
        ) : (
          <div className="col-span-2 grid place-items-center text-xs text-muted-foreground">{t("noImage")}</div>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-1 px-3 pb-2 pt-3">
        <p className="eyebrow-label">
          {o.occasion ? to(o.occasion) : t("outfit")} · {t("pieces", { count: o.items.length })}
        </p>
        <h2 className="line-clamp-2 text-lg font-bold leading-snug">{o.reason ?? "Outfit"}</h2>
        <p className="text-sm font-semibold">
          {o.totalPrice > 0 ? formatVnd(o.totalPrice) : "—"} <span className="text-muted-foreground">· {date}</span>
        </p>
        <div className="mt-3 flex items-center gap-2">
          <Link href={`/studio?outfit=${encodeURIComponent(o.id)}`} className={cn(buttonVariants({ size: "sm" }), "flex-1")}>
            {t("open")}
            <ArrowUpRight />
          </Link>
          <Button onClick={onDelete} variant="ghost" size="icon" className="delete-control" aria-label={t("delete")} title={t("delete")}>
            <Trash2 />
          </Button>
        </div>
      </div>
    </Card>
  );
}
