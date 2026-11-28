/**
 * Test HỢP ĐỒNG A ↔ B: chạy bộ chuẩn hóa của BFF trên đúng file mock mà B công bố (contracts/mock_responses.json).
 * B đổi tên field / thêm event mà A chưa hiểu → test này đỏ ngay trên CI của A.
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { normalizeAgentEvent } from "@/lib/contracts/events";
import { SOURCES } from "@/lib/contracts/product";

const mock = JSON.parse(readFileSync(new URL("../../contracts/mock_responses.json", import.meta.url), "utf8")) as {
  chat_stream_demo: { event: string; data: unknown }[];
};

describe("contracts/mock_responses.json của B", () => {
  it("mọi event của B đều được BFF hiểu (không event nào bị bỏ)", () => {
    for (const { event, data } of mock.chat_stream_demo) {
      expect(normalizeAgentEvent(event, data), event).not.toBeNull();
    }
  });

  it("chuỗi event đúng thứ tự kỳ vọng, kết thúc bằng done (token của B → text)", () => {
    const types = mock.chat_stream_demo.map((e) => normalizeAgentEvent(e.event, e.data)?.type);
    expect(types[0]).toBe("status");
    expect(types).toContain("products");
    expect(types).toContain("text");
    expect(types.at(-1)).toBe("done");
  });

  it("done đọc đúng estimated_cost_vnd; thẻ đọc why_recommended + price_comparison_summary", () => {
    const done = mock.chat_stream_demo.find((e) => e.event === "done")!;
    expect(normalizeAgentEvent("done", done.data)).toMatchObject({ type: "done", latencyMs: 620, costVnd: 145 });
    const products = normalizeAgentEvent("products", mock.chat_stream_demo.find((e) => e.event === "products")!.data);
    if (products?.type !== "products") throw new Error("no products");
    expect(products.items[0].why_recommended).toContain("4.9★");
    expect(products.items[0].price_comparison_summary).toContain("Từ 419.000đ");
  });

  it("nguồn trong mock của B thuộc danh sách SOURCES của A", () => {
    for (const e of mock.chat_stream_demo.filter((x) => x.event === "products")) {
      for (const item of (e.data as { items: { source: string }[] }).items) expect(SOURCES).toContain(item.source);
    }
  });
});
