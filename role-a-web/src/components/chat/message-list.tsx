"use client";
/** Danh sách tin nhắn + mọi trạng thái của 1 câu trả lời (A4, A5, A12). */
import { AlertTriangle, BookmarkCheck, Check, ChevronDown, Copy, RefreshCw, Search, SlidersHorizontal, Sparkles, UserCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
import { BrandMark } from "@/components/shell/brand-mark";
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
        <a key={url} href={url} target="_blank" rel="noopener noreferrer" className="surface-pill rounded-full px-3 py-1.5 font-medium">
          {label} ↗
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

  const lastAssistantId = messages.findLast((m) => m.role === "assistant")?.id;

  return (
    <div className="chat-content product-grid-frame flex flex-col gap-6">
      {messages.map((m) =>
        m.role === "user" ? (
          <div key={m.id} data-chat-query className="flex justify-end">
            <div
              className="chat-query animate-surface-rise max-w-[85%] whitespace-pre-wrap break-words px-4 py-2.5 text-sm font-medium"
              style={{ background: "var(--chat-user-pill-bg, var(--bubble-user-bg))", color: "var(--chat-user-pill-text, var(--bubble-user-fg))" }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {m.imageData && <img src={m.imageData} alt={t("imagePreview")} className="mb-2 max-h-56 max-w-full rounded-xl object-contain" />}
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
      return <Sparkles className="size-3.5 text-primary" />;
    case "open_search_page":
      return <Search className="size-3.5 text-primary" />;
    case "save_outfit":
      return <BookmarkCheck className="size-3.5 text-primary" />;
    case "update_profile":
      return <UserCheck className="size-3.5 text-primary" />;
    default:
      return <SlidersHorizontal className="size-3.5 text-primary" />;
  }
}

function AssistantMessage({
  m, agentName, isLast, reordering, onQuickReply, onRetry, onViewAll, onRunAction,
}: { m: ChatMessage; agentName?: string; isLast: boolean; reordering: boolean } & Pick<Props, "onQuickReply" | "onRetry" | "onViewAll" | "onRunAction">) {
  const t = useTranslations("chat");
  const [copied, setCopied] = useState(false);
  const products = m.parts.find((p): p is Extract<MessagePart, { type: "products" }> => p.type === "products");
  const clarify = m.parts.find((p): p is Extract<MessagePart, { type: "clarify" }> => p.type === "clarify");
  const actions = m.parts.filter((p): p is Extract<MessagePart, { type: "action" }> => p.type === "action");
  const error = m.parts.find((p): p is Extract<MessagePart, { type: "error" }> => p.type === "error");

  if (products) {
    return (
      <div className="flex flex-col gap-3">
        {products.items.length > 0 ? (
          <div className="product-grid" role="group" aria-label={t("productResults")} aria-busy={reordering}>
            {products.items.map((product) => <ProductCard key={product.id} p={product} />)}
          </div>
        ) : <p role="status" className="text-sm text-muted-foreground">{t("noProducts")}</p>}
        {products.total > products.items.length && (
          <Link href={searchHref(products)} onClick={() => onViewAll(products)} className="surface-pill pressable flex min-h-9 w-fit items-center gap-2 px-3 text-xs font-semibold">
            {t("viewAll", { total: products.total })} <span aria-hidden>→</span>
          </Link>
        )}
        <details className="chat-search-options">
          <summary className="surface-pill pressable flex min-h-9 w-fit cursor-pointer items-center gap-2 px-3 text-xs font-semibold">
            {t("searchOptions")} <ChevronDown className="size-4" aria-hidden />
          </summary>
          <div className="flex flex-col items-start gap-2 py-2">
            <StoreSearchLinks part={products} />
            {isLast && <Button variant="outline" size="sm" onClick={onRetry}><RefreshCw />{t("retry")}</Button>}
            <ResponseActions actions={actions} onRunAction={onRunAction} />
          </div>
        </details>
      </div>
    );
  }

  if (m.pending && !clarify && !error && actions.length === 0) {
    return (
      <div role="status">
        <span className="sr-only">{t("status.working")}</span>
        <div className="product-grid" aria-hidden="true">
          {[0, 1, 2, 3].map((item) => (
            <div key={item}>
              <Skeleton className="product-tile__media" />
              <Skeleton className="mt-2 h-3 w-4/5" />
              <Skeleton className="mt-2 h-3 w-1/2" />
              <Skeleton className="mt-2 h-3 w-2/3" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  const name = agentName || t("agentLabel");
  const showAvatar = Boolean((m.content || clarify) && !error);

  return (
    <div className="chat-assistant-row animate-surface-rise flex items-start gap-2.5">
      {/* Avatar nằm cạnh phần trả lời (không còn là tiêu đề phía trên tin nhắn). */}
      {showAvatar && <BrandMark className="chat-assistant-avatar" title={name} />}
      <div className="flex min-w-0 flex-1 flex-col gap-2">
      {m.content && !clarify && !error && (
        <div className="surface max-w-[92%] self-start whitespace-pre-wrap rounded-2xl px-4 py-3 text-sm leading-relaxed">{m.content}</div>
      )}

      {clarify && (
        <div className="surface flex max-w-[92%] flex-col gap-2.5 self-start rounded-[22px] rounded-tl-md px-4 py-3 text-sm">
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

      <ResponseActions actions={actions} onRunAction={onRunAction} />

      {error && (
        <div className="surface flex items-start gap-2 rounded-2xl border-destructive/40 px-3.5 py-2.5 text-sm" role="alert">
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

      {!m.pending && m.content && !clarify && !error && (
        <div className="flex gap-1">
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
    </div>
  );
}

function ResponseActions({ actions, onRunAction }: {
  actions: Extract<MessagePart, { type: "action" }>[];
  onRunAction: Props["onRunAction"];
}) {
  if (!actions.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {actions.map((action, index) => (
        <button key={action.action + "-" + index} type="button"
          onClick={() => onRunAction?.(action)}
          className="surface-pill pressable inline-flex min-h-9 items-center gap-1.5 px-3.5 text-xs font-semibold">
          <ActionIcon action={action.action} />
          <span>{action.label || action.action}</span>
          <span aria-hidden>→</span>
        </button>
      ))}
    </div>
  );
}
