/**
 * Kiểu dữ liệu sản phẩm / truy vấn — hợp đồng A ↔ B (G1).
 *
 * Nguồn: Overview §3, §10 và tài liệu 01 của B (ProductCard, ParsedIntent, chips).
 * Schema "lỏng" (looseObject): field lạ được giữ nguyên, field thiếu có mặc định, để BFF không vỡ
 * khi B thêm field. KHI B CHỐT contracts/openapi.yaml: đối chiếu từng field ở đây (1 file duy nhất).
 */
import { z } from "zod";

export const CHIPS = ["cheapest", "premium", "top_rated", "best_selling"] as const;
export type Chip = (typeof CHIPS)[number];

/** "Rẻ nhất" và "Cao cấp" loại trừ nhau (Overview §3.2). Bật cái này thì tắt cái kia. */
export function toggleChip(chips: Chip[], chip: Chip): Chip[] {
  if (chips.includes(chip)) return chips.filter((c) => c !== chip);
  const opposite: Partial<Record<Chip, Chip>> = { cheapest: "premium", premium: "cheapest" };
  return [...chips.filter((c) => c !== opposite[chip]), chip];
}

// Khớp ProductSource của B (services/agent/app/schemas/product.py)
export const SOURCES = ["shopee", "lazada", "tiki", "tiktok_shop", "local_brand"] as const;
export type Source = (typeof SOURCES)[number];

export const CATEGORIES = ["tops", "bottoms", "outerwear", "dresses", "shoes", "bags", "accessories"] as const;
export type Category = (typeof CATEGORIES)[number];

export const PRODUCT_SLOTS = ["top", "bottom", "outerwear", "shoes", "accessory", "full_body"] as const;
export const ProductSlotSchema = z.enum(PRODUCT_SLOTS);
export type ProductSlot = z.infer<typeof ProductSlotSchema>;

const CATEGORY_SLOTS: Record<Category, ProductSlot> = {
  tops: "top", bottoms: "bottom", outerwear: "outerwear", shoes: "shoes",
  bags: "accessory", accessories: "accessory", dresses: "full_body",
};

export function productSlot(product: { title?: string; category?: string | null; slot?: ProductSlot | null }): ProductSlot | undefined {
  const category = product.category ?? "";
  if (category === "dresses" && /(?:chân váy|\bchan vay\b|\bskirts?\b)/i.test(product.title ?? "")) return "bottom";
  return Object.hasOwn(CATEGORY_SLOTS, category) ? CATEGORY_SLOTS[category as Category] : product.slot ?? undefined;
}

export const PriceOfferSchema = z.looseObject({
  source: z.string(),
  price: z.number(),
  url: z.string(),
  product_id: z.string().nullish(),
  shop_name: z.string().nullish(),
  shop_badge: z.string().nullish(),
});

export const ProductCardSchema = z.looseObject({
  id: z.string(),
  source: z.string(),
  title: z.string(),
  brand: z.string().nullish(),
  category: z.string().nullish(),
  slot: ProductSlotSchema.nullish(),
  price: z.number(),
  original_price: z.number().nullish(),
  currency: z.string().default("VND"),
  rating: z.number().nullish(),
  rating_count: z.number().nullish(),
  sold_count: z.number().nullish(),
  shop_name: z.string().nullish(),
  shop_badge: z.string().nullish(), // "mall" | "official" | "local_brand" ...
  url: z.string(),
  affiliate_url: z.string().nullish(),
  images: z.array(z.string()).default([]),
  fetched_at: z.string().nullish(),
  updated_minutes_ago: z.number().nullish(), // B tính sẵn → "cập nhật X phút trước"
  why_recommended: z.string().nullish(), // 1 dòng "vì sao gợi ý"
  attributes: z.record(z.string(), z.unknown()).nullish(),
  // So sánh giá nằm NGAY TRONG thẻ (B10): các tin đăng khác của cùng sản phẩm
  price_group_id: z.string().nullish(),
  match_type: z.enum(["exact_product", "similar_style", "none"]).nullish(),
  price_comparison_summary: z.string().nullish(), // chuỗi tiếng Việt B viết sẵn — UI dùng khi không dựng lại được
  other_offers: z.array(PriceOfferSchema).nullish(),
});
export type ProductCard = z.infer<typeof ProductCardSchema>;
export const PriceCompareSchema = z.looseObject({
  group_id: z.string(),
  kind: z.enum(["exact_product", "similar_style"]).default("exact_product"),
  offers: z.array(PriceOfferSchema).min(1),
});
export type PriceCompare = z.infer<typeof PriceCompareSchema>;

/** ParsedIntent của B. Chỉ khai báo các field UI dùng; còn lại giữ nguyên để gửi trả cho B (tinh chỉnh nhiều lượt). */
export const IntentSchema = z.looseObject({
  category: z.string().nullish(),
  brand: z.string().nullish(),
  gender: z.string().nullish(),
  keywords: z.array(z.string()).nullish(),
  keywords_vi: z.array(z.string()).nullish(),
  keywords_en: z.array(z.string()).nullish(),
  is_refinement: z.boolean().nullish(),
  color: z.string().nullish(),
  price_min: z.number().nullish(),
  price_max: z.number().nullish(),
  chips: z.array(z.string()).nullish(),
  include_sources: z.array(z.string()).nullish(),
  exclude_sources: z.array(z.string()).nullish(),
  excluded_sources: z.array(z.string()).nullish(),
});
export type Intent = z.infer<typeof IntentSchema>;

export interface Filters {
  price_min?: number;
  price_max?: number;
  sources?: Source[];
  min_rating?: number;
  min_sold?: number;
}

export const SORTS = ["relevance", "price_asc", "price_desc", "rating", "sold"] as const;
export type Sort = (typeof SORTS)[number];

export interface SearchRequest {
  query: string;
  intent?: Intent | null;
  chips: Chip[];
  filters?: Filters;
  sort?: Sort;
  cursor?: string | null;
  limit?: number;
  fast_mode?: boolean;
}

/** Response NỘI BỘ của BFF cho UI (HttpAgentClient đổi từ dạng page/page_size của B sang cursor). */
export const SearchResponseSchema = z.looseObject({
  items: z.array(ProductCardSchema),
  total: z.number().default(0),
  next_cursor: z.string().nullish(),
  price_compare: z.array(PriceCompareSchema).nullish(),
  relaxed_constraints: z.array(z.string()).nullish(),
  sources_missing: z.array(z.string()).nullish(),
});
export type SearchResponse = z.infer<typeof SearchResponseSchema>;

/** Dựng nhóm so sánh giá từ chính thẻ (thẻ + other_offers). null nếu không có nơi bán khác. */
export function compareFromCard(card: ProductCard): PriceCompare | null {
  if (!card.other_offers?.length || card.match_type === "none") return null;
  const offers = [{ source: card.source, price: card.price, url: card.url, product_id: card.id }, ...card.other_offers]
    .filter((o, i, all) => all.findIndex((x) => (x.product_id ?? x.url) === (o.product_id ?? o.url)) === i);
  return { group_id: card.price_group_id ?? card.id, kind: card.match_type === "similar_style" ? "similar_style" : "exact_product", offers };
}

/** Link mua: ưu tiên link affiliate (mô hình doanh thu, Overview §13.1). */
export function buyUrl(p: Pick<ProductCard, "url" | "affiliate_url">): string {
  return p.affiliate_url || p.url;
}
