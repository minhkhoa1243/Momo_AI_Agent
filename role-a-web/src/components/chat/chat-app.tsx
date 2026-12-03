"use client";
/**
 * Ứng dụng chat 2 vùng: ngăn lịch sử trái (thu gọn được từ thanh trên cùng) · chat giữa (có kết quả).
 * Trên điện thoại (390px): lịch sử là ngăn kéo, kết quả là danh sách gọn + trang "Xem tất cả".
 *
 * Dùng chung cho "/" và "/c/[id]". Khi hội thoại MỚI được tạo giữa lúc đang stream, URL đổi bằng
 * history.replaceState (không điều hướng) để không cắt stream; ref `knownId` chặn việc nạp lại.
 */
import { Bug, Plus } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { HistorySidebar } from "@/components/history/sidebar";
import { SAVED_CHANGED_EVENT, TOGGLE_HISTORY_EVENT } from "@/components/shell/glass-topbar";
import { buttonVariants } from "@/components/ui/button";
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
import { CHIPS, toggleChip as toggle, type Chip, type SearchResponse } from "@/lib/contracts/product";
import { guestStore, useGuestConversations } from "@/lib/guest-store";
import type { HistoryItem } from "@/lib/history";
import { useLocaleSetting } from "@/lib/i18n";
import type { Conversation, MessagePart, Profile, SavedOutfit, StoredMessage } from "@/lib/store/types";
import { SEARCH_CTX_KEY, STUDIO_SEED_KEY } from "@/lib/session-keys";
import { newId } from "@/lib/utils";
import { themeVars, type ThemeSetting } from "@/lib/theme";
import { Composer } from "./composer";
import { MessageList } from "./message-list";
import { ThemePicker } from "./theme-picker";

