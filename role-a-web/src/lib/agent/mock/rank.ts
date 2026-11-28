/**
 * Xếp hạng trong mock — cài theo Overview §3.3 và tài liệu 01 của B:
 *
 *   B1. Cổng liên quan R ∈ [0,1]: sai danh mục / sai giới tính → R = 0; sai màu → R = 0.3 (< ngưỡng).
 *       Chỉ giữ R ≥ 0.35 — tick "Rẻ nhất" không bao giờ đẩy món sai loại lên đầu.
 *   B2. score = R · (wp·S_giá + wr·S_sao + ws·S_bán)
 *       S_sao = (C·m + sao·n)/(C+n)/5 với C = 20, m = 4.5 (Bayesian)
 *       S_bán = log(1+bán)/log(1+max bán)
 *       Trọng số: không chip (0.34, 0.33, 0.33); mỗi chip đẩy yếu tố của nó lên 0.6.
 *   B3. 0 kết quả → bỏ màu → nâng trần giá +20%; ghi lại vào relaxed[].
 *
 * Đây là bản sao đơn giản để UI có hành vi giống thật. Nguồn sự thật là ranking.py của B.
 */
import type { Chip, Filters, Intent, PriceCompare, ProductCard, Sort } from "@/lib/contracts/product";
import { formatVnd } from "@/lib/utils";
import { fold } from "./intent";
import { getCatalog, publicCard, type MockProduct } from "./catalog";

export const R_MIN = 0.35;
const STOP = new Set([
  "nam", "men", "male", "nu", "women", "female", "unisex", "ao", "quan", "khoac", "giay", "tui", "dam", "vay", "duoi", "tren",
  "mau", "gia", "danh", "cao", "ban", "chay", "nghin", "trieu", "cho", "minh", "tim", "giup", "mot", "cai", "chiec", "the", "and", "for", "under",
]);
const C = 20;
const M = 4.5;

export function relevance(p: MockProduct, intent: Intent): number {
  if (intent.category && p._category !== intent.category) return 0;
  if (intent.gender && intent.gender !== "unisex" && p._gender !== "unisex" && p._gender !== intent.gender) return 0;
  if (intent.color && p._color !== intent.color) return 0.3;
  // Thưởng nhỏ cho từ khóa mô tả (kiểu dáng, chất liệu…). Bỏ từ chỉ giới tính/danh mục/giá — mọi món
  // trong tập đã khớp các điều đó rồi; nếu tính, chúng sẽ lấn át tác dụng của chip (lỗi phát hiện khi smoke test).
  const title = fold(p.title);
  const kw = (intent.keywords ?? []).filter((k) => k.length > 2 && !STOP.has(k) && title.includes(k)).length;
  return Math.min(1, 0.6 + (intent.color ? 0.25 : 0) + Math.min(0.06, kw * 0.02));
}

export function bayesRating(rating: number | null | undefined, n: number | null | undefined): number {
  const r = rating ?? M;
  const cnt = n ?? 0;
  return (C * M + r * cnt) / (C + cnt) / 5;
}

export function weights(chips: Chip[]): [number, number, number] {
  const vec: Record<Chip, [number, number, number]> = {
    cheapest: [0.6, 0.2, 0.2],
    premium: [0.6, 0.2, 0.2],
    top_rated: [0.2, 0.6, 0.2],
    best_selling: [0.2, 0.2, 0.6],
  };
  if (!chips.length) return [0.34, 0.33, 0.33];
  const sum = chips.reduce<[number, number, number]>((a, c) => [a[0] + vec[c][0], a[1] + vec[c][1], a[2] + vec[c][2]], [0, 0, 0]);
  return [sum[0] / chips.length, sum[1] / chips.length, sum[2] / chips.length];
}

function passesFilters(p: MockProduct, intent: Intent, f: Filters): boolean {
  const max = f.price_max ?? intent.price_max ?? undefined;
  const min = f.price_min ?? intent.price_min ?? undefined;
  if (max != null && p.price > max) return false;
  if (min != null && p.price < min) return false;
  const only = (intent as { only_sources?: string[] }).only_sources;
  if (only?.length && !only.includes(p.source)) return false;
  if (f.sources?.length && !f.sources.includes(p.source as never)) return false;
  if (intent.excluded_sources?.includes(p.source)) return false;
  if (f.min_rating && (p.rating ?? 0) < f.min_rating) return false;
  if (f.min_sold && (p.sold_count ?? 0) < f.min_sold) return false;
  return true;
}

export interface RankResult {
  ranked: { p: MockProduct; score: number; r: number }[];
  relaxed: string[];
  intentUsed: Intent;
}

