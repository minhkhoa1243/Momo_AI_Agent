/**
 * Ghép dữ liệu thật (agent B, combo C, outfit đã lưu trên Supabase) với bộ UI Style Studio (apps/web/outfit-ui).
 * Toàn bộ là hàm thuần → test được. Thứ tự lớp theo luật giải phẫu trong UI_ARCHITECTURE_AND_RULES.md §3:
 *   nón 10 → kính/dây chuyền 20 → áo 30 → túi 40 (rail trái) → quần 50 → giày 60.
 */
import type { OutfitItemData, OutfitSlot, TileTier } from "@/components/style-studio/outfit-ui";
import type { CandidateProduct, Combo, ComboItem, ProductCutoutResponse, StylingTheme } from "@/lib/contracts/outfit";
import { buyUrl, productSlot, type Category, type ProductCard } from "@/lib/contracts/product";
import { FALLBACK_CATALOG, OUTFIT_STYLES, getItemsByKind, getItemsBySubkind, resolveItemImage, type GarmentItem, type ItemSubkind } from "./outfit-catalog";

export const LAYER_SPEC: Record<ItemSubkind, { slotId: string; layer: number; placement: "center" | "side-left"; tileTier: TileTier; label: string; weight: number; removable: boolean }> = {
  hat: { slotId: "hat", layer: 10, placement: "center", tileTier: "hat", label: "Nón", weight: 0.36, removable: true },
  eyewear: { slotId: "eyewear", layer: 20, placement: "center", tileTier: "eyewear", label: "Kính râm", weight: 0.2, removable: true },
  necklace: { slotId: "necklace", layer: 20, placement: "center", tileTier: "eyewear", label: "Dây chuyền", weight: 0.2, removable: true },
  top: { slotId: "top", layer: 30, placement: "center", tileTier: "top", label: "Áo", weight: 1.18, removable: false },
  bag: { slotId: "bag", layer: 40, placement: "side-left", tileTier: "bag", label: "Túi xách", weight: 0.85, removable: true },
  outerwear: { slotId: "outerwear", layer: 35, placement: "center", tileTier: "top", label: "Áo khoác", weight: 1.18, removable: true },
  skirt: { slotId: "bottom", layer: 50, placement: "center", tileTier: "bottom", label: "Chân váy", weight: 1.25, removable: true },
  full_body: { slotId: "full_body", layer: 43, placement: "center", tileTier: "bottom", label: "Đầm / đồ liền", weight: 1.6, removable: true },
  bottom: { slotId: "bottom", layer: 50, placement: "center", tileTier: "bottom", label: "Quần", weight: 1.3, removable: false },
  shoes: { slotId: "shoes", layer: 60, placement: "center", tileTier: "shoes", label: "Giày", weight: 0.5, removable: false },
};

const SUBKINDS = Object.keys(LAYER_SPEC) as ItemSubkind[];

/** Danh mục của B/C (Category) ↔ loại món của Style Studio (ItemSubkind). */
export const SUBKIND_TO_CATEGORY: Record<ItemSubkind, Category> = {
  hat: "accessories", eyewear: "accessories", necklace: "accessories", top: "tops", bag: "bags", bottom: "bottoms", shoes: "shoes", outerwear: "outerwear", full_body: "dresses", skirt: "dresses",
};

/** slot UI ("top", "gap-top"…) → danh mục gửi cho /api/search. */
export function slotToCategory(slotOrZone: string): Category | undefined {
  if (slotOrZone === "gap-top") return "accessories";
  return (SUBKIND_TO_CATEGORY as Record<string, Category>)[slotOrZone];
}

