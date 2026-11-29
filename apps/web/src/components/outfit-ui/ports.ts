import type { ReactNode } from "react";
import type { OutfitItemData, OutfitSlot } from "./types";

/**
 * Optional commercial / catalog metadata attached to an OutfitItemData.
 * Core UI components do NOT render price or checkout chrome directly —
 * instead they pass this payload to ProductInfoPort renderers.
 */
export type ProductMetadata = {
  price?: string;
  priceAmount?: number;
  currency?: string;
  sku?: string;
  buyUrl?: string;
  sizes?: string[];
  colorName?: string;
  description?: string;
  extra?: Record<string, unknown>;
};

export type ProductInfoPortContext = {
  item: OutfitItemData;
  slot?: OutfitSlot;
  isHovered: boolean;
  viewSide: "front" | "back";
  onClose?: () => void;
};

/**
 * Extension Port 1 — Product Info & Pricing Port (NOT built by default).
 */
export type ProductInfoPort = {
  renderHoverBadge?: (ctx: ProductInfoPortContext) => ReactNode;
  renderDetailPanel?: (ctx: ProductInfoPortContext) => ReactNode;
};

export type ChatBotTabPortContext = {
  eyebrow: string;
  title: string;
  slots: OutfitSlot[];
  viewSide: "front" | "back";
  stageMode: "2d" | "3d";
  activeProduct: OutfitItemData | null;
  selectSlotItem: (slotId: string, item: OutfitItemData) => void;
  rotateSlot: (slotId: string, direction: -1 | 1) => void;
  removeSlot: (slotId: string) => void;
  scrambleOutfit: (direction: -1 | 1) => void;
  setViewSide: (side: "front" | "back") => void;
  triggerFullOutfit3D: () => Promise<void>;
};

/**
 * Extension Port 2 — AI Stylist / ChatBot Tab Port (NOT built by default).
 */
export type ChatBotTabPort = {
  dockPosition?: "right" | "left" | "bottom-right";
  renderTab?: (ctx: ChatBotTabPortContext) => ReactNode;
};

export type Splat3DGarmentInput = {
  category: "tops" | "bottoms" | "one-pieces";
  imageDataOrUrl: string;
};

export type Splat3DRequest = {
  imageDataOrUrl: string;
  side: "front" | "back";
  label: string;
  /** Optional full-body avatar/user photo for FASHN VTON v1.5 virtual try-on. */
  avatarImageDataOrUrl?: string;
  /** Optional flat garment cutouts to dress onto the avatar via FASHN VTON v1.5. */
  garments?: Splat3DGarmentInput[];
};

export type Splat3DResult = {
  plyUrl: string;
  format?: "spz" | "ply";
  side: "front" | "back";
  source: "prebaked" | "triposplat-spz" | "native-mps" | "browser-sharp" | "offline-cache";
};

/**
 * Extension Port 3 — Commercial 360° Gaussian Splat Provider Port.
 * Pipeline: FASHN VTON v1.5 (Apache 2.0) -> TripoSplat (MIT) -> Niantic SPZ (MIT)
 * + IndexedDB offline caching.
 */
export type Splat3DProviderPort = {
  name: string;
  supportsDualSide?: boolean;
  generateSplat: (request: Splat3DRequest) => Promise<Splat3DResult>;
};

export type OutfitStagePorts = {
  chatBot?: ChatBotTabPort;
  productInfo?: ProductInfoPort;
  splat3D?: Splat3DProviderPort;
};
