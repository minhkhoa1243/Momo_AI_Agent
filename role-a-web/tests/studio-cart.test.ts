import { describe, expect, it } from "vitest";
import { toSavedItem } from "@/lib/contracts/cart";
import { chatPathFor } from "@/lib/chat-route";
import { buildDemoSlots, productToUi, slotToCartProduct, toSlot } from "@/lib/style-studio/layers";

describe("nút giỏ hàng trên món trong Style Studio", () => {
  it("chuyển món hàng thật thành sản phẩm hợp lệ cho giỏ", () => {
    const slot = toSlot(productToUi({
      id: "shopee-123", source: "shopee", title: "Áo thun nam cotton", category: "tops",
      price: 199000.4, currency: "VND", url: "https://shopee.vn/p/123", images: ["https://cf.shopee.vn/a.jpg"],
    }));
    const product = slotToCartProduct(slot);
    expect(product).not.toBeNull();
    expect(product?.url).toBe("https://shopee.vn/p/123");
    expect(product?.price).toBe(199000);
    expect(product?.images).toContain("https://cf.shopee.vn/a.jpg");
    const saved = toSavedItem(product!);
    expect(saved.id).toBe("shopee-123");
    expect(saved.slot).toBe("top");
  });

  it("món mẫu chưa có link mua thì không thêm được vào giỏ", () => {
    for (const slot of buildDemoSlots(0)) expect(slotToCartProduct(slot)).toBeNull();
  });
});

describe("đường dẫn quay lại cuộc trò chuyện", () => {
  it("dùng /c/<id> khi đã có hội thoại, '/' khi chưa có", () => {
    expect(chatPathFor("abc")).toBe("/c/abc");
    expect(chatPathFor(null)).toBe("/");
  });
});