export function inferSubkind(text: string, category: string | null | undefined, fallback?: string): ItemSubkind {
  const t = text.toLowerCase();
  const cat = (category ?? "").toLowerCase();
  if (cat === "outerwear") return "outerwear";
  if (cat === "dresses") return productSlot({ title: text, category }) === "bottom" ? "skirt" : "full_body";
  if (/(nón|mũ|\bcap\b|beanie|bucket|\bhat\b)/.test(t)) return "hat";
  if (/(kính|sunglass|eyewear|gọng)/.test(t)) return "eyewear";
  if (/(dây chuyền|vòng cổ|necklace|pendant)/.test(t)) return "necklace";
  if (cat === "bags" || /(túi|balo|backpack|tote|crossbody|\bbag\b)/.test(t)) return "bag";
  if (cat === "shoes" || /(giày|sneaker|boot|loafer|sandal|dép|\bshoes?\b)/.test(t)) return "shoes";
  if (cat === "bottoms" || /(quần|jeans|denim|trouser|short|\bpants?\b|kaki|chino|chân váy|skirt)/.test(t)) return "bottom";
  if (cat === "tops") return "top";
  if (fallback && (SUBKINDS as string[]).includes(fallback)) return fallback as ItemSubkind;
  if (cat === "accessories") return "hat";
  return "top";
}

const MULTIPACK_GARMENT_RE =
  /\b(?:combo\s*[2-9]\d*|set\s*[2-9]\d*\s*(?:ao|quan|vay|doi|chiec|cai|mon)|set\s*(?:bo|do|ao\s+quan|quan\s+ao|2\s*mon)|bo\s+vest|bo\s+do|do\s+bo|bo\s+quan\s+ao|pijama|pyjama|lo\s*[2-9]\d*|hop\s*[2-9]\d*|pack\s*(?:of\s*)?[2-9]\d*|mua\s*\d+\s*tang\s*\d+|do\s+choi|mo\s+hinh|mini\s+brands?|zuru)\b/;
const PACKAGED_GARMENT_RE =
  /\b(?:hop\s+qua|qua\s+tang|tang\s+kem\s+hop|gap\s+san|dong\s+hop|gift\s*box|gift\s*set)\b/;
const NON_STAGE_ACCESSORY_RE =
  /\b(?:that\s+lung|day\s+nit|belts?|vi\s+da|vi\s+nam|vi\s+nu|vi\s+cam\s+tay|wallets?|card\s*holders?|tat\s+chan|vo\s+chan|tat\s+co|socks?|ca\s+vat|necktie|bow\s*tie|do\s+lot|quan\s+lot|boxer|briefs?|dong\s+ho|watches?|nuoc\s+hoa|perfume|moc\s+khoa|keychain|gang\s+tay|gloves?)\b/;
const HEADWEAR_RE = /\b(?:mu|non|caps?|beanies?|bucket|hats?|berets?|visors?)\b/;
const EYEWEAR_RE = /\b(?:kinh|sunglass\w*|eyewear|gong\s+kinh)\b/;
const NECKLACE_RE = /\b(?:day\s+chuyen|vong\s+co|necklaces?|pendants?|chokers?)\b/;

export const CURRENT_CUTOUT_MARKER = "/product-cutouts/v4-";

export function isCurrentCutoutUrl(url: string | null | undefined): boolean {
  return typeof url === "string" && url.includes(CURRENT_CUTOUT_MARKER);
}

/** Keep the same state reference when a cached response changes nothing. */
export function applySlotCutouts(
  slots: OutfitSlot[],
  resultFor: (slot: OutfitSlot) => ProductCutoutResponse | undefined,
): OutfitSlot[] {
  let changed = false;
  const next = slots.map((slot) => {
    const result = resultFor(slot);
    if (!result?.image_url) return slot;
    const renderAsPair = result.render_as_pair ?? slot.item.renderAsPair;
    if (result.image_url === slot.item.image && renderAsPair === slot.item.renderAsPair) return slot;
    changed = true;
    return {
      ...slot,
      item: {
        ...slot.item,
        originalImage: slot.item.originalImage || slot.item.image,
        image: result.image_url,
        renderAsPair,
      },
    };
  });
  return changed ? next : slots;
}

function foldStudioText(text: string): string {
  return text.toLowerCase().replace(/đ/g, "d").normalize("NFD").replace(/\p{Diacritic}/gu, "").replace(/[^a-z0-9]+/g, " ").trim();
}

