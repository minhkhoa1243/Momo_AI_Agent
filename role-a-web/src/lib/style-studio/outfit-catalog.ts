export type SlotKind = "head" | "top" | "bag" | "bottom" | "shoes";
export type ItemSubkind = "hat" | "eyewear" | "necklace" | "bag" | "top" | "bottom" | "shoes" | "outerwear" | "full_body" | "skirt";

export type GarmentItem = {
  id: string;
  kind: SlotKind;
  subkind: ItemSubkind;
  name: string;
  brand: string;
  price: string;
  image: string;
  backImage?: string;
  renderAsPair?: boolean;
  imageFilter?: string;
  tags: string[];
};

const PNG_BASE = "https://pngimg.com/uploads";

export const FALLBACK_CATALOG: GarmentItem[] = [
  // Headwear (100% transparent PNG real cap cutouts + real back-view cutouts)
  { id: "cap_classic_dark", kind: "head", subkind: "hat", name: "Classic Structured Cap", brand: "New Era", price: "890.000 ₫", image: `${PNG_BASE}/cap/cap_PNG5688.png`, backImage: "/garment-backs/back-cap.webp", tags: ["mũ", "nón", "cap", "new era"] },
  { id: "cap_charcoal", kind: "head", subkind: "hat", name: "Washed Charcoal Cap", brand: "MLB", price: "790.000 ₫", image: `${PNG_BASE}/cap/cap_PNG5688.png`, backImage: "/garment-backs/back-cap.webp", imageFilter: "grayscale(1) brightness(0.75) contrast(1.15)", tags: ["mũ", "nón", "cap", "đen", "mlb"] },

  // Eyewear & Necklaces (Layer 20 — below Hat, above Top, 100% transparent PNG cutouts)
  { id: "gm_sunglasses", kind: "head", subkind: "eyewear", name: "Lilit 01 Sunglasses", brand: "Gentle Monster", price: "6.400.000 ₫", image: `${PNG_BASE}/sunglasses/small/sunglasses_PNG153.png`, tags: ["kính", "kính râm", "eyewear", "sunglasses", "gentle monster"] },
  { id: "rb_acetate", kind: "head", subkind: "eyewear", name: "Wayfarer Acetate Black", brand: "Ray-Ban", price: "4.200.000 ₫", image: `${PNG_BASE}/sunglasses/small/sunglasses_PNG153.png`, tags: ["kính", "kính râm", "rayban", "sunglasses"] },

  // Tops (100% garment-only transparent PNG cutouts + dedicated un-flipped back views)
  { id: "top_jacket_utility", kind: "top", subkind: "top", name: "Utility Field Jacket", brand: "ICONDENIM", price: "890.000 ₫", image: `${PNG_BASE}/jacket/jacket_PNG8046.png`, backImage: "/garment-backs/back-jacket-utility.webp", tags: ["áo", "khoác", "jacket", "icondenim"] },
  { id: "top_leather_biker", kind: "top", subkind: "top", name: "Minimal Leather Jacket", brand: "Zara", price: "1.990.000 ₫", image: `${PNG_BASE}/leather_jacket/small/leather_jacket_PNG52.png`, backImage: `${PNG_BASE}/leather_jacket/small/leather_jacket_PNG52.png`, tags: ["áo", "khoác", "da", "đen", "jacket", "zara"] },
  { id: "top_polo_classic", kind: "top", subkind: "top", name: "Slate Zip Overshirt", brand: "Polomanor", price: "495.000 ₫", image: `${PNG_BASE}/dress_shirt/small/dress_shirt_PNG8117.png`, backImage: "/garment-backs/back-oxford-shirt.webp", imageFilter: "brightness(1.38) contrast(0.92) saturate(0.45)", tags: ["áo", "sơ mi", "overshirt", "polomanor"] },
  { id: "top_dress_shirt", kind: "top", subkind: "top", name: "Tailored Oxford Shirt", brand: "Aristino", price: "850.000 ₫", image: `${PNG_BASE}/dress_shirt/small/dress_shirt_PNG8117.png`, backImage: "/garment-backs/back-oxford-shirt.webp", tags: ["áo", "sơ mi", "oxford", "aristino"] },
  { id: "top_jacket_olive", kind: "top", subkind: "top", name: "Olive Field Bomber", brand: "Uniqlo", price: "980.000 ₫", image: `${PNG_BASE}/jacket/jacket_PNG8046.png`, backImage: "/garment-backs/back-jacket-utility.webp", imageFilter: "hue-rotate(48deg) saturate(0.82) brightness(0.92)", tags: ["áo", "khoác", "olive", "bomber", "uniqlo"] },

  // Bags (Side-left handheld/carry-on — front + back padded straps view)
  { id: "bag_backpack_black", kind: "bag", subkind: "bag", name: "Everyday Canvas Backpack", brand: "Herschel", price: "1.450.000 ₫", image: `${PNG_BASE}/backpack/small/backpack_PNG6365.png`, backImage: "/garment-backs/back-backpack.webp", tags: ["balo", "túi", "backpack", "herschel"] },
  { id: "bag_backpack_slate", kind: "bag", subkind: "bag", name: "Monochrome Utility Pack", brand: "Degrey", price: "790.000 ₫", image: `${PNG_BASE}/backpack/small/backpack_PNG6365.png`, backImage: "/garment-backs/back-backpack.webp", imageFilter: "grayscale(1) brightness(0.68) contrast(1.2)", tags: ["balo", "túi", "đen", "degrey"] },

  // Bottoms (100% transparent denim cutouts + back pockets view)
  { id: "bottom_jeans_indigo", kind: "bottom", subkind: "bottom", name: "501 Straight Indigo Jeans", brand: "Levi's", price: "1.890.000 ₫", image: `${PNG_BASE}/jeans/jeans_PNG5745.png`, backImage: "/garment-backs/back-jeans.webp", tags: ["quần", "jeans", "denim", "xanh", "levis"] },
  { id: "bottom_jeans_black", kind: "bottom", subkind: "bottom", name: "Washed Black Straight Jeans", brand: "ICONDENIM", price: "619.000 ₫", image: `${PNG_BASE}/jeans/jeans_PNG5745.png`, backImage: "/garment-backs/back-jeans.webp", imageFilter: "grayscale(1) brightness(0.48) contrast(1.22)", tags: ["quần", "jeans", "đen", "icondenim"] },
  { id: "bottom_jeans_vintage", kind: "bottom", subkind: "bottom", name: "Light Wash Vintage Denim", brand: "Uniqlo", price: "980.000 ₫", image: `${PNG_BASE}/jeans/jeans_PNG5745.png`, backImage: "/garment-backs/back-jeans.webp", imageFilter: "brightness(1.22) saturate(0.72) contrast(0.96)", tags: ["quần", "jeans", "xanh nhạt", "uniqlo"] },
  { id: "bottom_slacks_charcoal", kind: "bottom", subkind: "bottom", name: "Charcoal Straight Trousers", brand: "Aristino", price: "790.000 ₫", image: `${PNG_BASE}/jeans/jeans_PNG5745.png`, backImage: "/garment-backs/back-jeans.webp", imageFilter: "grayscale(0.92) brightness(0.72) contrast(1.08)", tags: ["quần", "âu", "xám", "aristino"] },

  // Shoes (100% transparent PNG real shoes — matched pairs + heel back views!)
  { id: "shoes_converse_pair", kind: "shoes", subkind: "shoes", name: "Chuck 70 Classic High", brand: "Converse", price: "1.950.000 ₫", image: `${PNG_BASE}/converse/converse_PNG14.png`, backImage: "/garment-backs/back-converse.webp", renderAsPair: true, tags: ["giày", "sneaker", "converse"] },
  { id: "shoes_converse_low", kind: "shoes", subkind: "shoes", name: "Chuck Taylor All Star", brand: "Converse", price: "1.650.000 ₫", image: `${PNG_BASE}/converse/converse_PNG25.png`, backImage: "/garment-backs/back-converse.webp", renderAsPair: true, tags: ["giày", "sneaker", "converse"] },
  { id: "shoes_runner_pair", kind: "shoes", subkind: "shoes", name: "Air Runner Low", brand: "Nike", price: "2.490.000 ₫", image: `${PNG_BASE}/running_shoes/small/running_shoes_PNG5827.png`, backImage: "/garment-backs/back-converse.webp", renderAsPair: true, tags: ["giày", "runner", "thể thao", "nike"] }
];

