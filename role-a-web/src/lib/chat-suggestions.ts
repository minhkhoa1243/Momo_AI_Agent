/**
 * Personalized & rotating chat welcome suggestions.
 * - Rotates a fresh set of 4 prompts on every visit / New Chat (`visitSeed`).
 * - Continuously improves ranking & generates tailored prompts from:
 *   1) Saved outfits & items (`SavedOutfit[]` — categories, occasions, brands, price band)
 *   2) User search frequency (`localStorage` query log + conversation history titles)
 */
import type { Locale } from "./i18n";
import type { SavedOutfit } from "./store/types";

export type SuggestionCategory =
  | "outerwear"
  | "tops"
  | "bottoms"
  | "dresses"
  | "shoes"
  | "bags"
  | "accessories"
  | "outfit";

export type SearchFrequencyMap = Record<string, { count: number; lastAt: number }>;

export interface SuggestionInput {
  locale: Locale;
  visitSeed: number;
  historyTitles?: string[];
  searchFrequency?: SearchFrequencyMap;
  savedOutfits?: SavedOutfit[];
  fallbackSamples?: string[];
  count?: number;
}

interface CuratedPrompt {
  id: string;
  category: SuggestionCategory;
  gender?: "male" | "female" | "unisex";
  occasion?: string;
  vi: string;
  en: string;
}

const FREQ_STORAGE_KEY = "momo:search-freq:v1";
const VISIT_SEED_KEY = "momo:welcome-visit-seed:v1";

const CURATED_POOL: CuratedPrompt[] = [
  {
    id: "bomber-men",
    category: "outerwear",
    gender: "male",
    occasion: "street",
    vi: "Áo khoác bomber nam dưới 500k, đánh giá cao",
    en: "Men's bomber jacket under 500k, well reviewed",
  },
  {
    id: "sneaker-women",
    category: "shoes",
    gender: "female",
    occasion: "casual",
    vi: "Giày sneaker trắng nữ bán chạy",
    en: "Best-selling white sneakers for women",
  },
  {
    id: "party-dress",
    category: "dresses",
    gender: "female",
    occasion: "party",
    vi: "Váy dự tiệc màu đỏ dưới 1 triệu",
    en: "Red party dress under 1 million",
  },
  {
    id: "jeans-men",
    category: "bottoms",
    gender: "male",
    occasion: "casual",
    vi: "Quần jean nam ống suông màu đen",
    en: "Men's straight black jeans",
  },
  {
    id: "varsity-street",
    category: "outerwear",
    gender: "unisex",
    occasion: "street",
    vi: "Áo khoác varsity local brand dưới 1 triệu",
    en: "Local brand varsity jacket under 1 million",
  },
  {
    id: "oxford-office",
    category: "tops",
    gender: "male",
    occasion: "work",
    vi: "Áo sơ mi công sở nam chống nhăn dưới 500k",
    en: "Men's wrinkle-free office shirt under 500k",
  },
  {
    id: "cargo-street",
    category: "bottoms",
    gender: "unisex",
    occasion: "street",
    vi: "Quần cargo túi hộp ống rộng streetwear",
    en: "Wide-leg streetwear cargo pants",
  },
  {
    id: "polo-smart",
    category: "tops",
    gender: "male",
    occasion: "work",
    vi: "Áo polo nam form đẹp đi làm dưới 400k",
    en: "Smart casual men's polo shirt under 400k",
  },
  {
    id: "loafer-leather",
    category: "shoes",
    gender: "male",
    occasion: "work",
    vi: "Giày loafer da nam đi làm, đánh giá cao",
    en: "Well-reviewed leather loafers for work",
  },
  {
    id: "tote-canvas",
    category: "bags",
    gender: "unisex",
    occasion: "casual",
    vi: "Túi tote vải canvas đi học, đi làm dưới 350k",
    en: "Canvas tote bag for school or work under 350k",
  },
  {
    id: "hoodie-chill",
    category: "outerwear",
    gender: "unisex",
    occasion: "casual",
    vi: "Áo hoodie nỉ form rộng local brand dưới 600k",
    en: "Oversized local brand hoodie under 600k",
  },
  {
    id: "midi-black",
    category: "dresses",
    gender: "female",
    occasion: "date",
    vi: "Váy midi đen đi hẹn hò dưới 800k",
    en: "Black midi dress for a date under 800k",
  },
  {
    id: "tee-basic",
    category: "tops",
    gender: "unisex",
    occasion: "casual",
    vi: "Áo thun cotton basic form rộng bán chạy",
    en: "Best-selling oversized basic cotton tee",
  },
  {
    id: "blazer-smart",
    category: "outerwear",
    gender: "unisex",
    occasion: "work",
    vi: "Áo blazer tối giản mặc đi làm dưới 1 triệu",
    en: "Minimalist office blazer under 1 million",
  },
  {
    id: "crossbody-bag",
    category: "bags",
    gender: "unisex",
    occasion: "street",
    vi: "Túi đeo chéo nam nữ đi chơi dưới 500k",
    en: "Everyday crossbody bag under 500k",
  },
  {
    id: "trousers-men",
    category: "bottoms",
    gender: "male",
    occasion: "work",
    vi: "Quần tây nam ống suông công sở dưới 600k",
    en: "Men's tailored straight trousers under 600k",
  },
];