export function rank(intent: Intent, chips: Chip[], filters: Filters = {}, sort: Sort = "relevance", locale: "vi" | "en" = "vi"): RankResult {
  const catalog = getCatalog();
  const relaxed: string[] = [];
  let used: Intent = { ...intent };
  const select = (it: Intent) =>
    catalog.map((p) => ({ p, r: relevance(p, it) })).filter((x) => x.r >= R_MIN && passesFilters(x.p, it, filters));

  let rel = select(used);
  if (!rel.length && used.color) {
    used = { ...used, color: null };
    relaxed.push(locale === "en" ? "dropped the color" : "bỏ điều kiện màu");
    rel = select(used);
  }
  if (!rel.length && used.price_max) {
    used = { ...used, price_max: Math.round((used.price_max * 1.2) / 1000) * 1000 };
    relaxed.push(locale === "en" ? `raised max price to ${formatVnd(used.price_max!)}` : `nâng trần giá lên ${formatVnd(used.price_max!)}`);
    rel = select(used);
  }

  const prices = rel.map((x) => x.p.price);
  const lo = Math.min(...prices);
  const hi = Math.max(...prices);
  const maxSold = Math.max(1, ...rel.map((x) => x.p.sold_count ?? 0));
  const [wp, wr, ws] = weights(chips);
  const premium = chips.includes("premium");

  const ranked = rel.map(({ p, r }) => {
    const norm = hi > lo ? (p.price - lo) / (hi - lo) : 0.5;
    const sPrice = premium ? Math.min(1, norm + (p.shop_badge ? 0.1 : 0)) : 1 - norm;
    const sRating = bayesRating(p.rating, p.rating_count);
    const sSold = Math.log1p(p.sold_count ?? 0) / Math.log1p(maxSold);
    return { p, r, score: r * (wp * sPrice + wr * sRating + ws * sSold) };
  });

  const by: Record<Sort, (a: (typeof ranked)[number], b: (typeof ranked)[number]) => number> = {
    relevance: (a, b) => b.score - a.score,
    price_asc: (a, b) => a.p.price - b.p.price,
    price_desc: (a, b) => b.p.price - a.p.price,
    rating: (a, b) => bayesRating(b.p.rating, b.p.rating_count) - bayesRating(a.p.rating, a.p.rating_count),
    sold: (a, b) => (b.p.sold_count ?? 0) - (a.p.sold_count ?? 0),
  };
  ranked.sort(by[sort]);
  return { ranked, relaxed, intentUsed: used };
}

/** 1 thẻ cho mỗi mẫu (lấy tin đăng rẻ nhất) + nhóm so sánh giá cho hàng có thương hiệu ở ≥ 2 sàn. */
export function dedupeWithCompare(ranked: RankResult["ranked"]): { cards: ProductCard[]; compare: PriceCompare[] } {
  const groups = new Map<string, MockProduct[]>();
  for (const { p } of ranked) groups.set(p._base, [...(groups.get(p._base) ?? []), p]);
  const cards: ProductCard[] = [];
  const compare: PriceCompare[] = [];
  const seen = new Set<string>();
  for (const { p } of ranked) {
    if (seen.has(p._base)) continue;
    seen.add(p._base);
    const listings = [...(groups.get(p._base) ?? [p])].sort((a, b) => a.price - b.price);
    const best = listings[0];
    const grouped = Boolean(best.brand) && new Set(listings.map((l) => l.source)).size >= 2;
    const offers = listings.map((l) => ({ source: l.source, price: l.price, url: l.url, product_id: l.id, shop_name: l.shop_name, shop_badge: l.shop_badge }));
    cards.push({
      ...publicCard(best),
      why_recommended: whyLine(best),
      price_group_id: grouped ? p._base : null,
      match_type: grouped ? "exact_product" : "none",
      other_offers: grouped ? offers.slice(1) : [],
      price_comparison_summary: grouped ? `Từ ${formatVnd(offers[0].price)} ở ${offers[0].source} · ${offers.length - 1} nơi khác` : null,
    });
    if (grouped) compare.push({ group_id: p._base, kind: "exact_product", offers });
  }
  return { cards, compare };
}

const COLOR_VI: Record<string, string> = {
  black: "đen", white: "trắng", gray: "xám", beige: "be", cream: "kem", navy: "navy", denim: "denim", brown: "nâu",
  olive: "xanh rêu", red: "đỏ", pink: "hồng", yellow: "vàng",
};

/**
 * "Vì sao gợi ý" — 1 dòng LÝ DO, không lặp lại số đã có trên thẻ (sao, lượt bán hiển thị riêng).
 * Chỉ dựa trên dữ liệu sản phẩm, không bịa (Overview §3.5). Agent thật của B do LLM viết dòng này.
 */
function whyLine(p: MockProduct): string {
  const parts: string[] = [];
  if (p.shop_badge) parts.push(p.shop_badge);
  if ((p.sold_count ?? 0) >= 10000) parts.push("bán rất chạy");
  if ((p.rating ?? 0) >= 4.7 && (p.rating_count ?? 0) >= 1000) parts.push("nhiều đánh giá tốt");
  if (COLOR_VI[p._color]) parts.push(`màu ${COLOR_VI[p._color]}`);
  return parts.join(" · ");
}
