"use client";
/**
 * Hook chat phía trình duyệt (A4). Gửi POST /api/chat, đọc SSE, ghép UiEvent thành tin nhắn.
 *
 * Luồng 1 lượt:  send() → thêm tin user + tin trợ lý "pending" → meta → status… → intent → products/clarify
 *                → text (stream từng chữ) → done | error → lưu lịch sử (khách: localStorage; user: server đã lưu)
 *
 * Debug: mỗi event kèm thời điểm (ms từ lúc gửi) được giữ trong `events` — bật bảng debug bằng ?debug=1.
 */
import { useCallback, useRef, useState } from "react";
import { ApiCallError } from "@/lib/api-client";
import { isUiEvent, type UiEvent } from "@/lib/contracts/events";
import type { Chip, Intent } from "@/lib/contracts/product";
import { guestStore } from "@/lib/guest-store";
import { deriveTitle } from "@/lib/history";
import { parseJson, readSse } from "@/lib/sse";
import type { MessagePart, StoredMessage } from "@/lib/store/types";
import { newId } from "@/lib/utils";

export interface ChatMessage extends StoredMessage {
  pending?: boolean;
  status?: string;
  statusMessage?: string;
  imageData?: string;
}

export interface DebugEvent {
  at: number;
  event: UiEvent;
}

export type ChatPhase = "idle" | "streaming" | "quota" | "error";

export interface UseAgentChatOptions {
  isUser: boolean;
  locale: "vi" | "en";
  onConversationCreated?: (id: string) => void;
  onAction?: (ev: Extract<UiEvent, { type: "action" }>) => void;
}

