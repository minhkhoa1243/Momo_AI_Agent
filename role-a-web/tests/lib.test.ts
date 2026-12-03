import { describe, expect, it } from "vitest";
import { describeConfig, readConfig } from "@/lib/config";
import { resolveOutfitEndpoint } from "@/lib/contracts/outfit";
import { toggleChip } from "@/lib/contracts/product";
import { deriveTitle, groupHistory, historyContent } from "@/lib/history";
import { MemoryQuota, checkQuota, type QuotaStore } from "@/lib/quota";
import { PRESETS, contrastRatio, parseChatPalette, readableTextOn, textForGradient, themeVars } from "@/lib/theme";
import en from "@/messages/en.json";
import vi from "@/messages/vi.json";

describe("chip tiêu chí", () => {
  it("Rẻ nhất và Cao cấp loại trừ nhau; các chip khác bật cùng lúc", () => {
    expect(toggleChip(["cheapest", "top_rated"], "premium")).toEqual(["top_rated", "premium"]);
    expect(toggleChip(["top_rated"], "best_selling")).toEqual(["top_rated", "best_selling"]);
    expect(toggleChip(["top_rated"], "top_rated")).toEqual([]);
  });
});

describe("quota (A3)", () => {
  it("mặc định không giới hạn lượt dùng", async () => {
    const store = new MemoryQuota();
    const guest = { kind: "guest" as const, id: "g-unlimited" };
    for (let i = 0; i < 15; i++) expect((await checkQuota(guest, "1.1.1.1", "search", store)).ok).toBe(true);
    expect((await checkQuota(guest, "1.1.1.1", "outfit", store)).ok).toBe(true);
  });

  it("khi bật enforce: khách 10 lượt tìm/ngày, lượt 11 bị chặn; user không bị giới hạn khách", async () => {
    const store = new MemoryQuota();
    const guest = { kind: "guest" as const, id: "g1" };
    for (let i = 0; i < 10; i++) expect((await checkQuota(guest, "1.1.1.1", "search", store, { enforce: true })).ok).toBe(true);
    const blocked = await checkQuota(guest, "1.1.1.1", "search", store, { enforce: true });
    expect(blocked).toMatchObject({ ok: false, scope: "guest" });
    expect((await checkQuota({ kind: "user", id: "u" }, "1.1.1.1", "search", store, { enforce: true })).ok).toBe(true);
  });

  it("khi bật enforce: khách 1 lượt render outfit/ngày; xóa cookie vẫn bị chặn theo IP sau 3 lần", async () => {
    const store = new MemoryQuota();
    for (let i = 0; i < 3; i++) expect((await checkQuota({ kind: "guest", id: `g${i}` }, "9.9.9.9", "outfit", store, { enforce: true })).ok).toBe(true);
    expect((await checkQuota({ kind: "guest", id: "g-new" }, "9.9.9.9", "outfit", store, { enforce: true })).ok).toBe(false);
  });

  it("Redis lỗi → cho qua (fail-open) để không sập demo", async () => {
    const broken: QuotaStore = { name: "broken", consume: async () => Promise.reject(new Error("redis down")) };
    expect((await checkQuota({ kind: "guest", id: "g" }, "ip", "search", broken, { enforce: true })).ok).toBe(true);
  });

  it("cửa sổ thời gian hết → đếm lại", async () => {
    const q = new MemoryQuota();
    await q.consume("k", 1, 60, 0);
    expect((await q.consume("k", 1, 60, 1000)).ok).toBe(false);
    expect((await q.consume("k", 1, 60, 61_000)).ok).toBe(true);
  });
});