type ProductsPart = Extract<MessagePart, { type: "products" }>;
type ActionPart = Extract<MessagePart, { type: "action" }>;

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
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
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

  const executeWebAction = useCallback(
    async (act: { action: string; payload: Record<string, unknown> }, navigate: boolean) => {
      const payload = act.payload ?? {};
      switch (act.action) {
        case "apply_chips": {
          const raw = Array.isArray(payload.chips) ? payload.chips : [];
          const valid = raw.filter((c): c is Chip => typeof c === "string" && (CHIPS as readonly string[]).includes(c));
          if (valid.length) setChips(valid);
          return;
        }
        case "update_profile": {
          const gender = payload.gender === "male" || payload.gender === "female" ? payload.gender : undefined;
          const size = payload.size === "S" || payload.size === "M" || payload.size === "L" || payload.size === "XL" ? payload.size : undefined;
          const height_cm = typeof payload.height_cm === "number" ? payload.height_cm : undefined;
          const weight_kg = typeof payload.weight_kg === "number" ? payload.weight_kg : undefined;
          const default_budget = typeof payload.budget_max === "number" ? payload.budget_max : undefined;
          if (isUser) {
            try {
              const curr = await api<Profile>("/api/profile");
              await api<Profile>("/api/profile", {
                method: "PUT",
                json: {
                  ...curr,
                  ...(gender !== undefined ? { gender } : {}),
                  ...(size !== undefined ? { size } : {}),
                  ...(height_cm !== undefined ? { height_cm } : {}),
                  ...(weight_kg !== undefined ? { weight_kg } : {}),
                  ...(default_budget !== undefined ? { default_budget } : {}),
                  onboarded: true,
                },
              });
            } catch {
              /* ignore profile update error */
            }
          } else {
            const curr = guestStore.getProfile();
            guestStore.saveProfile({
              ...curr,
              ...(gender !== undefined ? { gender } : {}),
              ...(size !== undefined ? { size } : {}),
              ...(height_cm !== undefined ? { height_cm } : {}),
              ...(weight_kg !== undefined ? { weight_kg } : {}),
              ...(default_budget !== undefined ? { default_budget } : {}),
              onboarded: true,
            });
          }
          if (navigate) router.push("/profile");
          return;
        }
        case "save_outfit": {
          if (isUser) {
            const rawItems = Array.isArray(payload.items) ? (payload.items as Record<string, unknown>[]) : [];
            const comboItems = rawItems
              .filter((it) => typeof it.id === "string" && typeof it.title === "string" && typeof it.category === "string")
              .map((it) => {
                const imgs = Array.isArray(it.images)
                  ? it.images.filter((u): u is string => typeof u === "string")
                  : typeof it.image_url === "string"
                    ? [it.image_url]
                    : [];
                return {
                  slot: String(it.category),
                  locked: false,
                  product: {
                    id: String(it.id),
                    source: String(it.source ?? "local_brand"),
                    title: String(it.title),
                    category: String(it.category),
                    price: typeof it.price === "number" ? it.price : 0,
                    url: typeof it.url === "string" ? it.url : null,
                    images: imgs.slice(0, 4),
                  },
                };
              });
            if (comboItems.length > 0 && !navigate) {
              const occ = typeof payload.occasion === "string" && ["work", "casual", "date", "party", "sport"].includes(payload.occasion)
                ? payload.occasion
                : "casual";
              try {
                await api("/api/outfits", {
                  method: "POST",
                  json: {
                    comboId: `agent-${newId().slice(0, 12)}`,
                    items: comboItems,
                    totalPrice: typeof payload.total_price === "number" ? Math.round(payload.total_price) : 0,
                    reason: typeof payload.title === "string" ? payload.title : null,
                    occasion: occ,
                    sourceImageUrl: null,
                    flatlayUrl: null,
                    renderUrl: null,
                  },
                });
                window.dispatchEvent(new Event(SAVED_CHANGED_EVENT));
              } catch {
                /* ignore duplicate or limit error */
              }
            }
            if (navigate) router.push("/saved");
          } else if (navigate) {
            router.push("/login");
          }
          return;
        }
        case "open_style_studio": {
          const prod = payload.product as Record<string, unknown> | undefined;
          if (prod && typeof prod.id === "string") {
            const imgs = Array.isArray(prod.images)
              ? prod.images.filter((u): u is string => typeof u === "string")
              : typeof prod.image_url === "string"
                ? [prod.image_url]
                : [];
            sessionStorage.setItem(STUDIO_SEED_KEY, JSON.stringify({ ...prod, images: imgs }));
          }
          if (navigate) router.push(prod ? "/studio?seed=1" : "/studio");
          return;
        }
        case "open_search_page": {
          const q = typeof payload.query === "string" ? payload.query : "";
          const rawChips = Array.isArray(payload.chips) ? payload.chips : [];
          const validChips = rawChips.filter((c): c is Chip => typeof c === "string" && (CHIPS as readonly string[]).includes(c));
          sessionStorage.setItem(SEARCH_CTX_KEY, JSON.stringify({ query: q, intent: null, chips: validChips.length ? validChips : chips }));
          if (navigate) router.push(q ? `/search?q=${encodeURIComponent(q)}` : "/search");
          return;
        }
      }
    },
    [chips, isUser, router],
  );

  const onAgentAction = useCallback(
    (ev: { action: string; payload: Record<string, unknown> }) => {
      void executeWebAction(ev, false);
    },
    [executeWebAction],
  );

  const chat = useAgentChat({ isUser, locale, onConversationCreated, onAction: onAgentAction });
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

  // Nút lịch sử ở thanh trên cùng: desktop → thu/mở ngăn; mobile → mở ngăn kéo
  useEffect(() => {
    const toggle = () => {
      if (window.matchMedia("(min-width: 1024px)").matches) setSidebarCollapsed((c) => !c);
      else setSidebarOpen((o) => !o);
    };
    window.addEventListener(TOGGLE_HISTORY_EVENT, toggle);
    return () => window.removeEventListener(TOGGLE_HISTORY_EVENT, toggle);
  }, []);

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

  const lastUser = [...chat.messages].reverse().find((m) => m.role === "user");

  const activeTitle = historyItems.find((h) => h.id === chat.conversationId)?.title;
  // Không còn viên trạng thái "ASSISTANT · ONLINE": chỉ báo một dòng khi máy chủ trợ lý không kết nối được
  const showOffline = health.status === "offline";

  return (
    <div className="flex h-[calc(100dvh-var(--topbar-h))] overflow-hidden" style={themeVars(chatTheme) as CSSProperties}>
      <HistorySidebar
        items={historyItems}
        activeId={chat.conversationId}
        guest={!isUser}
        open={sidebarOpen}
        collapsed={sidebarCollapsed}
        onClose={() => setSidebarOpen(false)}
        onNew={newChat}
        onRename={(id, title) => void mutate(id, { title })}
        onTogglePin={(id, pinned) => void mutate(id, { pinned })}
        onDelete={(id) => void remove(id)}
      />
      <section className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        {/* Hình nền theme hội thoại (preset khác "Mặc định") */}
        <div className="pointer-events-none absolute inset-0 opacity-40 transition-[background] duration-700" style={{ background: "var(--chat-wallpaper)" }} aria-hidden />
        <div className="relative flex h-12 shrink-0 items-center gap-2 px-4 sm:px-6">
          {activeTitle && <h2 className="min-w-0 truncate font-serif text-[17px] leading-none">{activeTitle}</h2>}
          {showOffline && (
            <button type="button" onClick={health.refresh} title={t("statusHintOffline")} className="inline-flex min-w-0 items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground">
              <span className="size-1.5 shrink-0 rounded-full bg-destructive" aria-hidden />
              <span className="truncate">{t("statusHintOffline")}</span>
            </button>
          )}
          <div className="ml-auto flex items-center gap-1">
            {debug && <Bug className="size-4 text-warning" aria-label={t("debug")} />}
            {chat.messages.length > 0 && (
              <button type="button" className="grid size-8 place-items-center rounded-full text-foreground transition-colors hover:bg-subtle lg:hidden" onClick={newChat} aria-label={ta("newChat")}>
                <Plus className="size-4" />
              </button>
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
              onRunAction={(act: ActionPart) => void executeWebAction(act, true)}
            />
          )}
          {chat.phase === "quota" && (
            <div className="mx-auto mb-6 w-full max-w-3xl px-4 sm:px-6" role="alert">
              <div className="rounded-2xl border border-hairline bg-surface p-6 text-sm">
                <p className="eyebrow-label">{t("quotaEyebrow")}</p>
                <p className="mt-2 font-serif text-2xl leading-tight">{t("quotaTitle")}</p>
                <p className="mt-2 text-muted-foreground">
                  {t("quotaBody", { searches: info?.limits.guestDailySearches ?? 10, outfits: info?.limits.guestDailyOutfits ?? 1 })}
                </p>
                <Link href="/login" className={`${buttonVariants({ size: "sm" })} mt-4`}>
                  {ta("login")}
                </Link>
              </div>
            </div>
          )}
          {debug && <DebugPanel events={chat.events} requestId={chat.requestId} />}
        </main>
        {!isUser && info && chat.messages.length > 0 && <p className="relative px-4 pb-1 text-center text-[11px] text-muted-foreground">{t("guestNotice")}</p>}
        <Composer chips={chips} onToggleChip={(c) => void onToggleChip(c)} onSend={(s, image) => void send(s, image)} onStop={chat.stop} streaming={chat.phase === "streaming"} />
      </section>
    </div>
  );
}

