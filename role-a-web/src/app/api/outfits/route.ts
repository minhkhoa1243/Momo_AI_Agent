/**
 * /api/outfits — outfit đã lưu của người dùng (Studio → "Lưu outfit").
 *   GET  → { items, guest }   khách nhận [] (cần đăng nhập để lưu)
 *   POST → lưu 1 outfit; 401 LOGIN_REQUIRED nếu là khách, 409 khi đã đủ MAX_SAVED_OUTFITS
 * Supabase: bảng outfits (002 + 004), RLS chỉ chủ sở hữu. Chưa có Supabase: lưu trong bộ nhớ (dev).
 */
import { z } from "zod";
import { getViewer } from "@/lib/auth/viewer";
import { CATEGORIES, ProductSlotSchema, productSlot } from "@/lib/contracts/product";
import { apiError, readBody } from "@/lib/http";
import { MAX_SAVED_OUTFITS } from "@/lib/store/types";

// URL http(s), đường dẫn nội bộ của web ("/garment-backs/…" — ảnh cutout của Style Studio), hoặc SVG nhỏ dạng
// data: (ảnh giả của chế độ mock — chỉ hiện qua <img> nên không chạy được script).
// Ảnh tải lên dạng data: (khi chưa có Supabase Storage) quá lớn để lưu → trình duyệt gửi null.
const Url = z.string().max(2048).regex(/^(https?:\/\/|data:image\/svg\+xml[;,]|\/(?![/\\]))/i, "Chỉ nhận URL http(s)");
const Product = z.looseObject({
  id: z.string().max(200),
  source: z.string().max(60),
  title: z.string().max(300),
  category: z.enum(CATEGORIES),
  slot: ProductSlotSchema.nullish(),
  price: z.number().nonnegative(),
  url: Url.nullish(),
  affiliate_url: Url.nullish(),
  images: z.array(Url).max(4),
});
const Item = z.object({
  slot: z.enum(CATEGORIES),
  locked: z.boolean(),
  owned: z.boolean().optional(),
  product: Product.nullish(),
  source_item: z.looseObject({ id: z.string().max(80), category: z.enum(CATEGORIES), image_url: Url.nullish() }).nullish(),
});
const Body = z.object({
  comboId: z.string().min(1).max(80),
  items: z.array(Item).min(1).max(6).refine((items) => {
    const slots = items.map((item) => productSlot({ title: item.product?.title, category: item.slot }));
    return new Set(slots).size === slots.length &&
      !(slots.includes("full_body") && (slots.includes("top") || slots.includes("bottom")));
  }, "Các món trong bộ bị trùng vị trí"),
  totalPrice: z.number().int().nonnegative(),
  reason: z.string().max(500).nullable(),
  occasion: z.enum(["work", "casual", "date", "party", "sport"]).nullable(),
  sourceImageUrl: Url.nullable(),
  flatlayUrl: Url.nullable(),
  renderUrl: Url.nullable(),
});

export async function GET() {
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return Response.json({ items: [], guest: true });
  return Response.json({ items: await store.listOutfits(viewer.id), guest: false });
}

export async function POST(request: Request) {
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return apiError(401, "LOGIN_REQUIRED", "Đăng nhập để lưu outfit");
  const body = await readBody(request, Body);
  if (!body.ok) return body.response;
  if ((await store.listOutfits(viewer.id)).length >= MAX_SAVED_OUTFITS) {
    return apiError(409, "OUTFIT_LIMIT", `Đã lưu tối đa ${MAX_SAVED_OUTFITS} outfit — xóa bớt rồi lưu tiếp`);
  }
  const saved = await store.saveOutfit(viewer.id, body.data as Parameters<typeof store.saveOutfit>[1]);
  return Response.json(saved, { status: 201 });
}