export function isStudioGarment(title: string, category?: string | null, expectedSlot?: string): boolean {
  const name = foldStudioText(title);
  if (MULTIPACK_GARMENT_RE.test(name) || PACKAGED_GARMENT_RE.test(name)) return false;

  const slotNorm = (expectedSlot ?? "").toLowerCase();
  const catNorm = (category ?? "").toLowerCase();

  // Strictly block belts, wallets, socks, ties, watches, etc. from ever landing in upper head/neck slots!
  if (
    slotNorm === "hat" ||
    slotNorm === "eyewear" ||
    slotNorm === "necklace" ||
    slotNorm === "accessories" ||
    slotNorm === "gap-top" ||
    catNorm === "accessories"
  ) {
    if (NON_STAGE_ACCESSORY_RE.test(name)) return false;
    if (slotNorm === "hat") return HEADWEAR_RE.test(name);
    if (slotNorm === "eyewear") return EYEWEAR_RE.test(name);
    if (slotNorm === "necklace") return NECKLACE_RE.test(name);
    return HEADWEAR_RE.test(name) || EYEWEAR_RE.test(name) || NECKLACE_RE.test(name);
  }

  if (slotNorm !== "shoes" && inferSubkind(title, category) !== "shoes") return true;
  const cleaning = /\b(?:khan giay|khan uot|giay uot|giay lau|khan lau|ve sinh (?:giay|sneakers?)|lot giay|day giay|tu truyen|hoi ky|tissues?|wet wipes?|shoe cleaner|shoe cleaning|(?:shoe|sneaker) wipes)\b/;
  return !cleaning.test(name) && /\b(?:giay|dep|sneakers?|trainers?|boots?|loafers?|sandals?|shoes?|heels?|derby|oxford)\b/.test(name);
}

/** Loại món của 1 item đang hiện (ưu tiên nhãn đã gắn lúc tạo). */
export function subkindOf(item: OutfitItemData): ItemSubkind {
  const s = item.productMeta?.extra?.subkind;
  return typeof s === "string" && (SUBKINDS as string[]).includes(s) ? (s as ItemSubkind) : inferSubkind(`${item.name} ${item.brand}`, null);
}

export function formatVnd(price: number): string {
  return Number.isFinite(price) && price > 0 ? `${Math.round(price).toLocaleString("vi-VN")} ₫` : "";
}

/** Giá dạng chữ của catalog demo ("890.000 ₫") → số. */
export function parseVnd(text: string | undefined): number | undefined {
  const digits = (text ?? "").replace(/\D/g, "");
  return digits ? Number(digits) : undefined;
}

export function toSlot(item: OutfitItemData, subkind: ItemSubkind = subkindOf(item)): OutfitSlot {
  const s = LAYER_SPEC[subkind];
  return { slotId: s.slotId, layer: s.layer, placement: s.placement, tileTier: s.tileTier, label: s.label, weight: s.weight, removable: s.removable, item };
}

// ---------- Catalog demo (ảnh cutout có sẵn, KHÔNG có link mua) ----------

export function catalogToUi(item: GarmentItem): OutfitItemData {
  return {
    id: item.id,
    name: item.name,
    brand: item.brand,
    image: resolveItemImage(item.image),
    backImage: item.backImage ? resolveItemImage(item.backImage) : undefined,
    renderAsPair: item.renderAsPair,
    imageFilter: item.imageFilter,
    iconHint: item.subkind === "hat" || item.subkind === "eyewear" || item.subkind === "necklace" || item.subkind === "bag" ? item.subkind : "garment",
    productMeta: { price: item.price, priceAmount: parseVnd(item.price), extra: { subkind: item.subkind, source: "demo" } },
  };
}

const pick = <T,>(list: T[], i: number) => list[((i % list.length) + list.length) % list.length];

/** Outfit demo theo style (giống apps/web): áo + quần + giày, thêm nón/kính/túi tùy style. */
export function buildDemoSlots(styleIndex: number): OutfitSlot[] {
  const idx = ((styleIndex % OUTFIT_STYLES.length) + OUTFIT_STYLES.length) % OUTFIT_STYLES.length;
  const by = (k: ItemSubkind) => getItemsBySubkind(FALLBACK_CATALOG, k);
  const items: GarmentItem[] = [pick(getItemsByKind(FALLBACK_CATALOG, "top"), idx), pick(getItemsByKind(FALLBACK_CATALOG, "bottom"), idx), pick(getItemsByKind(FALLBACK_CATALOG, "shoes"), idx)];
  if (idx === 1 || idx === 3) items.push(pick(by("hat"), 0));
  if (idx === 3 || idx === 4) items.push(pick(by("eyewear"), 0));
  if (idx === 2 || idx === 4) items.push(pick(by("bag"), 0));
  return items.reduce<OutfitSlot[]>((slots, garment) => upsertSlot(slots, toSlot(catalogToUi(garment))), []);
}

