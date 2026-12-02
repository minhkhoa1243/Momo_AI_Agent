/**
 * Personalized & rotating chat welcome suggestions.
 * - Zero robotic Mad-Libs string concatenation: every line is natural, editorial-grade phrasing.
 * - Filters out noisy, profane, debug, or non-fashion conversation history before inferring tastes.
 * - Excludes prompts already sitting in recent conversation history so suggestions stay fresh.
 * - Balances each 4-line set across personalized companion picks, full outfit styling,
 *   specific garment hunts, and cross-platform price/review comparisons.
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

type PromptKind = "item" | "outfit" | "compare" | "companion";

interface CuratedPrompt {
  id: string;
  kind: PromptKind;
  category: SuggestionCategory;
  gender?: "male" | "female" | "unisex";
  occasion?: string;
  /** Companion prompts specifically pair with a saved outfit in this occasion or complementary slot. */
  companionFor?: SuggestionCategory[];
  vi: string;
  en: string;
}

const FREQ_STORAGE_KEY = "momo:search-freq:v1";
const VISIT_SEED_KEY = "momo:welcome-visit-seed:v1";

const CURATED_POOL: CuratedPrompt[] = [
  // ---- Full outfit styling prompts ----
  {
    id: "outfit-coffee-men",
    kind: "outfit",
    category: "outfit",
    gender: "male",
    occasion: "date",
    vi: "Phối 1 set đồ nam đi cafe cuối tuần gọn gàng dưới 1.5 triệu",
    en: "Put together a clean coffee-date outfit for men under 1.5M",
  },
  {
    id: "outfit-office-men",
    kind: "outfit",
    category: "outfit",
    gender: "male",
    occasion: "work",
    vi: "Lên outfit đi làm tối giản cho nam, mặc thoáng cả ngày",
    en: "Build a breathable minimalist office outfit for men",
  },
  {
    id: "outfit-street-unisex",
    kind: "outfit",
    category: "outfit",
    gender: "unisex",
    occasion: "street",
    vi: "Gợi ý set streetwear local brand với quần ống rộng dưới 1.2 triệu",
    en: "Style a relaxed streetwear look with wide-leg trousers under 1.2M",
  },
  {
    id: "outfit-date-women",
    kind: "outfit",
    category: "outfit",
    gender: "female",
    occasion: "date",
    vi: "Phối outfit nữ đi hẹn hò thanh lịch, nhẹ nhàng dưới 1.5 triệu",
    en: "Style an effortless smart-casual date outfit for women under 1.5M",
  },
  {
    id: "outfit-office-women",
    kind: "outfit",
    category: "outfit",
    gender: "female",
    occasion: "work",
    vi: "Lên 1 set công sở nữ hiện đại không bị cứng, tầm 1 triệu",
    en: "Put together a modern women's office look around 1M",
  },
  {
    id: "outfit-korean-unisex",
    kind: "outfit",
    category: "outfit",
    gender: "unisex",
    occasion: "casual",
    vi: "Phối đồ kiểu Hàn Quốc dạo phố tông kem và nâu đất",
    en: "Build a Korean smart-casual street look in cream and earth tones",
  },

  // ---- Natural companion prompts linked to saved outfits (NO Mad-Libs!) ----
  {
    id: "comp-trousers-men",
    kind: "companion",
    category: "bottoms",
    gender: "male",
    occasion: "work",
    companionFor: ["tops", "outerwear", "shoes"],
    vi: "Tìm quần tây ống suông phối hợp với áo bạn đã lưu",
    en: "Find clean straight-leg trousers to pair with your saved shirts",
  },
  {
    id: "comp-shirts-men",
    kind: "companion",
    category: "tops",
    gender: "male",
    occasion: "work",
    companionFor: ["bottoms", "shoes", "outerwear"],
    vi: "Chọn áo sơ mi linen hoặc polo dệt kim phối cùng tủ đồ đã lưu",
    en: "Pick a relaxed linen shirt or knit polo to match your saved pieces",
  },
  {
    id: "comp-outerwear-men",
    kind: "companion",
    category: "outerwear",
    gender: "male",
    occasion: "casual",
    companionFor: ["tops", "bottoms"],
    vi: "Tìm áo khoác nhẹ hoặc overshirt khoác ngoài set đồ bạn đã lưu",
    en: "Find a clean overshirt or light jacket to layer over your saved look",
  },
  {
    id: "comp-shoes-men",
    kind: "companion",
    category: "shoes",
    gender: "male",
    occasion: "work",
    companionFor: ["tops", "bottoms", "outerwear"],
    vi: "Gợi ý giày loafer hoặc sneaker tối giản hoàn thiện outfit đã lưu",
    en: "Choose minimal loafers or white sneakers to finish your saved outfit",
  },
  {
    id: "comp-tops-women",
    kind: "companion",
    category: "tops",
    gender: "female",
    occasion: "date",
    companionFor: ["bottoms", "bags", "shoes"],
    vi: "Tìm áo kiểu hoặc cardigan mỏng dễ phối với đồ bạn đã lưu",
    en: "Find a soft knit top or blouse that pairs with your saved pieces",
  },
  {
    id: "comp-bags-women",
    kind: "companion",
    category: "bags",
    gender: "female",
    occasion: "date",
    companionFor: ["dresses", "tops", "bottoms"],
    vi: "Chọn túi xách tối giản hợp tông với outfit bạn đã lưu",
    en: "Pick a minimalist handbag to tie your saved outfit together",
  },
  {
    id: "comp-sneakers-unisex",
    kind: "companion",
    category: "shoes",
    gender: "unisex",
    occasion: "casual",
    companionFor: ["tops", "bottoms", "outerwear"],
    vi: "Tìm đôi sneaker dễ phối đồ với các món bạn vừa lưu",
    en: "Find versatile everyday sneakers that go with your saved pieces",
  },

  // ---- Specific contemporary garment hunts ----
  {
    id: "linen-shirt-men",
    kind: "item",
    category: "tops",
    gender: "male",
    occasion: "date",
    vi: "Áo sơ mi linen nam form thoáng màu trắng kem dưới 600k",
    en: "Relaxed cream or white linen shirt for men under 600k",
  },
  {
    id: "knit-polo-men",
    kind: "item",
    category: "tops",
    gender: "male",
    occasion: "work",
    vi: "Áo polo dệt kim nam lịch sự đi làm lẫn đi cafe dưới 500k",
    en: "Textured knit polo shirt for work and weekends under 500k",
  },
  {
    id: "boxy-tee-unisex",
    kind: "item",
    category: "tops",
    gender: "unisex",
    occasion: "casual",
    vi: "Áo thun cotton dày form boxy local brand đứng dáng",
    en: "Heavyweight boxy cotton tee from Vietnamese local brands",
  },
  {
    id: "raw-jeans-men",
    kind: "item",
    category: "bottoms",
    gender: "male",
    occasion: "casual",
    vi: "Quần jeans nam ống suông màu xanh wash hoặc đen dưới 900k",
    en: "Straight-leg washed indigo or black denim jeans under 900k",
  },
  {
    id: "pleated-trousers-men",
    kind: "item",
    category: "bottoms",
    gender: "male",
    occasion: "work",
    vi: "Quần tây nam xếp ly ống đứng hiện đại dưới 700k",
    en: "Modern pleated straight trousers for men under 700k",
  },
  {
    id: "wide-chinos-unisex",
    kind: "item",
    category: "bottoms",
    gender: "unisex",
    occasion: "casual",
    vi: "Quần kaki ống rộng màu be hoặc rêu dễ phối đồ",
    en: "Relaxed wide-leg chinos in beige or olive under 650k",
  },
  {
    id: "harrington-jacket-men",
    kind: "item",
    category: "outerwear",
    gender: "male",
    occasion: "casual",
    vi: "Áo khoác Harrington hoặc bomber tối giản nam dưới 800k",
    en: "Clean Harrington or minimalist bomber jacket under 800k",
  },
  {
    id: "structured-blazer-unisex",
    kind: "item",
    category: "outerwear",
    gender: "unisex",
    occasion: "work",
    vi: "Áo blazer phom relaxed mặc đi làm hay đi chơi đều hợp",
    en: "Relaxed-fit blazer that dresses up or down under 1.2M",
  },
  {
    id: "cardigan-women",
    kind: "item",
    category: "outerwear",
    gender: "female",
    occasion: "date",
    vi: "Áo cardigan len mỏng nữ tông kem hoặc xám dưới 550k",
    en: "Lightweight knit cardigan in cream or soft grey under 550k",
  },
  {
    id: "midi-slip-women",
    kind: "item",
    category: "dresses",
    gender: "female",
    occasion: "date",
    vi: "Đầm midi nữ tối giản đi hẹn hò hoặc đi tiệc nhẹ dưới 900k",
    en: "Minimalist midi dress for dinner dates or events under 900k",
  },
  {
    id: "linen-dress-women",
    kind: "item",
    category: "dresses",
    gender: "female",
    occasion: "casual",
    vi: "Váy linen dáng suông nữ mặc mát đi biển hoặc cuối tuần",
    en: "Breezy linen sundress for warm weekends under 750k",
  },
  {
    id: "penny-loafer-men",
    kind: "item",
    category: "shoes",
    gender: "male",
    occasion: "work",
    vi: "Giày penny loafer da mềm màu nâu đậm hoặc đen dưới 1.2 triệu",
    en: "Supple dark-brown or black leather penny loafers under 1.2M",
  },
  {
    id: "canvas-tote-unisex",
    kind: "item",
    category: "bags",
    gender: "unisex",
    occasion: "casual",
    vi: "Túi tote canvas đứng phom đựng vừa laptop 14 inch dưới 450k",
    en: "Structured canvas tote bag that fits a 14-inch laptop under 450k",
  },
  {
    id: "leather-crossbody-unisex",
    kind: "item",
    category: "bags",
    gender: "unisex",
    occasion: "street",
    vi: "Túi đeo chéo tối giản đi chơi hàng ngày dưới 600k",
    en: "Minimal everyday crossbody bag under 600k",
  },
  {
    id: "sunglasses-unisex",
    kind: "item",
    category: "accessories",
    gender: "unisex",
    occasion: "casual",
    vi: "Kính râm gọng acetate cổ điển đi nắng dưới 500k",
    en: "Classic acetate sunglasses for sunny days under 500k",
  },

  // ---- Cross-platform review & price comparison prompts ----
  {
    id: "compare-sneakers-unisex",
    kind: "compare",
    category: "shoes",
    gender: "unisex",
    occasion: "casual",
    vi: "So sánh giày sneaker trắng dưới 1 triệu nhiều đánh giá tốt nhất",
    en: "Compare top-rated white everyday sneakers under 1M across shops",
  },
  {
    id: "compare-hoodie-unisex",
    kind: "compare",
    category: "outerwear",
    gender: "unisex",
    occasion: "street",
    vi: "So sánh áo hoodie local brand dưới 700k theo đánh giá người mua",
    en: "Compare local brand hoodies under 700k by customer reviews",
  },
  {
    id: "compare-polo-men",
    kind: "compare",
    category: "tops",
    gender: "male",
    occasion: "work",
    vi: "So sánh giá và review áo polo nam đi làm dưới 450k giữa các sàn",
    en: "Compare prices and reviews for men's work polos under 450k",
  },
  {
    id: "compare-jeans-women",
    kind: "compare",
    category: "bottoms",
    gender: "female",
    occasion: "casual",
    vi: "So sánh quần jeans nữ ống rộng lưng cao đánh giá cao dưới 650k",
    en: "Compare high-waisted wide-leg women's jeans under 650k",
  },
];

