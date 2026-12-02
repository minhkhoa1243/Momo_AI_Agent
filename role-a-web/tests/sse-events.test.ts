import { describe, expect, it } from "vitest";
import { normalizeAgentEvent } from "@/lib/contracts/events";
import { encodeSse, readSse, SseParser } from "@/lib/sse";

describe("SseParser", () => {
  it("ghép event bị cắt giữa chừng qua nhiều chunk mạng", () => {
    const p = new SseParser();
    expect(p.push("event: tok")).toEqual([]);
    expect(p.push('en\ndata: {"delta":"Xin')).toEqual([]);
    expect(p.push(' chào"}\n\n')).toEqual([{ event: "token", data: '{"delta":"Xin chào"}', id: undefined }]);
  });

  it("chấp nhận \\r\\n và \\r tách nhau ở ranh giới chunk", () => {
    const p = new SseParser();
    const out = [...p.push("event: a\r"), ...p.push("\ndata: 1\r\n\r\n")];
    expect(out).toEqual([{ event: "a", data: "1", id: undefined }]);
  });

  it("nối nhiều dòng data, bỏ comment/ping, event mặc định là message", () => {
    const p = new SseParser();
    const out = p.push(": ping\n\ndata: a\ndata: b\n\n");
    expect(out).toEqual([{ event: "message", data: "a\nb", id: undefined }]);
  });

  it("phát nốt event cuối khi stream kết thúc mà thiếu dòng trống", () => {
    const p = new SseParser();
    p.push("event: done\ndata: {}");
    expect(p.end()).toEqual([{ event: "done", data: "{}", id: undefined }]);
  });

  it("readSse đọc được UTF-8 bị cắt giữa byte", async () => {
    const bytes = new TextEncoder().encode(encodeSse("text", { delta: "Đầm đỏ" }));
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        for (const b of bytes) c.enqueue(new Uint8Array([b])); // từng byte một
        c.close();
      },
    });
    const got = [];
    for await (const m of readSse(stream)) got.push(m);
    expect(got).toHaveLength(1);
    expect(JSON.parse(got[0].data)).toEqual({ delta: "Đầm đỏ" });
  });
});

describe("normalizeAgentEvent — chuẩn hóa event của B", () => {
  it("status nhận step | stage | status", () => {
    expect(normalizeAgentEvent("status", { stage: "parsing_intent" })).toEqual({ type: "status", step: "parsing_intent", message: undefined });
  });

  it("token của B → text; chấp nhận delta | text | token", () => {
    expect(normalizeAgentEvent("token", { text: "abc" })).toEqual({ type: "text", delta: "abc" });
    expect(normalizeAgentEvent("token", { token: "x" })).toEqual({ type: "text", delta: "x" });
    expect(normalizeAgentEvent("token", {})).toBeNull();
  });

  it("clarify lấy quick_replies", () => {
    expect(normalizeAgentEvent("clarify", { question: "Nam hay nữ?", quick_replies: ["Nam", "Nữ", 3] })).toEqual({
      type: "clarify", question: "Nam hay nữ?", quickReplies: ["Nam", "Nữ"],
    });
  });

  it("products: giữ field lạ, có mặc định, bỏ nhóm so sánh hỏng", () => {
    const ev = normalizeAgentEvent("products", {
      items: [{ id: "1", source: "shopee", title: "Áo", price: 100000, url: "https://x", extra_field: 1 }],
      price_compare: [{ group_id: "g", offers: [] }],
      relaxed_constraints: ["bỏ điều kiện màu"],
    });
    expect(ev?.type).toBe("products");
    if (ev?.type !== "products") return;
    expect(ev.items[0]).toMatchObject({ currency: "VND", images: [], extra_field: 1 });
    expect(ev.priceCompare).toEqual([]); // offers rỗng → không hợp lệ → bỏ
    expect(ev.total).toBe(1);
    expect(ev.relaxed).toEqual(["bỏ điều kiện màu"]);
  });

  it("products thiếu field bắt buộc → null (không làm vỡ UI)", () => {
    expect(normalizeAgentEvent("products", { items: [{ id: "1" }] })).toBeNull();
  });

  it("action event chuẩn hóa action, label và payload", () => {
    expect(
      normalizeAgentEvent("action", {
        action: "open_style_studio",
        label: "Mở trong Style Studio",
        payload: { auto_compose: true, product: { id: "shopee:1" } },
      }),
    ).toEqual({
      type: "action",
      action: "open_style_studio",
      label: "Mở trong Style Studio",
      payload: { auto_compose: true, product: { id: "shopee:1" } },
    });
    expect(normalizeAgentEvent("action", {})).toBeNull();
  });

  it("done/error/event lạ", () => {
    expect(normalizeAgentEvent("done", { latency_ms: 812, cost_vnd: 320, trace_id: "t" })).toEqual({ type: "done", latencyMs: 812, costVnd: 320, traceId: "t" });
    expect(normalizeAgentEvent("error", { code: "X", retryable: false })).toMatchObject({ code: "X", retryable: false });
    expect(normalizeAgentEvent("something_new", {})).toBeNull();
  });
});