// ---------- Sản phẩm thật từ B (/api/search) và C (/api/outfit/compose) ----------

const PLACEHOLDER_IMG_RE = /(?:^|\.|\/\/)(?:placehold\.co|via\.placeholder\.com|dummyimage\.com)\b/i;

/** Kiểm tra ảnh sản phẩm có phải ảnh thật dùng được cho Style Studio (loại ảnh placeholder). */
export function isUsableProductImage(url: string | null | undefined): boolean {
  if (!url) return false;
  const trimmed = url.trim();
  if (!trimmed || PLACEHOLDER_IMG_RE.test(trimmed)) return false;
  return /^https?:\/\//i.test(trimmed) || trimmed.startsWith("/");
}

/** Lọc ưu tiên sản phẩm có ảnh thật chất lượng dùng được (không lấy thẻ placehold.co). */
export function filterUsableProducts<T extends { images?: string[] }>(items: T[]): T[] {
  return items.filter((item) => isUsableProductImage(item.images?.[0]));
}

export interface StudioSuggestion {
  combo: Combo;
  slots: OutfitSlot[];
  stylingTheme?: StylingTheme;
  stylingLabel?: string;
}

export function studioSuggestions(
  base: OutfitSlot[], locked: ReadonlySet<string>, combos: Combo[], unavailableSlots: string[] = [],
  emptySlots: ReadonlySet<string> = new Set(),
): StudioSuggestion[] {
  const options: StudioSuggestion[] = [];
  const signatures = new Set<string>();
  const unavailable = new Set(unavailableSlots);
  for (const combo of combos) {
    const queue = new Map<Category, OutfitSlot[]>();
    for (const slot of base) {
      const extraCat = (slot.item.productMeta?.extra as { category?: Category } | undefined)?.category;
      const category = (locked.has(slot.slotId) && extraCat) ? extraCat : SUBKIND_TO_CATEGORY[subkindOf(slot.item)];
      const group = queue.get(category) ?? [];
      group.push(slot);
      queue.set(category, group);
    }
    const replacements = new Map<string, OutfitSlot>();
    const retained = new Set<string>();
    let reused = false;
    for (const item of combo.items) {
      const group = queue.get(item.slot);
      const index = group?.findIndex((slot) => item.source_item?.id
        ? slot.slotId === item.source_item.id
        : locked.has(slot.slotId) === item.locked) ?? -1;
      const target = index >= 0 ? group?.splice(index, 1)[0] : undefined;
      if (target && item.locked) {
        retained.add(target.slotId);
        if (item.product && !locked.has(target.slotId)) reused = true;
      }
      if (!target || item.locked || !item.product ||
          !isStudioGarment(item.product.title, item.product.category, target.slotId) ||
          !isUsableProductImage(item.product.images?.[0])) continue;
      const subkind = subkindOf(target.item);
      const replacement = candidateToUi(item.product, subkind);
      if (toSlot(replacement).slotId !== target.slotId) continue;
      replacements.set(target.slotId, toSlot(replacement));
    }
    if (!replacements.size && !reused) continue;
    const slots = base.filter((slot) => !unavailable.has(slot.slotId) &&
      (replacements.has(slot.slotId) || (!emptySlots.has(slot.slotId) && retained.has(slot.slotId))))
      .map((slot) => replacements.get(slot.slotId) ?? slot);
    const signature = JSON.stringify(slots.map((slot) => [slot.slotId, slot.item.id]));
    if (signatures.has(signature)) continue;
    signatures.add(signature);
    options.push({ combo, slots });
  }
  return options;
}

