"use client";

import { Ellipsis, ExternalLink, Heart, ImageOff, Shirt } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useCart } from "@/hooks/use-cart";
import { buyUrl, type ProductCard as Card } from "@/lib/contracts/product";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import { cn, formatVnd } from "@/lib/utils";

export function trackClickOut(p: Card) {
  const body = JSON.stringify({ type: "click_out", payload: { product_id: p.id, source: p.source, price: p.price } });
  navigator.sendBeacon?.("/api/events", new Blob([body], { type: "application/json" }));
}

export function ProductCard({ p, className }: { p: Card; className?: string }) {
  const t = useTranslations("card");
  const ts = useTranslations("sources");
  const tc = useTranslations("cart");
  const router = useRouter();
  const cart = useCart();
  const menuRef = useRef<HTMLDetailsElement>(null);
  const [imgIdx, setImgIdx] = useState(0);
  const saved = cart.items.some((item) => item.id === p.id);
  const source = ts.has(p.source) ? ts(p.source) : p.source;
  const shop = p.brand?.trim() || p.shop_name?.trim() || source;
  const image = p.images.filter((url) => url && !url.includes("placehold.co"))[imgIdx];
  const originalPrice = p.original_price && p.original_price > p.price ? p.original_price : null;
  const shopLink = { href: buyUrl(p), target: "_blank", rel: "noopener noreferrer sponsored", onClick: () => trackClickOut(p) };

  useEffect(() => {
    function handleOutsidePointerDown(event: PointerEvent) {
      const menu = menuRef.current;
      if (menu?.open && !menu.contains(event.target as Node)) {
        menu.open = false;
      }
    }
    document.addEventListener("pointerdown", handleOutsidePointerDown);
    return () => document.removeEventListener("pointerdown", handleOutsidePointerDown);
  }, []);

  function styleWith() {
    if (menuRef.current) menuRef.current.open = false;
    sessionStorage.setItem(STUDIO_SEED_KEY, JSON.stringify(p));
    router.push(`/studio?seed=${encodeURIComponent(p.id)}`);
  }

  return (
    <article className={cn("product-tile relative min-w-0", className)}>
      <div className="product-tile__media">
        <a {...shopLink} tabIndex={-1} aria-hidden="true" className="grid size-full place-items-center">
          {image ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={image} alt="" loading="lazy" referrerPolicy="no-referrer"
              onError={() => setImgIdx((index) => index + 1)} className="size-full object-cover" />
          ) : <ImageOff className="size-6 text-muted-foreground" />}
        </a>
        <details ref={menuRef} className="product-tile__menu"
          onKeyDown={(event) => {
            if (event.key !== "Escape" || !event.currentTarget.open) return;
            event.stopPropagation();
            event.currentTarget.open = false;
            event.currentTarget.querySelector("summary")?.focus();
          }}>
          <summary className="icon-control surface-pill frost-control pressable" aria-label={t("productActions", { name: p.title })}>
            <Ellipsis aria-hidden />
          </summary>
          <div className="product-tile__actions surface-strong">
            <a {...shopLink} onClick={() => {
              trackClickOut(p);
              if (menuRef.current) menuRef.current.open = false;
            }}><ExternalLink aria-hidden />{t("openStore")}</a>
            <button type="button" onClick={styleWith}><Shirt aria-hidden />{t("outfit")}</button>
          </div>
        </details>
        <button type="button" aria-pressed={saved} disabled={!cart.ready || cart.pending.has(p.id)}
          aria-label={saved ? tc("removeItem", { name: p.title }) : tc("saveItem", { name: p.title })}
          onClick={() => void cart.toggle(p)} className="product-tile__heart icon-control surface-pill frost-control pressable">
          <Heart className={saved ? "fill-current text-primary" : undefined} aria-hidden />
        </button>
      </div>
      <div className="product-tile__metadata">
        <h3 className="truncate text-sm font-semibold" title={p.title}><a {...shopLink} className="hover:underline">{p.title}</a></h3>
        <p className="flex items-baseline gap-x-1.5 truncate text-sm leading-normal">
          <span className="shrink-0 font-bold">{formatVnd(p.price)}</span>
          {originalPrice && <s className="truncate text-xs text-muted-foreground" title={formatVnd(originalPrice)}>{formatVnd(originalPrice)}</s>}
        </p>
        <p className="truncate text-xs text-muted-foreground" title={shop}>{shop}</p>
      </div>
    </article>
  );
}
