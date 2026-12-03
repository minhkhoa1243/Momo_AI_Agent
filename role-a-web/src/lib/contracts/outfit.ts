/**
 * Hợp đồng A ↔ C (C9) — khớp 1-1 với role-c-outfit/app/outfit/schemas.py.
 * Đổi ở đây thì phải đổi bên Python (hoặc ngược lại). Khi có contracts/openapi.yaml thì sinh tự động.
 */
import type { Category } from "./product";

export type Gender = "male" | "female" | "unisex";
export type Occasion = "work" | "casual" | "date" | "party" | "sport";
export type RenderStatus = "queued" | "running" | "done" | "failed";

export interface CandidateProduct {
  id: string;
  source: string;
  title: string;
  brand?: string | null;
  category: Category;
  slot?: import("./product").ProductSlot | null;
  gender?: Gender | null;
  price: number;
  original_price?: number | null;
  url?: string | null;
  affiliate_url?: string | null;
  images: string[];
  attributes?: Record<string, unknown>;
}

export interface GarmentItem {
  id: string;
  category: Category;
  color?: string | null;
  color_hex?: string | null;
  material?: string | null;
  style?: string | null;
  bbox?: number[] | null;
  image_url?: string | null;
  confidence?: number;
  locked?: boolean;
  product?: CandidateProduct | null;
}

export interface DecomposeResponse {
  source_image_url: string;
  items: GarmentItem[];
  provider: string;
  latency_ms: number;
}

export interface ProductCutoutResponse {
  image_url: string | null;
  render_as_pair?: boolean | null;
  quality?: string | null;
}

export interface ProductCutoutBatchResponse {
  results: ProductCutoutResponse[];
}

export interface ComboItem {
  slot: Category;
  locked: boolean;
  source_item?: GarmentItem | null;
  product?: CandidateProduct | null;
  owned?: boolean;
}

export type StylingTheme = Occasion | "old_money" | "streetwear" | "minimalist";

export interface Combo {
  id: string;
  items: ComboItem[];
  total_price: number;
  within_budget: boolean;
  outfit_total?: number;
  score: { color: number; formality: number; occasion: number; total: number };
  reason: string;
  flatlay_url?: string | null;
}

export interface ComposeRequest {
  items: GarmentItem[];
  constraints: { budget?: number | null; occasion?: Occasion | null; climate?: string | null; prefer_wardrobe?: boolean };
  gender?: Gender | null;
  num_combos?: number;
  seed?: number | null;
  style_query?: string | null;
  user_preferences?: import("./profile").UserPreferences | null;
  locale?: "vi" | "en";
  include_flatlay?: boolean;
  fast_mode?: boolean;
  styling_assistant?: boolean;
}

export interface OutfitReference { title: string; url: string }

export interface OutfitPhotoReference extends OutfitReference {
  image_url: string;
  provider: "google_images" | "editorial";
  query: string;
}

export interface ComposeResponse {
  combos: Combo[];
  relaxed_constraints: string[];
  unavailable_slot_ids?: string[];
  latency_ms: number;
  references?: OutfitReference[];
  reference_photo?: OutfitPhotoReference | null;
  reference_status?: "used" | "unavailable" | null;
  style_summary?: string | null;
  assistant_style?: StylingTheme;
  /** Display header for styles beyond the base themes, e.g. "Y2K" or a free-text prompt. */
  assistant_style_label?: string | null;
  assistant_budget?: number;
  assistant_gender?: Gender;
}

export interface Mannequin {
  id: string;
  gender: "male" | "female";
  height_band: string;
  body_shape: string;
  image_url: string;
}

export interface RenderJob {
  render_id: string;
  status: RenderStatus;
  step: string;
  mannequin_id: string;
  combo_id: string;
  image_url?: string | null;
  fallback_flatlay_url?: string | null;
  provider?: string | null;
  cached?: boolean;
  duration_ms?: number | null;
  error?: string | null;
  ai_label: string;
}

