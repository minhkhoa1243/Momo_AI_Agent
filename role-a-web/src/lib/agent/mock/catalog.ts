/**
 * Kho sản phẩm GIẢ cho chế độ mock. Không phải dữ liệu thật: giá/sao/lượt bán là bịa, link trỏ về
 * example.com, ảnh là SVG vẽ sẵn. Chỉ để A dựng và test UI khi chưa có agent của B.
 *
 * Hàng CÓ thương hiệu được đăng ở 2–3 sàn với giá khác nhau → có dữ liệu cho thẻ "so sánh giá".
 * Sinh tất định (cùng input → cùng output) để test và ảnh chụp màn hình ổn định.
 */
import type { Category, ProductCard, Source } from "@/lib/contracts/product";

interface Base {
  key: string;
  title: string;
  brand: string | null;
  category: Category;
  gender: "male" | "female" | "unisex";
  color: string;
  style: "sporty" | "street" | "casual" | "smart_casual" | "formal";
  price: number;
  rating: number;
  ratingCount: number;
  sold: number;
}

// prettier-ignore
const BASES: Base[] = [
  { key: "bomber-olive", title: "Áo khoác bomber nam xanh rêu", brand: "Degrey", category: "outerwear", gender: "male", color: "olive", style: "street", price: 459000, rating: 4.8, ratingCount: 3100, sold: 12400 },
  { key: "bomber-black", title: "Áo khoác bomber đen lót dù", brand: "Coolmate", category: "outerwear", gender: "male", color: "black", style: "street", price: 419000, rating: 4.9, ratingCount: 2000, sold: 28500 },
  { key: "bomber-basic", title: "Áo bomber nam basic form rộng", brand: null, category: "outerwear", gender: "male", color: "olive", style: "street", price: 199000, rating: 4.5, ratingCount: 380, sold: 2100 },
  { key: "bomber-2rv", title: "Áo bomber 5 sao 2 đánh giá", brand: null, category: "outerwear", gender: "male", color: "black", style: "street", price: 289000, rating: 5.0, ratingCount: 2, sold: 9 },
  { key: "jacket-denim-m", title: "Áo khoác jean nam xanh wash", brand: "Levi's", category: "outerwear", gender: "male", color: "denim", style: "casual", price: 890000, rating: 4.7, ratingCount: 800, sold: 1900 },
  { key: "blazer-navy", title: "Blazer nam navy form slim", brand: "Owen", category: "outerwear", gender: "male", color: "navy", style: "formal", price: 990000, rating: 4.5, ratingCount: 300, sold: 700 },
  { key: "trench-beige", title: "Áo trench coat nữ be dáng dài", brand: "Elise", category: "outerwear", gender: "female", color: "beige", style: "smart_casual", price: 1190000, rating: 4.7, ratingCount: 300, sold: 800 },
  { key: "jacket-denim-f", title: "Áo khoác jean nữ croptop", brand: null, category: "outerwear", gender: "female", color: "denim", style: "casual", price: 320000, rating: 4.6, ratingCount: 1000, sold: 3600 },
  { key: "tee-white", title: "Áo thun cotton trắng basic", brand: "Coolmate", category: "tops", gender: "male", color: "white", style: "casual", price: 149000, rating: 4.8, ratingCount: 5200, sold: 28500 },
  { key: "tee-black-os", title: "Áo thun oversize đen", brand: "Levents", category: "tops", gender: "unisex", color: "black", style: "street", price: 289000, rating: 4.7, ratingCount: 1800, sold: 9100 },
  { key: "polo-navy", title: "Áo polo pique navy", brand: "Routine", category: "tops", gender: "male", color: "navy", style: "smart_casual", price: 329000, rating: 4.8, ratingCount: 2100, sold: 7600 },
  { key: "shirt-oxford", title: "Sơ mi oxford trắng dài tay", brand: "Owen", category: "tops", gender: "male", color: "white", style: "formal", price: 399000, rating: 4.6, ratingCount: 950, sold: 3200 },
  { key: "tee-cheap", title: "Áo thun nam cổ tròn giá rẻ", brand: null, category: "tops", gender: "male", color: "gray", style: "casual", price: 59000, rating: 4.2, ratingCount: 900, sold: 15000 },
  { key: "blouse-cream", title: "Áo blouse lụa kem cổ nơ", brand: "Elise", category: "tops", gender: "female", color: "cream", style: "smart_casual", price: 450000, rating: 4.7, ratingCount: 700, sold: 2400 },
  { key: "crop-pink", title: "Áo croptop hồng pastel", brand: null, category: "tops", gender: "female", color: "pink", style: "casual", price: 159000, rating: 4.6, ratingCount: 1900, sold: 8800 },
  { key: "knit-black", title: "Áo len mỏng đen ôm", brand: "Ivy Moda", category: "tops", gender: "female", color: "black", style: "smart_casual", price: 390000, rating: 4.7, ratingCount: 600, sold: 1900 },
  { key: "jeans-slim", title: "Quần jean slim nam xanh nhạt", brand: "Routine", category: "bottoms", gender: "male", color: "denim", style: "casual", price: 399000, rating: 4.7, ratingCount: 2600, sold: 10200 },
  { key: "jeans-black", title: "Quần jean đen ống đứng", brand: "Levents", category: "bottoms", gender: "unisex", color: "black", style: "street", price: 450000, rating: 4.6, ratingCount: 900, sold: 3300 },
  { key: "chino-beige", title: "Quần chino nam be", brand: "Coolmate", category: "bottoms", gender: "male", color: "beige", style: "smart_casual", price: 299000, rating: 4.8, ratingCount: 3400, sold: 15000 },
  { key: "slacks-gray", title: "Quần âu nam xám slim", brand: "Owen", category: "bottoms", gender: "male", color: "gray", style: "formal", price: 459000, rating: 4.6, ratingCount: 700, sold: 2500 },
  { key: "jogger-gray", title: "Quần jogger nỉ xám", brand: null, category: "bottoms", gender: "unisex", color: "gray", style: "sporty", price: 179000, rating: 4.5, ratingCount: 4100, sold: 19000 },
  { key: "jeans-wide-f", title: "Quần jean nữ ống rộng xanh", brand: "Routine", category: "bottoms", gender: "female", color: "denim", style: "casual", price: 399000, rating: 4.7, ratingCount: 3000, sold: 11000 },
  { key: "skirt-black", title: "Chân váy chữ A đen", brand: null, category: "bottoms", gender: "female", color: "black", style: "smart_casual", price: 210000, rating: 4.6, ratingCount: 1200, sold: 4300 },
  { key: "dress-red", title: "Đầm midi đỏ cổ vuông", brand: "Elise", category: "dresses", gender: "female", color: "red", style: "formal", price: 690000, rating: 4.8, ratingCount: 500, sold: 1600 },
  { key: "dress-black", title: "Đầm hai dây đen", brand: null, category: "dresses", gender: "female", color: "black", style: "formal", price: 320000, rating: 4.7, ratingCount: 700, sold: 2100 },
  { key: "dress-floral", title: "Đầm hoa nhí vàng đi biển", brand: null, category: "dresses", gender: "female", color: "yellow", style: "casual", price: 250000, rating: 4.6, ratingCount: 900, sold: 3300 },
  { key: "sneaker-white", title: "Giày sneaker trắng đế bằng", brand: "Ananas", category: "shoes", gender: "unisex", color: "white", style: "casual", price: 520000, rating: 4.8, ratingCount: 6100, sold: 22000 },
  { key: "derby-black", title: "Giày derby da đen nam", brand: "Vascara", category: "shoes", gender: "male", color: "black", style: "formal", price: 890000, rating: 4.6, ratingCount: 400, sold: 1200 },
  { key: "runner-gray", title: "Giày chạy bộ xám", brand: "Biti's Hunter", category: "shoes", gender: "unisex", color: "gray", style: "sporty", price: 690000, rating: 4.7, ratingCount: 5300, sold: 18000 },
  { key: "heels-black", title: "Giày cao gót mũi nhọn đen", brand: "Vascara", category: "shoes", gender: "female", color: "black", style: "formal", price: 590000, rating: 4.6, ratingCount: 1100, sold: 4200 },
  { key: "flats-beige", title: "Giày búp bê be", brand: null, category: "shoes", gender: "female", color: "beige", style: "smart_casual", price: 190000, rating: 4.5, ratingCount: 1700, sold: 6100 },
  { key: "backpack-black", title: "Balo laptop đen chống nước", brand: "Mikkor", category: "bags", gender: "unisex", color: "black", style: "casual", price: 390000, rating: 4.8, ratingCount: 2900, sold: 9700 },
  { key: "tote-brown", title: "Túi tote da nâu", brand: "Juno", category: "bags", gender: "female", color: "brown", style: "smart_casual", price: 490000, rating: 4.7, ratingCount: 1300, sold: 5000 },
  { key: "cap-black", title: "Mũ lưỡi trai đen thêu chữ", brand: "Degrey", category: "accessories", gender: "unisex", color: "black", style: "street", price: 179000, rating: 4.7, ratingCount: 1500, sold: 6400 },
  { key: "bucket-beige", title: "Mũ bucket be", brand: null, category: "accessories", gender: "unisex", color: "beige", style: "casual", price: 89000, rating: 4.4, ratingCount: 800, sold: 3000 },
];

