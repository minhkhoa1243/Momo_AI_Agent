import { describe, expect, it } from "vitest";
import type { AgentClient, ChatRequest } from "@/lib/agent/types";
import { chatStream, loadContext, type ChatContext } from "@/lib/chat-pipeline";
import type { UiEvent } from "@/lib/contracts/events";
import { parseJson, readSse } from "@/lib/sse";
import { MemoryStore } from "@/lib/store/memory";
import { Tracer } from "@/lib/trace";

function fakeAgent(events: UiEvent[]): AgentClient {
  return {
    name: "fake",
    async *chat() {
      for (const e of events) yield e;
    },
    search: async () => ({ items: [], total: 0 }),
    recordEvent: async () => {},
    health: async () => ({ ok: true, latencyMs: 0 }),
  };
}

const req = (conversationId: string | null): ChatRequest => ({
  conversationId, messages: [{ role: "user", content: "áo" }], chips: [], locale: "vi", userId: "u1", requestId: "rid-123456",
});

async function run(agent: AgentClient, ctx: ChatContext, conversationId: string | null) {
  const stream = chatStream({ agent, ctx, request: req(conversationId), userText: "áo khoác", tracer: new Tracer("chat", "rid-123456", () => {}), clientSignal: new AbortController().signal });
  const out: UiEvent[] = [];
  for await (const m of readSse(stream)) out.push(parseJson(m.data) as UiEvent);
  return out;
}

const product = { id: "p1", source: "shopee", title: "Áo", price: 1, url: "u", currency: "VND", images: [] };

describe("chatStream (BFF)", () => {
  it("meta đầu tiên, đúng 1 event kết thúc, lưu lịch sử cho user", async () => {
    const store = new MemoryStore();
    const conv = await store.createConversation("u1", "test");
    const ctx: ChatContext = { viewer: { kind: "user", id: "u1" }, agentUserId: "u1", store };
    const evs = await run(
      fakeAgent([
        { type: "intent", intent: { category: "outerwear" } },
        { type: "products", items: [product], priceCompare: [], total: 1, relaxed: [], sourcesMissing: [] },
        { type: "action", action: "open_style_studio", label: "Mở trong Style Studio", payload: { auto_compose: true } },
        { type: "text", delta: "Xin " },
        { type: "text", delta: "chào" },
        { type: "done" },
        { type: "text", delta: "SAU DONE — không được gửi" },
      ]),
      ctx,
      conv.id,
    );
    expect(evs[0]).toMatchObject({ type: "meta", conversationId: conv.id, agent: "fake" });
    expect(evs.filter((e) => e.type === "done" || e.type === "error")).toHaveLength(1);
    expect(evs.some((e) => e.type === "text" && e.delta.includes("SAU DONE"))).toBe(false);

    const msgs = await store.listMessages("u1", conv.id);
    expect(msgs.map((m) => m.role)).toEqual(["user", "assistant"]);
    expect(msgs[1].content).toBe("Xin chào");
    expect(msgs[1].parts.map((p) => p.type)).toEqual(["text", "products", "action"]);
    expect((await store.getConversation("u1", conv.id))?.lastIntent).toEqual({ category: "outerwear" });
  });

  it("agent kết thúc mà không gửi done → BFF tự phát error", async () => {
    const ctx: ChatContext = { viewer: { kind: "guest", id: "g" }, agentUserId: "guest:g", store: new MemoryStore() };
    const evs = await run(fakeAgent([{ type: "text", delta: "dở dang" }]), ctx, null);
    expect(evs.at(-1)).toMatchObject({ type: "error", code: "AGENT_STREAM_INCOMPLETE" });
  });

  it("agent ném lỗi giữa chừng → error, không vỡ stream", async () => {
    const boom: AgentClient = {
      ...fakeAgent([]),
      async *chat() {
        yield { type: "status", step: "parsing_intent" } as UiEvent;
        throw new Error("kết nối đứt");
      },
    };
    const ctx: ChatContext = { viewer: { kind: "guest", id: "g" }, agentUserId: "guest:g", store: new MemoryStore() };
    const evs = await run(boom, ctx, null);
    expect(evs.at(-1)).toMatchObject({ type: "error", code: "BFF_STREAM_ERROR", message: "kết nối đứt" });
  });
});

describe("loadContext", () => {
  it("khách: dùng lịch sử/ý định trình duyệt gửi lên (tối đa 10 lượt)", async () => {
    const ctx: ChatContext = { viewer: { kind: "guest", id: "g" }, agentUserId: "guest:g", store: new MemoryStore() };
    const history = Array.from({ length: 15 }, (_, i) => ({ role: "user" as const, content: `m${i}` }));
    const out = await loadContext({ conversationId: null, message: "x", chips: [], locale: "vi", history, previousIntent: { category: "shoes" } }, ctx);
    expect(out.history).toHaveLength(10);
    expect(out.previousIntent).toEqual({ category: "shoes" });
  });

  it("user: tạo hội thoại mới nếu chưa có; id lạ/của người khác → notFound", async () => {
    const store = new MemoryStore();
    const ctx: ChatContext = { viewer: { kind: "user", id: "u1" }, agentUserId: "u1", store };
    const created = await loadContext({ conversationId: null, message: "áo khoác bomber nam", chips: [], locale: "vi", history: [] }, ctx);
    expect(created.conversationId).toBeTruthy();
    expect((await store.getConversation("u1", created.conversationId!))?.title).toBe("áo khoác bomber nam");

    const other = await store.createConversation("u2", "của người khác");
    const denied = await loadContext({ conversationId: other.id, message: "x", chips: [], locale: "vi", history: [] }, ctx);
    expect(denied.notFound).toBe(true);
  });

  it("nạp previousProducts từ tin nhắn trợ lý gần nhất để lượt sau phối đồ quanh món đó", async () => {
    const store = new MemoryStore();
    const conv = await store.createConversation("u1", "quần jean đen");
    await store.appendMessages("u1", conv.id, [
      { id: "m1", role: "user", content: "quần jean đen", parts: [], createdAt: "2026-12-02T00:00:00Z" },
      {
        id: "m2",
        role: "assistant",
        content: "Gợi ý quần jean đen",
        parts: [{ type: "products", items: [product], priceCompare: [], total: 1, relaxed: [], sourcesMissing: [], query: "quần jean đen", intent: null }],
        createdAt: "2026-12-02T00:00:01Z",
      },
    ]);
    const ctx: ChatContext = { viewer: { kind: "user", id: "u1" }, agentUserId: "u1", store };
    const loaded = await loadContext({ conversationId: conv.id, message: "phối đồ với món này", chips: [], locale: "vi", history: [] }, ctx);
    expect(loaded.previousProducts).toHaveLength(1);
    expect(loaded.previousProducts[0].id).toBe(product.id);
  });
});