function EmptyState({ suggestions, onPick }: { suggestions: string[]; onPick: (s: string) => void }) {
  const t = useTranslations("chat");
  return (
    <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col items-center justify-center gap-9 px-5 pb-10 pt-[6vh]">
      <header className="animate-glass-rise flex max-w-2xl flex-col items-center gap-4 text-center">
        <h1 className="font-serif text-4xl leading-[1.05] tracking-tight text-balance md:text-5xl">{t("emptyTitle")}</h1>
        <p className="max-w-lg text-[15px] leading-relaxed text-muted-foreground text-pretty">{t("emptySubtitle")}</p>
      </header>
      {/* Gợi ý: viên thuốc trắng viền hairline, đậm viền khi rê chuột */}
      <ul className="flex w-full max-w-2xl flex-wrap justify-center gap-2.5" aria-label={t("suggestionsLabel")}>
        {suggestions.map((s, i) => (
          <li key={s} className="animate-glass-rise min-w-0 max-w-full" style={{ animationDelay: `${80 + i * 50}ms` }}>
            <button
              type="button"
              onClick={() => onPick(s)}
              title={s}
              className="editorial-pill max-w-full px-4 py-2 text-left text-[13.5px] leading-snug sm:max-w-[22rem] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              <span className="truncate">{s}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function DebugPanel({ events, requestId }: { events: { at: number; event: { type: string } }[]; requestId: string | null }) {
  return (
    <details open className="mx-auto mb-4 max-w-3xl rounded-2xl border border-dashed border-hairline bg-surface p-3 font-mono text-xs">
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