export function scopedStudioSuggestions(combos: Combo[], theme: StylingTheme, label?: string | null): StudioSuggestion[] {
  const results: StudioSuggestion[] = [];
  for (const combo of combos) {
    const slots = combo.items.flatMap(({ slot, product }) => {
      const image = product?.images.find(isUsableProductImage);
      if (!product || !image || !Number.isSafeInteger(product.price) || product.price <= 0 ||
          !isStudioGarment(product.title, product.category) || product.category !== slot) {
        return [];
      }
      const item = candidateToUi({ ...product, images: [image, ...product.images.filter((url) => url !== image)] });
      return [primaryGarmentSlot(item)];
    });
    const ids = new Set(slots.map(({ slotId }) => slotId));
    if (ids.size !== combo.items.length || !["top", "bottom", "shoes"].every((id) => ids.has(id))) continue;
    if (combo.outfit_total !== undefined && outfitTotal(slots) !== combo.outfit_total) continue;
    results.push({ combo, slots, stylingTheme: theme, ...(label ? { stylingLabel: label } : {}) });
  }
  return results;
}

type ProductLike = Pick<ProductCard, "id" | "source" | "title" | "price" | "url"> &
  Partial<Pick<ProductCard, "brand" | "category" | "slot" | "images" | "affiliate_url" | "currency" | "shop_name" | "why_recommended" | "attributes" | "rating" | "sold_count">>;

export function productToUi(p: ProductLike, fallbackSlot?: string): OutfitItemData {
  const canonical = productSlot(p);
  const subkind = canonical === "bottom" && p.category === "dresses" ? "skirt" :
    canonical && canonical !== "accessory" ? canonical : inferSubkind(p.title, p.category, fallbackSlot);
  const link = buyUrl({ url: p.url ?? "", affiliate_url: p.affiliate_url ?? null });
  const attrs = (p.attributes ?? {}) as Record<string, unknown>;
  const preCutout =
    typeof attrs.cutout_url === "string" &&
    isUsableProductImage(attrs.cutout_url) &&
    isCurrentCutoutUrl(attrs.cutout_url)
      ? attrs.cutout_url
      : undefined;
  const cleanShot = typeof attrs.studio_clean_image === "string" && isUsableProductImage(attrs.studio_clean_image) ? attrs.studio_clean_image : undefined;
  const gallery = Array.isArray(attrs.gallery_images)
    ? attrs.gallery_images.filter((u): u is string => typeof u === "string" && isUsableProductImage(u))
    : (p.images ?? []).filter((u) => isUsableProductImage(u));
  const rawPrimary = gallery[0] ?? p.images?.[0];
  const primaryImage = preCutout || cleanShot || rawPrimary || "";
  const renderAsPair =
    typeof attrs.render_as_pair === "boolean" ? attrs.render_as_pair : subkind === "shoes";
  const itemGender = typeof attrs.gender === "string" ? attrs.gender.toLowerCase() : undefined;
  const itemColor = typeof attrs.color === "string" ? attrs.color.toLowerCase() : undefined;
  const itemStyle = typeof attrs.style === "string" ? attrs.style.toLowerCase() : undefined;
  return {
    id: p.id,
    name: p.title,
    brand: p.brand || p.shop_name || p.source.toUpperCase(),
    image: primaryImage,
    originalImage: rawPrimary,
    renderAsPair,
    iconHint: subkind === "hat" || subkind === "eyewear" || subkind === "necklace" || subkind === "bag" ? subkind : "garment",
    productMeta: {
      price: formatVnd(p.price),
      priceAmount: p.price,
      currency: p.currency || "VND",
      sku: p.id,
      buyUrl: link || undefined,
      description: p.why_recommended ?? undefined,
      extra: {
        source: p.source,
        category: p.category ?? SUBKIND_TO_CATEGORY[subkind],
        subkind,
        gender: itemGender,
        color: itemColor,
        style: itemStyle,
        rating: typeof p.rating === "number" ? p.rating : undefined,
        soldCount: typeof p.sold_count === "number" ? p.sold_count : undefined,
        candidateUrls: gallery.slice(0, 5),
        scope: Object.fromEntries(["category", "subcategory", "source_category", "tags", "gender", "age_group", "audience"].map((key) => [key, attrs[key]])),
      },
    },
  };
}