export type StudioReferenceSlot = import("./product").ProductSlot | "hat" | "eyewear" | "necklace" | "bag" | "outfit_reference";
export interface StudioReference {
  slot: StudioReferenceSlot;
  title: string;
  image_data: string;
}
export interface StudioImageRequest {
  references: StudioReference[];
  mode?: "multiview" | "try_on";
  variation?: string;
  mannequin_gender?: "male" | "female";
}
export interface StudioJob {
  id: string;
  stage: "image" | "model" | "done" | "failed";
  photo_url: string | null;
  back_photo_url?: string | null;
  model_url: string | null;
  progress: number | null;
  error: "image_configuration" | "image_access" | "image_billing" | "image_quota" | "image_failed" | "back_image_access" | "back_image_billing" | "back_image_quota" | "back_image_failed" | "model_configuration" | "model_quota" | "model_failed" | null;
}
export const STUDIO_JOB_ID = /^[a-f0-9]{32}$/;

/** Endpoint outfit mà BFF được phép gọi (danh sách cố định — chặn dùng BFF để gọi bừa). */
export type OutfitEndpoint =
  | { name: "decompose"; method: "POST"; path: "/v1/outfit/decompose" }
  | { name: "product_cutout"; method: "POST"; path: "/v1/outfit/product-cutout" }
  | { name: "product_cutout_batch"; method: "POST"; path: "/v1/outfit/product-cutout/batch" }
  | { name: "studio_ai"; method: "POST"; path: "/v1/outfit/studio-ai" }
  | { name: "studio_ai_status"; method: "GET"; path: string }
  | { name: "compose"; method: "POST"; path: "/v1/outfit/compose" }
  | { name: "render"; method: "POST"; path: "/v1/outfit/render" }
  | { name: "render_status"; method: "GET"; path: string }
  | { name: "mannequin_match"; method: "GET"; path: "/v1/mannequins/match" };

const RENDER_ID = /^[a-f0-9]{8,40}$/i;

/** slug của /api/outfit/[...slug] → endpoint của C. null = không cho phép. */
export function resolveOutfitEndpoint(slug: string[], method: string): OutfitEndpoint | null {
  const key = slug.join("/");
  if (method === "POST" && key === "decompose") return { name: "decompose", method, path: "/v1/outfit/decompose" };
  if (method === "POST" && key === "product-cutout") return { name: "product_cutout", method, path: "/v1/outfit/product-cutout" };
  if (method === "POST" && key === "product-cutout/batch") return { name: "product_cutout_batch", method, path: "/v1/outfit/product-cutout/batch" };
  if (method === "POST" && key === "studio-ai") return { name: "studio_ai", method, path: "/v1/outfit/studio-ai" };
  if (method === "GET" && slug.length === 2 && slug[0] === "studio-ai" && STUDIO_JOB_ID.test(slug[1]))
    return { name: "studio_ai_status", method, path: `/v1/outfit/studio-ai/${slug[1]}` };
  if (method === "POST" && key === "compose") return { name: "compose", method, path: "/v1/outfit/compose" };
  if (method === "POST" && key === "render") return { name: "render", method, path: "/v1/outfit/render" };
  if (method === "GET" && key === "mannequins/match") return { name: "mannequin_match", method, path: "/v1/mannequins/match" };
  if (method === "GET" && slug.length === 2 && slug[0] === "render" && RENDER_ID.test(slug[1]))
    return { name: "render_status", method, path: `/v1/outfit/render/${slug[1]}` };
  return null;
}

/** Query được phép chuyển tiếp cho mannequins/match. */
export const MANNEQUIN_QUERY_KEYS = ["gender", "height_cm", "weight_kg", "size"] as const;

/** Chữ tiến độ render cho UI (C trả `step`). */
export function renderStepKey(step: string): string {
  if (step.startsWith("rendering")) return "rendering";
  return ["queued", "preparing", "removing_background", "uploading", "done"].includes(step) ? step : "working";
}