export const OUTFIT_STYLES = [
  {
    id: "weekend",
    eyebrow: "FLAT LAY OUTFIT",
    title: "Weekend in the city"
  },
  {
    id: "smart-casual",
    eyebrow: "SMART CASUAL",
    title: "Saigon coffee date"
  },
  {
    id: "monochrome",
    eyebrow: "URBAN MONOCHROME",
    title: "Midnight minimal"
  },
  {
    id: "street-denim",
    eyebrow: "STREET DENIM",
    title: "Sunday errands"
  },
  {
    id: "minimal-office",
    eyebrow: "MINIMAL OFFICE",
    title: "Clean studio day"
  }
];

export function resolveItemImage(image: string): string {
  if (image.startsWith("http://") || image.startsWith("https://") || image.startsWith("/")) {
    return image;
  }
  return `/api/outfit-assets/${image}`;
}

export function getItemsByKind(catalog: GarmentItem[], kind: SlotKind | "accessory" | "upper-accessory"): GarmentItem[] {
  return catalog.filter((item) => {
    if (kind === "upper-accessory") {
      return item.subkind === "eyewear" || item.subkind === "necklace" || item.subkind === "hat";
    }
    if (kind === "accessory") {
      return item.kind === "head" || item.kind === "bag";
    }
    return item.kind === kind;
  });
}

export function getItemsBySubkind(catalog: GarmentItem[], subkind: ItemSubkind): GarmentItem[] {
  return catalog.filter((item) => item.subkind === subkind);
}

export function getRecommendations(
  catalog: GarmentItem[],
  kind: SlotKind | "accessory" | "upper-accessory",
  query: string,
  excludeId?: string,
  preferNonHat?: boolean
): GarmentItem[] {
  const pool = getItemsByKind(catalog, kind);
  const normalized = query.trim().toLowerCase();
  const filtered = normalized
    ? pool.filter(
        (item) =>
          item.name.toLowerCase().includes(normalized) ||
          item.brand.toLowerCase().includes(normalized) ||
          item.tags.some((t) => t.toLowerCase().includes(normalized))
      )
    : pool;

  const sorted = [...filtered].sort((a, b) => {
    if (preferNonHat && !normalized) {
      const aNonHat = a.subkind !== "hat" ? 0 : 1;
      const bNonHat = b.subkind !== "hat" ? 0 : 1;
      if (aNonHat !== bNonHat) return aNonHat - bNonHat;
    }
    if (a.id === excludeId) return 1;
    if (b.id === excludeId) return -1;
    return 0;
  });

  return sorted.slice(0, 3);
}