const CATEGORY_SIGNALS: Array<[SuggestionCategory, RegExp]> = [
  ["outerwear", /\b(bomber|jacket|hoodie|blazer|cardigan|varsity|khoac|coat|gile)\b/i],
  ["dresses", /\b(dress|dresses|vay|dam|midi|maxi)\b/i],
  ["bottoms", /\b(jean|jeans|quan|trouser|pants|cargo|short|shorts|skirt|chan vay|kaki)\b/i],
  ["shoes", /\b(shoe|shoes|giay|sneaker|sneakers|loafer|boot|boots|sandal|dep)\b/i],
  ["bags", /\b(bag|bags|tui|tote|balo|backpack|crossbody|clutch|wallet|vi da)\b/i],
  ["accessories", /\b(cap|hat|mu|non|belt|that lung|kinh|sunglass)\b/i],
  ["tops", /\b(shirt|tee|polo|top|ao thun|so mi|ao phong|blouse|sweater)\b/i],
];

const CATEGORY_LABELS: Record<SuggestionCategory, { vi: string; en: string }> = {
  outerwear: { vi: "Áo khoác", en: "Outerwear" },
  tops: { vi: "Áo thun & sơ mi", en: "Tops & shirts" },
  bottoms: { vi: "Quần dài & jean", en: "Jeans & trousers" },
  dresses: { vi: "Váy đầm", en: "Dresses" },
  shoes: { vi: "Giày sneaker & da", en: "Sneakers & shoes" },
  bags: { vi: "Túi xách & balo", en: "Bags & totes" },
  accessories: { vi: "Phụ kiện", en: "Accessories" },
  outfit: { vi: "Outfit", en: "Outfits" },
};

const COMPLEMENT_CATEGORY: Record<SuggestionCategory, SuggestionCategory> = {
  outerwear: "bottoms",
  tops: "bottoms",
  bottoms: "tops",
  dresses: "bags",
  shoes: "outerwear",
  bags: "shoes",
  accessories: "tops",
  outfit: "outerwear",
};