const CATEGORY_SIGNALS: Array<[SuggestionCategory, RegExp]> = [
  ["outerwear", /\b(bomber|jacket|hoodie|blazer|cardigan|varsity|khoac|coat|gile|overshirt|harrington)\b/i],
  ["dresses", /\b(dress|dresses|vay|dam|midi|maxi|sundress)\b/i],
  ["bottoms", /\b(jean|jeans|quan|trouser|trousers|pants|cargo|short|shorts|skirt|chan vay|kaki|chino|chinos)\b/i],
  ["shoes", /\b(shoe|shoes|giay|sneaker|sneakers|loafer|loafers|boot|boots|sandal|dep|derby|oxford)\b/i],
  ["bags", /\b(bag|bags|tui|tote|balo|backpack|crossbody|clutch|handbag)\b/i],
  ["accessories", /\b(cap|hat|mu|non|kinh|sunglass|eyewear|necklace|day chuyen)\b/i],
  ["tops", /\b(shirt|tee|polo|top|tops|ao thun|so mi|ao phong|blouse|sweater|knit|linen)\b/i],
  ["outfit", /\b(outfit|phoi do|set do|style|styling|look)\b/i],
];

const NOISE_OR_PROFANITY_RE =
  /\b(cac|buoi|lon|dit|di me|du ma|dm|vcl|vl|cc|fuck|shit|bitch|asshole|penis|dick|porn|sex|supabase|\.env|api[_ ]?key|token|password|secret|da cho)\b/i;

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
    .replace(/\s+/g, " ")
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
  if (/\b(nam|men|male|mens)\b/.test(folded)) return "male";
  if (/\b(nu|women|female|womens|dress|vay|dam)\b/.test(folded)) return "female";
  return null;
}

