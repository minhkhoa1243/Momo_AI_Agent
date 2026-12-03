import { z } from "zod";
import { ProductCardSchema, ProductSlotSchema, productSlot } from "./product";

export const MAX_GUEST_CART_ITEMS = 80;
const webUrl = z.url({ protocol: /^https?$/ });
const imageUrl = z.union([webUrl, z.string().regex(/^\/(?![/\\])/)]).pipe(z.string().max(2048));

export const SavedItemSchema = ProductCardSchema.pick({
  id: true, source: true, title: true, brand: true, category: true, slot: true,
  price: true, currency: true, url: true, affiliate_url: true, images: true,
  shop_name: true,
}).extend({
  id: z.string().min(1).max(200),
  source: z.string().min(1).max(60),
  title: z.string().min(1).max(300),
  brand: z.string().max(120).nullish(),
  shop_name: z.string().max(160).nullish(),
  price: z.number().int().nonnegative(),
  url: webUrl.max(2048),
  affiliate_url: webUrl.max(2048).nullish(),
  slot: ProductSlotSchema.nullish(),
  images: z.array(imageUrl).max(5).default([]),
}).strip();

export type SavedItem = z.infer<typeof SavedItemSchema>;

export function toSavedItem(product: z.input<typeof ProductCardSchema>): SavedItem {
  const slot = productSlot(product);
  return SavedItemSchema.parse({
    ...product,
    title: product.title.slice(0, 300),
    brand: product.brand?.slice(0, 120),
    shop_name: product.shop_name?.slice(0, 160),
    affiliate_url: webUrl.safeParse(product.affiliate_url).success ? product.affiliate_url : null,
    slot,
    images: (product.images ?? []).filter((image) => imageUrl.safeParse(image).success).slice(0, 5),
  });
}
