"use client";
/**
 * Ứng dụng chat 2 vùng: lịch sử trái · chat giữa (có kết quả). Thanh outfit mẫu bên phải đã bỏ để khung chat rộng, gọn.
 * Trên điện thoại (390px): lịch sử là ngăn kéo, kết quả là danh sách gọn + trang "Xem tất cả".
 *
 * Dùng chung cho "/" và "/c/[id]", được ChatHost giữ sống ở layout: sang Style Studio rồi quay lại vẫn còn
 * nguyên hội thoại (kể cả câu trả lời đang stream). Khi hội thoại MỚI được tạo giữa lúc đang stream, URL đổi bằng
 * history.replaceState (không điều hướng) để không cắt stream; ref `knownKey` chặn việc nạp lại.
 */
import { ArrowRight, Bug, Menu, MessageSquarePlus } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties } from "react";
import { HistorySidebar } from "@/components/history/sidebar";
import { SAVED_CHANGED_EVENT } from "@/components/shell/glass-topbar";
import { Button, buttonVariants } from "@/components/ui/button";
import { SectionHeading } from "@/components/ui/design";
import { useCart } from "@/hooks/use-cart";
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
import { chatPathFor, setLastChatPath } from "@/lib/chat-route";
import { SEARCH_CTX_KEY, STUDIO_SEED_KEY } from "@/lib/session-keys";
import { newId } from "@/lib/utils";
import { parseChatPalette, persistChatPalette, readChatPalette, subscribeChatPalette, themeVars, type ThemeSetting } from "@/lib/theme";
import { Composer } from "./composer";
import { MessageList } from "./message-list";
import { ThemePicker } from "./theme-picker";

type ProductsPart = Extract<MessagePart, { type: "products" }>;
type ActionPart = Extract<MessagePart, { type: "action" }>;

