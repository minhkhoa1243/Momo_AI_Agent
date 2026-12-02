"use client";
/** Danh sách tin nhắn + mọi trạng thái của 1 câu trả lời (A4, A5, A12). */
import { AlertTriangle, BookmarkCheck, Check, Copy, Loader2, RefreshCw, Search, SlidersHorizontal, Sparkles, UserCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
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
        <a key={url} href={url} target="_blank" rel="noopener noreferrer" className="glass-pill rounded-full px-3 py-1.5 font-medium">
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

  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id;

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-5 px-3 py-4 sm:px-4">
      {messages.map((m) =>
        m.role === "user" ? (
          <div key={m.id} className="flex justify-end">
            <div
              className="animate-glass-rise max-w-[85%] whitespace-pre-wrap rounded-[22px] rounded-br-md px-4 py-2.5 text-sm shadow-[inset_0_1px_0_rgba(255,255,255,0.22),0_12px_26px_-14px_rgba(15,26,21,0.55)] transition-[background] duration-700"
              style={{ background: "var(--bubble-user-bg)", color: "var(--bubble-user-fg)" }}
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
      return <Sparkles className="size-3.5 text-room-accent" />;
    case "open_search_page":
      return <Search className="size-3.5 text-room-accent" />;
    case "save_outfit":
      return <BookmarkCheck className="size-3.5 text-room-accent" />;
    case "update_profile":
      return <UserCheck className="size-3.5 text-room-accent" />;
    default:
      return <SlidersHorizontal className="size-3.5 text-room-accent" />;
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
    <div className="animate-glass-rise flex flex-col gap-2">
      <span className="flex items-center gap-2">
        <span className="size-5 rounded-full bg-[radial-gradient(circle_at_32%_28%,#ffffff_0%,#cfe3d3_45%,#8bb395_100%)] shadow-[0_2px_8px_rgba(31,52,44,0.25)]" aria-hidden />
        <span className="eyebrow-label">{agentName || t("agentLabel")}</span>
      </span>

      {m.pending && !m.content && !m.parts.length && (
        <div className="flex flex-col gap-2" aria-live="polite">
          <p className="glass-pill inline-flex items-center gap-2 self-start rounded-full px-3.5 py-1.5 text-xs text-muted-foreground">
            <Loader2 className="size-3.5 animate-spin text-room-accent" />
            {t.has(`status.${m.status}`) ? t(`status.${m.status}`) : (m.statusMessage || t("status.working"))}
          </p>
          {m.status === "searching_sources" && (
            <div className="grid gap-1.5 sm:grid-cols-2">
              {[0, 1, 2, 3].map((i) => (
                <Skeleton key={i} className="glass h-[72px] rounded-2xl" />
              ))}
            </div>
          )}
        </div>
      )}

      {m.content && <div className="glass max-w-[92%] self-start whitespace-pre-wrap rounded-[22px] rounded-tl-md px-4 py-2.5 text-sm leading-relaxed">{m.content}</div>}

      {clarify && (
        <div className="glass flex max-w-[92%] flex-col gap-2.5 self-start rounded-[22px] rounded-tl-md px-4 py-3 text-sm">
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
          <div className={`grid gap-0.5 transition-opacity sm:grid-cols-2 ${reordering ? "opacity-60" : ""}`}>
            {products.items.map((p) => (
              <ProductCard key={p.id} p={p} />
            ))}
          </div>
          {products.total > products.items.length && (
            <Link href={searchHref(products)} onClick={() => onViewAll(products)} className="glass-pill self-start rounded-full px-4 py-1.5 text-xs font-semibold transition-transform hover:-translate-y-px">
              {t("viewAll", { total: products.total })} →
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
              className="glass-pill inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-semibold transition-transform hover:-translate-y-px"
            >
              <ActionIcon action={act.action} />
              <span>{act.label || act.action}</span>
              <span aria-hidden>→</span>
            </button>
          ))}
        </div>
      )}

      {error && (
        <div className="glass flex items-start gap-2 rounded-2xl border-destructive/40 px-3.5 py-2.5 text-sm" role="alert">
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
  );
}
