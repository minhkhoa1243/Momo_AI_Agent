"use client";
/**
 * Ứng dụng chat 3 vùng (Overview §5): lịch sử trái · chat giữa · kết quả phải (≥ 1280px).
 * Trên điện thoại (390px): lịch sử là ngăn kéo, kết quả nằm trong carousel + trang "Xem tất cả".
 *
 * Dùng chung cho "/" và "/c/[id]". Khi hội thoại MỚI được tạo giữa lúc đang stream, URL đổi bằng
 * history.replaceState (không điều hướng) để không cắt stream; ref `knownId` chặn việc nạp lại.
 */
import { Bug } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { AppHeader } from "@/components/app-header";
import { HistorySidebar } from "@/components/history/sidebar";
import { buttonVariants } from "@/components/ui/button";
import { useAgentChat } from "@/hooks/use-agent-chat";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { toggleChip as toggle, type Chip, type SearchResponse } from "@/lib/contracts/product";
import { guestStore, useGuestConversations } from "@/lib/guest-store";
import type { HistoryItem } from "@/lib/history";
import { useLocaleSetting } from "@/lib/i18n";
import type { Conversation, MessagePart, StoredMessage } from "@/lib/store/types";
import { SEARCH_CTX_KEY } from "@/lib/session-keys";
import { themeVars, type ThemeSetting } from "@/lib/theme";
import { Composer } from "./composer";
import { MessageList, compareFor } from "./message-list";
import { ProductCard } from "./product-card";
import { ThemePicker } from "./theme-picker";

type ProductsPart = Extract<MessagePart, { type: "products" }>;

