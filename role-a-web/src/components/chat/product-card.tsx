"use client";
/**
 * Thẻ sản phẩm tối giản: ảnh nhỏ, tên (tối đa 2 dòng), giá, tên sàn. Không sao/đã bán/giảm giá/mô tả —
 * người dùng bấm vào thẻ để xem đầy đủ trên trang của sàn (tab mới).
 * Cả thẻ là vùng bấm nhờ link "kéo giãn" (after:inset-0); nút Phối đồ nằm trên link nên vẫn bấm riêng được.
 * MỌI con số lấy từ dữ liệu nguồn (ProductCard) — UI không tự tính/bịa.
 */
import { Shirt } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { buyUrl, type ProductCard as Card } from "@/lib/contracts/product";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import { cn, formatVnd } from "@/lib/utils";

/** Báo B 1 lượt bấm ra sàn (unit economics). sendBeacon không chặn việc mở tab mới. */
export function trackClickOut(p: Card) {
  const body = JSON.stringify({ type: "click_out", payload: { product_id: p.id, source: p.source, price: p.price } });
  navigator.sendBeacon?.("/api/events", new Blob([body], { type: "application/json" }));
}

export function ProductCard({ p, className }: { p: Card; className?: string }) {
  const t = useTranslations("card");
  const ts = useTranslations("sources");
  const router = useRouter();
  const [imgIdx, setImgIdx] = useState(0);
  const source = ts.has(p.source) ? ts(p.source) : p.source;
  const images = (p.images ?? []).filter((u) => Boolean(u && !u.includes("placehold.co")));
  const image = images[imgIdx];

  function styleWith() {
    sessionStorage.setItem(STUDIO_SEED_KEY, JSON.stringify(p));
    router.push("/studio?seed=1");
  }

  return (
    <article className={cn("group relative flex items-center gap-3 rounded-2xl p-2 text-card-foreground transition-colors hover:bg-foreground/[0.06] focus-within:bg-foreground/[0.06]", className)}>
      {image ? (
        // Ảnh từ CDN của nhiều sàn khác nhau (+ data URL ở mock) → dùng <img> thay vì next/image để khỏi khai báo từng domain
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={image}
          alt=""
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setImgIdx((i) => i + 1)}
          className="size-14 shrink-0 rounded-xl bg-white/60 object-cover object-top"
        />
      ) : (
        <div className="size-14 shrink-0 rounded-xl bg-muted" aria-hidden />
      )}
      <div className="min-w-0 flex-1">
        <h3 className="line-clamp-2 text-sm leading-snug" title={p.title}>
          <a
            href={buyUrl(p)}
            target="_blank"
            rel="noopener noreferrer sponsored"
            onClick={() => trackClickOut(p)}
            className="outline-none after:absolute after:inset-0 after:rounded-2xl after:content-['']"
          >
            {p.title}
          </a>
        </h3>
        <p className="mt-1 flex items-baseline gap-2 leading-normal">
          <span className="text-sm font-bold">{formatVnd(p.price)}</span>
          <span className="truncate text-xs text-muted-foreground">{source}</span>
        </p>
      </div>
      <button
        type="button"
        onClick={styleWith}
        aria-label={t("outfit")}
        title={t("outfit")}
        className="relative z-10 grid size-8 shrink-0 place-items-center rounded-full text-muted-foreground opacity-70 transition hover:bg-foreground/10 hover:text-foreground hover:opacity-100 focus-visible:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/60 [&_svg]:size-4"
      >
        <Shirt />
      </button>
    </article>
  );
}
