"use client";
/**
 * Ứng dụng chat 3 vùng (Overview §5): lịch sử trái · chat giữa (có kết quả) · outfit mẫu phải (≥ 1280px).
 * Trên điện thoại (390px): lịch sử là ngăn kéo, kết quả nằm trong carousel + trang "Xem tất cả".
 *
 * Dùng chung cho "/" và "/c/[id]". Khi hội thoại MỚI được tạo giữa lúc đang stream, URL đổi bằng
 * history.replaceState (không điều hướng) để không cắt stream; ref `knownId` chặn việc nạp lại.
 */
import { ArrowUpRight, Bug, Menu, MessageSquarePlus } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { HistorySidebar } from "@/components/history/sidebar";
import { SAVED_CHANGED_EVENT } from "@/components/shell/glass-topbar";
import { Button, buttonVariants } from "@/components/ui/button";
import { useAgentChat } from "@/hooks/use-agent-chat";
import { useAgentHealth } from "@/hooks/use-agent-health";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import {
  buildChatSuggestions,
  loadSearchFrequency,
  nextVisitSeed,
  recordSearchFrequency,
  type SearchFrequencyMap,
} from "@/lib/chat-suggestions";
import { SOURCES, toggleChip as toggle, type Chip, type SearchResponse } from "@/lib/contracts/product";
import { guestStore, useGuestConversations } from "@/lib/guest-store";
import type { HistoryItem } from "@/lib/history";
import { useLocaleSetting } from "@/lib/i18n";
import type { Conversation, MessagePart, SavedOutfit, StoredMessage } from "@/lib/store/types";
import { SEARCH_CTX_KEY } from "@/lib/session-keys";
import { themeVars, type ThemeSetting } from "@/lib/theme";
import { Composer } from "./composer";
import { MessageList } from "./message-list";
import { SampleOutfits } from "./sample-outfits";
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
  const [savedOutfits, setSavedOutfits] = useState<SavedOutfit[]>([]);
  const [searchFreq, setSearchFreq] = useState<SearchFrequencyMap>({});
  const [visitSeed, setVisitSeed] = useState<number>(0);
  const guestItems = useGuestConversations();
  const knownId = useRef<string | null>(null);

  // Tăng version → effect bên dưới tải lại danh sách (không gọi setState thẳng trong effect)
  const [historyVersion, setHistoryVersion] = useState(0);
  const [savedVersion, setSavedVersion] = useState(0);
  const refreshHistory = useCallback(() => setHistoryVersion((v) => v + 1), []);
  const refreshSaved = useCallback(() => setSavedVersion((v) => v + 1), []);

  // Mỗi lần mở trang chat → sinh visitSeed mới + nạp tần suất tìm kiếm từ localStorage
  useEffect(() => {
    let alive = true;
    Promise.resolve().then(() => {
      if (!alive) return;
      setVisitSeed(nextVisitSeed());
      setSearchFreq(loadSearchFrequency());
    });
    return () => {
      alive = false;
    };
  }, []);

  const onConversationCreated = useCallback(
    (id: string) => {
      knownId.current = id;
      window.history.replaceState(null, "", `/c/${id}`);
      refreshHistory();
    },
    [refreshHistory],
  );

  const chat = useAgentChat({ isUser, locale, onConversationCreated });
  const messagesViewport = useRef<HTMLElement>(null);
  const followReply = useRef(true);
  const firstMessage = chat.messages[0]?.id;
  const viewportFirstMessage = useRef(firstMessage);
  const latestMessage = chat.messages.at(-1);
  useLayoutEffect(() => {
    if (viewportFirstMessage.current !== firstMessage) {
      viewportFirstMessage.current = firstMessage;
      followReply.current = true;
    }
    const viewport = messagesViewport.current;
    if (viewport && followReply.current) viewport.scrollTop = viewport.scrollHeight;
  }, [firstMessage, latestMessage?.id, latestMessage?.content.length, latestMessage?.parts.length, chat.phase]);
  const health = useAgentHealth();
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
    if (!isUser) return;
    let alive = true;
    api<{ items: SavedOutfit[] }>("/api/outfits", { cache: "no-store" })
      .then((d) => alive && setSavedOutfits(d.items))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [isUser, savedVersion]);

  useEffect(() => {
    window.addEventListener("momo-history-changed", refreshHistory);
    window.addEventListener(SAVED_CHANGED_EVENT, refreshSaved);
    return () => {
      window.removeEventListener("momo-history-changed", refreshHistory);
      window.removeEventListener(SAVED_CHANGED_EVENT, refreshSaved);
    };
  }, [refreshHistory, refreshSaved]);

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

  const suggestions = useMemo(() => {
    if (visitSeed === 0) return t.raw("samples") as string[];
    return buildChatSuggestions({
      locale,
      visitSeed,
      historyTitles: historyItems.map((h) => h.title),
      searchFrequency: searchFreq,
      savedOutfits: isUser ? savedOutfits : [],
      fallbackSamples: t.raw("samples") as string[],
    });
  }, [locale, visitSeed, historyItems, searchFreq, isUser, savedOutfits, t]);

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
    setVisitSeed(nextVisitSeed());
    router.push("/");
  }

  async function remove(id: string) {
    if (isUser) {
      await api(`/api/conversations/${id}`, { method: "DELETE" }).catch(() => undefined);
      refreshHistory();
    } else guestStore.remove(id);
    if (id === chat.conversationId) newChat();
  }

  async function send(text: string, imageData?: string) {
    followReply.current = true;
    if (!imageData) setSearchFreq(recordSearchFrequency(text));
    await chat.send(text, { chips, imageData });
    refreshHistory();
  }

  /** Bấm chip → xếp lại kết quả gần nhất ngay (A5 "Tick chip thì thứ tự kết quả đổi"). */
  async function onToggleChip(c: Chip) {
    const next = toggle(chips, c);
    setChips(next);
    const target = [...chat.messages].reverse().find((m) => m.role === "assistant" && m.parts.some((p) => p.type === "products"));
    const part = target?.parts.find((p): p is ProductsPart => p.type === "products");
    if (!target || !part || chat.phase === "streaming") return;
    if (part.imageBased) {
      const mode = next.at(-1);
      const items = [...part.items];
      if (mode === "cheapest") items.sort((a, b) => a.price - b.price);
      if (mode === "premium") items.sort((a, b) => b.price - a.price);
      if (mode === "top_rated") items.sort((a, b) => (b.rating ?? 0) - (a.rating ?? 0));
      if (mode === "best_selling") items.sort((a, b) => (b.sold_count ?? 0) - (a.sold_count ?? 0));
      chat.replaceProducts(target.id, { ...part, items });
      return;
    }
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

  const hasResults = chat.messages.some((m) => m.parts.some((p) => p.type === "products" && p.items.length > 0));
  const lastUser = [...chat.messages].reverse().find((m) => m.role === "user");

  const activeTitle = historyItems.find((h) => h.id === chat.conversationId)?.title;
  const agentName = chatTheme?.agentNickname || t("agentLabel");
  const isReplying = chat.phase === "streaming";
  const statusDotClass = isReplying
    ? "bg-success shadow-[0_0_10px_var(--success)] animate-pulse"
    : health.status === "online"
      ? "bg-success shadow-[0_0_8px_var(--success)]"
      : health.status === "offline"
        ? "bg-destructive shadow-[0_0_8px_var(--destructive)]"
        : "bg-warning shadow-[0_0_8px_var(--warning)] animate-pulse";
  const statusLabel = isReplying
    ? t("assistantPillReplying", { name: agentName })
    : health.status === "online"
      ? t("assistantPill", { name: agentName })
      : health.status === "offline"
        ? t("assistantPillOffline", { name: agentName })
        : health.status === "waking"
          ? t("assistantPillWaking", { name: agentName })
          : t("assistantPillChecking", { name: agentName });
  const statusHint =
    health.status === "online"
      ? health.latencyMs !== null
        ? t("statusHintOnline", { ms: health.latencyMs })
        : t("statusHintOnlineNoMs")
      : health.status === "offline"
        ? t("statusHintOffline")
        : health.status === "waking"
          ? t("statusHintWaking")
          : t("statusHintChecking");

  return (
    <div className="flex h-[calc(100dvh-var(--topbar-h))] gap-3 overflow-hidden lg:p-3" style={themeVars(chatTheme) as CSSProperties}>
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
      <section className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden lg:rounded-[28px]">
        {/* Hình nền theme hội thoại: phủ mờ để vẫn thấy nền boutique phía sau */}
        <div className="pointer-events-none absolute inset-0 opacity-55 transition-[background] duration-700" style={{ background: "var(--chat-wallpaper)" }} aria-hidden />
        <div className="relative flex h-14 shrink-0 items-center gap-2 px-3 sm:px-4">
          <Button variant="ghost" size="icon-sm" className="lg:hidden" onClick={() => setSidebarOpen(true)} aria-label={ta("menu")}>
            <Menu />
          </Button>
          <button
            type="button"
            onClick={health.refresh}
            title={statusHint}
            aria-label={statusHint}
            className="glass-pill flex min-w-0 cursor-pointer items-center gap-2 rounded-full py-1.5 pl-2.5 pr-3.5 text-left transition-opacity hover:opacity-90"
          >
            <span className={`size-2 shrink-0 rounded-full transition-colors duration-300 ${statusDotClass}`} aria-hidden />
            {activeTitle ? (
              <span className="truncate font-display text-sm italic">{activeTitle}</span>
            ) : (
              <span className="eyebrow-label truncate text-[9.5px]">{statusLabel}</span>
            )}
          </button>
          <div className="ml-auto flex items-center gap-1">
            {debug && <Bug className="size-4 text-warning" aria-label={t("debug")} />}
            {chat.messages.length > 0 && (
              <Button variant="ghost" size="icon-sm" className="lg:hidden" onClick={newChat} aria-label={ta("newChat")}>
                <MessageSquarePlus />
              </Button>
            )}
            <ThemePicker value={chatTheme} onChange={onTheme} />
          </div>
        </div>
        <main ref={messagesViewport} className="scroll-thin relative min-h-0 flex-1 overflow-y-auto overscroll-y-contain"
          onScroll={(event) => {
            const viewport = event.currentTarget;
            followReply.current = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 64;
          }}>
          {chat.messages.length === 0 ? (
            <EmptyState suggestions={suggestions} onPick={(s) => void send(s)} />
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
            <div className="glass mx-auto mb-4 max-w-3xl rounded-3xl p-5 text-sm" role="alert">
              <p className="eyebrow-label text-warning">{t("quotaEyebrow")}</p>
              <p className="mt-1 font-display text-lg italic">{t("quotaTitle")}</p>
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
        {!isUser && info && chat.messages.length > 0 && <p className="relative px-4 pb-1 text-center text-[11px] text-muted-foreground">{t("guestNotice")}</p>}
        <Composer chips={chips} onToggleChip={(c) => void onToggleChip(c)} onSend={(s, image) => void send(s, image)} onStop={chat.stop} streaming={chat.phase === "streaming"} />
      </section>
      {/* Kết quả đã hiện trong khung chat → cột phải dành cho outfit mẫu của Style Studio */}
      {hasResults && (
        <aside className="glass animate-glass-rise scroll-thin hidden w-[22rem] shrink-0 overflow-y-auto rounded-[28px] p-4 xl:block" aria-label={t("outfitsTitle")}>
          <SampleOutfits />
        </aside>
      )}
    </div>
  );
}

function EmptyState({ suggestions, onPick }: { suggestions: string[]; onPick: (s: string) => void }) {
  const t = useTranslations("chat");
  const ts = useTranslations("sources");
  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center gap-3 px-4 pb-8 pt-[6vh] text-center">
      {/* Icon Liquid Glass dựng bằng Blender (tools/blender_boutique_backdrops.py) */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/blender-icons/chat-bubble-glass.webp" alt="" width={112} height={112} fetchPriority="high" decoding="async" className="momo-float size-28 drop-shadow-[0_18px_30px_rgba(20,34,28,0.18)]" />
      <p className="eyebrow-label">{t("emptyEyebrow")}</p>
      <h1 className="font-display text-[clamp(28px,4vw,42px)] font-medium italic leading-tight tracking-tight">{t("emptyTitle")}</h1>
      <p className="max-w-md text-sm text-muted-foreground">{t("emptySubtitle")}</p>
      <div className="mt-4 grid w-full gap-3 sm:grid-cols-2">
        {suggestions.map((s, i) => (
          <button
            key={s}
            type="button"
            onClick={() => onPick(s)}
            className="glass group animate-glass-rise flex items-start gap-3 rounded-3xl p-4 text-left text-sm transition-transform duration-200 hover:-translate-y-0.5"
            style={{ animationDelay: `${120 + i * 70}ms` }}
          >
            <span className="font-mono text-[10px] tracking-widest text-muted-foreground">{String(i + 1).padStart(2, "0")}</span>
            <span className="flex-1 font-medium">{s}</span>
            <ArrowUpRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-room-accent" />
          </button>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap justify-center gap-1.5" aria-label={t("sourcesLabel")}>
        {SOURCES.map((src) => (
          <span key={src} className="glass-pill rounded-full px-3 py-1 font-mono text-[10px] tracking-wider text-muted-foreground">
            {ts(src)}
          </span>
        ))}
      </div>
    </div>
  );
}

function DebugPanel({ events, requestId }: { events: { at: number; event: { type: string } }[]; requestId: string | null }) {
  return (
    <details open className="glass mx-auto mb-4 max-w-3xl rounded-2xl border-dashed p-3 font-mono text-xs">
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