export function ChatApp() {
  const t = useTranslations("chat");
  const ta = useTranslations("app");
  const router = useRouter();
  const params = useParams<{ id?: string }>();
  const debug = useSearchParams().get("debug") === "1";
  const routeId = params?.id ?? null;
  const locale = useLocaleSetting();
  const { info } = useViewer();
  const isUser = info?.viewer.kind === "user";

  const [chips, setChips] = useState<Chip[]>([]);
  const [chatTheme, setChatTheme] = useState<ThemeSetting | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [reorderingId, setReorderingId] = useState<string | null>(null);
  const [serverItems, setServerItems] = useState<Conversation[]>([]);
  const guestItems = useGuestConversations();
  const knownId = useRef<string | null>(null);

  // Tăng version → effect bên dưới tải lại danh sách (không gọi setState thẳng trong effect)
  const [historyVersion, setHistoryVersion] = useState(0);
  const refreshHistory = useCallback(() => setHistoryVersion((v) => v + 1), []);

  const onConversationCreated = useCallback(
    (id: string) => {
      knownId.current = id;
      window.history.replaceState(null, "", `/c/${id}`);
      refreshHistory();
    },
    [refreshHistory],
  );

  const chat = useAgentChat({ isUser, locale, onConversationCreated });
  const { load } = chat;

  useEffect(() => {
    if (!isUser) return;
    let alive = true;
    api<{ items: Conversation[] }>("/api/conversations", { cache: "no-store" })
      .then((d) => alive && setServerItems(d.items))
      .catch(() => undefined); // giữ danh sách cũ
    return () => {
      alive = false;
    };
  }, [isUser, historyVersion]);

  useEffect(() => {
    window.addEventListener("momo-history-changed", refreshHistory);
    return () => window.removeEventListener("momo-history-changed", refreshHistory);
  }, [refreshHistory]);

  // Nạp hội thoại theo URL (chờ biết là user hay khách)
  useEffect(() => {
    if (!info || routeId === knownId.current) return;
    knownId.current = routeId;
    let alive = true;
    const apply = (id: string | null, data?: { messages: StoredMessage[]; lastIntent: Conversation["lastIntent"]; theme: ThemeSetting | null }) => {
      load(id, data);
      setChatTheme(data?.theme ?? null);
    };
    if (!routeId) {
      Promise.resolve().then(() => alive && apply(null));
    } else if (isUser) {
      api<{ conversation: Conversation; messages: StoredMessage[] }>(`/api/conversations/${routeId}`)
        .then((d) => alive && apply(routeId, { messages: d.messages, lastIntent: d.conversation.lastIntent, theme: d.conversation.theme }))
        .catch(() => alive && router.replace("/"));
    } else {
      Promise.resolve().then(() => {
        if (!alive) return;
        const c = guestStore.get(routeId);
        if (c) apply(routeId, { messages: c.messages, lastIntent: c.lastIntent, theme: c.theme });
        else router.replace("/");
      });
    }
    return () => {
      alive = false;
    };
  }, [info, routeId, isUser, load, router]);

  const historyItems: HistoryItem[] = useMemo(
    () => (isUser ? serverItems : guestItems).map((c) => ({ id: c.id, title: c.title, pinned: c.pinned, updatedAt: c.updatedAt })),
    [isUser, serverItems, guestItems],
  );

  async function mutate(id: string, patch: { title?: string; pinned?: boolean; theme?: ThemeSetting | null }) {
    if (isUser) {
      await api(`/api/conversations/${id}`, { method: "PATCH", json: patch }).catch(() => undefined);
      refreshHistory();
    } else {
      guestStore.patch(id, patch);
    }
  }

  function newChat() {
    knownId.current = null;
    load(null);
    setChatTheme(null);
    setSidebarOpen(false);
    router.push("/");
  }

  async function remove(id: string) {
    if (isUser) {
      await api(`/api/conversations/${id}`, { method: "DELETE" }).catch(() => undefined);
      refreshHistory();
    } else guestStore.remove(id);
    if (id === chat.conversationId) newChat();
  }

  async function send(text: string) {
    await chat.send(text, { chips });
    refreshHistory();
  }

  /** Bấm chip → xếp lại kết quả gần nhất ngay (A5 "Tick chip thì thứ tự kết quả đổi"). */
  async function onToggleChip(c: Chip) {
    const next = toggle(chips, c);
    setChips(next);
    const target = [...chat.messages].reverse().find((m) => m.role === "assistant" && m.parts.some((p) => p.type === "products"));
    const part = target?.parts.find((p): p is ProductsPart => p.type === "products");
    if (!target || !part || chat.phase === "streaming") return;
    setReorderingId(target.id);
    try {
      const res = await api<SearchResponse>("/api/search", {
        method: "POST",
        json: { query: part.query, intent: part.intent, chips: next, limit: Math.max(8, part.items.length) },
      });
      chat.replaceProducts(target.id, { ...part, items: res.items, priceCompare: res.price_compare ?? part.priceCompare, total: res.total || part.total });
    } catch {
      /* giữ thứ tự cũ */
    } finally {
      setReorderingId(null);
    }
  }

  function onTheme(v: ThemeSetting) {
    setChatTheme(v);
    if (chat.conversationId) void mutate(chat.conversationId, { theme: v });
  }

  function rememberSearch(part: ProductsPart) {
    sessionStorage.setItem(SEARCH_CTX_KEY, JSON.stringify({ query: part.query, intent: part.intent, chips }));
  }

  const latestProducts = [...chat.messages].reverse().flatMap((m) => m.parts).find((p): p is ProductsPart => p.type === "products");
  const lastUser = [...chat.messages].reverse().find((m) => m.role === "user");

  return (
    <div className="flex h-dvh overflow-hidden" style={themeVars(chatTheme) as CSSProperties}>
      <HistorySidebar
        items={historyItems}
        activeId={chat.conversationId}
        guest={!isUser}
        open={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        onNew={newChat}
        onRename={(id, title) => void mutate(id, { title })}
        onTogglePin={(id, pinned) => void mutate(id, { pinned })}
        onDelete={(id) => void remove(id)}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <AppHeader
          onMenu={() => setSidebarOpen(true)}
          extra={
            <>
              {debug && <Bug className="size-4 text-warning" aria-label={t("debug")} />}
              <ThemePicker value={chatTheme} onChange={onTheme} />
            </>
          }
        />
        <main className="flex-1 overflow-y-auto" style={{ background: "var(--chat-wallpaper)" }}>
          {chat.messages.length === 0 ? (
            <EmptyState onPick={(s) => void send(s)} />
          ) : (
            <MessageList
              messages={chat.messages}
              agentName={chatTheme?.agentNickname}
              reorderingId={reorderingId}
              onQuickReply={(r) => void send(r)}
              onRetry={() => lastUser && chat.regenerate(chips)}
              onViewAll={rememberSearch}
            />
          )}
          {chat.phase === "quota" && (
            <div className="mx-auto mb-4 max-w-3xl rounded-xl border border-warning/50 bg-warning/10 p-4 text-sm" role="alert">
              <p className="font-medium">{t("quotaTitle")}</p>
              <p className="mt-1 text-muted-foreground">
                {t("quotaBody", { searches: info?.limits.guestDailySearches ?? 10, outfits: info?.limits.guestDailyOutfits ?? 1 })}
              </p>
              <Link href="/login" className={`${buttonVariants({ size: "sm" })} mt-3`}>
                {ta("login")}
              </Link>
            </div>
          )}
          {debug && <DebugPanel events={chat.events} requestId={chat.requestId} />}
        </main>
        {!isUser && info && chat.messages.length > 0 && <p className="px-4 pb-1 text-center text-[11px] text-muted-foreground">{t("guestNotice")}</p>}
        <Composer chips={chips} onToggleChip={(c) => void onToggleChip(c)} onSend={(s) => void send(s)} onStop={chat.stop} streaming={chat.phase === "streaming"} />
      </div>
      {latestProducts && latestProducts.items.length > 0 && (
        <aside className="hidden w-[30rem] shrink-0 overflow-y-auto border-l border-border p-4 xl:block" aria-label={ta("results")}>
          <h2 className="mb-3 text-sm font-semibold">{ta("results")}</h2>
          <div className="grid grid-cols-2 gap-3">
            {latestProducts.items.map((p) => (
              <ProductCard key={p.id} p={p} compare={compareFor(p, latestProducts.priceCompare)} className="w-full" />
            ))}
          </div>
        </aside>
      )}
    </div>
  );
}

function EmptyState({ onPick }: { onPick: (s: string) => void }) {
  const t = useTranslations("chat");
  const samples = t.raw("samples") as string[];
  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center gap-4 px-4 py-16 text-center">
      <h1 className="text-2xl font-semibold">{t("emptyTitle")}</h1>
      <p className="text-sm text-muted-foreground">{t("emptySubtitle")}</p>
      <div className="grid w-full gap-2 sm:grid-cols-2">
        {samples.map((s) => (
          <button key={s} type="button" onClick={() => onPick(s)} className="rounded-xl border border-border bg-card p-3 text-left text-sm hover:bg-accent">
            {s}
          </button>
        ))}
      </div>
    </div>
  );
}

function DebugPanel({ events, requestId }: { events: { at: number; event: { type: string } }[]; requestId: string | null }) {
  return (
    <details open className="mx-auto mb-4 max-w-3xl rounded-xl border border-dashed border-warning p-3 font-mono text-xs">
      <summary className="cursor-pointer">
        debug · request {requestId ?? "-"} · {events.length} events
      </summary>
      <ol className="mt-2 max-h-64 overflow-auto">
        {events.map((e, i) => (
          <li key={i}>
            +{e.at}ms <b>{e.event.type}</b> {JSON.stringify(e.event).slice(0, 160)}
          </li>
        ))}
      </ol>
    </details>
  );
}
