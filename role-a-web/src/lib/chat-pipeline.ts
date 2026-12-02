/**
 * Pipeline BFF cho 1 câu chat (A4) — tách khỏi route handler để test được không cần Next.js.
 *
 *   validate → auth → quota → load_context → agent_stream (chuẩn hóa từng event, chuyển tiếp ngay)
 *   → collect (gom text/products/clarify) → persist (chỉ user) → done
 *
 * Bất biến:
 *   - Trình duyệt luôn nhận `meta` đầu tiên và đúng 1 event kết thúc (`done` hoặc `error`).
 *   - Lỗi lưu DB không làm hỏng câu trả lời đã stream — chỉ log.
 *   - Người dùng bấm "Dừng" (đóng kết nối) → hủy request sang agent ngay.
 */
import type { UiEvent } from "@/lib/contracts/events";
import type { Intent, ProductCard } from "@/lib/contracts/product";
import type { AgentClient, ChatRequest, ChatTurn, ViewerProfile } from "@/lib/agent/types";
import { deriveTitle } from "@/lib/history";
import type { MessagePart, Store, StoredMessage } from "@/lib/store/types";
import { encodeSse } from "@/lib/sse";
import type { Tracer } from "@/lib/trace";
import { newId } from "@/lib/utils";

export interface ChatInput {
  conversationId: string | null;
  message: string;
  chips: ChatRequest["chips"];
  filters?: ChatRequest["filters"];
  locale: "vi" | "en";
  previousIntent?: Intent | null;
  previousProducts?: ProductCard[];
  history: ChatTurn[];
  profile?: ViewerProfile | null;
}

export interface ChatContext {
  viewer: { kind: "user" | "guest"; id: string };
  agentUserId: string;
  store: Store;
}

const HISTORY_TURNS = 10;

function extractRecentProducts(messages: StoredMessage[]): ProductCard[] {
  for (let i = messages.length - 1; i >= 0; i--) {
    const m = messages[i];
    if (m.role !== "assistant") continue;
    const part = m.parts.find(
      (p): p is Extract<MessagePart, { type: "products" }> => p.type === "products" && p.items.length > 0,
    );
    if (part) return part.items.slice(0, 8);
  }
  return [];
}

/** Nạp ngữ cảnh: user lấy từ DB (lịch sử + ý định trước + sản phẩm vừa hiện + hồ sơ); khách lấy từ body do trình duyệt gửi. */
export async function loadContext(input: ChatInput, ctx: ChatContext) {
  if (ctx.viewer.kind === "guest") {
    return {
      conversationId: null as string | null,
      history: input.history.slice(-HISTORY_TURNS),
      previousIntent: input.previousIntent ?? null,
      previousProducts: (input.previousProducts ?? []).slice(0, 8),
      profile: input.profile ?? null,
      notFound: false,
    };
  }
  const uid = ctx.viewer.id;
  let conv = input.conversationId ? await ctx.store.getConversation(uid, input.conversationId) : null;
  if (input.conversationId && !conv) return { conversationId: null, history: [], previousIntent: null, previousProducts: [] as ProductCard[], profile: null, notFound: true };
  conv ??= await ctx.store.createConversation(uid, deriveTitle(input.message));
  const [messages, profile] = await Promise.all([ctx.store.listMessages(uid, conv.id), ctx.store.getProfile(uid)]);
  return {
    conversationId: conv.id,
    history: messages.slice(-HISTORY_TURNS).map((m) => ({ role: m.role, content: m.content })),
    previousIntent: conv.lastIntent,
    previousProducts: extractRecentProducts(messages),
    profile: { gender: profile.gender, size: profile.size, height_cm: profile.height_cm, weight_kg: profile.weight_kg, styles: profile.styles, default_budget: profile.default_budget, preferred_sources: profile.preferred_sources },
    notFound: false,
  };
}

/** Gom event thành nội dung tin nhắn trợ lý để lưu lịch sử (mở lại không phải tìm lại — Overview §10). */
export class Collector {
  text = "";
  parts: MessagePart[] = [];
  intent: Intent | null = null;
  ended: "done" | "error" | null = null;

