"use client";
/** Danh sách tin nhắn + mọi trạng thái của 1 câu trả lời (A4, A5, A12). */
import { AlertTriangle, BookmarkCheck, Check, Copy, Loader2, RefreshCw, Search, SlidersHorizontal, Sparkles, UserCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
import { BrandMark } from "@/components/brand/brand-mark";
import { Button } from "@/components/ui/button";
import { Chip, Skeleton } from "@/components/ui/misc";
import type { ChatMessage } from "@/hooks/use-agent-chat";
import type { Source } from "@/lib/contracts/product";
import type { MessagePart } from "@/lib/store/types";
import { ProductCard } from "./product-card";

export function searchHref(part: Extract<MessagePart, { type: "products" }>) {
  return `/search?q=${encodeURIComponent(part.query)}`;
}

const marketplaceSearch = {
  shopee: "https://shopee.vn/search?keyword=",
  lazada: "https://www.lazada.vn/catalog/?q=",
  tiki: "https://tiki.vn/search?q=",
  tiktok_shop: "https://www.tiktok.com/search?q=",
};

const officialStores = new Map([
  ["adidas", "https://www.adidas.com.vn/vi"],
  ["fnos", "https://fnos.vn/shop/"],
  ["rvb", "https://rvb.vn/vi/shop"],
]);

const shopeeStores = new Map([["fnos", "https://shopee.vn/fnos.vn"]]);

function StoreSearchLinks({ part }: { part: Extract<MessagePart, { type: "products" }> }) {
  const t = useTranslations("chat");
  const ts = useTranslations("sources");
  const query = part.imageBased
    ? part.intent?.brand || part.items[0]?.title
    : part.query.trim();
  if (!query) return null;

  const permitted = (source: Source) => {
    const included = part.intent?.include_sources;
    const excluded = part.intent?.exclude_sources ?? part.intent?.excluded_sources;
    return !excluded?.includes(source) && (!included?.length || included.includes(source));
  };
  const offers = part.items.flatMap((card) => [card, ...(card.other_offers ?? [])]);
  const shown = new Set(part.items.map((card) => card.source));
  const brand = part.intent?.brand;
  const shopeeStore = brand && shopeeStores.get(brand.trim().toLowerCase());
  const links = (Object.keys(marketplaceSearch) as (keyof typeof marketplaceSearch)[])
    .filter((source) => permitted(source) && !shown.has(source))
    .map((source) => {
      const storefront = source === "shopee" && shopeeStore ? shopeeStore : undefined;
      const sourceLabel = source === "tiktok_shop" ? "TikTok" : ts(source);
      return {
        label: storefront ? `${brand} · ${sourceLabel}` : sourceLabel,
        url: storefront ?? marketplaceSearch[source] + encodeURIComponent(query),
      };
    });
  const official = brand && officialStores.get(brand.toLowerCase());
  if (brand && official && permitted("local_brand")) {
    const officialHost = new URL(official).hostname.replace(/^www\./, "");
    if (!offers.some((offer) => URL.canParse(offer.url) &&
      new URL(offer.url).hostname.replace(/^www\./, "") === officialHost)) {
      links.unshift({ label: t("officialStore", { brand }), url: official });
    }
  }
  if (!links.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
      <span>{t("searchOtherShops")}</span>
      {links.map(({ label, url }) => (
        <a key={url} href={url} target="_blank" rel="noopener noreferrer" className="editorial-pill px-3 py-1.5 font-medium">
          {label} <span aria-hidden>↗</span>
        </a>
      ))}
    </div>
  );
}

interface Props {
  messages: ChatMessage[];
  agentName?: string;
  onQuickReply: (text: string) => void;
  onRetry: () => void;
  onViewAll: (part: Extract<MessagePart, { type: "products" }>) => void;
  onRunAction?: (part: Extract<MessagePart, { type: "action" }>) => void;
  reorderingId: string | null;
}

export function MessageList({ messages, agentName, onQuickReply, onRetry, onViewAll, onRunAction, reorderingId }: Props) {
  const t = useTranslations("chat");

  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id;

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-4 pb-6 pt-4 sm:px-6">
      {messages.map((m) =>
        m.role === "user" ? (
          <div key={m.id} className="flex justify-end">
            <div
              className="animate-glass-rise max-w-[80%] whitespace-pre-wrap rounded-2xl px-4 py-2.5 text-[15px] leading-relaxed transition-[background] duration-700"
              style={{ background: "var(--bubble-user-bg)", color: "var(--bubble-user-fg)" }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {m.imageData && <img src={m.imageData} alt={t("imagePreview")} className="mb-2 max-h-56 max-w-full rounded-lg object-contain" />}
              {m.content}
            </div>
          </div>
        ) : (
          <AssistantMessage
            key={m.id}
            m={m}
            agentName={agentName}
            isLast={m.id === lastAssistantId}
            reordering={reorderingId === m.id}
            onQuickReply={onQuickReply}
            onRetry={onRetry}
            onViewAll={onViewAll}
            onRunAction={onRunAction}
          />
        ),
      )}
    </div>
  );
}

function ActionIcon({ action }: { action: string }) {
  switch (action) {
    case "open_style_studio":
      return <Sparkles className="size-3.5" strokeWidth={1.8} />;
    case "open_search_page":
      return <Search className="size-3.5" strokeWidth={1.8} />;
    case "save_outfit":
      return <BookmarkCheck className="size-3.5" strokeWidth={1.8} />;
    case "update_profile":
      return <UserCheck className="size-3.5" strokeWidth={1.8} />;
    default:
      return <SlidersHorizontal className="size-3.5" strokeWidth={1.8} />;
  }
}

function AssistantMessage({
  m, agentName, isLast, reordering, onQuickReply, onRetry, onViewAll, onRunAction,
}: { m: ChatMessage; agentName?: string; isLast: boolean; reordering: boolean } & Pick<Props, "onQuickReply" | "onRetry" | "onViewAll" | "onRunAction">) {
  const t = useTranslations("chat");
  const tc = useTranslations("chips");
  const [copied, setCopied] = useState(false);
  const products = m.parts.find((p): p is Extract<MessagePart, { type: "products" }> => p.type === "products");
  const clarify = m.parts.find((p): p is Extract<MessagePart, { type: "clarify" }> => p.type === "clarify");
  const actions = m.parts.filter((p): p is Extract<MessagePart, { type: "action" }> => p.type === "action");
  const error = m.parts.find((p): p is Extract<MessagePart, { type: "error" }> => p.type === "error");

  return (
    <div className="animate-glass-rise flex flex-col gap-3">
      <span className="flex items-center gap-2">
        <BrandMark className="size-7 shrink-0" weight={8} />
        <span className="eyebrow-label">{agentName || t("agentLabel")}</span>
      </span>

      {m.pending && !m.content && !m.parts.length && (
        <div className="flex flex-col gap-2" aria-live="polite">
          <p className="inline-flex items-center gap-2 self-start text-[13px] text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin" />
            {t.has(`status.${m.status}`) ? t(`status.${m.status}`) : (m.statusMessage || t("status.working"))}
          </p>
          {m.status === "searching_sources" && (
            <div className="grid grid-cols-2 gap-x-3 gap-y-6 sm:grid-cols-3">
              {[0, 1, 2].map((i) => (
                <div key={i} className="flex flex-col gap-2">
                  <Skeleton className="aspect-[3/4] rounded-xl" />
                  <Skeleton className="h-3 w-2/3 rounded-full" />
                  <Skeleton className="h-3 w-1/3 rounded-full" />
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {m.content && <div className="max-w-[95%] self-start whitespace-pre-wrap text-[15px] leading-[1.7] text-foreground text-pretty">{m.content}</div>}

      {clarify && (
        <div className="flex max-w-[95%] flex-col gap-3 self-start text-[15px] leading-relaxed">
          <p>{clarify.question}</p>
          <div className="flex flex-wrap gap-2">
            {clarify.quickReplies.map((r) => (
              <Chip key={r} onClick={() => onQuickReply(r)} disabled={!isLast}>
                {r}
              </Chip>
            ))}
          </div>
        </div>
      )}

      {products && products.items.length > 0 && (
        <div className="flex flex-col gap-2">
          {products.relaxed.length > 0 && <p className="text-xs text-warning">{t("relaxed", { list: products.relaxed.join(", ") })}</p>}
          {reordering && (
            <p className="inline-flex items-center gap-1 text-xs text-muted-foreground">
              <Loader2 className="size-3 animate-spin" /> {tc("reordering")}
            </p>
          )}
          <div className={`mt-1 grid grid-cols-2 gap-x-3 gap-y-6 transition-opacity sm:grid-cols-3 ${reordering ? "opacity-60" : ""}`}>
            {products.items.map((p) => (
              <ProductCard key={p.id} p={p} />
            ))}
          </div>
          {products.total > products.items.length && (
            <Link href={searchHref(products)} onClick={() => onViewAll(products)} className="editorial-pill mt-1 self-start px-4 py-1.5 text-xs font-semibold">
              {t("viewAll", { total: products.total })} <span aria-hidden>→</span>
            </Link>
          )}
        </div>
      )}

      {products && <StoreSearchLinks part={products} />}

      {actions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {actions.map((act, idx) => (
            <button
              key={`${act.action}-${idx}`}
              type="button"
              onClick={() => onRunAction?.(act)}
              className="editorial-pill cursor-pointer px-3.5 py-1.5 text-xs font-semibold"
            >
              <ActionIcon action={act.action} />
              <span>{act.label || act.action}</span>
              <span aria-hidden>→</span>
            </button>
          ))}
        </div>
      )}

      {error && (
        <div className="flex items-start gap-2.5 rounded-xl border border-hairline bg-surface px-4 py-3 text-sm" role="alert">
          <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" />
          <div className="flex-1">
            <p>
              {t("errorPrefix")}: {error.message}
            </p>
            <p className="text-xs text-muted-foreground">
              {t("requestId")}: {error.code}
            </p>
          </div>
          {isLast && (
            <Button size="sm" variant="outline" onClick={onRetry}>
              <RefreshCw /> {t("retry")}
            </Button>
          )}
        </div>
      )}

      {!m.pending && m.content && (
        <div className="-ml-1.5 -mt-1 flex gap-0.5 text-muted-foreground">
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label={copied ? t("copied") : t("copy")}
            onClick={() => {
              void navigator.clipboard?.writeText(m.content);
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            }}
          >
            {copied ? <Check /> : <Copy />}
          </Button>
          {isLast && (
            <Button size="icon-sm" variant="ghost" aria-label={t("regenerate")} onClick={onRetry}>
              <RefreshCw />
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