/** Search cards keep their catalog category, but an incoming jacket occupies the main top slot. */
export function chatSeedSlot(product: ProductCard): OutfitSlot {
  let item = productToUi(product);
  if (!productSlot(product)) {
    const terms = foldStudioText([product.category, product.title, product.attributes?.tags].join(" "));
    const category = /\b(?:giay|dep|sneakers?|loafers?|boots?|sandals?|footwear|shoes?)\b/.test(terms) ? "shoes"
      : /\b(?:chan vay|skirts?|vay)\b/.test(terms) ? "dresses"
      : /\b(?:quan|pants|trousers?|shorts?|jeans?|bottoms?)\b/.test(terms) ? "bottoms"
      : /\b(?:ao khoac|jackets?|hoodies?|cardigans?|blazers?|vests?|outerwear)\b/.test(terms) ? "outerwear"
      : undefined;
    if (category) {
      const title = category === "dresses" && !/\b(?:chan vay|skirts?)\b/.test(foldStudioText(product.title))
        ? { ...product, slot: "bottom" as const, category: "bottoms" }
        : { ...product, category };
      item = productToUi(title);
    }
  }
  return primaryGarmentSlot(item);
}

function primaryGarmentSlot(item: OutfitItemData): OutfitSlot {
  const slot = toSlot(item);
  const placement = slot.slotId === "outerwear" ? { ...toSlot(item, "top"), label: slot.label } : slot;
  return { ...placement, preserveProductOnCutoutFailure: true };
}

export function candidateToUi(p: CandidateProduct, fallbackSlot?: string): OutfitItemData {
  return productToUi({ ...p, url: p.url ?? "", brand: p.brand ?? undefined, category: p.category }, fallbackSlot);
}

// ---------- Lưu outfit (bảng outfits) ↔ slot ----------

/** Thông tin chỉ UI cần để dựng lại đúng món (ảnh sau, filter màu, đôi giày…) — cất trong product.attributes. */
interface StudioAttrs {
  subkind: ItemSubkind;
  brand: string;
  backImage?: string;
  originalImage?: string;
  imageFilter?: string;
  renderAsPair?: boolean;
  catalogId?: string;
}