const COLOR_HEX: Record<string, string> = {
  black: "#1f1f22", white: "#f2f2ee", gray: "#8a8a8a", beige: "#d7c3a0", cream: "#f0e6cd", navy: "#1e2855",
  denim: "#4b6991", brown: "#734b2d", olive: "#696e37", red: "#c3232d", pink: "#eb96b4", yellow: "#ebcd37",
};

const SHAPES: Record<Category, string> = {
  tops: "M70 40h60l35 30-15 20-15-10v80H65V80L50 90 35 70z",
  outerwear: "M65 35h70l45 45-18 22-17-14v92H55V88L38 102 20 80z M100 38v152",
  bottoms: "M60 30h80l10 160h-40l-10-110-10 110H50z",
  dresses: "M75 30h50l10 50 35 110H30l35-110z",
  shoes: "M25 120q0-25 30-25h30l30 25h50q15 0 15 20v10H25z",
  bags: "M50 80h100l10 100H40z M75 80q0-40 25-40t25 40",
  accessories: "M40 130q0-70 60-70t60 70z M20 130h160v12H20z",
};

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
}

export function productImage(category: Category, color: string): string {
  const fill = COLOR_HEX[color] ?? "#999";
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><rect width="200" height="200" fill="#f4f1ec"/><path d="${SHAPES[category]}" fill="${fill}" stroke="#444" stroke-width="2"/></svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

const ALL_SOURCES: Source[] = ["shopee", "lazada", "tiki", "tiktok_shop"];
// Giống B: shop_badge là chữ hiển thị sẵn
const BADGE: Record<Source, string> = { shopee: "Shopee Mall", lazada: "LazMall", tiki: "Tiki Chính Hãng", tiktok_shop: "TikTok Mall", local_brand: "Official Local Brand" };

export interface MockProduct extends ProductCard {
  _base: string;
  _gender: Base["gender"];
  _color: string;
  _style: Base["style"];
  _category: Category;
}

function buildCatalog(now: number): MockProduct[] {
  const out: MockProduct[] = [];
  for (const b of BASES) {
    const h = hash(b.key);
    // Có thương hiệu → 2–3 sàn (so sánh giá); không thương hiệu → 1 sàn
    const sources: Source[] = b.brand
      ? [ALL_SOURCES[h % 4], ALL_SOURCES[(h >> 3) % 4], ...(h % 3 === 0 ? [ALL_SOURCES[(h >> 6) % 4]] : [])]
      : [ALL_SOURCES[h % 4]];
    if (b.brand && h % 2 === 0) sources.push("local_brand");
    const uniq = [...new Set(sources)];
    uniq.forEach((src, i) => {
      const hh = hash(b.key + src);
      const delta = i === 0 ? 0 : ((hh % 9) - 3) * 5000; // giá lệch ±15–30k giữa các sàn
      const price = Math.max(39000, b.price + delta);
      out.push({
        id: `${src}-${b.key}`,
        source: src,
        title: b.title,
        brand: b.brand,
        category: b.category,
        price,
        original_price: hh % 3 === 0 ? null : Math.round((price * 1.25) / 1000) * 1000,
        currency: "VND",
        rating: b.rating,
        rating_count: b.ratingCount + (hh % 50),
        sold_count: Math.round(b.sold * (i === 0 ? 1 : 0.4)),
        shop_name: b.brand ? `${b.brand} Official` : `Shop ${(hh % 900) + 100}`,
        shop_badge: b.brand ? BADGE[src] : null,
        url: `https://example.com/demo/${src}/${b.key}`,
        affiliate_url: null,
        images: [productImage(b.category, b.color)],
        fetched_at: new Date(now - (hh % 90) * 60000).toISOString(),
        updated_minutes_ago: hh % 90,
        why_recommended: null,
        attributes: { color: b.color, style: b.style, gender: b.gender },
        _base: b.key,
        _gender: b.gender,
        _color: b.color,
        _style: b.style,
        _category: b.category,
      });
    });
  }
  return out;
}

let catalog: MockProduct[] | null = null;
export function getCatalog(now = Date.now()): MockProduct[] {
  catalog ??= buildCatalog(now);
  return catalog;
}

/** Bỏ field nội bộ `_…` trước khi gửi ra ngoài. */
export function publicCard(p: MockProduct): ProductCard {
  const card: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(p)) if (!k.startsWith("_")) card[k] = v;
  return card as ProductCard;
}
