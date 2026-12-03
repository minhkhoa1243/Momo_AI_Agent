/**
 * Lưu hội thoại + hồ sơ cho NGƯỜI DÙNG ĐÃ ĐĂNG NHẬP (A2, A6, A8).
 * Khách: lưu tạm trên trình duyệt (hooks/use-guest-history.ts), gộp vào tài khoản khi đăng nhập.
 *
 * Hai cài đặt: memory.ts (dev, mất khi tắt server) và supabase.ts (RLS: user_id = auth.uid()).
 * Mọi hàm nhận userId để bản memory cũng tách dữ liệu theo người — giống hành vi RLS.
 */
import type { ComboItem, Occasion } from "@/lib/contracts/outfit";
import type { Intent, PriceCompare, ProductCard } from "@/lib/contracts/product";
import type { ThemeSetting } from "@/lib/theme";

export type MessagePart =
  | { type: "text"; text: string }
  | {
      type: "products";
      items: ProductCard[];
      priceCompare: PriceCompare[];
      total: number;
      relaxed: string[];
      sourcesMissing: string[];
      query: string;
      intent: Intent | null;
      imageBased?: boolean;
    }
  | { type: "clarify"; question: string; quickReplies: string[] }
  | { type: "action"; action: string; label?: string; payload: Record<string, unknown> }
  | { type: "error"; code: string; message: string };

export interface Conversation {
  id: string;
  title: string;
  pinned: boolean;
  theme: ThemeSetting | null;
  lastIntent: Intent | null;
  createdAt: string;
  updatedAt: string;
}

export interface StoredMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  parts: MessagePart[];
  createdAt: string;
}

export type ConversationPatch = Partial<Pick<Conversation, "title" | "pinned" | "theme" | "lastIntent">>;

import type { SavedItem } from "@/lib/contracts/cart";

export interface Profile {
  top_size?: string | null;
  bottom_size?: string | null;
  liked_colors?: string[];
  avoided_colors?: string[];
  gender: "male" | "female" | null;
  size: "S" | "M" | "L" | "XL" | null;
  height_cm: number | null;
  weight_kg: number | null;
  styles: string[];
  default_budget: number | null;
  preferred_sources: string[];
  onboarded: boolean;
}

export const EMPTY_PROFILE: Profile = {
  gender: null, size: null, height_cm: null, weight_kg: null, top_size: null, bottom_size: null,
  liked_colors: [], avoided_colors: [], styles: [], default_budget: null, preferred_sources: [], onboarded: false,
};

export interface ImportedConversation {
  conversation: Pick<Conversation, "title" | "pinned" | "theme" | "createdAt" | "updatedAt" | "lastIntent">;
  messages: StoredMessage[];
}

/** Outfit đã lưu ("Lưu outfit" ở Studio) — bảng outfits của 002_outfit.sql (+ cột của 004_saved_outfits.sql). */
export interface SavedOutfit {
  id: string;
  comboId: string;
  items: ComboItem[]; // đủ product (link, giá, ảnh) → mở lại vẫn hover ra link mua, không phải gọi agent
  totalPrice: number;
  reason: string | null;
  occasion: Occasion | null;
  sourceImageUrl: string | null;
  flatlayUrl: string | null;
  renderUrl: string | null;
  createdAt: string;
}

export type NewSavedOutfit = Omit<SavedOutfit, "id" | "createdAt">;

/** Mỗi tài khoản giữ tối đa chừng này outfit (chặn lạm dụng; đủ cho demo). */
export const MAX_SAVED_OUTFITS = 50;

export interface Store {
  readonly name: string;
  listConversations(userId: string): Promise<Conversation[]>;
  getConversation(userId: string, id: string): Promise<Conversation | null>;
  createConversation(userId: string, title: string): Promise<Conversation>;
  updateConversation(userId: string, id: string, patch: ConversationPatch): Promise<Conversation | null>;
  deleteConversation(userId: string, id: string): Promise<boolean>;
  listMessages(userId: string, conversationId: string): Promise<StoredMessage[]>;
  appendMessages(userId: string, conversationId: string, messages: StoredMessage[]): Promise<void>;
  /** Gộp lịch sử khách vào tài khoản khi đăng nhập (A6). Trả số hội thoại đã nhập. */
  importConversations(userId: string, items: ImportedConversation[]): Promise<number>;
  listSavedItems(userId: string): Promise<SavedItem[]>;
  addSavedItem(userId: string, product: SavedItem): Promise<void>;
  removeSavedItem(userId: string, id: string): Promise<void>;
  getProfile(userId: string): Promise<Profile>;
  saveProfile(userId: string, profile: Profile): Promise<Profile>;
  listOutfits(userId: string): Promise<SavedOutfit[]>;
  saveOutfit(userId: string, outfit: NewSavedOutfit): Promise<SavedOutfit>;
  deleteOutfit(userId: string, id: string): Promise<boolean>;
}
