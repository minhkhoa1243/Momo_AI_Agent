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
  /** true khi món đang mở bộ tìm kiếm (đã bấm vào món). */
  isHovered: boolean;
  viewSide: "front" | "back";
  onClose?: () => void;
};

/**
 * Extension Port 1 — Product Info Port.
 * `renderQuickActions` vẽ các nút nhỏ gọn luôn hiện ở góc mỗi món (ví dụ nút thêm vào giỏ hàng).
 */
export type ProductInfoPort = {
  renderQuickActions?: (ctx: ProductInfoPortContext) => ReactNode;
};

export type ChatBotTabPortContext = {
  eyebrow: string;
  title: string;
  slots: OutfitSlot[];
  selectSlotItem: (slotId: string, item: OutfitItemData) => void;
  rotateSlot: (slotId: string, direction: -1 | 1) => void;
  removeSlot: (slotId: string) => void;
  scrambleOutfit: (direction: -1 | 1) => void;
};

/**
 * Extension Port 2 — AI Stylist / ChatBot Tab Port (NOT built by default).
 */
export type ChatBotTabPort = {
  renderTab?: (ctx: ChatBotTabPortContext) => ReactNode;
};

export type OutfitStagePorts = {
  chatBot?: ChatBotTabPort;
  productInfo?: ProductInfoPort;
};
