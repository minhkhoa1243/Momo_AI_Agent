"use client";
/** Danh sách tin nhắn + mọi trạng thái của 1 câu trả lời (A4, A5, A12). */
import { AlertTriangle, Check, Copy, Loader2, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Chip, Skeleton } from "@/components/ui/misc";
import type { ChatMessage } from "@/hooks/use-agent-chat";
import type { PriceCompare, ProductCard as Card } from "@/lib/contracts/product";
import type { MessagePart } from "@/lib/store/types";
import { ProductCard } from "./product-card";

export function compareFor(card: Card, groups: PriceCompare[]): PriceCompare | undefined {
  return groups.find((g) => g.offers.some((o) => o.product_id === card.id) || card.id.endsWith(g.group_id));
}

export function searchHref(part: Extract<MessagePart, { type: "products" }>) {
  return `/search?q=${encodeURIComponent(part.query)}`;
}

interface Props {
  messages: ChatMessage[];
  agentName?: string;
  onQuickReply: (text: string) => void;
  onRetry: () => void;
  onViewAll: (part: Extract<MessagePart, { type: "products" }>) => void;
  reorderingId: string | null;
}

export function MessageList({ messages, agentName, onQuickReply, onRetry, onViewAll, reorderingId }: Props) {
  const end = useRef<HTMLDivElement>(null);
  const last = messages.at(-1);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, last?.content.length, last?.parts.length]);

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
          />
        ),
      )}
      <div ref={end} />
    </div>
  );
}

function AssistantMessage({
  m, agentName, isLast, reordering, onQuickReply, onRetry, onViewAll,
}: { m: ChatMessage; agentName?: string; isLast: boolean; reordering: boolean } & Pick<Props, "onQuickReply" | "onRetry" | "onViewAll">) {
  const t = useTranslations("chat");
  const tc = useTranslations("chips");
  const [copied, setCopied] = useState(false);
  const products = m.parts.find((p): p is Extract<MessagePart, { type: "products" }> => p.type === "products");
  const clarify = m.parts.find((p): p is Extract<MessagePart, { type: "clarify" }> => p.type === "clarify");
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
            {t.has(`status.${m.status}`) ? t(`status.${m.status}`) : t("status.working")}
          </p>
          {m.status === "searching_sources" && (
            <div className="flex gap-3 overflow-hidden">
              {[0, 1, 2].map((i) => (
                <Skeleton key={i} className="glass h-72 w-56 shrink-0 rounded-[22px]" />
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
          {products.sourcesMissing.length > 0 && <p className="text-xs text-warning">{t("sourcesMissing", { list: products.sourcesMissing.join(", ") })}</p>}
          {reordering && (
            <p className="inline-flex items-center gap-1 text-xs text-muted-foreground">
              <Loader2 className="size-3 animate-spin" /> {tc("reordering")}
            </p>
          )}
          <div className={`scroll-thin -mx-3 flex snap-x gap-3 overflow-x-auto px-3 pb-3 pt-1 transition-opacity sm:-mx-4 sm:px-4 ${reordering ? "opacity-60" : ""}`}>
            {products.items.map((p) => (
              <ProductCard key={p.id} p={p} compare={compareFor(p, products.priceCompare)} className="snap-start" />
            ))}
          </div>
          {products.total > products.items.length && (
            <Link href={searchHref(products)} onClick={() => onViewAll(products)} className="glass-pill self-start rounded-full px-4 py-1.5 text-xs font-semibold transition-transform hover:-translate-y-px">
              {t("viewAll", { total: products.total })} →
            </Link>
          )}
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
