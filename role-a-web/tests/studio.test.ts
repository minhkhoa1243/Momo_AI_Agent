import { describe, expect, it } from "vitest";
import { MemoryStore } from "@/lib/store/memory";
import { MAX_SAVED_OUTFITS, type NewSavedOutfit } from "@/lib/store/types";
import { applySlotCutouts, buildDemoSlots, chatSeedSlot, comboItemToSlot, inferSubkind, isCurrentCutoutUrl, isStudioGarment, outfitTotal, productToUi, rankPoolForOutfit, scopedStudioSuggestions, rotatePoolItem, slotToComboItem, studioSuggestions, toSlot, upsertSlot } from "@/lib/style-studio/layers";
import { resolveOutfitEndpoint, type Combo } from "@/lib/contracts/outfit";
import { checkProxyUrl, isPublicIp } from "@/lib/style-studio/net-guard";
import { toSavedItem } from "@/lib/contracts/cart";
import { parseStudioPrompt } from "@/lib/studio-prompt";

describe("hộp chat Studio — hiểu ngân sách + dịp mặc", () => {
  it.each([
    ["đi làm, dưới 1 triệu", { budget: 1_000_000, occasion: "work" }],
    ["hẹn hò 800k", { budget: 800_000, occasion: "date" }],
    ["đi chơi cuối tuần tối đa 1.5tr", { budget: 1_500_000, occasion: "casual" }],
    ["dự tiệc cưới", { budget: undefined, occasion: "party" }],
    ["đi đám cưới cuối tuần", { budget: undefined, occasion: "party" }],
    ["tập gym dưới 500 nghìn", { budget: 500_000, occasion: "sport" }],
    ["Sport under 1 million", { budget: 1_000_000, occasion: "sport" }],
    ["under 1m", { budget: 1_000_000, occasion: undefined }],
    ["budget 800k", { budget: 800_000, occasion: undefined }],
    ["tối đa 400.000 đ", { budget: 400_000, occasion: undefined }],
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

  it("accepts a small budget for an explicit warning but ignores a minimum-only request", () => {
    expect(parseStudioPrompt("trên 500k").budget).toBeUndefined();
    expect(parseStudioPrompt("dưới 10k").budget).toBe(10_000);
  });
});

describe("Style Studio — ghép dữ liệu thật vào UI của apps/web", () => {
  it("keeps the same state for failed and identical cached cutouts", () => {
    const slots = buildDemoSlots(0);
    expect(applySlotCutouts(slots, () => ({ image_url: null }))).toBe(slots);
    expect(applySlotCutouts(slots, (slot) => ({ image_url: slot.item.image }))).toBe(slots);
  });

  it("applies an actual cutout once and keeps the original image as the source", () => {
    const slots = buildDemoSlots(0);
    const [top] = slots;
    const cutout = { image_url: "https://shop.example/product-cutouts/v4-top.png", render_as_pair: false };
    const resultFor = (slot: typeof top) => slot.slotId === top.slotId ? cutout : undefined;
    const updated = applySlotCutouts(slots, resultFor);
    expect(updated).not.toBe(slots);
    expect(updated[0].item).toMatchObject({
      id: top.item.id,
      image: cutout.image_url,
      originalImage: top.item.image,
      renderAsPair: false,
    });
    expect(updated[1]).toBe(slots[1]);
    expect(applySlotCutouts(updated, resultFor)).toBe(updated);
    expect(applySlotCutouts(updated, () => ({ image_url: null }))).toBe(updated);
  });

  it("binds the generated theme and exact canvas total, including locked prices", () => {
    const combo: Combo = {
      id: "sport", total_price: 730000, outfit_total: 1_010_000, within_budget: false, reason: "Sport",
      score: { color: 1, formality: 1, occasion: 1, total: 1 },
      items: [
        { slot: "tops", locked: true, product: { id: "top", source: "tiki", title: "Áo thun thể thao nam", category: "tops", price: 280000, images: ["https://shop.example/top.jpg"] } },
        { slot: "bottoms", locked: false, product: { id: "bottom", source: "tiki", title: "Quần short thể thao nam", category: "bottoms", price: 290000, images: ["https://shop.example/bottom.jpg"] } },
        { slot: "shoes", locked: false, product: { id: "shoes", source: "tiki", title: "Giày chạy bộ nam", category: "shoes", price: 440000, images: ["https://shop.example/shoes.jpg"] } },
      ],
    };
    const [option] = scopedStudioSuggestions([combo], "sport");
    expect(option.stylingTheme).toBe("sport");
    expect(option.slots.every((slot) => slot.preserveProductOnCutoutFailure)).toBe(true);
    expect(outfitTotal(option.slots)).toBe(1_010_000);
    expect(scopedStudioSuggestions([{ ...combo, items: combo.items.slice(0, 2) }], "sport")).toEqual([]);
    expect(scopedStudioSuggestions([{ ...combo, outfit_total: 1 }], "sport")).toEqual([]);
  });

  it("places a unisex streetwear outfit (hoodie returned as a top) and carries the style label", () => {
    const combo: Combo = {
      id: "street", total_price: 1_388_000, outfit_total: 1_388_000, within_budget: true, reason: "Street",
      score: { color: 1, formality: 1, occasion: 1, total: 1 },
      items: [
        { slot: "tops", locked: false, product: { id: "h", source: "shopee", title: "Áo hoodie nỉ bông unisex nam nữ", category: "tops", price: 239000, images: ["https://shop.example/h.jpg"] } },
        { slot: "bottoms", locked: false, product: { id: "b", source: "shopee", title: "Quần túi hộp kaki form rộng", category: "bottoms", price: 259000, images: ["https://shop.example/b.jpg"] } },
        { slot: "shoes", locked: false, product: { id: "s", source: "shopee", title: "Giày Nike Dunk Low Panda", category: "shoes", price: 890000, images: ["https://shop.example/s.jpg"] } },
      ],
    };
    const [option] = scopedStudioSuggestions([combo], "streetwear", "Y2K");
    expect(option.stylingLabel).toBe("Y2K");
    expect(option.slots.map((slot) => slot.slotId).sort()).toEqual(["bottom", "shoes", "top"]);
    expect(scopedStudioSuggestions([combo], "streetwear")[0].stylingLabel).toBeUndefined();
  });

  it("places a suggested jacket in the top row with the matching shopping list", () => {
    const combo: Combo = {
      id: "da-lat", total_price: 890000, outfit_total: 890000, within_budget: true, reason: "Layered",
      score: { color: 1, formality: 1, occasion: 1, total: 1 },
      items: [
        { slot: "outerwear", locked: false, product: { id: "wool", source: "tiki", title: "Áo khoác len nam", category: "outerwear", price: 340000, images: ["https://placehold.co/a.jpg", "https://shop.example/wool.jpg"] } },
        { slot: "bottoms", locked: false, product: { id: "pants", source: "tiki", title: "Quần nhung tăm", category: "bottoms", price: 250000, images: ["https://shop.example/pants.jpg"] } },
        { slot: "shoes", locked: false, product: { id: "boots", source: "tiki", title: "Giày boot cổ thấp", category: "shoes", price: 300000, images: ["https://shop.example/boots.jpg"] } },
      ],
    };
    const [option] = scopedStudioSuggestions([combo], "casual", "Đi Đà Lạt");
    expect(option.slots.map((slot) => slot.slotId)).toEqual(["top", "bottom", "shoes"]);
    expect(option.slots[0].item.image).toBe("https://shop.example/wool.jpg");
    expect(option.slots[0].item.productMeta?.extra?.subkind).toBe("outerwear");
    expect(outfitTotal(option.slots)).toBe(890000);
  });

  it("keeps distinct outfits, filters unusable images and preserves locked pieces", () => {
    const base = buildDemoSlots(0);
    const combo = (id: string, shoe: string, img: string): Combo => ({
      id, total_price: 250000, within_budget: true, reason: "Matched",
      score: { color: 1, formality: 1, occasion: 1, total: 1 },
      items: [
        { slot: "tops", locked: true },
        { slot: "shoes", locked: false, product: { id: shoe, source: "tiki", title: "Giày sneaker trắng", category: "shoes", price: 250000, images: [img] } },
      ],
    });
    const options = studioSuggestions(base, new Set(["top"]), [
      combo("first", "shoe-a", "https://shop.example/a.jpg"),
      combo("duplicate", "shoe-a", "https://shop.example/a.jpg"),
      combo("wrong", "shoe-b", "https://placehold.co/a.jpg"),
      combo("second", "shoe-c", "https://shop.example/c.jpg"),
    ]);
    expect(options.map(({ combo }) => combo.id)).toEqual(["first", "second"]);
    expect(options.map(({ slots }) => slots.find((slot) => slot.slotId === "shoes")?.item.id)).toEqual(["shoe-a", "shoe-c"]);
    expect(options[1].slots.find((slot) => slot.slotId === "top")).toBe(base.find((slot) => slot.slotId === "top"));
  });
  it("replaces a cart item in the same outfit slot and resolves dress conflicts", () => {
    const place = (title: string, category: string) => toSlot(productToUi(toSavedItem({
      id: title, source: "local_brand", title, category, price: 220000,
      url: "https://shop.example/product", images: ["https://shop.example/product.jpg"],
    })));
    const base = buildDemoSlots(0);
    const skirt = place("Chân váy midi xám", "dresses");
    expect(skirt.slotId).toBe("bottom");
    expect(upsertSlot(base, skirt).filter((slot) => slot.slotId === "bottom")).toEqual([skirt]);
    const dress = place("Đầm dự tiệc", "dresses");
    const dressed = upsertSlot(upsertSlot(base, skirt), dress);
    expect(dressed.map((slot) => slot.slotId)).toEqual(["full_body", "shoes"]);
    expect(upsertSlot(dressed, skirt).map((slot) => slot.slotId)).toEqual(["bottom", "shoes"]);
    const bag = place("Túi tote", "bags");
    const cap = place("Mũ lưỡi trai", "accessories");
    expect(upsertSlot([bag], cap)).toEqual([cap]);
  });

  it.each([
    ["Áo khoác bomber", "outerwear", [], "top"],
    ["Quần đùi", "bottoms", [], "bottom"],
    ["Giày chạy bộ", "shoes", [], "shoes"],
    ["Runner 01", null, ["sneaker"], "shoes"],
    ["Váy xếp ly", null, [], "bottom"],
  ] as const)("places %s into exactly one canonical flat-lay slot", (title, category, tags, slotId) => {
    const base = buildDemoSlots(0);
    const picked = chatSeedSlot({
      id: "chat-item", title, category, attributes: { tags },
      images: ["https://shop.example/item.jpg"], source: "tiki", price: 250_000,
      currency: "VND", url: "https://shop.example/item",
    });
    const stages = upsertSlot(base, picked);

    expect(picked).toMatchObject({ slotId, preserveProductOnCutoutFailure: true });
    expect(stages.map((slot) => slot.slotId)).toEqual(["top", "bottom", "shoes"]);
    expect(stages.find((slot) => slot.slotId === slotId)?.item.id).toBe("chat-item");
    expect(outfitTotal(stages)).toBe(outfitTotal(base.filter((slot) => slot.slotId !== slotId)) + 250_000);
  });

  it("chặn khăn lau sneaker, đồ chơi mini và combo/set bộ trên sân khấu Studio", () => {
    expect(isStudioGarment("Khăn giấy ướt vệ sinh giày sneaker", "shoes", "shoes")).toBe(false);
    expect(isStudioGarment("Zuru Đồ Chơi Sưu Tầm Mini Brands Sneaker", "shoes", "shoes")).toBe(false);
    expect(isStudioGarment("Giày Sneaker Nike Court", "shoes", "shoes")).toBe(true);
    expect(isStudioGarment("Combo 4 Áo Thun Cotton Nam Đủ Màu", "tops", "top")).toBe(false);
    expect(isStudioGarment("Set 3 quần short mặc nhà", "bottoms", "bottom")).toBe(false);
    expect(isStudioGarment("Bộ Vest Be Sáng Kẻ Sọc", "tops", "top")).toBe(false);
    expect(isStudioGarment("Set bộ pijama kẻ sọc hồng", "bottoms", "bottom")).toBe(false);
    expect(isStudioGarment("Áo Thun Cotton Compact Trắng", "tops", "top")).toBe(true);
    // Belts, wallets, socks, and gift-boxed items must NEVER enter head/hat slots!
    expect(isStudioGarment("Thắt lưng da bò nam mặt khóa tự động", "accessories", "hat")).toBe(false);
    expect(isStudioGarment("Classic Black Leather Belt", "accessories", "accessories")).toBe(false);
    expect(isStudioGarment("Ví da nam cầm tay cao cấp", "accessories", "gap-top")).toBe(false);
    expect(isStudioGarment("Mũ lưỡi trai đen tối giản", "accessories", "hat")).toBe(true);
    expect(isStudioGarment("Kính râm gọng tròn cổ điển", "accessories", "eyewear")).toBe(true);
    expect(isStudioGarment("Áo Sơ Mi Nam Hộp Quà Tặng Cao Cấp", "tops", "top")).toBe(false);
    expect(comboItemToSlot({
      slot: "shoes", locked: false,
      product: { id: "wipes", source: "tiki", title: "Khăn giấy lau sneaker", category: "shoes", price: 20_000, images: [] },
    })).toBeNull();
  });
  it("rankPoolForOutfit ưu tiên cutout v4 sạch, cùng giới tính và hợp dịp mặc khi bấm mũi tên < >", () => {
    const stageOthers = [
      toSlot(productToUi({
        id: "b1", source: "local_brand", title: "Quần kaki nam ống suông màu be", category: "bottoms",
        price: 490_000, url: "https://shop.vn/b1", images: ["https://cdn/product-cutouts/v4-none-b1.png"],
        attributes: { gender: "male", color: "beige", style: "casual" },
      }), "bottom"),
    ];
    const stiffOldOffice = productToUi({
      id: "top-stiff", source: "tiki", title: "Áo Sơ Mi Nam Công Sở Trung Niên", category: "tops",
      price: 350_000, url: "https://tiki.vn/t1", images: ["https://cdn/raw-stiff.jpg"],
      attributes: { gender: "male", color: "blue", style: "formal" },
    }, "top");
    const wrongGender = productToUi({
      id: "top-female", source: "local_brand", title: "Áo Blouse Nữ Trắng", category: "tops",
      price: 380_000, url: "https://shop.vn/f1", images: ["https://cdn/product-cutouts/v4-none-f1.png"],
      attributes: { gender: "female", color: "white", style: "casual" },
    }, "top");
    const cleanDateShirt = productToUi({
      id: "top-clean", source: "local_brand", title: "Áo Sơ Mi Linen Nam Trắng Kem", category: "tops",
      price: 450_000, url: "https://shop.vn/m1",
      images: ["https://cdn/raw-m1.jpg"],
      attributes: {
        cutout_url: "https://cdn/product-cutouts/v4-none-m1.png",
        gender: "male", color: "white", style: "smart_casual",
      },
      rating: 4.9, sold_count: 120,
    }, "top");

    const ranked = rankPoolForOutfit([stiffOldOffice, wrongGender, cleanDateShirt], stageOthers, "date", "male");
    expect(ranked[0].id).toBe("top-clean");
    expect(ranked[ranked.length - 1].id).toBe("top-female");
  });
  it("chỉ ưu tiên cutout_url v4 đã xác thực, bỏ qua cutout v3 cũ và hỗ trợ endpoint batch", () => {
    expect(isCurrentCutoutUrl("https://cdn/product-cutouts/v4-none-shoe.png")).toBe(true);
    expect(isCurrentCutoutUrl("https://cdn/product-cutouts/v3-none-shoe.png")).toBe(false);
    expect(resolveOutfitEndpoint(["product-cutout", "batch"], "POST")).toEqual({
      name: "product_cutout_batch",
      method: "POST",
      path: "/v1/outfit/product-cutout/batch",
    });

    const pairShoe = productToUi({
      id: "shoe-pair",
      source: "local_brand",
      title: "Giày Loafer Da Đôi",
      price: 650_000,
      url: "https://shop.vn/shoe-pair",
      category: "shoes",
      images: ["https://cdn/raw-cover.jpg", "https://cdn/clean-shot.jpg"],
      attributes: {
        cutout_url: "https://cdn/product-cutouts/v4-none-shoe-pair.png",
        render_as_pair: false,
        gender: "male",
        gallery_images: ["https://cdn/raw-cover.jpg", "https://cdn/clean-shot.jpg"],
      },
    });
    expect(pairShoe.image).toBe("https://cdn/product-cutouts/v4-none-shoe-pair.png");
    expect(pairShoe.renderAsPair).toBe(false);
    expect(pairShoe.productMeta?.extra?.gender).toBe("male");
    expect(pairShoe.productMeta?.extra?.candidateUrls).toEqual(["https://cdn/raw-cover.jpg", "https://cdn/clean-shot.jpg"]);

    // Legacy v3 cutout is ignored so the UI automatically re-cuts with v4!
    const legacyV3 = productToUi({
      id: "legacy-shirt",
      source: "tiki",
      title: "Áo Sơ Mi Công Sở",
      price: 350_000,
      url: "https://tiki.vn/p1",
      category: "tops",
      images: ["https://cdn/raw-shirt.jpg"],
      attributes: {
        cutout_url: "https://cdn/product-cutouts/v3-none-broken.png",
      },
    });
    expect(legacyV3.image).toBe("https://cdn/raw-shirt.jpg");
  });
  it("outfit demo xếp đúng lớp giải phẫu: nón 10 → kính 20 → áo 30 → túi 40 → quần 50 → giày 60", () => {
    for (let i = 0; i < 5; i++) {
      const slots = buildDemoSlots(i);
      expect(slots.map((s) => s.slotId)).toEqual(expect.arrayContaining(["top", "bottom", "shoes"]));
      for (const s of slots) expect({ hat: 10, eyewear: 20, top: 30, bag: 40, bottom: 50, shoes: 60 }[s.slotId]).toBe(s.layer);
      expect(slots.find((s) => s.slotId === "bag")?.placement ?? "side-left").toBe("side-left");
    }
  });

  it("sản phẩm của B → món trên sân khấu: link mua ưu tiên affiliate, đúng lớp theo tên/danh mục", () => {
    const ui = productToUi({ id: "p1", source: "tiki", title: "Giày sneaker trắng", price: 520000, url: "https://tiki.vn/p1", affiliate_url: "https://aff/p1", category: "shoes", images: ["https://cdn/p1.png"] });
    expect(ui.productMeta).toMatchObject({ buyUrl: "https://aff/p1", priceAmount: 520000, extra: { subkind: "shoes", source: "tiki" } });
    expect(ui.renderAsPair).toBe(true);
    expect(inferSubkind("Mũ lưỡi trai đen", "accessories")).toBe("hat");
    expect(inferSubkind("Kính râm gọng tròn", "accessories")).toBe("eyewear");
    expect(inferSubkind("Áo khoác bomber", "outerwear")).toBe("outerwear");
  });

  it("lưu rồi mở lại giữ nguyên món: ảnh mặt sau, filter màu, link mua, món demo vẫn duyệt được catalog", () => {
    const demo = buildDemoSlots(4); // có kính + túi
    const real = toSlot(productToUi({ id: "p2", source: "shopee", title: "Quần jean ống suông", price: 399000, url: "https://shopee.vn/p2", category: "bottoms", images: ["https://cdn/p2.png"] }));
    const outfit = [...demo.filter((s) => s.slotId !== "bottom"), real];
    const back = outfit.map(slotToComboItem).map(comboItemToSlot);
    expect(back.map((s) => s?.slotId).sort()).toEqual(outfit.map((s) => s.slotId).sort());
    const jeans = back.find((s) => s?.slotId === "bottom")!;
    expect(jeans.item.productMeta?.buyUrl).toBe("https://shopee.vn/p2");
    const top = back.find((s) => s?.slotId === "top")!;
    const orig = outfit.find((s) => s.slotId === "top")!;
    expect(top.item).toMatchObject({ id: orig.item.id, backImage: orig.item.backImage, imageFilter: orig.item.imageFilter });
    expect(outfitTotal(back.filter((s) => s !== null))).toBe(outfitTotal(outfit));
  });

  it("rotatePoolItem xoay vòng tròn tới/lui trên danh sách sản phẩm thật", () => {
    const pool = [{ id: "a" }, { id: "b" }, { id: "c" }];
    expect(rotatePoolItem(pool, "a", 1)?.id).toBe("b");
    expect(rotatePoolItem(pool, "c", 1)?.id).toBe("a");
    expect(rotatePoolItem(pool, "a", -1)?.id).toBe("c");
    expect(rotatePoolItem(pool, "demo_item", 1)?.id).toBe("a");
    expect(rotatePoolItem(pool, "demo_item", -1)?.id).toBe("c");
    expect(rotatePoolItem([], "a", 1)).toBeNull();
  });
});

describe("/api/img-proxy — chặn SSRF", () => {
  it("IP nội bộ / loopback / metadata cloud bị chặn, IP công khai được phép", () => {
    for (const ip of ["127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1", "fc00::1", "fe80::1", "::ffff:127.0.0.1"]) expect(isPublicIp(ip)).toBe(false);
    for (const ip of ["8.8.8.8", "104.18.2.3", "2606:4700::1111"]) expect(isPublicIp(ip)).toBe(true);
  });

  it("URL: chỉ http(s) cổng 80/443, không localhost/credential; origin của agent luôn được phép", () => {
    const agent = ["http://localhost:8000"];
    expect(checkProxyUrl("https://cdn.example.com/a.png", agent).ok).toBe(true);
    expect(checkProxyUrl("http://localhost:8000/static/a.png", agent)).toMatchObject({ ok: true, trusted: true });
    for (const bad of ["file:///etc/passwd", "http://localhost:3000/x", "http://127.0.0.1/x", "http://[::1]/x", "https://cdn.example.com:8443/a.png", "https://u:p@cdn.example.com/a.png", "http://169.254.169.254/latest/meta-data", "http://api.internal/x"]) {
      expect(checkProxyUrl(bad, agent).ok).toBe(false);
    }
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