/** `active` = đang ở room chat. Khi ẩn (đang ở tab khác) ChatApp vẫn giữ state nhưng không phản ứng theo URL. */
export function ChatApp({ active = true }: { active?: boolean }) {
  const { failed: cartFailed } = useCart();
  const tc = useTranslations("cart");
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
  const savedPalette = useSyncExternalStore(subscribeChatPalette, readChatPalette, () => "");
  const activeTheme = chatTheme ?? parseChatPalette(savedPalette);
  const chatPalette = themeVars(activeTheme);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [reorderingId, setReorderingId] = useState<string | null>(null);
  const [serverItems, setServerItems] = useState<Conversation[]>([]);
  const [savedOutfits, setSavedOutfits] = useState<SavedOutfit[]>([]);
  const [searchFreq, setSearchFreq] = useState<SearchFrequencyMap>({});
  const [visitSeed, setVisitSeed] = useState<number>(0);
  const guestItems = useGuestConversations();
  // Khóa "<viewer>|<conversation id>" đã nạp. Kèm loại viewer để đăng nhập/đăng xuất thì nạp lại cho đúng chủ.
  const knownKey = useRef<string | null>(null);
  const viewerTag = isUser ? "user" : "guest";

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
      knownKey.current = `${viewerTag}|${id}`;
      window.history.replaceState(null, "", chatPathFor(id));
      refreshHistory();
    },
    [refreshHistory, viewerTag],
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
          if (navigate) router.push(typeof prod?.id === "string" ? `/studio?seed=${encodeURIComponent(prod.id)}` : "/studio");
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
  const positionedResult = useRef<string | null>(null);
  const latestMessage = chat.messages.at(-1);
  const latestResultId = latestMessage?.parts.some((part) => part.type === "products") ? latestMessage.id : null;
  useLayoutEffect(() => {
    if (viewportFirstMessage.current !== firstMessage) {
      viewportFirstMessage.current = firstMessage;
      positionedResult.current = null;
      followReply.current = true;
    }
    const viewport = messagesViewport.current;
    if (!viewport || !followReply.current) return;
    const queries = viewport.querySelectorAll<HTMLElement>("[data-chat-query]");
    const currentQuery = queries[queries.length - 1];
    if (latestResultId) {
      if (positionedResult.current !== latestResultId) {
        positionedResult.current = latestResultId;
        currentQuery?.scrollIntoView({ block: "start" });
      }
      return;
    }
    if (latestMessage?.pending) {
      currentQuery?.scrollIntoView({ block: "nearest" });
      return;
    }
    viewport.scrollTop = viewport.scrollHeight;
  }, [firstMessage, latestResultId, latestMessage?.id, latestMessage?.pending, latestMessage?.parts.length, chat.phase]);

  // Quay lại tab Chat: giữ đúng chỗ đang đọc. Nếu câu trả lời đã đổi lúc đang ở tab khác thì đưa tới phần mới.
  const scrollMemory = useRef({ top: 0, signature: "" });
  const latestSignature = `${latestMessage?.id ?? ""}|${latestMessage?.pending ? 1 : 0}|${latestMessage?.parts.length ?? 0}`;
  const wasActive = useRef(active);
  useLayoutEffect(() => {
    const viewport = messagesViewport.current;
    const resumed = active && !wasActive.current;
    wasActive.current = active;
    if (!active) {
      scrollMemory.current.signature = latestSignature;
      return;
    }
    if (!resumed || !viewport) return;
    if (scrollMemory.current.signature === latestSignature || !followReply.current) {
      viewport.scrollTop = scrollMemory.current.top;
      return;
    }
    const queries = viewport.querySelectorAll<HTMLElement>("[data-chat-query]");
    const currentQuery = queries[queries.length - 1];
    if (latestResultId && currentQuery) currentQuery.scrollIntoView({ block: "start" });
    else viewport.scrollTop = viewport.scrollHeight;
  }, [active, latestSignature, latestResultId]);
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

  // Tab Chat / logo trên topbar trỏ về đúng hội thoại đang mở.
  useEffect(() => {
    setLastChatPath(chatPathFor(chat.conversationId));
  }, [chat.conversationId]);

  // Nạp hội thoại theo URL (chờ biết là user hay khách). Khi đang ở tab khác thì không đụng tới hội thoại.
  useEffect(() => {
    const key = `${viewerTag}|${routeId ?? ""}`;
    if (!info || !active || key === knownKey.current) return;
    knownKey.current = key;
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
  }, [info, active, viewerTag, routeId, isUser, load, router]);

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
    knownKey.current = `${viewerTag}|`;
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
      chat.replaceProducts(target.id, { ...part, items: res.items, priceCompare: res.price_compare ?? part.priceCompare, total: res.total });
    } catch {
      /* giữ thứ tự cũ */
    } finally {
      setReorderingId(null);
    }
  }

  function onTheme(v: ThemeSetting) {
    setChatTheme(v);
    persistChatPalette(v);
    if (chat.conversationId) void mutate(chat.conversationId, { theme: v });
  }

  function rememberSearch(part: ProductsPart) {
    sessionStorage.setItem(SEARCH_CTX_KEY, JSON.stringify({ query: part.query, intent: part.intent, chips }));
  }

  const lastUser = [...chat.messages].reverse().find((m) => m.role === "user");

  const activeTitle = historyItems.find((h) => h.id === chat.conversationId)?.title;
  const agentName = chatTheme?.agentNickname || t("agentLabel");
  const isReplying = chat.phase === "streaming";
  const statusDotClass = isReplying
    ? "bg-success animate-pulse"
    : health.status === "online"
      ? "bg-success"
      : health.status === "offline"
        ? "bg-destructive"
        : "bg-warning animate-pulse";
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
    <div className="chat-workspace flex h-full min-h-0 overflow-hidden" data-chat-palette={chatPalette["--chat-bg"] ? "" : undefined} style={chatPalette as CSSProperties}>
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
      <section className="relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        <div className="chat-subbar relative flex min-h-14 shrink-0 items-center gap-2 px-[var(--gutter)]">
          <Button variant="outline" size="icon" aria-controls="chat-history" aria-expanded={sidebarOpen}
            onClick={() => setSidebarOpen((open) => !open)} aria-label={ta("history")}>
            <Menu />
          </Button>
          <button
            type="button"
            onClick={health.refresh}
            title={statusHint}
            aria-label={statusHint}
            className="surface-pill pressable flex min-h-9 min-w-0 cursor-pointer items-center gap-2 px-3 text-left"
          >
            <span className={`size-2 shrink-0 rounded-full transition-colors duration-300 ${statusDotClass}`} aria-hidden />
            {activeTitle ? (
              <span className="truncate text-sm font-semibold">{activeTitle}</span>
            ) : (
              <span className="eyebrow-label truncate">{statusLabel}</span>
            )}
          </button>
          <div className="ml-auto flex items-center gap-1">
            {debug && <Bug className="size-4 text-warning" aria-label={t("debug")} />}
            {chat.messages.length > 0 && (
              <Button variant="ghost" size="icon-sm" className="lg:hidden" onClick={newChat} aria-label={ta("newChat")}>
                <MessageSquarePlus />
              </Button>
            )}
            <ThemePicker value={activeTheme} onChange={onTheme} />
          </div>
        </div>
        <main ref={messagesViewport} className="scroll-thin relative min-h-0 flex-1 overflow-y-auto overscroll-y-contain"
          onScroll={(event) => {
            const viewport = event.currentTarget;
            if (!active || viewport.clientHeight === 0) return;
            scrollMemory.current.top = viewport.scrollTop;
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
            <div className="surface mx-auto mb-4 max-w-3xl rounded-3xl p-5 text-sm" role="alert">
              <p className="eyebrow-label text-warning">{t("quotaEyebrow")}</p>
              <p className="mt-1 text-lg font-semibold">{t("quotaTitle")}</p>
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
        {cartFailed && <p role="alert" className="shrink-0 px-4 text-center text-sm text-destructive">{tc("failed")}</p>}
        <div className="shrink-0"><Composer chips={chips} onToggleChip={(c) => void onToggleChip(c)} onSend={(s, image) => void send(s, image)} onStop={chat.stop} streaming={chat.phase === "streaming"} /></div>
      </section>
    </div>
  );
}

function EmptyState({ suggestions, onPick }: { suggestions: string[]; onPick: (s: string) => void }) {
  const t = useTranslations("chat");
  return (
    <div className="chat-empty mx-auto flex w-full max-w-2xl flex-col">
      <SectionHeading title={t("emptyTitle")} subtitle={t("emptySubtitle")} />
      <ul className="chat-prompts mx-auto grid w-full gap-2" aria-label={t("suggestionsLabel")}>
        {suggestions.map((s) => (
          <li key={s}>
            <button
              type="button"
              onClick={() => onPick(s)}
              className="group surface-pill pressable flex min-h-11 w-full items-center gap-3 px-4 py-2 text-left text-sm leading-normal"
            >
              <ArrowRight className="size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-primary" aria-hidden />
              <span className="min-w-0 flex-1">{s}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function DebugPanel({ events, requestId }: { events: { at: number; event: { type: string } }[]; requestId: string | null }) {
  return (
    <details open className="surface mx-auto mb-4 max-w-3xl rounded-2xl border-dashed p-3 font-mono text-xs">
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
