import { describe, expect, it } from "vitest";
import type { UiEvent } from "@/lib/contracts/events";
import { MockAgentClient } from "@/lib/agent/mock/client";
import { parseIntent, parsePrice } from "@/lib/agent/mock/intent";
import { bayesRating, dedupeWithCompare, rank } from "@/lib/agent/mock/rank";
import type { ChatRequest } from "@/lib/agent/types";

const agent = new MockAgentClient(0);

async function collect(req: Partial<ChatRequest> & { text: string }): Promise<UiEvent[]> {
  const out: UiEvent[] = [];
  const full: ChatRequest = {
    conversationId: null, messages: [{ role: "user", content: req.text }], chips: [], locale: "vi", userId: "u", requestId: "r",
    ...req,
  };
  for await (const ev of agent.chat(full, new AbortController().signal)) out.push(ev);
  return out;
}

describe("hiểu ý định (mock)", () => {
  it("bóc danh mục, giới tính, giá, chip từ câu tiếng Việt", () => {
    const { intent, clarify } = parseIntent("áo khoác bomber nam màu rêu dưới 500k, đánh giá cao", null, { locale: "vi" });
    expect(intent).toMatchObject({ category: "outerwear", gender: "male", color: "olive", price_max: 500000 });
    expect(intent.chips).toContain("top_rated");
    expect(clarify).toBeNull();
  });

  it("parse query tiếng Anh well-reviewed và bỏ token giá/review khỏi keywords", () => {
    const { intent } = parseIntent("Men’s bomber jacket under 500k, well reviewed", null, { locale: "en" });
    expect(intent).toMatchObject({ category: "outerwear", gender: "male", price_max: 500000 });
    expect(intent.chips).toContain("top_rated");
    expect(intent.keywords).toEqual(["bomber", "jacket"]);
    expect(parseIntent("men's bomber under 500k, well-reviewed", null, { locale: "en" }).intent.chips).toContain("top_rated");
  });

  it("khoảng giá: 300k đến 600k, dưới 1 triệu", () => {
    expect(parsePrice("300k den 600k")).toEqual({ min: 300000, max: 600000 });
    expect(parsePrice("duoi 1 trieu")).toMatchObject({ max: 1_000_000 });
  });

  it("sản phẩm cụ thể được tìm ngay cả khi chưa chọn giới tính và ngân sách", () => {
    const { intent, clarify } = parseIntent("giày Nike", null, { locale: "vi" });
    expect(intent).toMatchObject({ category: "shoes", brand: "nike" });
    expect(clarify).toBeNull();
  });

  it("hồ sơ có giới tính → không hỏi lại", () => {
    expect(parseIntent("áo khoác bomber", null, { locale: "vi", profileGender: "male" }).clarify).toBeNull();
  });

  it("tinh chỉnh nhiều lượt: 'rẻ hơn chút' giảm trần giá, giữ danh mục cũ", () => {
    const first = parseIntent("áo khoác bomber nam dưới 500k", null, { locale: "vi" }).intent;
    const next = parseIntent("rẻ hơn chút", first, { locale: "vi" });
    expect(next.refined).toBe(true);
    expect(next.intent).toMatchObject({ category: "outerwear", gender: "male", price_max: 400000 });
  });
});