export function useAgentChat({ isUser, locale, onConversationCreated, onAction }: UseAgentChatOptions) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [phase, setPhase] = useState<ChatPhase>("idle");
  const [lastIntent, setLastIntent] = useState<Intent | null>(null);
  const [events, setEvents] = useState<DebugEvent[]>([]);
  const [requestId, setRequestId] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const patchAssistant = (id: string, fn: (m: ChatMessage) => ChatMessage) =>
    setMessages((list) => list.map((m) => (m.id === id ? fn(m) : m)));

  /** Nạp lại 1 hội thoại (từ server với user, từ localStorage với khách). */
  const load = useCallback((id: string | null, data?: { messages: StoredMessage[]; lastIntent: Intent | null }) => {
    abortRef.current?.abort();
    setConversationId(id);
    setMessages(data?.messages ?? []);
    setLastIntent(data?.lastIntent ?? null);
    setEvents([]);
    setPhase("idle");
  }, []);

  const send = useCallback(
    async (text: string, opts: { chips: Chip[]; imageData?: string }) => {
      const message = text.trim();
      if (!message || phase === "streaming") return;
      const t0 = performance.now();
      const userMsg: ChatMessage = { id: newId(), role: "user", content: message, parts: [], createdAt: new Date().toISOString() };
      const asstId = newId();
      const asst: ChatMessage = { id: asstId, role: "assistant", content: "", parts: [], createdAt: new Date().toISOString(), pending: true };
      const history = messages.filter((m) => !m.pending).map((m) => ({ role: m.role, content: m.content.slice(0, 4000) }));
      const recentProductsPart = [...messages]
        .reverse()
        .find((m) => m.role === "assistant" && !m.pending && m.parts.some((p) => p.type === "products" && p.items.length > 0))
        ?.parts.find((p): p is Extract<MessagePart, { type: "products" }> => p.type === "products" && p.items.length > 0);
      const previousProducts = recentProductsPart?.items.slice(0, 8);
      setMessages((list) => [...list, { ...userMsg, imageData: opts.imageData }, asst]);
      setPhase("streaming");
      setEvents([]);

      const ac = new AbortController();
      abortRef.current = ac;
      let text_ = "";
      const parts: MessagePart[] = [];
      let intent: Intent | null = lastIntent;
      let ended = false;
      let convId = conversationId;

      try {
        const res = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: ac.signal,
          body: JSON.stringify({
            conversationId: isUser ? conversationId : null,
            message,
            imageData: opts.imageData,
            chips: opts.chips,
            locale,
            ...(isUser
              ? {}
              : {
                  previousIntent: lastIntent,
                  previousProducts,
                  history: history.slice(-10),
                  profile: guestProfileHint(),
                }),
          }),
        });
        setRequestId(res.headers.get("x-request-id"));
        if (!res.ok || !res.body) {
          const err = (await res.json().catch(() => ({}))) as { error?: { code?: string; message?: string; requestId?: string } };
          throw new ApiCallError(res.status, err.error?.code ?? `HTTP_${res.status}`, err.error?.message ?? `Lỗi ${res.status}`, err.error?.requestId);
        }
        for await (const msg of readSse(res.body)) {
          const ev = parseJson(msg.data);
          if (!isUiEvent(ev)) continue;
          setEvents((list) => [...list, { at: Math.round(performance.now() - t0), event: ev }]);
          switch (ev.type) {
            case "meta":
              if (ev.conversationId && ev.conversationId !== convId) {
                convId = ev.conversationId;
                setConversationId(ev.conversationId);
                onConversationCreated?.(ev.conversationId);
              }
              break;
            case "status":
              patchAssistant(asstId, (m) => ({ ...m, status: ev.step, statusMessage: ev.message }));
              break;
            case "intent":
              intent = ev.intent;
              setLastIntent(ev.intent);
              break;
            case "products":
              parts.push({ type: "products", items: ev.items, priceCompare: ev.priceCompare, total: ev.total, relaxed: ev.relaxed, sourcesMissing: ev.sourcesMissing, query: message, intent, imageBased: Boolean(opts.imageData) || undefined });
              patchAssistant(asstId, (m) => ({ ...m, parts: [...parts] }));
              break;
            case "clarify":
              parts.push({ type: "clarify", question: ev.question, quickReplies: ev.quickReplies });
              patchAssistant(asstId, (m) => ({ ...m, parts: [...parts] }));
              break;
            case "action":
              parts.push({ type: "action", action: ev.action, label: ev.label, payload: ev.payload });
              patchAssistant(asstId, (m) => ({ ...m, parts: [...parts] }));
              onAction?.(ev);
              break;
            case "text":
              text_ += ev.delta;
              patchAssistant(asstId, (m) => ({ ...m, content: text_, status: undefined }));
              break;
            case "error":
              parts.push({ type: "error", code: ev.code, message: ev.message });
              patchAssistant(asstId, (m) => ({ ...m, parts: [...parts] }));
              ended = true;
              break;
            case "done":
              ended = true;
              break;
          }
        }
        if (!ended) parts.push({ type: "error", code: "STREAM_CUT", message: "Mất kết nối giữa chừng" });
        setPhase(parts.some((p) => p.type === "error") ? "error" : "idle");
      } catch (e) {
        if (ac.signal.aborted) {
          setPhase("idle");
        } else if (e instanceof ApiCallError && e.status === 429) {
          parts.push({ type: "error", code: e.code, message: e.message });
          setPhase("quota");
        } else {
          parts.push({ type: "error", code: e instanceof ApiCallError ? e.code : "NETWORK", message: e instanceof Error ? e.message : String(e) });
          setPhase("error");
        }
      }
      const finalAsst: ChatMessage = { ...asst, content: text_, parts: [...parts], pending: false, status: undefined };
      patchAssistant(asstId, () => finalAsst);

      // Khách: lưu lịch sử trên trình duyệt (user: server đã lưu trong pipeline BFF)
      if (!isUser && !ac.signal.aborted) {
        const id = convId ?? newId();
        if (!convId) {
          convId = id;
          setConversationId(id);
          onConversationCreated?.(id);
        }
        const prev = guestStore.get(id);
        const now = new Date().toISOString();
        guestStore.upsert({
          id,
          title: prev?.title ?? deriveTitle(message),
          pinned: prev?.pinned ?? false,
          theme: prev?.theme ?? null,
          lastIntent: intent,
          createdAt: prev?.createdAt ?? now,
          updatedAt: now,
          messages: [...(prev?.messages ?? []), userMsg, { ...finalAsst, pending: undefined }].slice(-200),
        });
      }
    },
    [conversationId, isUser, lastIntent, locale, messages, onAction, onConversationCreated, phase],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  /** Tạo lại câu trả lời cuối: bỏ cặp (user, trợ lý) cuối rồi gửi lại câu user đó. */
  const regenerate = useCallback(
    (chips: Chip[]) => {
      const lastUser = [...messages].reverse().find((m) => m.role === "user");
      if (!lastUser) return;
      setMessages((list) => list.slice(0, list.lastIndexOf(lastUser)));
      void send(lastUser.content, { chips, imageData: lastUser.imageData });
    },
    [messages, send],
  );

  /** Thay danh sách sản phẩm của 1 tin nhắn (khi bấm chip → BFF /api/search trả thứ tự mới). */
  const replaceProducts = useCallback((messageId: string, part: Extract<MessagePart, { type: "products" }>) => {
    setMessages((list) => list.map((m) => (m.id === messageId ? { ...m, parts: m.parts.map((p) => (p.type === "products" ? part : p)) } : m)));
  }, []);

  return { messages, conversationId, phase, lastIntent, events, requestId, send, stop, regenerate, load, replaceProducts };
}

function guestProfileHint() {
  const p = guestStore.getProfile();
  return p.gender || p.size || p.height_cm ? { gender: p.gender ?? null, size: p.size ?? null, height_cm: p.height_cm ?? null, weight_kg: p.weight_kg ?? null } : null;
}
