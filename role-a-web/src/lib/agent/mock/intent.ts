/**
 * Hiểu ý định kiểu luật (chỉ dùng trong mock). Mô phỏng "chế độ local" của IntentParser bên B:
 * bóc danh mục, giới tính, khoảng giá, màu, chip, sàn; tinh chỉnh nhiều lượt ("rẻ hơn chút", "màu đen thôi");
 * hỏi lại tối đa 1 câu khi thiếu thông tin làm đổi hẳn kết quả (Overview §3.1).
 */
import type { Category, Chip, Intent, Source } from "@/lib/contracts/product";

export function fold(s: string): string {
  return s.toLowerCase().replace(/đ/g, "d").normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim();
}

const CATEGORY_RULES: [Category, RegExp][] = [
  ["outerwear", /\b(ao khoac|bomber|jacket|blazer|trench|coat|hoodie)\b/],
  ["bottoms", /\b(quan|jeans?|chino|jogger|chan vay|skirt|pants|trousers|shorts)\b/],
  ["dresses", /\b(dam|vay|dress)\b/],
  ["shoes", /\b(giay|sneakers?|shoes|dep|boots?|cao got|heels)\b/],
  ["bags", /\b(tui|balo|bags?|backpack|tote)\b/],
  ["accessories", /\b(mu|non|cap|hat|phu kien)\b/],
  ["tops", /\b(ao thun|ao phong|tee|t-shirt|polo|so mi|shirt|blouse|croptop|ao len|ao)\b/],
];

const COLOR_RULES: [string, RegExp][] = [
  ["olive", /\b(xanh reu|reu|olive)\b/],
  ["navy", /\b(xanh navy|navy|xanh than)\b/],
  ["black", /\b(den|black)\b/],
  ["white", /\b(trang|white)\b/],
  ["gray", /\b(xam|gray|grey|ghi)\b/],
  ["beige", /\b(mau be|beige|kaki|khaki)\b/],
  ["cream", /\b(kem|cream)\b/],
  ["brown", /\b(nau|brown)\b/],
  ["red", /\b(mau do|red)\b/],
  ["pink", /\b(hong|pink)\b/],
  ["yellow", /\b(vang|yellow)\b/],
];

const CHIP_RULES: [Chip, RegExp][] = [
  ["cheapest", /\b(re nhat|gia re|re thoi|tiet kiem|cheap|cheapest)\b/],
  ["premium", /\b(xin|hang hieu|cao cap|premium|luxury)\b/],
  ["top_rated", /\b(danh gia cao|review tot|uy tin|top rated|well[- ]reviewed|well[- ]rated|highly rated|good reviews?)\b/],
  ["best_selling", /\b(ban chay|nhieu nguoi mua|hot|best ?sell(er|ing)?)\b/],
];

const KEYWORD_STOP = new Set([
  "nam", "men", "male", "nu", "women", "female", "unisex", "under", "below", "over", "above", "duoi", "tren",
  "well", "reviewed", "review", "reviews", "good", "highly", "rated", "rating", "top", "best", "selling",
  "danh", "gia", "cao", "tot", "uy", "tin", "ban", "chay", "cheap", "cheapest", "cheaply",
]);

