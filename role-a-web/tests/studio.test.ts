import { describe, expect, it } from "vitest";
import type { Combo } from "@/lib/contracts/outfit";
import { MemoryStore } from "@/lib/store/memory";
import { MAX_SAVED_OUTFITS, type NewSavedOutfit } from "@/lib/store/types";
import { boardRows, piecesFromCombo, type BoardPiece } from "@/lib/studio-board";
import { parseStudioPrompt } from "@/lib/studio-prompt";

describe("hộp chat Studio — hiểu ngân sách + dịp mặc", () => {
  it.each([
    ["đi làm, dưới 1 triệu", { budget: 1_000_000, occasion: "work" }],
    ["hẹn hò 800k", { budget: 800_000, occasion: "date" }],
    ["đi chơi cuối tuần tối đa 1.5tr", { budget: 1_500_000, occasion: "casual" }],
    ["dự tiệc cưới", { budget: undefined, occasion: "party" }],
    ["đi đám cưới cuối tuần", { budget: undefined, occasion: "party" }],
    ["tập gym dưới 500 nghìn", { budget: 500_000, occasion: "sport" }],
  ])("%s", (text, want) => {
    const p = parseStudioPrompt(text);
    expect(p.understood).toBe(true);
    expect(p.budget).toBe(want.budget);
    expect(p.occasion).toBe(want.occasion);
  });

  it("bỏ ngân sách / shuffle hiểu được; câu vô nghĩa thì không", () => {
    expect(parseStudioPrompt("bỏ ngân sách")).toMatchObject({ clearBudget: true, understood: true });
    expect(parseStudioPrompt("shuffle bộ khác").understood).toBe(true);
    expect(parseStudioPrompt("shuffle bộ khác").budget).toBeUndefined();
    expect(parseStudioPrompt("xin chào").understood).toBe(false);
  });

  it("chỉ có giá sàn ('trên 500k') hoặc số quá nhỏ thì không đặt ngân sách", () => {
    expect(parseStudioPrompt("trên 500k").budget).toBeUndefined();
    expect(parseStudioPrompt("dưới 10k").budget).toBeUndefined();
  });
});

describe("bảng phối đồ", () => {
  const piece = (slot: BoardPiece["slot"], key = slot): BoardPiece => ({ key, slot, image: null });

  it("xếp dọc: phụ kiện → áo khoác + áo → túi + quần → giày; bỏ hàng trống", () => {
    const rows = boardRows([piece("shoes"), piece("bottoms"), piece("tops"), piece("accessories"), piece("bags"), piece("outerwear")]);
    expect(rows.map((r) => r.pieces.map((p) => p.slot))).toEqual([["accessories"], ["outerwear", "tops"], ["bags", "bottoms"], ["shoes"]]);
  });

  it("món từ combo mang đủ link mua (ưu tiên affiliate), giá, nguồn, trạng thái giữ", () => {
    const combo: Combo = {
      id: "c1", total_price: 450000, within_budget: true, reason: "", score: { color: 1, formality: 1, occasion: 1, total: 1 },
      items: [
        { slot: "tops", locked: true, source_item: { id: "tops_0", category: "tops", color: "white", image_url: "https://x/crop.png" } },
        { slot: "bottoms", locked: false, product: { id: "p", source: "tiki", title: "Quần jean", category: "bottoms", price: 450000, url: "https://tiki.vn/p", affiliate_url: "https://aff/p", images: ["https://x/p.png"] } },
      ],
    };
    const [kept, bought] = piecesFromCombo(combo);
    expect(kept).toMatchObject({ key: "tops_0", locked: true, url: null, image: "https://x/crop.png", color: "white" });
    expect(bought).toMatchObject({ key: "bottoms_1", url: "https://aff/p", price: 450000, source: "tiki", image: "https://x/p.png" });
  });
});

describe("outfit đã lưu (MemoryStore — cùng hành vi RLS của Supabase)", () => {
  const outfit: NewSavedOutfit = {
    comboId: "c1", items: [], totalPrice: 100, reason: "r", occasion: "work", sourceImageUrl: null, flatlayUrl: null, renderUrl: null,
  };

  it("mới nhất trước; mỗi người chỉ thấy và xóa được của mình", async () => {
    const s = new MemoryStore();
    const a = await s.saveOutfit("u1", outfit);
    const b = await s.saveOutfit("u1", { ...outfit, comboId: "c2" });
    expect((await s.listOutfits("u1")).map((o) => o.id)).toEqual([b.id, a.id]);
    expect(await s.listOutfits("u2")).toEqual([]);
    expect(await s.deleteOutfit("u2", a.id)).toBe(false);
    expect(await s.deleteOutfit("u1", a.id)).toBe(true);
    expect((await s.listOutfits("u1")).map((o) => o.id)).toEqual([b.id]);
  });

  it(`giữ tối đa ${MAX_SAVED_OUTFITS} outfit`, async () => {
    const s = new MemoryStore();
    for (let i = 0; i < MAX_SAVED_OUTFITS + 3; i++) await s.saveOutfit("u1", { ...outfit, comboId: `c${i}` });
    expect(await s.listOutfits("u1")).toHaveLength(MAX_SAVED_OUTFITS);
  });
});

describe("redirect sau đăng nhập (chạy sau proxy của Render)", async () => {
  const { publicOrigin, safeNextPath } = await import("@/lib/http");
  const reqAt = (headers: Record<string, string>) => new Request("https://0.0.0.0:10000/auth/callback?code=x", { headers });

  it("dùng host công khai do proxy gửi, không dùng địa chỉ nội bộ của container", () => {
    expect(publicOrigin(reqAt({ "x-forwarded-host": "momo-web.onrender.com", "x-forwarded-proto": "https" }), {})).toBe("https://momo-web.onrender.com");
    expect(publicOrigin(reqAt({ host: "momo-web.onrender.com", "x-forwarded-proto": "https" }), {})).toBe("https://momo-web.onrender.com");
    expect(publicOrigin(reqAt({ "x-forwarded-host": "a.com" }), { PUBLIC_SITE_URL: "https://momo.vn/" })).toBe("https://momo.vn");
    expect(publicOrigin(reqAt({ "x-forwarded-host": "evil.com/x" }), {})).toBe("https://0.0.0.0:10000");
  });

  it("next chỉ nhận đường dẫn nội bộ", () => {
    expect(safeNextPath("/studio")).toBe("/studio");
    for (const bad of ["//evil.com", "/\\evil.com", "https://evil.com", "evil", null, "/a\nb"]) expect(safeNextPath(bad)).toBe("/");
  });
});