function isCleanFashionSignal(text: string): boolean {
  const folded = foldText(text);
  if (folded.length < 4 || folded.length > 140) return false;
  if (NOISE_OR_PROFANITY_RE.test(folded)) return false;
  return detectCategory(folded) !== null;
}

function hashSeed(input: string, seed: number): number {
  let h = (2166136261 ^ (seed * 16777619)) >>> 0;
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return (h % 1000) / 1000;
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
  if (!isCleanFashionSignal(cleaned)) return loadSearchFrequency();
  const key = cleaned.slice(0, 80);
  const current = loadSearchFrequency();
  const prev = current[key];
  const next: SearchFrequencyMap = {
    ...current,
    [key]: { count: (prev?.count ?? 0) + 1, lastAt: Date.now() },
  };
  const entries = Object.entries(next)
    .filter(([k]) => isCleanFashionSignal(k))
    .sort((a, b) => b[1].lastAt - a[1].lastAt || b[1].count - a[1].count)
    .slice(0, 30);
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

function matchesRecentHistory(candidateText: string, recentFolded: string[]): boolean {
  const key = foldText(candidateText);
  if (!key) return false;
  const prefix = key.slice(0, 22);
  return recentFolded.some((h) => h === key || (prefix.length >= 16 && h.startsWith(prefix)) || (h.length >= 16 && key.startsWith(h)));
}

/**
 * Builds 4 fresh, editorial-grade chat suggestions that rotate on every visit (`visitSeed`)
 * and adapt naturally to clean fashion signals from search history + saved outfits.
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
  const savedCategories = new Set<SuggestionCategory>();
  let maleScore = 0;
  let femaleScore = 0;
  const now = Date.now();

  const bumpCategory = (cat: SuggestionCategory | null, weight: number) => {
    if (!cat) return;
    catScores.set(cat, (catScores.get(cat) ?? 0) + weight);
  };

  // 1. Clean fashion signals from search frequency (with 14-day recency decay so old clicks don't freeze taste)
  for (const [q, meta] of Object.entries(searchFrequency)) {
    if (!isCleanFashionSignal(q)) continue;
    const ageDays = Math.max(0, (now - (meta.lastAt || now)) / 86_400_000);
    const decay = Math.exp(-ageDays / 14);
    const w = (1.2 + Math.min(4, meta.count) * 0.85) * decay;
    bumpCategory(detectCategory(q), w);
    const g = detectGender(q);
    if (g === "male") maleScore += w;
    if (g === "female") femaleScore += w;
  }

  // 2. Clean fashion signals from recent conversation titles (ignoring profanity/debug/junk titles!)
  const recentCleanHistory: string[] = [];
  for (const rawTitle of historyTitles.slice(0, 18)) {
    const folded = foldText(rawTitle);
    if (folded) recentCleanHistory.push(folded);
    if (!isCleanFashionSignal(rawTitle)) continue;
    bumpCategory(detectCategory(rawTitle), 0.9);
    const g = detectGender(rawTitle);
    if (g === "male") maleScore += 0.7;
    if (g === "female") femaleScore += 0.7;
  }

  // 3. Signals from Saved Outfits
  for (const outfit of savedOutfits) {
    if (outfit.occasion) {
      occasionScores.set(outfit.occasion, (occasionScores.get(outfit.occasion) ?? 0) + 2.4);
    }
    for (const item of outfit.items) {
      const cat = detectCategory(item.slot || item.product?.category || item.product?.title || "");
      if (cat) {
        savedCategories.add(cat);
        bumpCategory(cat, 2.0);
      }
      const g = detectGender(item.product?.title || "");
      if (g === "male") maleScore += 1.2;
      if (g === "female") femaleScore += 1.2;
    }
  }

  const preferredGender: "male" | "female" | null =
    maleScore > femaleScore + 0.5 ? "male" : femaleScore > maleScore + 0.5 ? "female" : null;
  const hasSaved = savedOutfits.length > 0;
  const topCat = [...catScores.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
  const targetCompCat = topCat ? COMPLEMENT_CATEGORY[topCat] : null;

  // 4. Score every natural curated prompt
  const scored = CURATED_POOL.map((item) => {
    const text = locale === "en" ? item.en : item.vi;
    const isCompanion = item.kind === "companion";
    // Companion prompts only surface when the user actually has saved outfits!
    if (isCompanion && !hasSaved) {
      return { item, text, score: -999 };
    }
    let score = hashSeed(item.id, visitSeed) * 3.8;

    const catAff = catScores.get(item.category) ?? 0;
    const occAff = item.occasion ? (occasionScores.get(item.occasion) ?? 0) : 0;
    score += Math.min(catAff, 6) * 0.55 + Math.min(occAff, 5) * 0.65;

    if (targetCompCat && item.category === targetCompCat) {
      score += 0.9;
    }
    if (isCompanion && hasSaved) {
      const pairsWithSaved = item.companionFor?.some((c) => savedCategories.has(c)) ?? false;
      score += pairsWithSaved ? 3.2 : 1.6;
    }

    if (preferredGender) {
      if (item.gender === preferredGender) score += 2.1;
      else if (item.gender && item.gender !== "unisex") score -= 3.5;
      else score += 0.35;
    }

    // Strongly demote anything the user already searched recently so suggestions never feel stuck!
    if (matchesRecentHistory(text, recentCleanHistory)) {
      score -= 8.0;
    }

    return { item, text, score };
  })
    .filter((x) => x.score > -100)
    .sort((a, b) => b.score - a.score);

  const picked: string[] = [];
  const seenFolded = new Set<string>();
  const usedCategories = new Set<SuggestionCategory>();
  const usedKinds = new Map<PromptKind, number>();

  const tryTake = (entry: (typeof scored)[number], enforceDiversity: boolean): boolean => {
    const key = foldText(entry.text);
    if (!key || seenFolded.has(key)) return false;
    if (enforceDiversity) {
      if (usedCategories.has(entry.item.category)) return false;
      if (entry.item.kind === "outfit" && (usedKinds.get("outfit") ?? 0) >= 1) return false;
      if (entry.item.kind === "companion" && (usedKinds.get("companion") ?? 0) >= 1) return false;
      if (entry.item.kind === "compare" && (usedKinds.get("compare") ?? 0) >= 1) return false;
    }
    seenFolded.add(key);
    usedCategories.add(entry.item.category);
    usedKinds.set(entry.item.kind, (usedKinds.get(entry.item.kind) ?? 0) + 1);
    picked.push(entry.text);
    return true;
  };

  // Slot 1: Best personalized pick (saved-outfit companion if saved outfits exist, else top-affinity item/search)
  if (hasSaved) {
    const bestCompanion = scored.find((e) => e.item.kind === "companion");
    if (bestCompanion) tryTake(bestCompanion, true);
  }
  if (picked.length === 0 && scored[0]) {
    tryTake(scored[0], true);
  }

  // Slot 2: Ensure at least 1 full outfit styling idea in every empty state
  if ((usedKinds.get("outfit") ?? 0) === 0 && picked.length < count) {
    const bestOutfit = scored.find((e) => e.item.kind === "outfit");
    if (bestOutfit) tryTake(bestOutfit, true);
  }

  // Slot 3: Ensure at least 1 cross-platform comparison or distinct item pick
  if (picked.length < count) {
    const bestCompare = scored.find((e) => e.item.kind === "compare" && !usedCategories.has(e.item.category));
    if (bestCompare) tryTake(bestCompare, true);
  }

  // Fill remaining slots with diverse categories
  for (const entry of scored) {
    if (picked.length >= count) break;
    tryTake(entry, true);
  }
  for (const entry of scored) {
    if (picked.length >= count) break;
    tryTake(entry, false);
  }

  return picked.slice(0, count);
}