function foldText(input: string): string {
  return input
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

const CANONICAL_CATEGORIES = new Set<SuggestionCategory>([
  "outerwear",
  "tops",
  "bottoms",
  "dresses",
  "shoes",
  "bags",
  "accessories",
  "outfit",
]);

function detectCategory(text: string): SuggestionCategory | null {
  const folded = foldText(text);
  if (CANONICAL_CATEGORIES.has(folded as SuggestionCategory)) {
    return folded as SuggestionCategory;
  }
  for (const [cat, re] of CATEGORY_SIGNALS) {
    if (re.test(folded)) return cat;
  }
  return null;
}

function detectGender(text: string): "male" | "female" | null {
  const folded = ` ${foldText(text).replace(/['’]s\b/g, "")} `;
  if (/\b(nam|men|male)\b/.test(folded)) return "male";
  if (/\b(nu|women|female|dress|vay|dam)\b/.test(folded)) return "female";
  return null;
}

function hashSeed(input: string, seed: number): number {
  let h = (2166136261 ^ (seed * 16777619)) >>> 0;
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return (h % 1000) / 1000;
}

function formatBudgetShort(vnd: number, locale: Locale): string {
  const rounded = Math.max(300_000, Math.min(2_000_000, Math.round(vnd / 100_000) * 100_000));
  if (rounded >= 1_000_000) {
    const m = rounded / 1_000_000;
    const num = Number.isInteger(m) ? String(m) : m.toFixed(1);
    return locale === "en" ? `under ${num}M` : `dưới ${num} triệu`;
  }
  return locale === "en" ? `under ${Math.round(rounded / 1000)}k` : `dưới ${Math.round(rounded / 1000)}k`;
}

export function loadSearchFrequency(): SearchFrequencyMap {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(FREQ_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === "object" ? (parsed as SearchFrequencyMap) : {};
  } catch {
    return {};
  }
}

export function recordSearchFrequency(query: string): SearchFrequencyMap {
  if (typeof window === "undefined") return {};
  const cleaned = query.trim().replace(/\s+/g, " ");
  if (cleaned.length < 2) return loadSearchFrequency();
  const key = cleaned.slice(0, 80);
  const current = loadSearchFrequency();
  const prev = current[key];
  const next: SearchFrequencyMap = {
    ...current,
    [key]: { count: (prev?.count ?? 0) + 1, lastAt: Date.now() },
  };
  // Keep top 40 entries by recency/count so localStorage stays compact
  const entries = Object.entries(next)
    .sort((a, b) => b[1].count - a[1].count || b[1].lastAt - a[1].lastAt)
    .slice(0, 40);
  const trimmed = Object.fromEntries(entries);
  try {
    window.localStorage.setItem(FREQ_STORAGE_KEY, JSON.stringify(trimmed));
  } catch {
    /* ignore storage quota errors */
  }
  return trimmed;
}

export function nextVisitSeed(): number {
  if (typeof window === "undefined") return 1;
  try {
    const prev = Number(window.sessionStorage.getItem(VISIT_SEED_KEY) || "0");
    const next = (Number.isFinite(prev) ? prev : 0) + 1 + Math.floor(Math.random() * 7);
    window.sessionStorage.setItem(VISIT_SEED_KEY, String(next));
    return next;
  } catch {
    return Math.floor(Math.random() * 10_000) + 1;
  }
}

/**
 * Builds 4 chat suggestions that rotate on every visit (`visitSeed`)
 * and adapt to user search frequency + saved outfits.
 */
export function buildChatSuggestions(input: SuggestionInput): string[] {
  const {
    locale,
    visitSeed,
    historyTitles = [],
    searchFrequency = {},
    savedOutfits = [],
    count = 4,
  } = input;

  const catScores = new Map<SuggestionCategory, number>();
  const occasionScores = new Map<string, number>();
  let maleScore = 0;
  let femaleScore = 0;
  const savedPrices: number[] = [];

  const bumpCategory = (cat: SuggestionCategory | null, weight: number) => {
    if (!cat) return;
    catScores.set(cat, (catScores.get(cat) ?? 0) + weight);
  };

  // 1. Signals from explicit search frequency (strongest weight for repeated searches)
  for (const [q, meta] of Object.entries(searchFrequency)) {
    const w = 1.5 + Math.min(5, meta.count) * 1.1;
    bumpCategory(detectCategory(q), w);
    const g = detectGender(q);
    if (g === "male") maleScore += w;
    if (g === "female") femaleScore += w;
  }

  // 2. Signals from past conversation titles
  for (const title of historyTitles.slice(0, 20)) {
    bumpCategory(detectCategory(title), 1.0);
    const g = detectGender(title);
    if (g === "male") maleScore += 0.8;
    if (g === "female") femaleScore += 0.8;
  }

  // 3. Signals from Saved Outfits (categories, occasions, average item budget)
  for (const outfit of savedOutfits) {
    if (outfit.occasion) {
      occasionScores.set(outfit.occasion, (occasionScores.get(outfit.occasion) ?? 0) + 2.5);
    }
    for (const item of outfit.items) {
      const cat = detectCategory(item.slot || item.product?.category || item.product?.title || "");
      bumpCategory(cat, 2.2);
      if (item.product?.price && item.product.price > 0) {
        savedPrices.push(item.product.price);
      }
      const g = detectGender(item.product?.title || "");
      if (g === "male") maleScore += 1.0;
      if (g === "female") femaleScore += 1.0;
    }
  }

  const preferredGender: "male" | "female" | null =
    maleScore > femaleScore + 0.5 ? "male" : femaleScore > maleScore + 0.5 ? "female" : null;

  const avgSavedPrice =
    savedPrices.length > 0 ? savedPrices.reduce((a, b) => a + b, 0) / savedPrices.length : null;

  const picked: string[] = [];
  const seenFolded = new Set<string>();
  const addPrompt = (text: string) => {
    const key = foldText(text);
    if (!key || seenFolded.has(key)) return;
    seenFolded.add(key);
    picked.push(text);
  };

  // 4. Generate up to 1 tailored dynamic prompt when user has saved outfits or frequent searches
  const topCategories = [...catScores.entries()].sort((a, b) => b[1] - a[1]);
  if (topCategories.length > 0) {
    const [topCat] = topCategories[0];
    const targetCat = visitSeed % 2 === 0 ? topCat : COMPLEMENT_CATEGORY[topCat];
    const label = CATEGORY_LABELS[targetCat][locale];
    const genderTag =
      preferredGender === "male"
        ? locale === "en"
          ? "for men "
          : "nam "
        : preferredGender === "female"
          ? locale === "en"
            ? "for women "
            : "nữ "
          : "";
    const budgetText = avgSavedPrice ? ` ${formatBudgetShort(avgSavedPrice * 1.25, locale)}` : "";
    const suffix =
      savedOutfits.length > 0 && visitSeed % 2 === 1
        ? locale === "en"
          ? "to match your saved style"
          : "phối hợp với outfit đã lưu"
        : locale === "en"
          ? "top rated"
          : "đánh giá cao";

    const dynamicPrompt =
      locale === "en"
        ? `${label} ${genderTag}${budgetText}, ${suffix}`.replace(/\s+/g, " ").replace(" ,", ",").trim()
        : `${label} ${genderTag}${budgetText}, ${suffix}`.replace(/\s+/g, " ").replace(" ,", ",").trim();

    addPrompt(dynamicPrompt);
  }

  // 5. Rank curated pool using affinity (saved + frequency) + per-visit seeded rotation
  const rankedPool = CURATED_POOL.map((item) => {
    const catAffinity = catScores.get(item.category) ?? 0;
    const occAffinity = item.occasion ? (occasionScores.get(item.occasion) ?? 0) : 0;
    const genderBonus =
      preferredGender && item.gender === preferredGender
        ? 1.8
        : preferredGender && item.gender && item.gender !== "unisex" && item.gender !== preferredGender
          ? -1.2
          : 0.2;
    // Rotation jitter ensures every new visit surfaces fresh combinations while preserving personalization
    const rotation = hashSeed(item.id, visitSeed) * 4.2;
    return {
      item,
      score: catAffinity * 0.75 + occAffinity * 0.6 + genderBonus + rotation,
    };
  }).sort((a, b) => b.score - a.score);

  const usedCategories = new Set<SuggestionCategory>();
  for (const { item } of rankedPool) {
    if (picked.length >= count) break;
    // Prefer category diversity across the 4 cards
    if (usedCategories.has(item.category) && picked.length < count - 1) continue;
    usedCategories.add(item.category);
    addPrompt(locale === "en" ? item.en : item.vi);
  }

  // Fill any remaining slots if diversity pass skipped duplicates
  for (const { item } of rankedPool) {
    if (picked.length >= count) break;
    addPrompt(locale === "en" ? item.en : item.vi);
  }

  return picked.slice(0, count);
}
