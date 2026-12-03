import { afterEach, describe, expect, it, vi } from "vitest";
import { HttpAgentClient } from "@/lib/agent/http";
import type { ChatRequest } from "@/lib/agent/types";
import type { UiEvent } from "@/lib/contracts/events";
import { IntentSchema } from "@/lib/contracts/product";

const req = {
  conversationId: null,
  userId: "u1",
  requestId: "r1",
  messages: [{ role: "user", content: "áo thun" }],
  chips: [],
  locale: "vi",
} as unknown as ChatRequest;

function sse(): Response {
  return new Response('event: done\ndata: {"type":"done"}\n\n', { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

async function collect(client: HttpAgentClient): Promise<UiEvent[]> {
  const out: UiEvent[] = [];
  for await (const ev of client.chat(req, new AbortController().signal)) out.push(ev);
  return out;
}

describe("HttpAgentClient.chat — Render cold start", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("thử lại khi Render trả 502 lúc agent đang khởi động, rồi stream bình thường", async () => {
    vi.useFakeTimers();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response("bad gateway", { status: 502 }))
      .mockResolvedValueOnce(new Response("unavailable", { status: 503 }))
      .mockResolvedValueOnce(sse());
    vi.stubGlobal("fetch", fetchMock);

    const done = collect(new HttpAgentClient("http://agent", "k", 60_000));
    await vi.runAllTimersAsync();
    const events = await done;

    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(events.filter((e) => e.type === "status" && e.step === "waking_agent")).toHaveLength(1);
    expect(events.some((e) => e.type === "error")).toBe(false);
    expect(events.at(-1)?.type).toBe("done");
  });

  it("không thử lại lỗi 4xx", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("nope", { status: 401 }));
    vi.stubGlobal("fetch", fetchMock);

    const events = await collect(new HttpAgentClient("http://agent", "k", 60_000));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(events).toEqual([expect.objectContaining({ type: "error", code: "AGENT_HTTP_401", retryable: false })]);
  });

  it("hết thời gian chờ mà agent vẫn 502 → báo lỗi AGENT_HTTP_502", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response("bad gateway", { status: 502 }));
    vi.stubGlobal("fetch", fetchMock);

    const events = await collect(new HttpAgentClient("http://agent", "k", 1_500));

    expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(events.at(-1)).toEqual(expect.objectContaining({ type: "error", code: "AGENT_HTTP_502", retryable: true }));
  });
});

describe("HttpAgentClient.search", () => {
  afterEach(() => vi.unstubAllGlobals());

  const search = {
    query: "Nam",
    chips: [],
    userId: "u1",
    requestId: "r1",
    intent: IntentSchema.parse({
      category: "bottoms",
      gender: "male",
      is_refinement: true,
      keywords_vi: ["quần đùi"],
      brand: "Coolmate",
      price_max: 400_000,
      include_sources: ["tiki", "shopee"],
    }),
  } as const;

  it("giữ loại sản phẩm, thương hiệu, giá và nguồn khi mở kết quả từ một lượt lọc", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({ items: [], total: 0 }));
    vi.stubGlobal("fetch", fetchMock);
    const client = new HttpAgentClient("http://agent", "k", 2_000);

    await client.search(
      { ...search, chips: [], filters: { price_max: 600_000, sources: ["tiki", "lazada"] } },
      new AbortController().signal,
    );

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toMatchObject({
      query: "quần đùi Coolmate",
      category: "bottoms",
      gender: "male",
      price_max: 400_000,
      sources: ["tiki"],
    });
  });

  it("trả danh sách rỗng khi hai bộ lọc giá không giao nhau", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const client = new HttpAgentClient("http://agent", "k", 2_000);

    const result = await client.search(
      { ...search, chips: [], filters: { price_min: 450_000 } },
      new AbortController().signal,
    );

    expect(result).toEqual({ items: [], total: 0 });
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