describe("xếp hạng (mock, theo Overview §3.3)", () => {
  it("cổng liên quan: tick 'Rẻ nhất' không đẩy món sai loại lên", () => {
    const { ranked } = rank({ category: "outerwear", gender: "male" }, ["cheapest"]);
    expect(ranked.length).toBeGreaterThan(0);
    expect(ranked.every((x) => x.p._category === "outerwear")).toBe(true);
  });

  it("Bayesian: 5★/2 đánh giá thua 4,8★/3.000 đánh giá", () => {
    expect(bayesRating(5, 2)).toBeLessThan(bayesRating(4.8, 3000));
  });

  it("bật 'Bán chạy' → món bán nhiều nhất lên đầu", () => {
    const base = rank({ category: "outerwear", gender: "male" }, []).ranked[0].p;
    const best = rank({ category: "outerwear", gender: "male" }, ["best_selling"]).ranked[0].p;
    expect(best.sold_count).toBeGreaterThanOrEqual(base.sold_count ?? 0);
    expect(best.title).toContain("bomber đen"); // 28.500 lượt bán
  });

  it("có từ khóa trong câu (vd 'nam') thì chip 'Bán chạy' vẫn quyết định thứ tự", async () => {
    const res = await agent.search({ query: "áo khoác bomber nam", chips: ["best_selling"], limit: 3, requestId: "r", userId: "u" });
    const sold = res.items.map((p) => p.sold_count ?? 0);
    expect(sold).toEqual([...sold].sort((a, b) => b - a));
    expect(res.items[0].title).toContain("bomber đen");
  });

  it("0 kết quả → nới màu rồi ghi lại relaxed", () => {
    const { ranked, relaxed } = rank({ category: "outerwear", gender: "male", color: "pink" }, []);
    expect(ranked.length).toBeGreaterThan(0);
    expect(relaxed).toEqual(["bỏ điều kiện màu"]);
  });

  it("giữ nguyên trần giá khi không có món phù hợp", () => {
    const { ranked, relaxed, intentUsed } = rank({ category: "outerwear", color: "pink", price_max: 1_000 }, []);
    expect(ranked).toEqual([]);
    expect(relaxed).toEqual([]);
    expect(intentUsed.price_max).toBe(1_000);
  });

  it("gom so sánh giá chỉ cho hàng có thương hiệu ở ≥ 2 sàn; 1 thẻ mỗi mẫu", () => {
    const { cards, compare } = dedupeWithCompare(rank({ category: "outerwear", gender: "male" }, []).ranked);
    expect(new Set(cards.map((c) => c.title)).size).toBe(cards.length);
    expect(compare.length).toBeGreaterThan(0);
    for (const g of compare) expect(new Set(g.offers.map((o) => o.source)).size).toBeGreaterThanOrEqual(2);
  });
});

describe("MockAgentClient.chat — đúng chuỗi event như B", () => {
  it("tìm đủ thông tin: status → intent → status → products → text… → done", async () => {
    const evs = await collect({ text: "áo khoác bomber nam dưới 500k" });
    const types = evs.map((e) => e.type);
    expect(types.slice(0, 4)).toEqual(["status", "intent", "status", "products"]);
    expect(types.at(-1)).toBe("done");
    expect(types).toContain("text");
    const products = evs.find((e) => e.type === "products");
    if (products?.type !== "products") throw new Error("no products");
    expect(products.items.length).toBeLessThanOrEqual(8);
    expect(products.items.every((p) => p.price <= 500000)).toBe(true);
  });

  it("thiếu thông tin: clarify rồi done, không có products", async () => {
    const types = (await collect({ text: "tìm cho mình một bộ đồ đi chơi" })).map((e) => e.type);
    expect(types).toEqual(["status", "intent", "clarify", "done"]);
  });

  it("#loi giả lập lỗi để test UI", async () => {
    expect((await collect({ text: "#loi" }))[0]).toMatchObject({ type: "error", code: "MOCK_ERROR" });
  });

  it("hủy giữa chừng (người dùng bấm Dừng) → generator dừng", async () => {
    const ac = new AbortController();
    const req: ChatRequest = { conversationId: null, messages: [{ role: "user", content: "#cham áo khoác nam" }], chips: [], locale: "vi", userId: "u", requestId: "r" };
    const it = new MockAgentClient(10).chat(req, ac.signal)[Symbol.asyncIterator]();
    await it.next(); // status
    ac.abort();
    await expect(it.next()).rejects.toBeDefined();
  });
});