const savableUrl = (u: string | undefined) => (u && (/^https?:\/\//i.test(u) || /^\/(?![/\\])/.test(u)) && u.length <= 2048 ? u : undefined);

export function slotToComboItem(slot: OutfitSlot): ComboItem {
  const it = slot.item;
  const subkind = subkindOf(it);
  const attrs: StudioAttrs = {
    subkind, brand: it.brand, backImage: savableUrl(it.backImage), imageFilter: it.imageFilter, renderAsPair: it.renderAsPair,
    originalImage: it.originalImage !== it.image ? savableUrl(it.originalImage) : undefined,
    catalogId: it.productMeta?.extra?.source === "demo" ? it.id : undefined,
  };
  const image = savableUrl(it.image);
  return {
    slot: SUBKIND_TO_CATEGORY[subkind],
    locked: false,
    product: {
      id: it.id.slice(0, 200),
      source: String(it.productMeta?.extra?.source ?? "demo").slice(0, 60),
      title: it.name.slice(0, 300),
      brand: it.brand,
      category: SUBKIND_TO_CATEGORY[subkind],
      slot: productSlot({ title: it.name, category: SUBKIND_TO_CATEGORY[subkind] }),
      price: it.productMeta?.priceAmount ?? parseVnd(it.productMeta?.price) ?? 0,
      url: savableUrl(it.productMeta?.buyUrl) ?? null,
      images: image ? [image] : [],
      attributes: { ...(it.productMeta?.extra?.scope as Record<string, unknown> | undefined), style_studio: attrs },
    },
  };
}

/**
 * Món trên khung phối → sản phẩm cho giỏ hàng (nút giỏ hàng nhỏ ở góc mỗi món trong Studio).
 * Món mẫu của studio chưa có link mua thì trả null: giỏ hàng cần link sản phẩm thật.
 */
export function slotToCartProduct(slot: OutfitSlot): ProductCard | null {
  const meta = slot.item.productMeta;
  const url = meta?.buyUrl;
  if (!url || !/^https?:\/\//i.test(url) || url.length > 2048 || meta?.extra?.source === "demo") return null;
  const product = slotToComboItem(slot).product;
  if (!product) return null;
  const images = [...new Set([slot.item.originalImage, slot.item.image]
    .filter((u): u is string => typeof u === "string" && /^https?:\/\//i.test(u) && u.length <= 2048))].slice(0, 5);
  return {
    id: product.id,
    source: product.source,
    title: product.title,
    brand: product.brand ?? null,
    category: product.category ?? null,
    slot: product.slot ?? null,
    price: Math.max(0, Math.round(product.price)),
    currency: meta?.currency || "VND",
    url,
    images,
  };
}

export function comboItemToSlot(ci: ComboItem): OutfitSlot | null {
  const p = ci.product;
  if (!p) return null;
  const a = (p.attributes?.style_studio ?? {}) as Partial<StudioAttrs>;
  const knownDemo = a.catalogId && FALLBACK_CATALOG.some((item) => item.id === a.catalogId);
  if (!knownDemo && !isStudioGarment(p.title, p.category, ci.slot)) return null;
  const subkind = a.subkind && (SUBKINDS as string[]).includes(a.subkind) ? a.subkind : inferSubkind(p.title, p.category);
  const ui = productToUi({ ...p, url: p.url ?? "", brand: a.brand ?? p.brand ?? undefined }, subkind);
  ui.backImage = a.backImage;
  ui.originalImage = savableUrl(a.originalImage) ?? ui.originalImage;
  ui.imageFilter = a.imageFilter;
  ui.renderAsPair = a.renderAsPair ?? subkind === "shoes";
  if (a.catalogId) {
    ui.id = a.catalogId; // món demo → giữ id để mũi tên ‹ › vẫn duyệt được catalog
    ui.productMeta = { ...ui.productMeta, extra: { ...ui.productMeta?.extra, source: "demo" } };
  }
  return toSlot(ui, subkind);
}

/** Tổng tiền các món có giá. */
export function outfitTotal(slots: OutfitSlot[]): number {
  return slots.reduce((s, x) => s + (x.item.productMeta?.priceAmount ?? parseVnd(x.item.productMeta?.price) ?? 0), 0);
}

/** Đặt 1 món vào đúng lớp của nó: thay món cùng lớp nếu có, không thì thêm. */
export function upsertSlot(slots: OutfitSlot[], next: OutfitSlot): OutfitSlot[] {
  const getSlot = (slot: OutfitSlot) => productSlot({ title: slot.item.name, category: SUBKIND_TO_CATEGORY[subkindOf(slot.item)] });
  const target = getSlot(next);
  const kept = slots.filter((slot) => {
    const current = getSlot(slot);
    if (slot.slotId === next.slotId || current === target) return false;
    if ((current === "top" || current === "outerwear") && (target === "top" || target === "outerwear")) return false;
    if (target === "full_body") return current !== "top" && current !== "bottom";
    if (current === "full_body") return target !== "top" && target !== "bottom";
    return true;
  });
  return [...kept, next].sort((a, b) => a.layer - b.layer);
}

/** Từ khóa tìm kiếm mặc định để lấy danh sách món thật khi người dùng bấm mũi tên ‹ › xoay từng món. */
export const SUBKIND_ROTATE_QUERY: Record<ItemSubkind, string> = {
  hat: "mũ nón",
  eyewear: "kính mát",
  necklace: "dây chuyền vòng cổ",
  top: "áo",
  bag: "túi balo",
  bottom: "quần",
  shoes: "giày sneaker",
  outerwear: "áo khoác",
  full_body: "đầm váy liền thân",
  skirt: "chân váy",
};

/** Xoay tới/lui 1 bước trong danh sách món (vòng tròn, tự tránh lặp lại món hiện tại nếu danh sách có ≥ 2 món). */
export function rotatePoolItem<T extends { id: string }>(pool: T[], currentId: string, direction: -1 | 1): T | null {
  if (!pool.length) return null;
  const idx = pool.findIndex((item) => item.id === currentId);
  if (idx < 0) return direction === 1 ? pool[0] : pool[pool.length - 1];
  const nextIdx = (idx + direction + pool.length) % pool.length;
  return pool[nextIdx];
}

const NEUTRAL_COLORS = new Set(["black", "white", "gray", "grey", "beige", "cream", "navy", "brown", "khaki", "charcoal"]);
const STIFF_OFFICE_TITLE_RE = /\b(?:trung\s+nien|cong\s+so|van\s+phong|doanh\s+nhan)\b/;
const FORMALITY_RANK: Record<string, number> = { sporty: 0, street: 1, casual: 1.5, smart_casual: 2.5, formal: 4 };
const OCCASION_FORMALITY: Record<string, number> = { sport: 0, casual: 1.5, date: 2.3, work: 2.8, party: 3.2 };

function inferBasicColor(text: string): string | undefined {
  const f = foldStudioText(text);
  if (/\b(?:den|black)\b/.test(f)) return "black";
  if (/\b(?:trang|white)\b/.test(f)) return "white";
  if (/\b(?:be|beige|kem|cream)\b/.test(f)) return "beige";
  if (/\b(?:xam|ghi|grey|gray)\b/.test(f)) return "grey";
  if (/\b(?:navy|xanh than|xanh den)\b/.test(f)) return "navy";
  if (/\b(?:nau|brown|camel|bo)\b/.test(f)) return "brown";
  if (/\b(?:reu|olive|xanh la|green)\b/.test(f)) return "olive";
  if (/\b(?:xanh|blue|denim)\b/.test(f)) return "blue";
  if (/\b(?:do|red|burgundy)\b/.test(f)) return "red";
  if (/\b(?:hong|pink)\b/.test(f)) return "pink";
  return undefined;
}

/**
 * Ranks `< >` rotation candidates against the OTHER items currently on stage so clicking `<` or `>`
 * moves cleanly between well-cut, gender-consistent, color- & formality-coherent pieces.
 */
export function rankPoolForOutfit(
  candidates: OutfitItemData[],
  otherSlots: OutfitSlot[],
  occasion?: string | null,
  preferredGender?: string | null,
): OutfitItemData[] {
  const otherColors = otherSlots
    .map((s) => {
      const ex = s.item.productMeta?.extra as { color?: string } | undefined;
      return ex?.color || inferBasicColor(s.item.name);
    })
    .filter((c): c is string => Boolean(c));
  const otherAccents = new Set(otherColors.filter((c) => !NEUTRAL_COLORS.has(c)));
  const otherFormalities = otherSlots
    .map((s) => {
      const ex = s.item.productMeta?.extra as { style?: string } | undefined;
      return ex?.style ? FORMALITY_RANK[ex.style] : undefined;
    })
    .filter((n): n is number => typeof n === "number");
  const targetFormality = occasion && occasion in OCCASION_FORMALITY
    ? OCCASION_FORMALITY[occasion]
    : otherFormalities.length
      ? otherFormalities.reduce((a, b) => a + b, 0) / otherFormalities.length
      : 1.8;
  const relaxedOcc = occasion === "casual" || occasion === "date" || occasion === "sport";

  return [...candidates]
    .map((item, idx) => {
      const extra = (item.productMeta?.extra ?? {}) as {
        gender?: string;
        color?: string;
        style?: string;
        rating?: number;
        soldCount?: number;
      };
      let score = 0;
      // 1. Strongly prioritize verified v4 cutouts (instant crisp visual quality)
      if (isCurrentCutoutUrl(item.image)) score += 3.0;
      // 2. Strict gender coherence (a wrong-gender garment must NEVER outrank a same-gender piece)
      if (preferredGender && extra.gender && extra.gender !== "unisex") {
        score += extra.gender === preferredGender ? 1.5 : -12.0;
      }
      // 3. Color harmony with active outfit on stage
      const col = extra.color || inferBasicColor(item.name);
      if (col) {
        if (NEUTRAL_COLORS.has(col)) {
          score += 1.1;
        } else if (otherAccents.size === 0 || otherAccents.has(col)) {
          score += 1.25;
        } else {
          score -= 0.7;
        }
      }
      // 4. Formality / occasion vibe coherence
      if (extra.style && extra.style in FORMALITY_RANK) {
        const diff = Math.abs(FORMALITY_RANK[extra.style] - targetFormality);
        score += Math.max(-1.0, 1.2 - diff * 0.55);
      }
      if (relaxedOcc && STIFF_OFFICE_TITLE_RE.test(foldStudioText(item.name))) {
        score -= 2.4;
      }
      // 5. Proven rating & social proof
      if (typeof extra.rating === "number" && extra.rating >= 4.5) score += 0.45;
      if (typeof extra.soldCount === "number" && extra.soldCount >= 10) score += 0.35;
      // Slight tie-breaker preserving search relevance
      score -= idx * 0.02;
      return { item, score };
    })
    .sort((a, b) => b.score - a.score)
    .map((x) => x.item);
}

