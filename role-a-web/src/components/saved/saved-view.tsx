"use client";
/**
 * Tab "Đã lưu" — tủ đồ các outfit đã lưu từ Style Studio (GET/DELETE /api/outfits, Supabase).
 * Mở lại: /studio?outfit=<id> (Studio tự nạp outfit). Khách: mời đăng nhập rồi quay lại đây.
 */
import { ArrowUpRight, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { SAVED_CHANGED_EVENT } from "@/components/shell/glass-topbar";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/misc";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import type { SavedOutfit } from "@/lib/store/types";
import { resolveItemImage } from "@/lib/style-studio/outfit-catalog";
import { cn, formatVnd } from "@/lib/utils";

export function SavedView() {
  const t = useTranslations("saved");
  const { info } = useViewer();
  const isUser = info?.viewer.kind === "user";
  const [items, setItems] = useState<SavedOutfit[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isUser) return;
    let alive = true;
    api<{ items: SavedOutfit[] }>("/api/outfits", { cache: "no-store" })
      .then((d) => alive && setItems(d.items))
      .catch((e) => alive && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      alive = false;
    };
  }, [isUser]);

  async function remove(o: SavedOutfit) {
    if (!window.confirm(t("deleteConfirm"))) return;
    try {
      await api(`/api/outfits/${o.id}`, { method: "DELETE" });
      setItems((l) => (l ?? []).filter((x) => x.id !== o.id));
      window.dispatchEvent(new Event(SAVED_CHANGED_EVENT));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-4 pb-12 pt-8 sm:px-6">
      <header className="flex flex-col items-center gap-1 text-center">
        <p className="eyebrow-label">{t("eyebrow")}</p>
        <h1 className="font-display text-[clamp(30px,4vw,44px)] font-medium italic leading-tight tracking-tight">{t("title")}</h1>
        <p className="max-w-md text-sm text-muted-foreground">{t("subtitle")}</p>
      </header>

      {!info ? (
        <Grid>
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="glass h-80 rounded-[28px]" />
          ))}
        </Grid>
      ) : !isUser ? (
        <div className="glass-strong animate-glass-rise mx-auto flex max-w-md flex-col items-center gap-3 rounded-[32px] p-8 text-center">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/blender-icons/liquid-glass-box.png" alt="" width={88} height={88} className="momo-float size-22" />
          <p className="font-display text-2xl italic">{t("guestTitle")}</p>
          <p className="text-sm text-muted-foreground">{t("guestBody")}</p>
          <Link href="/login?next=/saved" className={cn(buttonVariants({ size: "lg" }), "mt-1")}>
            {t("login")}
          </Link>
        </div>
      ) : (
        <>
          {error && (
            <p className="glass mx-auto rounded-2xl px-4 py-2.5 text-sm text-destructive" role="alert">
              {error}
            </p>
          )}
          <Grid>
            <Link
              href="/studio"
              className="glass group animate-glass-rise flex min-h-80 flex-col items-center justify-center gap-3 rounded-[28px] border-dashed p-6 text-center transition-transform duration-300 hover:-translate-y-1"
            >
              <span className="ink-pill grid size-12 place-items-center rounded-full transition-transform group-hover:rotate-90">
                <Plus className="size-5" />
              </span>
              <span className="font-display text-xl italic">{t("newOutfit")}</span>
              <span className="text-xs text-muted-foreground">{t("newOutfitHint")}</span>
            </Link>
            {items === null
              ? [0, 1].map((i) => <Skeleton key={i} className="glass h-80 rounded-[28px]" />)
              : items.map((o, i) => <OutfitCard key={o.id} o={o} index={i} onDelete={() => void remove(o)} />)}
          </Grid>
          {items?.length === 0 && <p className="text-center text-sm text-muted-foreground">{t("empty")}</p>}
        </>
      )}
    </main>
  );
}

function Grid({ children }: { children: ReactNode }) {
  return <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{children}</div>;
}

function OutfitCard({ o, index, onDelete }: { o: SavedOutfit; index: number; onDelete: () => void }) {
  const t = useTranslations("saved");
  const to = useTranslations("studio.occasions");
  const images = o.items
    .map((i) => i.product?.images?.[0] ?? i.source_item?.image_url ?? null)
    .filter((x): x is string => Boolean(x))
    .slice(0, 4)
    .map(resolveItemImage);
  const date = new Date(o.createdAt).toLocaleDateString("vi-VN");

  return (
    <article className="glass group animate-glass-rise flex flex-col overflow-hidden rounded-[28px] p-2" style={{ animationDelay: `${80 + index * 60}ms` }}>
      <div className="grid aspect-[4/3] grid-cols-2 gap-1.5 overflow-hidden rounded-[22px] bg-[#f4f1ee]/80 p-2">
        {images.length ? (
          images.map((src, i) => (
            <div key={i} className={cn("grid place-items-center overflow-hidden rounded-2xl bg-white/70", images.length === 1 && "col-span-2", images.length === 3 && i === 0 && "row-span-2")}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={src} alt="" loading="lazy" className="max-h-full max-w-full object-contain p-2 transition-transform duration-500 group-hover:scale-105" />
            </div>
          ))
        ) : (
          <div className="col-span-2 grid place-items-center text-xs text-muted-foreground">{t("noImage")}</div>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-1 px-3 pb-2 pt-3">
        <p className="eyebrow-label text-[9px]">
          {o.occasion ? to(o.occasion) : t("outfit")} · {t("pieces", { count: o.items.length })}
        </p>
        <h2 className="line-clamp-2 font-display text-lg font-medium italic leading-snug">{o.reason ?? "Outfit"}</h2>
        <p className="font-mono text-[13px] tracking-tight">
          {o.totalPrice > 0 ? formatVnd(o.totalPrice) : "—"} <span className="text-muted-foreground">· {date}</span>
        </p>
        <div className="mt-3 flex items-center gap-2">
          <Link href={`/studio?outfit=${encodeURIComponent(o.id)}`} className={cn(buttonVariants({ size: "sm" }), "flex-1")}>
            {t("open")}
            <ArrowUpRight />
          </Link>
          <button type="button" onClick={onDelete} className={buttonVariants({ variant: "ghost", size: "icon-sm" })} aria-label={t("delete")} title={t("delete")}>
            <Trash2 />
          </button>
        </div>
      </div>
    </article>
  );
}