function extractKeywords(text: string): string[] {
  return text
    .replace(/['’]s\b/gi, "")
    .split(/[\s,./!?-]+/)
    .map((word) => word.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, ""))
    .filter((word) => {
      const normalized = fold(word);
      return (
        normalized.length > 2 &&
        !KEYWORD_STOP.has(normalized) &&
        !/^\d+(?:[.,]\d+)?(?:k|m|tr|trieu|million)?$/.test(normalized)
      );
    })
    .slice(0, 8);
}

const SOURCE_RULES: [Source, RegExp][] = [
  ["shopee", /\bshopee\b/],
  ["lazada", /\blazada\b/],
  ["tiki", /\btiki\b/],
  ["tiktok_shop", /\btiktok\b/],
];

function money(n: string, unit: string | undefined): number {
  const v = Number.parseFloat(n.replace(",", "."));
  if (unit && /^(tr|trieu|m)/.test(unit)) return Math.round(v * 1_000_000);
  if (unit && /^(k|nghin|ngan)/.test(unit)) return Math.round(v * 1000);
  return v < 1000 ? Math.round(v * 1000) : Math.round(v);
}

const NUM = String.raw`(\d+(?:[.,]\d+)?)\s*(k|nghin|ngan|tr|trieu|m)?\b`;

export function parsePrice(t: string): { min?: number; max?: number } {
  const range = new RegExp(String.raw`(?:tu\s*)?${NUM}\s*(?:den|toi|-|to)\s*${NUM}`).exec(t);
  if (range) return { min: money(range[1], range[2] ?? range[4]), max: money(range[3], range[4]) };
  const max = new RegExp(String.raw`(?:duoi|under|<|toi da|max)\s*${NUM}`).exec(t);
  const min = new RegExp(String.raw`(?:tren|over|>|tu)\s*${NUM}`).exec(t);
  return { max: max ? money(max[1], max[2]) : undefined, min: min ? money(min[1], min[2]) : undefined };
}

export interface ParseResult {
  intent: Intent;
  clarify: { question: string; quickReplies: string[] } | null;
  refined: boolean;
}

const GENDERED: Category[] = ["tops", "bottoms", "outerwear", "shoes"];

export function parseIntent(
  message: string,
  previous: Intent | null | undefined,
  opts: { profileGender?: "male" | "female" | null; locale: "vi" | "en" },
): ParseResult {
  const t = fold(message);
  const category = CATEGORY_RULES.find(([, re]) => re.test(t))?.[0] ?? null;
  const gender = /\b(nam|men|male|boy|con trai)\b/.test(t) ? "male" : /\b(nu|women|female|girl|con gai)\b/.test(t) ? "female" : /\bunisex\b/.test(t) ? "unisex" : null;
  const color = COLOR_RULES.find(([, re]) => re.test(t))?.[0] ?? null;
  const chips = CHIP_RULES.filter(([, re]) => re.test(t)).map(([c]) => c);
  const price = parsePrice(t);
  const sources = /\b(chi|only)\b/.test(t) ? SOURCE_RULES.filter(([, re]) => re.test(t)).map(([s]) => s) : [];

  // Tinh chỉnh: câu ngắn không nêu danh mục mới → kế thừa ý định cũ, chỉ sửa trường thay đổi (B6)
  const refined = !!previous && !category;
  const base: Intent = refined ? { ...previous } : { keywords: [] };
  const intent: Intent = {
    ...base,
    category: category ?? base.category ?? null,
    gender: gender ?? base.gender ?? opts.profileGender ?? null,
    color: color ?? base.color ?? null,
    price_min: price.min ?? base.price_min ?? null,
    price_max: price.max ?? base.price_max ?? null,
    chips: [...new Set([...(refined ? (base.chips ?? []) : []), ...chips])],
    excluded_sources: base.excluded_sources ?? [],
    keywords: refined ? base.keywords : extractKeywords(message),
  };
  if (sources.length) (intent as Record<string, unknown>).only_sources = sources;
  if (refined && /\b(re hon|cheaper)\b/.test(t)) {
    if (intent.price_max) intent.price_max = Math.round((intent.price_max * 0.8) / 1000) * 1000;
    else intent.chips = [...new Set([...(intent.chips ?? []), "cheapest"])];
  }
  if (intent.chips?.includes("cheapest") && intent.chips.includes("premium")) {
    intent.chips = intent.chips.filter((c) => c !== (chips.includes("premium") ? "cheapest" : "premium"));
  }

  const en = opts.locale === "en";
  let clarify: ParseResult["clarify"] = null;
  if (!intent.category) {
    clarify = en
      ? { question: "What kind of item are you looking for?", quickReplies: ["Jacket", "T-shirt", "Pants", "Shoes"] }
      : { question: "Bạn đang tìm món gì?", quickReplies: ["Áo khoác", "Áo thun", "Quần", "Giày"] };
  } else if (!intent.gender && GENDERED.includes(intent.category as Category)) {
    clarify = en
      ? { question: "Is this for men or women?", quickReplies: ["Men", "Women", "Unisex"] }
      : { question: "Bạn tìm đồ nam hay nữ?", quickReplies: ["Nam", "Nữ", "Unisex"] };
  }
  return { intent, clarify, refined };
}
