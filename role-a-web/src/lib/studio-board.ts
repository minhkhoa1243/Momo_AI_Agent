/**
 * Dữ liệu của bảng phối đồ (components/studio/lookbook.tsx) — tách khỏi component để test được.
 * Bố cục dọc như ảnh chụp flat-lay: phụ kiện → áo khoác/áo → đầm → túi + quần → giày.
 */
import type { Combo, GarmentItem } from "@/lib/contracts/outfit";
import { buyUrl, type Category } from "@/lib/contracts/product";

export interface BoardPiece {
  key: string;
  slot: Category;
  image: string | null;
  color?: string | null;
  title?: string | null;
  price?: number | null;
  url?: string | null;
  source?: string | null;
  locked?: boolean;
  owned?: boolean;
}

/** Hàng của bảng (trên → dưới) và độ cao tương đối của mỗi hàng. */
const ROWS: { slots: Category[]; weight: number }[] = [
  { slots: ["accessories"], weight: 1 },
  { slots: ["outerwear", "tops"], weight: 3 },
  { slots: ["dresses"], weight: 4.5 },
  { slots: ["bags", "bottoms"], weight: 3 },
  { slots: ["shoes"], weight: 1.4 },
];

/** Xếp món vào hàng theo ROWS; hàng không có món thì bỏ. Thuần → test được. */
export function boardRows(pieces: BoardPiece[]): { weight: number; pieces: BoardPiece[] }[] {
  return ROWS.map((r) => ({
    weight: r.weight,
    pieces: r.slots.flatMap((slot) => pieces.filter((p) => p.slot === slot)),
  })).filter((r) => r.pieces.length > 0);
}

export function piecesFromCombo(combo: Combo): BoardPiece[] {
  return combo.items.map((i, n) => ({
    key: `${i.slot}_${n}`,
    slot: i.slot,
    image: i.product?.images?.[0] ?? i.source_item?.image_url ?? null,
    color: i.source_item?.color ?? (i.product?.attributes?.color as string | undefined) ?? null,
    title: i.product?.title ?? null,
    price: i.product?.price ?? null,
    url: i.product ? buyUrl({ url: i.product.url ?? "", affiliate_url: i.product.affiliate_url }) || null : null,
    source: i.product?.source ?? null,
    locked: i.locked,
    owned: i.owned,
  }));
}

export function piecesFromItems(items: GarmentItem[]): BoardPiece[] {
  return items.map((i) => ({
    key: i.id,
    slot: i.category,
    image: i.image_url ?? i.product?.images?.[0] ?? null,
    color: i.color,
    title: i.product?.title ?? null,
    price: i.product?.price ?? null,
    url: i.product ? buyUrl({ url: i.product.url ?? "", affiliate_url: i.product.affiliate_url }) || null : null,
    source: i.product?.source ?? null,
    locked: i.locked,
  }));
}