describe("theme Messenger (A13)", () => {
  it("tỉ lệ tương phản WCAG chuẩn", () => {
    expect(contrastRatio("#ffffff", "#000000")).toBeCloseTo(21, 0);
    expect(readableTextOn("#facc15")).toBe("#111111");
    expect(readableTextOn("#1e2855")).toBe("#ffffff");
  });

  it("restores scoped chat tokens from a persisted palette, including a custom color", () => {
    const palette = parseChatPalette('{"preset":"custom","bubble":"facc15"}');
    const tokens = themeVars(palette);
    expect(tokens["--chat-bg"]).toContain("#facc15");
    expect(Object.keys(tokens)).toHaveLength(7);
    expect(contrastRatio(tokens["--chat-user-pill-bg"], tokens["--chat-user-pill-text"])).toBeGreaterThanOrEqual(4.5);
    expect(themeVars(parseChatPalette('{"preset":"invalid"}'))).toEqual({});
  });

  it("mọi preset: chữ trên bong bóng đạt ≥ 4.5:1 ở CẢ 2 đầu gradient", () => {
    for (const p of PRESETS) {
      const fg = textForGradient(p.from, p.to);
      const worst = Math.min(contrastRatio(p.from, fg), contrastRatio(p.to, fg));
      expect(worst, p.id).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe("lịch sử (A6)", () => {
  it("nhóm ghim / hôm nay / 7 ngày / cũ hơn và lọc theo từ khóa", () => {
    const now = new Date("2026-11-28T10:00:00+07:00");
    const items = [
      { id: "a", title: "Áo bomber", pinned: false, updatedAt: "2026-11-28T08:00:00+07:00" },
      { id: "b", title: "Giày", pinned: false, updatedAt: "2026-11-25T08:00:00+07:00" },
      { id: "c", title: "Đầm", pinned: false, updatedAt: "2026-10-01T08:00:00+07:00" },
      { id: "d", title: "Túi", pinned: true, updatedAt: "2026-01-01T08:00:00+07:00" },
    ];
    const g = groupHistory(items, now);
    expect([g.pinned, g.today, g.week, g.older].map((l) => l.map((x) => x.id))).toEqual([["d"], ["a"], ["b"], ["c"]]);
    expect(groupHistory(items, now, "giày").week.map((x) => x.id)).toEqual(["b"]);
  });

  it("đặt tên hội thoại: cắt theo từ, có dấu …", () => {
    expect(deriveTitle("áo khoác bomber nam")).toBe("áo khoác bomber nam");
    const long = deriveTitle("tìm giúp mình một chiếc áo khoác bomber nam màu xanh rêu dưới năm trăm nghìn");
    expect(long.length).toBeLessThanOrEqual(49);
    expect(long.endsWith("…")).toBe(true);
  });
});

describe("BFF outfit — chỉ cho phép endpoint cố định", () => {
  it("map đúng endpoint của C", () => {
    expect(resolveOutfitEndpoint(["decompose"], "POST")?.path).toBe("/v1/outfit/decompose");
    expect(resolveOutfitEndpoint(["product-cutout"], "POST")?.path).toBe("/v1/outfit/product-cutout");
    expect(resolveOutfitEndpoint(["render", "a1b2c3d4e5f6a7b8"], "GET")?.path).toBe("/v1/outfit/render/a1b2c3d4e5f6a7b8");
  });
  it("chặn đường dẫn lạ / sai method / render_id bẩn", () => {
    expect(resolveOutfitEndpoint(["..", "admin"], "GET")).toBeNull();
    expect(resolveOutfitEndpoint(["decompose"], "GET")).toBeNull();
    expect(resolveOutfitEndpoint(["render", "../../health"], "GET")).toBeNull();
    expect(resolveOutfitEndpoint(["render", "x", "y"], "GET")).toBeNull();
  });
});

describe("cấu hình", () => {
  it("không điền gì → chạy local hoàn toàn", () => {
    const c = readConfig({});
    expect(c).toMatchObject({ agentMode: "mock", outfitMode: "mock", supabase: null, upstash: null, guestDailySearches: 10, guestDailyOutfits: 1 });
  });
  it("describeConfig không lộ bí mật", () => {
    const c = readConfig({ AGENT_MODE: "http", AGENT_URL: "https://agent.example", AGENT_API_KEY: "sk-secret-123", SUPABASE_SERVICE_ROLE_KEY: "service-secret" });
    const text = JSON.stringify(describeConfig(c));
    expect(text).not.toContain("sk-secret-123");
    expect(text).not.toContain("service-secret");
    expect(text).toContain("https://agent.example");
  });
  it("mặc định tắt giới hạn lượt dùng (chỉ bật lại khi QUOTA_DISABLED='false')", () => {
    const def = readConfig({});
    expect(def.quotaDisabled).toBe(true);
    expect(describeConfig(def).guest_limits).toContain("KHÔNG GIỚI HẠN");
    expect(readConfig({ QUOTA_DISABLED: "false" }).quotaDisabled).toBe(false);
  });
});

describe("i18n (A10)", () => {
  const keys = (o: unknown, prefix = ""): string[] =>
    typeof o === "object" && o !== null && !Array.isArray(o)
      ? Object.entries(o).flatMap(([k, v]) => keys(v, prefix ? `${prefix}.${k}` : k))
      : [prefix];
  it("vi.json và en.json có cùng bộ khóa", () => {
    expect(keys(en).sort()).toEqual(keys(vi).sort());
  });
});

describe("historyContent", () => {
  it("gắn danh sách sản phẩm đã hiện vào tin trợ lý để agent hiểu 'cái 1 và cái 3'", () => {
    const content = historyContent({
      role: "assistant",
      content: "Mình đã tìm được 2 lựa chọn.",
      parts: [{ type: "products", items: [{ title: "Tai nghe A", price: 69000 }, { title: "Tai nghe B", price: null }] }],
    });
    expect(content).toContain("Mình đã tìm được 2 lựa chọn.");
    expect(content).toContain("[Sản phẩm đã hiện: #1 Tai nghe A — 69.000đ; #2 Tai nghe B]");
  });

  it("giữ nguyên tin người dùng và tin không có sản phẩm", () => {
    expect(historyContent({ role: "user", content: "cái 1 và cái 3", parts: [] })).toBe("cái 1 và cái 3");
    expect(historyContent({ role: "assistant", content: "Chào bạn", parts: [{ type: "text" }] })).toBe("Chào bạn");
  });
});