  constructor(private readonly query: string, private readonly imageBased?: boolean) {}

  add(ev: UiEvent) {
    switch (ev.type) {
      case "text":
        this.text += ev.delta;
        break;
      case "intent":
        this.intent = ev.intent;
        break;
      case "products":
        this.parts.push({ type: "products", items: ev.items, priceCompare: ev.priceCompare, total: ev.total, relaxed: ev.relaxed, sourcesMissing: ev.sourcesMissing, query: this.query, intent: this.intent, imageBased: this.imageBased });
        break;
      case "clarify":
        this.parts.push({ type: "clarify", question: ev.question, quickReplies: ev.quickReplies });
        break;
      case "action":
        this.parts.push({ type: "action", action: ev.action, label: ev.label, payload: ev.payload });
        break;
      case "error":
        this.parts.push({ type: "error", code: ev.code, message: ev.message });
        this.ended = "error";
        break;
      case "done":
        this.ended = "done";
        break;
    }
  }

  messages(userText: string): StoredMessage[] {
    const now = Date.now();
    const parts: MessagePart[] = this.text ? [{ type: "text", text: this.text }, ...this.parts] : this.parts;
    return [
      { id: newId(), role: "user", content: userText, parts: [], createdAt: new Date(now).toISOString() },
      { id: newId(), role: "assistant", content: this.text, parts, createdAt: new Date(now + 1).toISOString() },
    ];
  }
}

/** Tạo ReadableStream SSE gửi cho trình duyệt. */
export function chatStream(opts: {
  agent: AgentClient;
  request: ChatRequest;
  ctx: ChatContext;
  userText: string;
  tracer: Tracer;
  clientSignal: AbortSignal;
}): ReadableStream<Uint8Array> {
  const { agent, request, ctx, userText, tracer, clientSignal } = opts;
  const enc = new TextEncoder();
  const upstream = new AbortController();
  const onClientAbort = () => upstream.abort(new DOMException("client closed", "AbortError"));
  clientSignal.addEventListener("abort", onClientAbort, { once: true });

  return new ReadableStream<Uint8Array>({
    async start(controller) {
      const send = (ev: UiEvent) => controller.enqueue(enc.encode(encodeSse(ev.type, ev)));
      const collector = new Collector(userText, request.imageData ? true : undefined);
      send({ type: "meta", requestId: request.requestId, conversationId: request.conversationId, agent: agent.name });
      let first = true;
      try {
        for await (const ev of agent.chat(request, upstream.signal)) {
          if (first) {
            tracer.mark("first_event", { type: ev.type });
            first = false;
          }
          collector.add(ev);
          send(ev);
          if (collector.ended) break;
        }
        if (!collector.ended && !upstream.signal.aborted) {
          const ev: UiEvent = { type: "error", code: "AGENT_STREAM_INCOMPLETE", message: "Agent kết thúc mà không gửi done", retryable: true };
          collector.add(ev);
          send(ev);
        }
      } catch (e) {
        if (!upstream.signal.aborted) {
          const ev: UiEvent = { type: "error", code: "BFF_STREAM_ERROR", message: e instanceof Error ? e.message : String(e), retryable: true };
          collector.add(ev);
          send(ev);
        }
      }
      tracer.mark("stream_end", { ended: collector.ended ?? "aborted", products: collector.parts.some((p) => p.type === "products") });

      if (ctx.viewer.kind === "user" && request.conversationId && collector.ended) {
        try {
          await tracer.step("persist", async () => {
            await ctx.store.appendMessages(ctx.viewer.id, request.conversationId!, collector.messages(userText));
            if (collector.intent) await ctx.store.updateConversation(ctx.viewer.id, request.conversationId!, { lastIntent: collector.intent });
          });
        } catch {
          // đã log trong tracer.step — câu trả lời vẫn tới người dùng
        }
      }
      clientSignal.removeEventListener("abort", onClientAbort);
      try {
        controller.close();
      } catch {
        // client đã đóng
      }
    },
    cancel() {
      upstream.abort(new DOMException("client closed", "AbortError"));
    },
  });
}
